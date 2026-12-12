# Windows 一键初始化脚本（部署到新电脑时执行）
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "=== 1/4 检查基础工具 ===" -ForegroundColor Cyan
foreach ($cmd in @("python", "node", "npm", "ffmpeg", "ffprobe")) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        throw "未找到命令 '$cmd'，请先安装并加入系统 PATH。"
    }
}

Write-Host "=== 2/4 安装 Python 依赖 ===" -ForegroundColor Cyan
python -m pip install -r (Join-Path $Root "requirements.txt")

Write-Host "=== 3/4 安装 Remotion 依赖并打上 Studio 补丁 ===" -ForegroundColor Cyan
Push-Location (Join-Path $Root "10-remotion-preview")
try {
    npm install
} finally {
    Pop-Location
}

Write-Host "=== 4/4 生成本机 bridge-tools.json 与必要空目录 ===" -ForegroundColor Cyan
$nodePath = (Get-Command node).Source
$ffprobePath = (Get-Command ffprobe).Source
$toolsJson = @{ node = $nodePath; ffprobe = $ffprobePath } | ConvertTo-Json
$toolsPath = Join-Path $Root "10-remotion-preview\bridge-tools.json"
[System.IO.File]::WriteAllText($toolsPath, $toolsJson + "`n", [System.Text.UTF8Encoding]::new($false))

foreach ($dir in @(
    "06-导出记录",
    "10-remotion-preview\public\assets",
    "10-remotion-preview\public\fonts",
    "10-remotion-preview\public\subtitles",
    "10-remotion-preview\共用资源\配乐",
    "10-remotion-preview\素材纠正历史",
    "11-素材使用账本\锁定快照"
)) {
    New-Item -ItemType Directory -Force -Path (Join-Path $Root $dir) | Out-Null
}

Write-Host "=== 运行环境自检 ===" -ForegroundColor Cyan
python (Join-Path $Root "check_env.py")
Write-Host "`n部署完成！运行 '10-remotion-preview\启动可调整预览.cmd' 即可打开剪辑台。" -ForegroundColor Green
