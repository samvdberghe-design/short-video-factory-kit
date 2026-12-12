# Short-Video Factory Kit（批量获客短视频自动化生产套件）

一套面向 Windows + NVIDIA GPU 的批量短视频生产工作流，包含：
- **素材人工标记与去重账本**（`08-批量标记工具` + `11-素材使用账本`，帧级去重、避免同批重复画面）
- **自动化选镜与批量时间线生成**（`10-remotion-preview/batch_pipeline.py`）
- **浏览器可视化剪辑预览台**（Remotion Studio，支持拖动互换镜头、滑移入点、一键替换/丢弃素材、全局撤销）
- **FFmpeg NVENC 极速 4K60 H.265 渲染 + Web 控制台**（比纯 Remotion 逐帧渲染快 6–9 倍，带开始/停止/重试/单条重渲按钮）
- **小V猫发布校验与原地改短号工具**（`xiaovmao_publish.py`，平铺无子目录、防雷同、违禁词/标签自动校验）

---

## 🤖 给豆包 / AI 助手的一键部署指令

如果你是直接把本仓库交给 **豆包** 或其他 AI 助手来帮你部署，直接复制下面这段话发给它即可：

> 请阅读这个仓库的 `README.md` 和 `docs/SOP-全流程操作指南.md`，按以下步骤在我这台 Windows 电脑上完成部署：
> 1. 克隆仓库到本地目录（例如 `D:\short-video-factory-kit`）。
> 2. 检查是否已安装 Python 3.10+、Node.js 20+、FFmpeg（带 `hevc_nvenc`）和 Microsoft Edge；如有缺失请给出安装命令。
> 3. 在仓库根目录执行 `powershell -ExecutionPolicy Bypass -File .\setup.ps1` 完成 Python/Node 依赖安装与 `bridge-tools.json` 生成。
> 4. 确认仓库已内置封面字体 `10-remotion-preview/public/fonts/AlibabaPuHuiTi-3-115-Black.ttf`，并在 `10-remotion-preview/共用资源/配乐/` 放入至少 1 首背景音乐（`.mp3` 或 `.wav`）。
> 5. 运行 `python check_env.py` 与 `10-remotion-preview` 下的单元测试确认全部通过。
> 6. 启动剪辑台（`9154`）、素材桥接（`9155`）与渲染控制台（`9156`），并参考 `examples/demo-batch/` 指导我建立第一批视频。

---

## 💻 运行环境要求

- **操作系统**：Windows 10 / 11（使用同盘 NTFS 硬链接共享媒体，不重复占磁盘）
- **Python**：3.10+（推荐 3.11+）
- **Node.js**：20.19+ / 22.13+ / 24+
- **FFmpeg & FFprobe**：需加入系统 `PATH`；推荐 NVIDIA 显卡 + 支持 `hevc_nvenc` 的 FFmpeg 构建
- **浏览器**：Windows 自带 Microsoft Edge（用于 `render_ffmpeg_exports.py` 毫秒级渲染透明 4K 封面/大字报层）
- **封面字体**：仓库已内置免费的 `AlibabaPuHuiTi-3-115-Black.ttf`（位于 `10-remotion-preview/public/fonts/`），无需手动下载
- **背景音乐**：将任意 `.mp3` / `.wav` 放入 `10-remotion-preview/共用资源/配乐/` 即可自动轮换配乐（也支持通过环境变量 `MUSIC_LIBRARY_DIR` 指定）

---

## 🚀 3 分钟快速部署

```powershell
# 1. 克隆仓库
git clone https://github.com/samvdberghe-design/short-video-factory-kit.git
cd short-video-factory-kit

# 2. 一键安装依赖、打 Studio 补丁并生成本机配置
powershell -ExecutionPolicy Bypass -File .\setup.ps1

# 3. 环境自检
python .\check_env.py

# 4. 跑一遍单元测试确认环境健康
cd .\10-remotion-preview
python -m unittest test_asset_storage.py test_swap_timing.py test_xiaovmao_publish.py
```

---

## 🎬 标准 6 步生产流程

| 步骤 | 做什么 | 命令 / 入口 |
| --- | --- | --- |
| **1. 启动服务** | 启动剪辑台 `9154`、桥接 `9155`、渲染控制台 `9156` | 双击 `10-remotion-preview/启动可调整预览.cmd`；另开 `python export_dashboard.py` |
| **2. 素材入库与标记** | 扫描新视频首帧归组，人工筛选实拍感（A）/待定（B）/CG感（C）与排序 | `python 07-素材筛选/全量扫描/scan_new_media.py <新素材目录>`<br>双击 `08-批量标记工具/打开批量标记.cmd` |
| **3. 准备批次** | 复制 `examples/demo-batch/`，放入文案、完整配音 `.wav` 与同名 `.srt` | 目录结构：`01-文案` / `02-配音` / `工程` |
| **4. 接入剪辑台** | 验收配音与 SRT、自动选镜并生成 Remotion 时间线 | `python batch_pipeline.py <批次目录>\批次配置.json --stage all` |
| **5. 审核微调** | 在 `http://localhost:9154/` 预览、拖动互换镜头、滑移或替换素材 | 审核满意后冻结导出快照：`node prepare_exports.cjs <批次目录>` |
| **6. 极速导出与发布** | 在 `http://127.0.0.1:9156/` 点「▶ 开始渲染」走 FFmpeg NVENC 4K60 出片，随后做发布校验与原地改短号 | `python xiaovmao_publish.py check <批次目录>`<br>`python xiaovmao_publish.py to-short <批次目录>` |

详细规范与每步避坑说明请阅读：[docs/SOP-全流程操作指南.md](docs/SOP-全流程操作指南.md)。

---

## 📂 目录结构说明

```text
short-video-factory-kit/
├── README.md                      # 总入口与部署说明
├── setup.ps1                      # Windows 一键初始化脚本
├── check_env.py                   # 环境自检脚本
├── requirements.txt               # Python 依赖（Pillow, playwright）
├── docs/
│   └── SOP-全流程操作指南.md       # 完整生产 SOP 与小V猫发布规范
├── examples/
│   └── demo-batch/                # 最小批次配置、文案、SRT、选镜与发布简介模板
├── 07-素材筛选/                    # 素材筛选策略与人工纠正记录模板
├── 08-批量标记工具/                # 本地 Web 素材人工标记与排序工具
├── 10-remotion-preview/           # 核心剪辑管线、Remotion Studio、FFmpeg NVENC 渲染器与 9156 控制台
└── 11-素材使用账本/                # 帧级去重账本、禁用清单与锁定快照模板
```
