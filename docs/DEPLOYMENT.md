# DayTrace · 昼迹 标准化技术栈、模型下载与安装部署指南

本文档面向希望将 DayTrace 部署在个人电脑、实验室工作站或打包分发给他人使用的开发者与用户，统一说明全栈依赖版本、三档硬件声学模型下载规范以及便携包 / 安装程序构建流程。

---

## 一、标准化技术栈矩阵

| 层级 | 组件与标准版本 | 作用说明 | 终端用户是否必装 |
| :--- | :--- | :--- | :--- |
| **后端服务与数据底座** | `Python 3.10–3.12` + `FastAPI` + `SQLite (WAL)` | 本地 REST 接口、MCP 双通道协议、单文件数据库与 5 秒原子撤销 | **必装**（或使用 Docker） |
| **前端静态工作台** | `React 19` + `TypeScript 5` + `Vite 6` + `Tailwind v4` + `KaTeX` | 流光玻璃 UI、双栏数学讲义、板书灯箱与离线公式字体 (`vendor/katex`) | 发行包已预编译 `frontend/dist`，**使用者免装 Node.js** |
| **无缝矢量长 PDF 引擎** | 系统自带 `Edge / Chrome`（或 `Playwright`）+ `PyMuPDF (fitz)` | 输出不截断公式与受力图的单页自适应高度矢量长 PDF | Windows / macOS 自带浏览器即可直出 |
| **本地音频编解码** | `FFmpeg` (`ffmpeg` + `ffprobe`) | 32-bit float 无损浮点增益预压缩、静音裁剪与 Opus 切片 | 需要导入新录音转写时必装 |
| **本地声学与声纹引擎** | `PyTorch 2.4+` + `FunASR` + `ERes2NetV2` + `Qwen3-ASR-1.7B` | 离线语音端点检测、192 维多原型抗串音声纹与多语种远场转写 | **按需选装**（见下方三档硬件配置） |

---

## 二、三档硬件配置与一键模型下载规范

仓库根目录的 [models.manifest.json](../models.manifest.json) 统一锁定了所有官方模型的 ModelScope（国内高速直连默认源）与 HuggingFace（海外源）ID、体积与相对目录结构，无需手工找权重或手改路径。

### 1. 先跑环境自检 (`doctor`)

```bash
python cli.py doctor
```

自动检查 Python、`frontend/dist`、`ffmpeg`、长 PDF 浏览器渲染器、CUDA 显存容量以及 6 个标准模型的本地就绪状态。

### 2. 按显存档位一键断点续传下载 (`setup-models`)

| 档位参数 | 适用设备 | 模型总下载量 | 包含组件 | 一键执行命令 |
| :--- | :--- | :--- | :--- | :--- |
| `web_only` | 任意核显轻薄本 | `0 MB` | 纯 Web 工作台 + 教材索引 + 长 PDF 导出 + 外部 Agent 读写 | 无需下载模型 |
| `fast` | `>= 4 GB` 显存或纯 CPU | `~1.1 GB` | `FSMN-VAD` + `ERes2NetV2 (192维声纹)` + `SeACo-Paraformer` + `CT-Punc` | `python cli.py setup-models --tier fast` |
| `flagship` | `>= 8 GB` NVIDIA 独显 | `~5.6 GB` | 在 `fast` 基础上增加 `Qwen3-ASR-1.7B`（远场抗混响外语/中文）+ `Qwen3-ForcedAligner-0.6B`（字级声纹对齐） | `python cli.py setup-models --tier flagship` |

- **海外网络切换 HuggingFace 源**：追加 `--hub huggingface`。
- **自定义模型存放目录**（例如放到大容量外置目录）：追加 `--models-root ../shared_ai_models/daytrace`，脚本下载完成后会自动把真实路径写入 `config.local.json`（已被 `.gitignore` 忽略，不污染仓库）。

---

## 三、三种使用与分发形态

### 形态 1：原生独立桌面窗口模式（零 Electron 体积膨胀）

安装核心依赖后直接运行：

```bash
python cli.py app
```

程序会自动在后台拉起本地 `127.0.0.1:8320` 服务（若已在运行则直接复用），并调用系统 Edge / Chrome 的 `--app` 独立无地址栏桌面窗口打开昼迹工作台。

### 形态 2：打包免 Node 绿色便携包 (`.zip`) 与 Windows 标准安装包 (`Setup.exe`)

为什么不把 5.6 GB CUDA 与大模型塞进单个 `.exe`？因为不同用户的显卡驱动（CUDA / MPS / CPU）不同，把 6 GB 权重硬塞进安装包会导致每次更新界面都要重下 6 GB。行业最稳妥的做法是 **「~15 MB 纯净桌面端壳程序 + 首次运行按档位拉取模型」**：

```bash
# 1. 确保前端已构建最新静态包
cd frontend && npm install && npm run build && cd ..

# 2. 一键构建脱敏便携包（自动先跑 privacy_guard 拦截任何个人数据泄露）
python scripts/build_release_bundle.py
```

构建产物位于 `dist_release/`（已在 `.gitignore` 中忽略）：
- **`DayTrace-Portable-v1.1.0-Win64.zip`**：解压即含预编译前端、离线 KaTeX 公式字体包、`启动昼迹桌面端.bat` 与 `一键初始化环境与模型.bat`（接收者无需安装 Node.js）。
- **`DayTrace-Setup-v1.1.0-Win64.exe`**：若打包机器安装了 [Inno Setup 6](https://jrsoftware.org/isinfo.php)，`build_release_bundle.py` 会自动调用 `ISCC.exe` 编译 [installer/DayTrace.iss](../installer/DayTrace.iss)，产出支持自定义安装路径、桌面快捷方式与标准卸载程序的 Windows 安装包（严格遵守普通用户权限安装，绝不注册开机自启）。

### 形态 3：Docker Compose 容器化部署

适合 NAS、家用迷你主机或云服务器自托管：

```bash
docker compose up -d --build
```
