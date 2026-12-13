# -*- coding: utf-8 -*-
"""Interactive local export dashboard (port 9156) with Start / Stop / Retry / Rerender controls."""
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parent
PROC_LOCK = threading.RLock()
RENDER_PROC = None


def current_job_dir() -> Path:
    return Path(json.loads((ROOT / "当前导出任务.json").read_text(encoding="utf-8"))["job_dir"])


def is_running() -> bool:
    global RENDER_PROC
    with PROC_LOCK:
        return RENDER_PROC is not None and RENDER_PROC.poll() is None


def start_render(only=None, reset_failed=False, reset_all=False):
    global RENDER_PROC
    with PROC_LOCK:
        if is_running():
            return False, "已有渲染任务正在运行"
        job_dir = current_job_dir()
        status_path = job_dir / "导出状态.json"
        stop_flag = job_dir / "STOP_REQUESTED"
        stop_flag.unlink(missing_ok=True)
        state = json.loads(status_path.read_text(encoding="utf-8"))
        changed = False
        for row in state.get("jobs", []):
            if reset_all or (reset_failed and row.get("state") == "failed") or (only and row["id"] in only):
                row["state"] = "queued"
                row["progress"] = 0
                row.pop("error", None)
                changed = True
        if changed:
            tmp = status_path.with_suffix(".ui.tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(status_path)

        engine = state.get("engine", "remotion")
        if engine == "ffmpeg_nvenc":
            cmd = [sys.executable, str(ROOT / "render_ffmpeg_exports.py"), "--job", str(job_dir)]
            if only:
                cmd += ["--only", *only]
        else:
            cmd = ["node", str(ROOT / "render_exports.cjs")]

        RENDER_PROC = subprocess.Popen(
            cmd, cwd=ROOT,
            stdout=open(job_dir / "render.stdout.log", "a", encoding="utf-8"),
            stderr=open(job_dir / "render.stderr.log", "a", encoding="utf-8"),
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return True, "已启动渲染"


def stop_render():
    global RENDER_PROC
    with PROC_LOCK:
        job_dir = current_job_dir()
        (job_dir / "STOP_REQUESTED").write_text("1", encoding="utf-8")
        if is_running():
            RENDER_PROC.terminate()
            return True, "正在停止渲染…"
        return True, "当前无运行中的渲染任务"


HTML = r'''<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>本地渲染控制台</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; background: #14191e; color: #e6ecf2; font: 13px "Microsoft YaHei", sans-serif; }
  main { max-width: 1480px; margin: 20px auto; padding: 0 20px 36px; }
  .top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; }
  h1 { font-size: 20px; margin: 0; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; background: #223544; color: #7cd4b3; margin-left: 8px; vertical-align: middle; }
  .controls { display: flex; flex-wrap: wrap; gap: 8px; }
  button { cursor: pointer; border: 1px solid #394654; background: #212a33; color: #e6ecf2; padding: 7px 12px; border-radius: 6px; font: 12px "Microsoft YaHei", sans-serif; transition: .15s; }
  button:hover:not(:disabled) { background: #2c3844; border-color: #53667a; }
  button:disabled { opacity: .45; cursor: not-allowed; }
  button.primary { background: #237a5b; border-color: #2f9a74; color: #fff; font-weight: 600; }
  button.primary:hover:not(:disabled) { background: #2a916c; }
  button.danger { background: #6b292e; border-color: #933c43; color: #fff; }
  button.danger:hover:not(:disabled) { background: #843339; }
  button.mini { padding: 2px 8px; font-size: 11px; }
  .card { background: #1b2229; border: 1px solid #2b343e; border-radius: 10px; padding: 12px 16px; margin-top: 12px; }
  .meta { color: #9fb0c1; font-size: 12px; margin: 4px 0; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
  .path-box { font-family: Consolas, monospace; background: #12171c; padding: 3px 7px; border-radius: 5px; color: #c7d5e2; font-size: 12px; }
  #summary { font-size: 16px; font-weight: 600; margin-bottom: 4px; }
  .overall-bar { width: 100%; height: 9px; accent-color: #4dc498; margin-top: 6px; }
  .list { margin-top: 14px; display: flex; flex-direction: column; gap: 2px; }
  .row { display: grid; grid-template-columns: minmax(220px, 1.8fr) 68px 170px 68px 68px 56px 145px; align-items: center; gap: 10px; padding: 4px 10px; border-radius: 4px; }
  .row:hover { background: #1c242c; }
  .row.head { position: sticky; top: 0; z-index: 10; background: #14191e; color: #8c9eae; font-size: 12px; padding: 8px 10px; }
  .row.head:hover { background: transparent; }
  .row.is-rendering { background: #17232e; }
  .row.is-failed { background: #2b1a1d; }
  .title { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .prog { display: flex; align-items: center; gap: 6px; }
  progress.row-bar { flex: 1; height: 6px; accent-color: #4dc498; }
  .pct { font-size: 12px; color: #9eb0c2; width: 34px; text-align: right; }
  .num { color: #b5c4d3; font-size: 12px; font-variant-numeric: tabular-nums; text-align: right; }
  .acts { display: flex; align-items: center; gap: 8px; justify-content: flex-end; }
  .st { display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 11px; text-align: center; }
  .st-queued { background: #262f38; color: #9aaaba; }
  .st-rendering { background: #1e3a4d; color: #7cc9ff; }
  .st-done { background: #1a382c; color: #7ee2b8; }
  .st-failed { background: #4a2326; color: #ff9c9c; }
  a { color: #7ee2b8; text-decoration: none; font-size: 12px; }
  a:hover { text-decoration: underline; }
  #toast { position: fixed; right: 20px; bottom: 20px; background: #23313d; border: 1px solid #445a6e; color: #eef4fa; padding: 9px 14px; border-radius: 6px; display: none; z-index: 99; }
  details { grid-column: 1 / -1; white-space: pre-wrap; color: #ff9c9c; font-size: 11px; word-break: break-all; padding-top: 4px; }
</style>
<main>
  <div class="top">
    <h1>本地渲染控制台 <span class="badge" id="engine">读取中</span></h1>
    <div class="controls">
      <button class="primary" id="btnStart" onclick="act('/api/start')">▶ 开始渲染</button>
      <button class="danger" id="btnStop" onclick="act('/api/stop')">■ 停止渲染</button>
      <button id="btnRetry" onclick="act('/api/retry-failed')">↻ 重试失败项</button>
      <button id="btnReset" onclick="confirmReset()">⟲ 全部重渲</button>
    </div>
  </div>
  <div class="card">
    <div id="summary">读取中…</div>
    <div class="meta">
      <span id="settings"></span>
      <span id="elapsed"></span>
    </div>
    <div class="meta">
      <span>输出目录：</span>
      <span class="path-box" id="outDir">-</span>
      <button class="mini" onclick="copyText(document.querySelector('#outDir').textContent)">复制目录</button>
    </div>
    <progress class="overall-bar" id="overall" max="1" value="0"></progress>
  </div>
  <div class="list">
    <div class="row head">
      <span>序号 / 标题</span><span>状态</span><span>进度</span><span style="text-align:right">片长</span><span style="text-align:right">耗时</span><span style="text-align:right">倍率</span><span style="text-align:right">成片与操作</span>
    </div>
    <div id="rows"></div>
  </div>
</main>
<div id="toast"></div>
<script>
const labels = { queued: '排队中', rendering: '渲染中', done: '已完成', failed: '失败' };
const phaseLabels = { idle: '就绪', preparing_overlays: '生成透明文案层…', rendering: '渲染中', done: '全部完成', stopped: '已停止', completed_with_errors: '完成（有失败项）', failed: '失败' };
function el(tag, text, cls) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; }
function toast(msg) { const t = document.querySelector('#toast'); t.textContent = msg; t.style.display = 'block'; clearTimeout(window._tt); window._tt = setTimeout(() => t.style.display = 'none', 2600); }
async function copyText(txt) { try { await navigator.clipboard.writeText(txt); toast('已复制：' + txt); } catch { toast('复制失败，请手动复制'); } }
async function act(url) {
  try {
    const r = await fetch(url, { method: 'POST' });
    const d = await r.json();
    toast(d.message || (r.ok ? '已执行' : '操作失败'));
    update();
  } catch (e) { toast('请求失败：' + e); }
}
function confirmReset() { if (confirm('确认将全部条目重置并重新渲染吗？')) act('/api/reset-all'); }

async function update() {
  try {
    const s = await (await fetch('/status', { cache: 'no-store' })).json();
    const done = s.jobs.filter(j => j.state === 'done').length;
    const active = s.jobs.filter(j => j.state === 'rendering').length;
    const fail = s.jobs.filter(j => j.state === 'failed').length;
    const running = !!s.process_running || active > 0 || s.phase === 'preparing_overlays';
    document.querySelector('#engine').textContent = s.engine === 'ffmpeg_nvenc' ? 'FFmpeg NVENC 直出' : 'Remotion';
    document.querySelector('#settings').textContent = s.settings || '';
    document.querySelector('#outDir').textContent = s.output_dir || s.batch_dir || s.job_dir || '-';
    const sumProg = s.jobs.reduce((acc, j) => acc + (j.progress || 0), 0) / Math.max(1, s.jobs.length);
    document.querySelector('#overall').value = sumProg;
    document.querySelector('#summary').textContent =
      `${phaseLabels[s.phase] || s.phase}　|　已完成 ${done} / ${s.jobs.length}　渲染中 ${active}　失败 ${fail}　(${Math.round(sumProg * 100)}%)`;
    document.querySelector('#elapsed').textContent = s.total_elapsed_seconds ? `总耗时：${s.total_elapsed_seconds} 秒` : '';

    document.querySelector('#btnStart').disabled = running || done === s.jobs.length;
    document.querySelector('#btnStop').disabled = !running;
    document.querySelector('#btnRetry').disabled = running || fail === 0;
    document.querySelector('#btnReset').disabled = running;

    const list = document.querySelector('#rows');
    list.replaceChildren();
    for (const j of s.jobs) {
      const row = el('div', undefined, 'row' + (j.state === 'rendering' ? ' is-rendering' : j.state === 'failed' ? ' is-failed' : ''));
      const seq = (j.basename || j.id).split('-')[1] || j.id;
      const title = el('span', `${seq} · ${j.title}`, 'title');
      title.title = `${seq} · ${j.title}`;

      const st = el('span', labels[j.state] || j.state, 'st st-' + (j.state || 'queued'));

      const prog = el('div', undefined, 'prog');
      const bar = el('progress', undefined, 'row-bar');
      bar.max = 1; bar.value = j.progress || 0;
      prog.append(bar, el('span', Math.round((j.progress || 0) * 100) + '%', 'pct'));

      const dur = el('span', (j.duration || 0).toFixed(2) + 's', 'num');
      const elap = el('span', j.elapsed_seconds ? j.elapsed_seconds.toFixed(1) + 's' : '-', 'num');
      const spd = el('span', (j.elapsed_seconds && j.duration) ? (j.duration / j.elapsed_seconds).toFixed(2) + 'x' : '-', 'num');

      const acts = el('div', undefined, 'acts');
      if (j.state === 'done' && j.bytes) {
        const a = el('a', `下载 (${(j.bytes / 1048576).toFixed(1)} MB)`);
        a.href = '/file/' + encodeURIComponent(j.id);
        acts.append(a);
      }
      const btn = el('button', '重渲', 'mini');
      btn.disabled = running;
      btn.onclick = () => act('/api/rerender/' + encodeURIComponent(j.id));
      acts.append(btn);

      row.append(title, st, prog, dur, elap, spd, acts);
      if (j.error) {
        const d = el('details');
        d.append(el('summary', '错误详情'), el('div', j.error));
        row.append(d);
      }
      list.append(row);
    }
  } catch {
    document.querySelector('#summary').textContent = '连接本地服务中…';
  }
}
update();
setInterval(update, 1000);
</script>
</html>'''


class Handler(BaseHTTPRequestHandler):
    def send_json(self, code, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        job_dir = current_job_dir()
        if self.path == "/status":
            state = json.loads((job_dir / "导出状态.json").read_text(encoding="utf-8"))
            state["process_running"] = is_running()
            self.send_json(200, state)
            return
        if self.path.startswith("/file/"):
            ident = unquote(self.path.split("/file/", 1)[1])
            state = json.loads((job_dir / "导出状态.json").read_text(encoding="utf-8"))
            row = next((r for r in state["jobs"] if r["id"] == ident and r["state"] == "done"), None)
            if not row:
                self.send_error(404)
                return
            p = job_dir / row["output"]
            if not p.is_file():
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(p.stat().st_size))
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(p.name))
            self.end_headers()
            with p.open("rb") as f:
                while chunk := f.read(1048576):
                    self.wfile.write(chunk)
            return
        body = HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path == "/api/start":
            ok, msg = start_render()
            self.send_json(200 if ok else 409, {"ok": ok, "message": msg})
        elif self.path == "/api/stop":
            ok, msg = stop_render()
            self.send_json(200, {"ok": ok, "message": msg})
        elif self.path == "/api/retry-failed":
            ok, msg = start_render(reset_failed=True)
            self.send_json(200 if ok else 409, {"ok": ok, "message": msg})
        elif self.path == "/api/reset-all":
            ok, msg = start_render(reset_all=True)
            self.send_json(200 if ok else 409, {"ok": ok, "message": msg})
        elif self.path.startswith("/api/rerender/"):
            ident = unquote(self.path.split("/api/rerender/", 1)[1])
            ok, msg = start_render(only=[ident])
            self.send_json(200 if ok else 409, {"ok": ok, "message": msg})
        else:
            self.send_json(404, {"ok": False, "message": "未知接口"})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("Export dashboard: http://127.0.0.1:9156", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 9156), Handler).serve_forever()
