# DayTrace · 昼迹 (`v1.1.0`)

**本地优先的随身音频记忆、192 维抗串音声纹分轨、教材级矢量长 PDF 讲义与外部高阶 Agent 精修工作台。**

![License: MIT](https://img.shields.io/badge/License-MIT-0071E3.svg)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)
![React 19 + Tailwind v4](https://img.shields.io/badge/Frontend-React_19_%2B_Tailwind_v4-06B6D4.svg)
![Local-First Privacy](https://img.shields.io/badge/Architecture-Local--First_SQLite-10B981.svg)

DayTrace 将随身领夹麦、平板/手机录音或桌面硬件录下的长音频，在本机离线完成**静音裁剪 → 远场多语种语音转写 → 毫秒级字词声纹分轨**，并默认通过 **MCP / CLI 双通道接口**交由外部高阶编码/推理 Agent（如 Claude Code、Antigravity、Cursor 等）结合跨日上下文与课程本地教材/参考笔记 PDF 完成精修定稿、靶向复习刷题与超前预习教案生成。

![DayTrace 今日概览与流光毛玻璃舞台](docs/showcase/01_today_hub_frosted.png)

---

## 核心亮点

### 1. 「本地声学底座 + 外部高阶 Agent 精修」协同架构
- **告别廉价小模型幻觉**：录音入库默认仅运行本地声学转写与声纹分轨（`skip_llm=true`），不自动消耗云端 API，也不让低上下文小模型乱改专业公式；由你常用的高阶 Agent 一键拉取 `refine_context`（含声学信噪比诊断、低音量存疑句定位、前序课程脉络与个人主线），写回高质量 `V2` 精修版讲义或复盘纪要。
- **同堂双机位录音对比与合并划一**：教室后排领夹麦 + 平板双录时，Agent 可交叉对比两份转写补全远场漏字，并一键将副机位录音安全归档并入主会话，保持时间轴干净唯一。
- **开箱即用 MCP Server 与 CLI**：内置 `backend/dt_agent.py --mcp`（标准 stdio JSON-RPC），一键导出自动接入压缩包发给任意外部 Agent 即可完成挂载。

### 2. 连续超长页讲义 v3、全矢量长 PDF 导出与外部资料库
- **连续超长页讲义 v3 与板书实拍归档**：按「本讲核心问题 → 知识路线 → 关键公式速查表 → 概念推导 → 典型例题与随题变式 → 巩固练习与自检（正文仅放题，解答核验附后） → 三列防错速查表 → 考核与任务 → 外语词汇表 → 课堂板书档案」组织，明确标注 `课堂原题 / 优化讲解 / 补充变式` 与原始板书 `校对说明`；支持黑板照片按 EXIF 拍摄时间自动对齐录音毫秒位置与灯箱原声翻页。
- **单页全矢量超长 PDF 离线导出**：基于内置离线 KaTeX 字体包与本地 Chromium/Edge + `PyMuPDF` 矢量合成器，一键导出单讲连续超长页 PDF（严格 `1` 页全矢量不断裂）、复习刷题教案（含详解版 / 空白手算题卷版）与带目录书签的整科合集长 PDF。
- **分科外部资料书架与显式「刷新识别」**：每个科目可绑定本地课件、习题集与参考笔记目录，点击「刷新识别」建立全量 PDF 逐页大纲索引（`page_index`），供外部 Agent 通过 `read_courseware` 按页核对官方原文。
- **交互式「复习与刷题」与「预习导读教案」**：支持例题逐步遮挡自算、折叠分步 KaTeX 推导、「待刷 / 需二刷 / 已掌握」三态追踪与超前预习导读。

| 双语理工 KaTeX 讲义与复习刷题 | 课程分科书架与预习导读教案 |
| :---: | :---: |
| ![复习与刷题工作台](docs/showcase/03_bilingual_mechanics_katex.png) | ![课程书架与预习教案](docs/showcase/04_study_hub_subjects.png) |

### 3. 五大日常模块、远场声学增强与抗串音声纹 v2
- **今日概览 (`Today Hub`)**：整合 `6:00–23:00` 昼迹声波轴、智能过滤通识免录课的专业课表、单日联动健身打卡与课堂重要通知折叠捕手。
- **独立待办与原话溯源 (`Todos Hub`)**：多桶筛选个人待办与夜间 Agent 工单，保留触发事项的录音原话引用与毫秒级一键跳回原声，支持已完成批量归档、历史回查与 5 秒原子撤销。
- **通用复盘与四档网页前级放大 (`General Review`)**：毫秒级波形对齐回放、内置 `100%–300%` Web Audio 防破音实时音量放大器、后端 32-bit Float 远场头室直通动态均衡、说话人快捷键 `1–9` 批改归并及单文件 HTML 汇报导出。
- **人物与抗串音声纹引擎 v2 (`People & Voiceprints`)**：引入同场信道均值消偏投影、轮次交界 `180ms` 防串音裁剪、句内插话纯度门禁与跨会话样本提纯，支持课堂讲师一键声纹建档回溯及「工程记录转直白沟通话术」改写台。
- **流光液态玻璃与声明式 Mod 工坊**：基于内联 SVG 光学折射滤镜与 `requestAnimationFrame` 零重绘鼠标镜面追光引擎，提供「流光玻璃 / 静谧磨砂 / 极简实色 / 温润宣纸」四档材质与 8 组 OKLab 主题色盘，支持通过 `plugins/<id>/manifest.json` 扩展小组件与行业核查台。

| 人物声纹档案与直白话术转译 | 四档光学材质与深色流光模式 |
| :---: | :---: |
| ![人物与声纹档案](docs/showcase/05_people_translator.png) | ![深色模式与外观工坊](docs/showcase/06_dark_mode_today.png) |

---

## 快速开始

### 方式一：本地 Python + Node 标准部署（推荐，支持挂载本地 GPU 声学引擎）

```bash
# 1. 复制本地配置模板（config.local.json 已被 Git 忽略，绝不上传）
cp config.example.json config.local.json

# 2. 安装 Git 提交前隐私守卫钩子（推荐）
python scripts/install_hooks.py

# 3. 安装后端轻量核心依赖（Python 3.10+）
pip install -r requirements.txt

# 4. 构建前端静态资源（Node.js 20+）
cd frontend
npm install
npm run build
cd ..

# 5. 启动服务（Windows 可运行 ./start.ps1，macOS/Linux 可运行 ./start.sh）
python cli.py serve --host 127.0.0.1 --port 8320
```

启动后浏览器打开：
- **本地工作台**：`http://127.0.0.1:8320/`（首次无录音时可点击顶部向导一键切入交互演示）
- **交互演示沙箱**：`http://127.0.0.1:8320/?demo=1`（全链路读写空气隔离，适合体验全貌或录屏出镜）
- **桌面迷你悬浮窗**：`http://127.0.0.1:8320/?widget=1`（Windows 可运行 `./start-widget.ps1` 唤起独立无框小窗）
- **独立原生桌面应用窗**：运行 `python cli.py app` 直接唤起无浏览器地址栏的独立桌面端窗口

> **标准化模型一键下载与桌面安装包打包**：运行 `python cli.py doctor` 可自检本机显卡、FFmpeg 与长 PDF 渲染环境；运行 `python cli.py setup-models --tier fast|flagship` 可按显存档位从 ModelScope 或 HuggingFace 自动断点续传下载标准声学与声纹模型并写入 `config.local.json`。如需打包免 Node 便携包或 Windows `Setup.exe` 安装程序分发给他人，运行 `python scripts/build_release_bundle.py`，完整规范请参阅 [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)。

### 方式二：Docker Compose 一键体验（免配环境）

```bash
docker compose up -d --build
```

容器默认在 `http://127.0.0.1:8320/` 提供完整 Web 与 MCP HTTP 服务，持久化数据保存在宿主机 `./user_data`。若需对局域网手机端暴露，设置环境变量 `DAYTRACE_API_TOKEN=your_secret_token`（未设置时非回环监听会自动生成随机令牌并打印在启动日志中）。

---

## 接入外部 Agent（MCP / CLI）

在 Claude Code、Antigravity、Cursor 等支持 MCP 的客户端中添加 `mcp.example.json` 配置（或在网页左下角 **设置 → API 与 Agent 接入** 一键下载自动接入包）：

```json
{
  "mcpServers": {
    "daytrace": {
      "command": "python",
      "args": ["./backend/dt_agent.py", "--mcp"],
      "env": {
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

常用 Agent 协同动作：
- `briefing` / `search`：跨日期检索某句话是谁在几点几分说的，返回精确毫秒时间戳；
- `refine_context` → `writeback_study` / `writeback_general`：拉取课堂或会议转写、板书清单与声学诊断，写回带 KaTeX 括号平衡校验的精修讲义；
- `rescan_resources` / `read_courseware`：刷新科目绑定教材目录并按页码或关键词读取官方课件原文；
- `merge_sessions`：将同堂副机位备份录音合并入主会话并安全归档；
- `bind_resources` / `lesson_context` → `writeback_lesson_plan`：生成阶段「复习与刷题」或「预习导读教案」。

---

## 目录结构

```text
DayTrace/
├── backend/
│   ├── app.py                 # FastAPI 主服务、安全与演示沙箱中间件、REST 路由
│   ├── agent_api.py           # 外部 Agent 上下文诊断、课件按页读取、讲义/教案写回与双源合并接口
│   ├── study_hub.py           # 连续讲义 v3 规范、外部教材逐页索引、Markdown 导出与原声生词本
│   ├── pdf_exporter.py        # 离线 KaTeX + Chromium/Edge + PyMuPDF 单页全矢量超长 PDF 导出引擎
│   ├── personal_os.py         # 今日概览、智能课表路由、本地 Markdown 增量同步与话术改写
│   ├── undo_manager.py        # 全站删除、批改与待办归档 5 秒无损原子撤销管理器
│   ├── plugin_engine.py       # 声明式 Mod 引擎、小组件编排与 ?demo=1 沙箱数据生成器
│   ├── worker_asr.py          # 独立声学子进程（32-bit Float 远场均衡 + FSMN-VAD + 192D 声纹）
│   ├── qwen3_asr_runner.py    # Qwen3-ASR-1.7B + ForcedAligner-0.6B 远场多语种对齐器
│   ├── voiceprint.py          # 抗串音声纹引擎 v2（信道均值消偏投影、边界裁剪与多原型聚类）
│   └── dt_agent.py            # CLI 与 MCP Server 双通道入口
├── frontend/                  # React 19 + TypeScript + Tailwind CSS v4 + 离线 KaTeX 前端工程
├── installer/DayTrace.iss     # Windows Inno Setup 桌面端安装包构建脚本
├── docs/DEPLOYMENT.md         # 硬件模型档位、一键下载与便携包/安装包构建规范
├── plugins/                   # 内置开源 Mod 示例（生词速刷、专注计时、ESP32 底座、访谈核查台等）
├── examples/demo_workspace/   # 零配置开箱即用的脱敏示例课表与本地档案模板
├── scripts/
│   ├── setup_models.py        # ModelScope / HuggingFace 三档模型断点续传下载器
│   ├── build_release_bundle.py# 免 Node 便携包与桌面安装器自动化打包脚本
│   ├── privacy_guard.py       # 提交前密钥、本机绝对路径、数据库音频与禁用词扫描守卫
│   ├── smoke_test.py          # 空库冷启动、演示模式隔离与防 SSRF/CSRF 自动化冒烟测试
│   └── install_hooks.py       # Git pre-commit 自动隐私钩子安装脚本
├── models.manifest.json       # 标准声学与声纹模型清单（lite / fast / flagship）
├── requirements.txt           # 轻量 Web 核心依赖
├── requirements-gpu.txt       # 本地 GPU 语音转写与声纹推理依赖
├── Dockerfile                 # 多阶段轻量容器构建定义
├── docker-compose.yml         # 一键容器编排配置
└── config.example.json        # 本地配置示例模板
```

---

## 隐私保护与发布前自检

DayTrace 从架构层将**代码仓**与**个人数据仓**彻底分离：
1. 个人真实配置写在 `config.local.json`，将 `data_dir` 与 `private_plugins_dir` 指向代码仓库外部目录；
2. 提交或打包前运行双重自动化校验：

```bash
python scripts/privacy_guard.py
python scripts/smoke_test.py
```

详情参阅 [SECURITY.md](SECURITY.md) 与 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 开源许可

本项目基于 [MIT License](LICENSE) 开源。
