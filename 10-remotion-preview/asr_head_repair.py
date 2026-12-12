# -*- coding: utf-8 -*-
"""修复 ASR 漏识别开头：检测首词起点异常，切前段带提示词重识别，通过对齐率校验后补回词级时间戳。

适用场景：整段配音开头有语音（如念出标题、第一两句），但 ASR 从中间才开始识别，
导致 .words.json 缺 0..首词 这一段，字幕时间轴塌到后段。

用法：
    python asr_head_repair.py "<配音目录>" "<basename>" [--prompt "提示词"] [--dry] [--force]

行为：
- 首词 start <= 0.4s 视为正常，直接退出（无需修复）。
- 截取 0..(首词 start + 0.05) 音频，调本地 3900 转写，默认提示词取 制作计划 该条的前两句。
- 把重识别结果前插到 words，再用 subtitle_builder 的字符级对齐算覆盖率；
  覆盖率 >= 0.94 才写回（写前备份 .bak），否则不落盘并打印差异，交人工判断。
"""
import json, io, os, re, sys, uuid, shutil, subprocess, tempfile, urllib.request
import difflib

def is_vis(ch):
    return bool(re.match(r"[\u4e00-\u9fffA-Za-z0-9]", ch))

def asr(path, prompt=""):
    boundary = "asr-" + uuid.uuid4().hex
    parts = []
    fields = {"model": "faster-whisper", "language": "zh", "response_format": "verbose_json",
              "timestamp_granularities[]": "word"}
    if prompt:
        fields["prompt"] = prompt
    for k, v in fields.items():
        parts.append(("--" + boundary + '\r\nContent-Disposition: form-data; name="' + k + '"\r\n\r\n' + v + "\r\n").encode())
    parts.append(("--" + boundary + '\r\nContent-Disposition: form-data; name="file"; filename="n.wav"\r\nContent-Type: audio/wav\r\n\r\n').encode())
    parts.append(open(path, "rb").read())
    parts.append(("\r\n--" + boundary + "--\r\n").encode())
    req = urllib.request.Request("http://127.0.0.1:3900/v1/audio/transcriptions", data=b"".join(parts),
                                 headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)

def coverage(full_text, words):
    """文案可视字序列与 words 的可视字序列对齐率。"""
    a = "".join(c for c in full_text if is_vis(c))
    b = "".join(c for w in words for c in w["word"] if is_vis(c))
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()

def main():
    argv = sys.argv[1:]
    if len(argv) < 2:
        print('用法: python asr_head_repair.py "<配音目录>" "<basename>" [--prompt "..."] [--dry] [--force]')
        return 2
    aud, base = argv[0], argv[1]
    prompt = ""
    dry = "--dry" in argv
    force = "--force" in argv
    if "--prompt" in argv:
        prompt = argv[argv.index("--prompt") + 1]

    words_path = os.path.join(aud, base + ".words.json")
    wav_path = os.path.join(aud, base + ".wav")
    plan_path = os.path.join(aud, "制作计划.json")
    for p in (words_path, wav_path):
        if not os.path.exists(p):
            print("缺少文件:", p)
            return 2

    rec = json.load(io.open(words_path, encoding="utf-8"))
    words = rec["words"]
    if not words:
        print("words 为空，交人工")
        return 1
    first = words[0]["start"]
    if first <= 0.4:
        print(f"首词起点 {first:.2f}s，在正常范围内，无需修复")
        return 0

    lines = []
    if os.path.exists(plan_path):
        for plan in json.load(io.open(plan_path, encoding="utf-8")):
            if plan["basename"] == base:
                lines = plan["lines"]
                break
    full_text = "".join(lines) if lines else rec.get("text", "")
    if not prompt:
        prompt = "".join(lines[:2]) or rec.get("text", "")

    cut_end = min(first + 0.05, first + 0.05)
    tmp = os.path.join(tempfile.gettempdir(), f"head_{uuid.uuid4().hex[:8]}.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", wav_path, "-t", f"{cut_end:.3f}",
                    "-ar", "16000", "-ac", "1", tmp], check=True)
    d = asr(tmp, prompt)
    heard = [{"word": w["word"], "start": w["start"], "end": w["end"]} for w in d.get("words", [])]
    if not heard:
        print(f"前段 {cut_end:.2f}s 重识别无结果，未修改")
        return 1

    merged = heard + [w for w in words if w["start"] >= cut_end - 0.05 - 0.01]
    before = coverage(full_text, words)
    after = coverage(full_text, merged)
    print(f"首词起点 {first:.2f}s｜前段识别 {len(heard)} 词，最早 {heard[0]['start']:.2f}s｜"
          f"覆盖率 {before:.3f} -> {after:.3f}")
    print("  前段文本:", "".join(w["word"] for w in heard))
    if after < 0.94 and not force:
        print("覆盖率未达 0.94，不落盘。确认无误后加 --force 或人工补。")
        return 1
    if dry:
        print("[dry] 未写入。")
        return 0
    if not os.path.exists(words_path + ".bak"):
        shutil.copy2(words_path, words_path + ".bak")
    rec["words"] = merged
    json.dump(rec, io.open(words_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("已写入", words_path, "words:", len(merged))
    return 0

if __name__ == "__main__":
    sys.exit(main())
