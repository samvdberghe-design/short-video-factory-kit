# -*- coding: utf-8 -*-
"""One-click environment check for short-video-factory-kit."""
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run_ver(cmd):
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        return True, out.strip().splitlines()[0]
    except Exception as exc:
        return False, str(exc)


def main():
    ok_all = True
    print("=== Short-Video Factory Kit 环境自检 ===")
    print(f"[PASS] Python: {sys.version.split()[0]} ({sys.executable})")

    for tool, args in [("node", ["-v"]), ("npm", ["-v"]), ("ffmpeg", ["-version"]), ("ffprobe", ["-version"])]:
        exe = shutil.which(tool) or shutil.which(tool + ".cmd")
        if not exe:
            print(f"[FAIL] {tool}: 未在 PATH 中找到")
            ok_all = False
            continue
        ok, line = run_ver([exe, *args])
        print(f"[{'PASS' if ok else 'FAIL'}] {tool}: {line}")
        if not ok:
            ok_all = False

    # Check NVENC availability
    if shutil.which("ffmpeg"):
        ok, out = run_ver(["ffmpeg", "-hide_banner", "-encoders"])
        has_nvenc = False
        try:
            full = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True, errors="replace")
            has_nvenc = "hevc_nvenc" in full
        except Exception:
            pass
        print(f"[{'PASS' if has_nvenc else 'WARN'}] FFmpeg hevc_nvenc: {'支持 NVIDIA 硬编码' if has_nvenc else '未检测到 hevc_nvenc（需 NVIDIA 显卡驱动与支持 NVENC 的 FFmpeg）'}")

    for mod in ("numpy", "PIL", "playwright"):
        found = importlib.util.find_spec(mod) is not None
        print(f"[{'PASS' if found else 'FAIL'}] Python 模块 {mod}: {'已安装' if found else '未安装，请运行 pip install -r requirements.txt'}")
        if not found:
            ok_all = False

    nm = ROOT / "10-remotion-preview/node_modules"
    print(f"[{'PASS' if nm.is_dir() else 'WARN'}] Remotion node_modules: {'已安装' if nm.is_dir() else '尚未安装，请运行 setup.ps1 或 npm install'}")

    bt = ROOT / "10-remotion-preview/bridge-tools.json"
    print(f"[{'PASS' if bt.is_file() else 'WARN'}] bridge-tools.json: {'已生成' if bt.is_file() else '尚未生成，运行 setup.ps1 自动生成'}")

    print("\n结论：", "环境就绪，可以启动服务！" if ok_all else "存在缺失项，请先按上方 [FAIL] 提示补齐后重新运行。")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
