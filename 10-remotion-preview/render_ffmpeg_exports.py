# -*- coding: utf-8 -*-
"""Fast direct FFmpeg NVENC 4K60 H.265 renderer for Remotion export jobs.

Supports both:
- SingleMaterial + FullLengthCopy (大字报) batches
- Multi-clip Video + OpeningCover + LiveSubtitles (常规口播) batches

Reads 当前导出任务.json (or --job <dir>) and updates 导出状态.json in real time
so the 9156 dashboard shows live progress, elapsed times, and per-item controls.
"""
import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCK = threading.RLock()
STOP_EVENT = threading.Event()
ACTIVE_PROCS = set()


def iso_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(status_path: Path, state: dict):
    with LOCK:
        state["updated_at"] = iso_now()
        tmp = status_path.with_suffix(".ffmpeg.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(10):
            try:
                os.replace(tmp, status_path)
                return
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.08)


def parse_tsx(tsx_path: Path, source_fps: int = 30):
    ast = json.loads(subprocess.check_output(
        ["node", str(ROOT / "clip-source.cjs"), str(tsx_path)],
        cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW
    ))
    clips = sorted(ast["clips"], key=lambda c: c["from"])
    text = tsx_path.read_text(encoding="utf-8")

    # Detect SingleMaterial holdFrames
    hold_m = re.search(r"<SingleMaterial\s+holdFrames=\{(\d+)\}", text)
    hold_frames = int(hold_m.group(1)) if hold_m else 0

    # Detect FullLengthCopy vs OpeningCover
    overlay = None
    flc_m = re.search(r"<FullLengthCopy\s+([^>]+)>\{(\".*?\")\}</FullLengthCopy>", text, re.S)
    if flc_m:
        attrs, raw_str = flc_m.group(1), flc_m.group(2)
        num_m = re.search(r'number=\{(".*?")\}', attrs)
        top_m = re.search(r'top=\{(\d+)\}', attrs)
        lay_m = re.search(r'layout=(?:"([^"]+)"|\{(".*?")\})', attrs)
        layout_val = lay_m.group(1) if (lay_m and lay_m.group(1)) else (json.loads(lay_m.group(2)) if lay_m else None)
        overlay = {
            "kind": "full_length_copy",
            "number": json.loads(num_m.group(1)) if num_m else "",
            "top": int(top_m.group(1)) if top_m else 460,
            "layout": layout_val,
            "text": json.loads(raw_str),
        }
    else:
        cov_m = re.search(r"<OpeningCover\s+(.*?)/>", text, re.S)
        if cov_m:
            attrs = cov_m.group(1)
            def gp(name, default=None):
                m = re.search(rf"{name}=\{{(.+?)\}}", attrs)
                return json.loads(m.group(1)) if m else default
            overlay = {
                "kind": "opening_cover",
                "title": gp("title", ""),
                "sequence": gp("sequence", 1),
                "productionName": gp("productionName", ""),
                "layoutId": gp("layoutId", "C13"),
                "lead": gp("lead", ""),
                "details": gp("details", []),
            }

    # Detect PictureAccents
    accents = []
    acc_m = re.search(r"<PictureAccents\s+cues=\{(\[.*?\])\}\s*/>", text, re.S)
    if acc_m:
        accents = json.loads(acc_m.group(1))

    # Detect LiveSubtitles
    sub_m = re.search(r'<LiveSubtitles\s+[^>]*staticFile\("([^"]+)"\)', text)
    subtitle_rel = sub_m.group(1) if sub_m else None

    # Parse Audio clips
    audios = []
    for m in re.finditer(r"<Audio\s+(.*?)/>", text):
        a = m.group(1)
        src_m = re.search(r'staticFile\("([^"]+)"\)', a)
        frm_m = re.search(r"from=\{(\d+)\}", a)
        dur_m = re.search(r"durationInFrames=\{(\d+)\}", a)
        vol_m = re.search(r"volume=\{([0-9.]+)\}", a)
        trim_m = re.search(r"trimBefore=\{(\d+)\}", a)
        if src_m and dur_m:
            audios.append({
                "src": src_m.group(1),
                "from": int(frm_m.group(1)) if frm_m else 0,
                "duration": int(dur_m.group(1)),
                "trim": int(trim_m.group(1)) if trim_m else 0,
                "volume": float(vol_m.group(1)) if vol_m else 1.0,
            })

    return {
        "clips": clips,
        "hold_frames": hold_frames,
        "overlay": overlay,
        "accents": accents,
        "subtitle_rel": subtitle_rel,
        "audios": audios,
        "source_fps": source_fps,
    }


def render_overlays_batch(overlay_jobs, public_dir: Path, cache_dir: Path):
    """Render all missing 2160x3840 transparent PNG overlays using ONE Edge browser instance."""
    needed = [j for j in overlay_jobs if not Path(j["outPng"]).is_file()]
    if not needed:
        return
    spec_path = cache_dir / "overlay_specs.json"
    spec_path.write_text(json.dumps(needed, ensure_ascii=False, indent=2), encoding="utf-8")
    subprocess.run(
        ["node", str(ROOT / "build_overlay_html.cjs"), str(spec_path), str(ROOT), str(public_dir)],
        cwd=ROOT, check=True, creationflags=subprocess.CREATE_NO_WINDOW
    )
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        try:
            page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=2)
            for item in needed:
                if STOP_EVENT.is_set():
                    break
                html_text = Path(item["outHtml"]).read_text(encoding="utf-8")
                page.set_content(html_text, wait_until="load")
                page.evaluate("() => document.fonts.ready")
                page.screenshot(path=item["outPng"], omit_background=True, type="png")
        finally:
            browser.close()


def write_ass(sub_json_path: Path, ass_path: Path):
    subs = load_json(sub_json_path)
    sub_fps = subs["fps"]
    def fmt(sec):
        cs = int(round(sec * 100))
        h, cs = divmod(cs, 360000)
        m, cs = divmod(cs, 6000)
        s, cs = divmod(cs, 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 2160",
        "PlayResY: 3840",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        # Calibrated to match Chromium 66px@1080p (126px glyph height @4K) & 8px stroke
        "Style: Default,Microsoft YaHei,176,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,10,4,8,120,120,2348,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cue in subs["cues"]:
        s = cue["from"] / sub_fps
        e = (cue["from"] + cue["duration"]) / sub_fps
        txt = cue["text"].replace("\\", "\\\\").replace("\n", "\\N")
        lines.append(f"Dialogue: 0,{fmt(s)},{fmt(e)},Default,,0,0,0,,{txt}")
    ass_path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def render_one(row: dict, parsed: dict, public_dir: Path, cache_dir: Path, job_dir: Path, status_path: Path, state: dict):
    if STOP_EVENT.is_set():
        return
    fps = parsed["source_fps"]
    clips = parsed["clips"]
    audios = parsed["audios"]
    overlay = parsed["overlay"]
    hold_frames = parsed["hold_frames"]
    total_sec = row["duration"]
    out_mp4 = Path(job_dir) / row["output"]
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = out_mp4.with_suffix(".rendering.mp4")

    t0 = time.perf_counter()
    with LOCK:
        row["state"] = "rendering"
        row["progress"] = 0
        row["started_at"] = iso_now()
        row.pop("error", None)
    save_state(status_path, state)
    print(f"RENDER_START {row['id']}", flush=True)

    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-progress", "pipe:1"]
    filter_parts = []

    for idx, c in enumerate(clips):
        src_path = public_dir / c["src"]
        rate = (c.get("attrs", {}).get("playbackRate", {}).get("value")) or 1
        start_s = c["trim"] / fps
        dur_s = c["duration"] / fps
        src_dur_s = dur_s * rate
        cmd += ["-hwaccel", "cuda", "-ss", f"{start_s:.6f}", "-t", f"{src_dur_s + 0.15:.6f}", "-i", str(src_path)]
        chain = [f"[{idx}:v]scale=2160:3840:force_original_aspect_ratio=increase:flags=bicubic,crop=2160:3840,setsar=1"]
        if abs(rate - 1.0) > 1e-4:
            chain.append(f"setpts=PTS/{rate:.6f}")
        chain.append("fps=60")
        chain.append(f"trim=duration={dur_s:.6f},setpts=PTS-STARTPTS")
        if hold_frames > 0 and idx == len(clips) - 1:
            hold_s = hold_frames / fps
            chain.append(f"tpad=stop_mode=clone:stop_duration={hold_s:.6f}")
        chain.append("format=yuv420p")
        filter_parts.append(",".join(chain) + f"[v{idx}]")

    cur_v = "[v0]"
    if len(clips) > 1:
        v_concat = "".join(f"[v{i}]" for i in range(len(clips)))
        filter_parts.append(f"{v_concat}concat=n={len(clips)}:v=1:a=0[vcat]")
        cur_v = "[vcat]"

    next_idx = len(clips)
    if overlay:
        png_path = cache_dir / f"{row['id']}.png"
        cmd += ["-i", str(png_path)]
        if overlay["kind"] == "full_length_copy":
            filter_parts.append(f"{cur_v}[{next_idx}:v]overlay=0:0:eof_action=repeat:shortest=0[vcov]")
        else:
            filter_parts.append(f"{cur_v}[{next_idx}:v]overlay=0:0:enable='lt(n,10)':eof_action=repeat:shortest=0[vcov]")
        cur_v = "[vcov]"
        next_idx += 1

    total_frames_60 = int(round(total_sec * 60))
    for acc_i, acc in enumerate(parsed.get("accents") or []):
        acc_png = cache_dir / f"{row['id']}-accent-{acc_i}.png"
        frm60 = max(10, int(round(acc["start"] * total_frames_60)))
        to60 = min(total_frames_60, int(round(acc["end"] * total_frames_60)))
        if to60 > frm60 and acc_png.is_file():
            cmd += ["-i", str(acc_png)]
            out_lbl = f"[vacc{acc_i}]"
            filter_parts.append(f"{cur_v}[{next_idx}:v]overlay=0:0:enable='between(n,{frm60},{to60 - 1})':eof_action=repeat:shortest=0{out_lbl}")
            cur_v = out_lbl
            next_idx += 1

    if parsed["subtitle_rel"]:
        ass_path = cache_dir / f"{row['id']}.ass"
        write_ass(public_dir / parsed["subtitle_rel"], ass_path)
        ass_esc = str(ass_path).replace("\\", "/").replace(":", "\\:")
        filter_parts.append(f"{cur_v}ass='{ass_esc}',format=yuv420p[vout]")
        cur_v = "[vout]"
    else:
        filter_parts.append(f"{cur_v}format=yuv420p[vout]")
        cur_v = "[vout]"

    audio_labels = []
    for a_i, a in enumerate(audios):
        inp = next_idx + a_i
        cmd += ["-i", str(public_dir / a["src"])]
        start_s = a["trim"] / fps
        dur_s = a["duration"] / fps
        delay_ms = int(round(a["from"] * 1000 / fps))
        filter_parts.append(
            f"[{inp}:a]atrim=start={start_s:.6f}:duration={dur_s:.6f},asetpts=PTS-STARTPTS,"
            f"volume={a['volume']},adelay={delay_ms}:all=1[a{a_i}]"
        )
        audio_labels.append(f"[a{a_i}]")

    if len(audio_labels) == 1:
        filter_parts.append(f"{audio_labels[0]}apad=whole_dur={total_sec:.6f},atrim=0:{total_sec:.6f}[aout]")
    elif len(audio_labels) > 1:
        filter_parts.append(f"{''.join(audio_labels)}amix=inputs={len(audio_labels)}:normalize=0:duration=longest,apad=whole_dur={total_sec:.6f},atrim=0:{total_sec:.6f}[aout]")

    cmd += ["-filter_complex", ";".join(filter_parts), "-map", cur_v]
    if audio_labels:
        cmd += ["-map", "[aout]", "-c:a", "aac", "-b:a", "320k"]
    cmd += [
        "-c:v", "hevc_nvenc", "-rc", "vbr", "-preset", "p1",
        "-b:v", "40M", "-maxrate", "60M", "-bufsize", "120M",
        "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-tag:v", "hvc1", "-r", "60",
        "-t", f"{total_sec:.6f}", "-movflags", "+faststart",
        str(tmp_mp4)
    ]

    # stderr goes to a file: an unread PIPE can fill up and deadlock ffmpeg.
    err_path = cache_dir / f"{row['id']}.ffmpeg.log"
    err_file = open(err_path, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=err_file,
        text=True, encoding="utf-8", errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW
    )
    with LOCK:
        ACTIVE_PROCS.add(proc)
    last_save = time.monotonic()
    last_progress_at = time.monotonic()
    last_out_us = -1
    timed_out_reason = None
    max_wall_sec = max(120.0, total_sec * 8.0)
    stall_sec = 45.0
    done_watching = threading.Event()

    def watchdog():
        nonlocal timed_out_reason
        while not done_watching.wait(2.0):
            if STOP_EVENT.is_set() or (job_dir / "STOP_REQUESTED").exists():
                STOP_EVENT.set()
                proc.terminate()
                return
            now_t = time.monotonic()
            if now_t - last_progress_at > stall_sec:
                timed_out_reason = f"渲染进度停滞超过 {int(stall_sec)} 秒，已自动中止以免阻塞批次"
                proc.terminate()
                return
            if now_t - t0 > max_wall_sec:
                timed_out_reason = f"单条渲染超过上限 {int(max_wall_sec)} 秒，已自动中止"
                proc.terminate()
                return

    watcher = threading.Thread(target=watchdog, daemon=True)
    watcher.start()
    try:
        for line in proc.stdout:
            if STOP_EVENT.is_set() or (job_dir / "STOP_REQUESTED").exists():
                STOP_EVENT.set()
                proc.terminate()
                break
            if line.startswith("out_time_us="):
                raw = line.split("=", 1)[1].strip()
                if raw.isdigit():
                    cur_us = int(raw)
                    if cur_us > last_out_us:
                        last_out_us = cur_us
                        last_progress_at = time.monotonic()
                    prog = min(0.99, max(0.0, cur_us / (total_sec * 1_000_000)))
                    row["progress"] = round(prog, 4)
                    now = time.monotonic()
                    if now - last_save > 0.6:
                        last_save = now
                        save_state(status_path, state)
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    finally:
        done_watching.set()
        err_file.close()
        with LOCK:
            ACTIVE_PROCS.discard(proc)
    stderr = err_path.read_text(encoding="utf-8", errors="replace")

    if STOP_EVENT.is_set():
        tmp_mp4.unlink(missing_ok=True)
        with LOCK:
            row["state"] = "queued"
            row["progress"] = 0
        save_state(status_path, state)
        return

    if timed_out_reason or proc.returncode != 0:
        tmp_mp4.unlink(missing_ok=True)
        with LOCK:
            row["state"] = "failed"
            row["error"] = timed_out_reason or (stderr or f"ffmpeg exit code {proc.returncode}")[-1500:]
        save_state(status_path, state)
        print(f"RENDER_FAILED {row['id']} ({timed_out_reason or proc.returncode})", flush=True)
        return

    os.replace(tmp_mp4, out_mp4)
    elapsed = round(time.perf_counter() - t0, 2)
    with LOCK:
        row["state"] = "done"
        row["progress"] = 1
        row["bytes"] = out_mp4.stat().st_size
        row["elapsed_seconds"] = elapsed
        row["finished_at"] = iso_now()
    save_state(status_path, state)
    print(f"RENDER_DONE {row['id']} ({elapsed}s)", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", type=Path, default=None)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--only", nargs="*", default=None)
    args = parser.parse_args()

    job_dir = args.job or Path(load_json(ROOT / "当前导出任务.json")["job_dir"])
    status_path = job_dir / "导出状态.json"
    stop_flag = job_dir / "STOP_REQUESTED"
    stop_flag.unlink(missing_ok=True)

    state = load_json(status_path)
    public_dir = Path(state["public_dir"])
    snapshot_src = job_dir / "工程快照/src"
    cache_dir = job_dir / "ffmpeg_overlay_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    source_fps = state.get("timeline_source_fps", 30)

    cap = load_json(ROOT / "render_capacity.json") if (ROOT / "render_capacity.json").is_file() else {}
    workers = args.workers or int(cap.get("parallelVideos", 3))

    selected = set(args.only) if args.only else None
    todo = [j for j in state["jobs"] if (selected is None and j.get("state") != "done") or (selected and j["id"] in selected)]
    if not todo:
        state["phase"] = "done"
        save_state(status_path, state)
        print("ALL_DONE", flush=True)
        return

    t_batch = time.perf_counter()
    state["phase"] = "preparing_overlays"
    state["engine"] = "ffmpeg_nvenc"
    state["batch_started_at"] = iso_now()
    state.pop("error", None)
    for row in todo:
        row["state"] = "queued"
        row["progress"] = 0
        row.pop("error", None)
    save_state(status_path, state)

    # 1. Parse all todo TSXs & batch-render transparent 4K overlays in one Edge instance
    parsed_map = {}
    overlay_specs = []
    for row in todo:
        tsx = snapshot_src / f"{row['id']}.tsx"
        p = parse_tsx(tsx, source_fps=source_fps)
        parsed_map[row["id"]] = p
        if p["overlay"]:
            overlay_specs.append({
                **p["overlay"],
                "outHtml": str(cache_dir / f"{row['id']}.html"),
                "outPng": str(cache_dir / f"{row['id']}.png"),
            })
        for acc_i, acc in enumerate(p.get("accents") or []):
            overlay_specs.append({
                "kind": "picture_accent",
                "text": acc["text"],
                "color": acc.get("color", "#ffeb55"),
                "outHtml": str(cache_dir / f"{row['id']}-accent-{acc_i}.html"),
                "outPng": str(cache_dir / f"{row['id']}-accent-{acc_i}.png"),
            })

    render_overlays_batch(overlay_specs, public_dir, cache_dir)
    if STOP_EVENT.is_set() or stop_flag.exists():
        state["phase"] = "stopped"
        save_state(status_path, state)
        return

    state["phase"] = "rendering"
    save_state(status_path, state)

    # 2. Parallel FFmpeg NVENC render
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [
            pool.submit(render_one, row, parsed_map[row["id"]], public_dir, cache_dir, job_dir, status_path, state)
            for row in todo
        ]
        for fut in concurrent.futures.as_completed(futs):
            fut.result()

    if STOP_EVENT.is_set() or stop_flag.exists():
        state["phase"] = "stopped"
    elif any(j.get("state") == "failed" for j in state["jobs"]):
        state["phase"] = "completed_with_errors"
    elif all(j.get("state") == "done" for j in state["jobs"]):
        state["phase"] = "done"
    else:
        state["phase"] = "idle"
    state["total_elapsed_seconds"] = round(time.perf_counter() - t_batch, 2)
    save_state(status_path, state)
    print(f"BATCH_FINISH phase={state['phase']} elapsed={state['total_elapsed_seconds']}s", flush=True)


if __name__ == "__main__":
    main()
