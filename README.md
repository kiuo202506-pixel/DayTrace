<div align="center">

# 🎙️ DayTrace · 昼迹

**把随身录下的课堂与日常原声，在本地沉淀成可自学的硬核讲义、有原声出处的待办，以及 AI 随时可查的长期个人记忆库。**

*Local-first ambient audio workspace for STEM students & deep reflectors — Obsidian-like local ownership with high-ceiling Agent synthesis.*

[![Release: v1.1.0](https://img.shields.io/badge/Release-v1.1.0-1D4ED8.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-0071E3.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)
[![React 19 + Tailwind v4](https://img.shields.io/badge/Frontend-React_19_%2B_Tailwind_v4-06B6D4.svg)](frontend/package.json)
[![Local-First SQLite](https://img.shields.io/badge/Storage-100%25_Local_SQLite_%2B_Markdown-10B981.svg)](SECURITY.md)
[![MCP Ready](https://img.shields.io/badge/Agent-MCP_%2B_CLI_Ready-7C3AED.svg)](mcp.example.json)

[**核心能力**](#-核心能力与界面一览) · [**查看单页超长讲义 PDF 样例**](examples/Sample_Long_Handout_Mechanics.pdf) · [**快速上手**](#-快速上手) · [**接入外部 Agent**](#-接入外部高阶-agentmcp--cli) · [**部署与打包**](docs/DEPLOYMENT.md) · [**设计初衷**](#-设计初衷为什么自己造这个轮子)

</div>

![DayTrace 今日概览与流光玻璃工作台](docs/showcase/01_today_hub_frosted.png)

---

## 🎯 你是不是也常碰到这几件事？

- **教室坐后排听不清，黑板拍了一堆照片**——课后既对不上当时老师讲到哪句，也没精力把零散草稿重新推成能复习的讲义。
- **试过各种「妙记 / AI 会议总结」**——两小时硬核专业课或深度讨论，被压成干巴巴的三五条摘要废话，关键公式变号、易错提醒全丢了，考前根本指望不上。
- **白天冒出的想法、随口答应的事**——当时不想打断节奏掏手机打字，结果到了晚上累趴下，早就忘得一干二净。

**DayTrace 就是为这种「白天全情投入、晚上深度复盘与自学」的场景打磨的：**

不需要购买昂贵的绑定会员硬件，直接配上手头现成的**录音设备或录音软件 + DayTrace**，就能低成本搭起「全天候记录 + 晚间复盘」流水线：
- 🎒 **课堂 / 讲座搭配**：`百元领夹麦（或手机录音机）+ 平板备份录音 + 手机随手拍黑板` → 晚上拖进 DayTrace 自动对齐时间轴、洗掉底噪，联动本地教材产出**单页超长矢量复习讲义**；
- 🚶 **日常做事 / 独处思考搭配**：`随身录音笔或手机后台录音软件` → 想到什么直接开口说句「记进待办 / 交给 AI」，晚上自动拎出**带原声出处的待办清单与全天言行复盘**，白天彻底告别边做事边解锁手机打字。

---

## 🔥 为什么不用现成的妙记 App，非要跑在本地？

1. **上限远高于固定摘要模板**：妙记类工具只能就着单次转写跑内置小模型，既读不到你电脑里的 **70 页官方课件、习题册和往期笔记**，也不会写代码验算公式。DayTrace 默认不烧廉价云端小模型 API（`skip_llm=true`），而是把提纯后的课堂轨迹与**逐页索引好的本地教材 PDF** 通过 MCP 交给你手头最强的顶配 Agent——模型越强、资料越全，产出上限越高。
2. **Obsidian 式的本地长期个人知识库**：所有录音原声、192 维声纹档案、逐字稿与双链 Markdown **100% 存在本机硬盘**，不锁在任何云端孤岛里。一个学期、一整年的课堂原话与日常思考沉淀下来，任何外部 Agent 接上就能跨月检索*「上个月老师怎么讲这个定理的」「上次讨论为什么否掉旧方案」*，真正成为懂你背景的长期外脑。
3. **专为学生党与喜欢深度思考的人打磨**：最初就是作者为自己的双语理工课与每日复盘设计的——后排远场 `300%` 防破音放大、领夹麦+平板双机位录音合并、例题逐步遮挡手算、去套话直白汇报改写，每一项都冲着「每天真能高频用起来」而做。

```mermaid
flowchart LR
    A["🎙️ 白天随身记录<br/>领夹麦 / 手机平板录音 + 板书拍照"] --> B["🔊 本地声学提纯<br/>远场均衡 · 静音剥离 · 192D 抗串音声纹"]
    B --> C[("🗂️ 本地长期记忆底座<br/>SQLite + Markdown + 教材 PDF 索引")]
    C --> D["🧠 顶配外部 Agent 接管<br/>Claude Code / Antigravity / Cursor"]
    D --> E["📄 真正能用的产出<br/>单页超长矢量讲义 · 原声待办 · 深度复盘"]
```

---

## ✨ 核心能力与界面一览

### 📐 1. 教材级连续超长页讲义 + 单页全矢量 PDF 导出

不再生成花花绿绿、卡片套卡片的「教师备课草稿」，而是严格按**学生自学顺序**编排连续超长页讲义（`v3`）：

- **清晰自洽的学习路径**：按 `本讲核心问题与路线 → 公式速查表 → 概念推导与双色受力 SVG → 对称例题与变式 → 题答分离巩固自测 → 三列防错速查表 → 课堂板书档案` 展开；明确区分 `课堂原题 / 优化讲解 / 补充变式`，板书笔误单独以灰字「校对说明」订正。
- **黑板实拍对齐 + 双机位合并**：上课拍的黑板照片按 `EXIF` 时间自动卡进录音对应毫秒位置；后排领夹麦 + 平板双录可交叉补全漏字并归档合一。
- **严格 `1` 页连续全矢量长 PDF**：内置离线 KaTeX 字体包与 `PyMuPDF` 矢量合成器，无论单讲多长均导出为**单张连续不断裂的全矢量长页 PDF**——发给同学或导入平板手写批注，无限放大不糊、所有公式均可检索复制。

> 📄 **眼见为实：直接点开仓库内置的单页超长矢量讲义样例**  
> 👉 **[examples/Sample_Long_Handout_Mechanics.pdf](examples/Sample_Long_Handout_Mechanics.pdf)**（`1` 页连续全矢量 · `356 KB`，含双色受力矢量图、等号纵向对齐推导、题答分离练习与防错速查表）

![单页连续超长矢量讲义导出实测展板](docs/showcase/03_vector_long_pdf_showcase.png)

| 双栏讲义精读（左 64% 讲义 SVG/KaTeX + 右 36% 逐字稿与前级放大） | 分科外部资料书架（本地教材 PDF 逐页索引 + 靶向复习刷题） |
| :---: | :---: |
| ![课堂双栏讲义与逐字稿对照](docs/showcase/03_bilingual_mechanics_katex.png) | ![课程分科书架与靶向刷题](docs/showcase/04_study_hub_subjects.png) |

---

### ☑️ 2. 说一句话就入池的原声待办 + 全天候声波轴

- **原话毫秒级溯源**：白天录音里随口说句「记进待办」「重点标记」或「交给 AI」，入库自动分流至**个人待办**与**夜间 Agent 工单**，并完整保留当时那句原话——点一下 `听原声` 立刻回到当时的上下文。
- **全天节奏一目了然**：`6:00–23:00` 昼迹声波轴把排课与实际录音对齐，通识水课自动降噪标为 `免录通识`；全站删除、批改、归档均支持 **5 秒底部一键无损撤销**。

| 独立待办中心（原话引用 + 交给 AI 工单 + 一键听原声） | 深色流光模式下的今日概览与昼迹声波轴 |
| :---: | :---: |
| ![原话溯源待办中心](docs/showcase/07_todos_verbatim_provenance.png) | ![深色流光今日概览](docs/showcase/06_dark_mode_today.png) |

---

### 🗣️ 3. 192 维抗串音声纹库 + 直白话术改写 + 外观/Mod 工坊

- **邻座插话也不乱认的抗串音声纹 v2**：基于 `ERes2NetV2` 192 维声纹嵌入，专项加入**同场信道均值消偏、轮次交界 `180ms` 裁剪与负向排斥样本**；给老师或同伴建档后，同场录音自动分清是谁在说话。
- **去套话直白汇报改写台**：按导师、负责人或合作方的沟通习惯绑定准则，把堆满专业缩写的工程草稿改写为「先摆现象与关键数字」的人话。
- **四档光学材质与声明式 Mod 插件**：支持 `流光玻璃 / 静谧磨砂 / 实色 / 宣纸` 四档表面材质与 8 组 OKLab 主题色；放一个 `plugins/<id>/manifest.json` 就能扩展自定义桌面组件与复盘模板。

| 人物多原型声纹档案与「按对方背景直白改写汇报」 | 外观定制（四档光学材质 / 8 色盘）与声明式 Mod 插件工坊 |
| :---: | :---: |
| ![人物声纹与直白话术转译](docs/showcase/05_people_translator.png) | ![外观定制与Mod插件工坊](docs/showcase/02_extension_studio_palette.png) |

---

## 🚀 快速上手

### 方式一：本地标准启动（推荐，支持本地 GPU 离线转写与声纹）

```bash
# 1. 复制本地配置模板（config.local.json 已被 Git 忽略，绝不上传）
cp config.example.json config.local.json

# 2. 安装 Git 提交前隐私守卫钩子（推荐）
python scripts/install_hooks.py

# 3. 安装后端轻量核心依赖（Python 3.10+）并构建前端（Node.js 20+）
pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..

# 4. 启动服务（Windows 可直接运行 ./start.ps1，macOS/Linux 运行 ./start.sh）
python cli.py serve --host 127.0.0.1 --port 8320
```

启动后支持 4 种打开方式：
- 🖥️ **主工作台**：`http://127.0.0.1:8320/`（空库首次打开可一键切入演示数据体验）
- 🧪 **空气隔离演示沙箱**：`http://127.0.0.1:8320/?demo=1`（只读沙箱，适合体验全功能或录屏）
- 📌 **桌面迷你悬浮条**：`http://127.0.0.1:8320/?widget=1`（Windows 可运行 `./start-widget.ps1`）
- 🪟 **无边框原生桌面窗**：运行 `python cli.py app` 直接作为独立桌面软件运行

#### 一键体检与下载本地声学模型

```bash
python cli.py doctor                          # 自检 Python、FFmpeg、显卡与长 PDF 渲染环境
python cli.py setup-models --tier flagship    # 可选 lite | fast | flagship，自动断点续传并写入配置
```

| 档位 (`--tier`) | 适用设备 | 模型组合 | 适用场景 |
| :--- | :--- | :--- | :--- |
| `lite` | 轻薄本 / 免 GPU 体验 | Web 工作台 + 长 PDF 导出 + 外部 Agent 精修 | 零显存占用，适合浏览、整理与导出讲义 |
| `fast` | `4 GB+` 显存或多核 CPU | `Paraformer-zh` + `FSMN-VAD` + `CAM++` | 中文课堂、日常讨论与晚间复盘快速转写 |
| `flagship` | `8 GB+` N 卡（如 RTX 4060/5070） | `Qwen3-ASR-1.7B` + `ForcedAligner` + `ERes2NetV2` | 远场中英法混杂专业课、毫秒级字词对齐与抗串音声纹 |

> 📦 **打包发给同学或朋友用**：运行 `python scripts/build_release_bundle.py` 可直接生成免 Node 绿色便携包或 Windows `Setup.exe` 安装程序，详见 **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**。

### 方式二：Docker Compose 一键体验

```bash
docker compose up -d --build
```

默认监听 `http://127.0.0.1:8320/`，数据保存在宿主机 `./user_data`。如需局域网手机访问，设置环境变量 `DAYTRACE_API_TOKEN=你的密钥` 即可。

---

## 🔌 接入外部高阶 Agent（MCP / CLI）

在 Claude Code、Antigravity、Cursor 等客户端中加入 [`mcp.example.json`](mcp.example.json)（或在网页左下角 **设置 → API 与 Agent 接入** 一键下载配置包）：

```json
{
  "mcpServers": {
    "daytrace": {
      "command": "python",
      "args": ["./backend/dt_agent.py", "--mcp"],
      "env": { "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8" }
    }
  }
}
```

- 🔍 `briefing` / `search`：跨日期检索某句话是谁在几点几分说的，直接定位原声毫秒时间戳；
- 📝 `refine_context` → `writeback_study` / `writeback_general`：拉取课堂转写、板书清单与信噪比诊断，写回精修讲义或复盘纪要；
- 📚 `rescan_resources` / `read_courseware`：刷新科目绑定的本地教材文件夹，按页码或关键词读取官方课件原文；
- 🔗 `merge_sessions`：将同堂副机位备份录音合并进主会话并安全归档；
- 🎯 `lesson_context` → `writeback_lesson_plan`：跨讲次生成「阶段复习刷题卷」或「超前预习导读」。

---

## 💡 设计初衷：为什么自己造这个轮子？

白天上课、做实验、跟人讨论时，人最怕「一心二用」——一边听一边慌张记笔记，往往记下了字句却漏掉了推导逻辑；可真等到了深夜想坐下来复盘，人已经很疲惫了，单凭脑子回忆，既想不起白天某处卡壳的原话，也很容易写成空洞的流水账。

市面上的 AI 录音应用大多在扮演**「替你省事的速记秘书」**：把两小时的内容压成三百字摘要，看似几秒钟读完了，实际上硬核推导和真实语境全被抹平了；更麻烦的是所有数据都锁在各自的云端 App 里，过几周就成了再也不会点开的历史垃圾。

所以 DayTrace 选择了另一条路子：
- **白天把注意力还给当下**：随便用什么顺手的录音设备低负担留存原声，不打断心流；
- **晚上用「本地底座 + 顶配 Agent」把厚度做出来**：本地声学引擎负责把几小时杂乱长音频洗成干净、分清说话人的结构化素材；顶配外部 Agent 结合你的本地教材与历史脉络，做出真正经得起推敲的超长讲义与自我审视；
- **像打理 Obsidian 一样沉淀自己的长期记忆**：每一天的课堂、讨论与思考都实打实留在你自己的硬盘里，时间越久，这套懂你全部来龙去脉的个人数据底座就越有价值。

---

<details>
<summary><b>📂 展开查看项目目录结构</b></summary>

```text
DayTrace/
├── backend/
│   ├── app.py                 # FastAPI 主服务、鉴权与 ?demo=1 沙箱隔离中间件
│   ├── agent_api.py           # 外部 Agent 上下文诊断、课件按页读取、写回与双源合并接口
│   ├── study_hub.py           # 连续超长页讲义 v3 规范、外部教材逐页索引、Markdown 与生词本
│   ├── pdf_exporter.py        # 离线 KaTeX + Chromium/Edge + PyMuPDF 单页全矢量长 PDF 引擎
│   ├── personal_os.py         # 今日概览、智能课表过滤、本地 Markdown 同步与直白话术改写
│   ├── undo_manager.py        # 全站删除、说话人批改与待办归档 5 秒无损原子撤销管理器
│   ├── plugin_engine.py       # 声明式 Mod 引擎、小组件编排与脱敏沙箱数据生成器
│   ├── worker_asr.py          # 独立声学子进程（32-bit Float 远场均衡 + FSMN-VAD + 192D 声纹）
│   ├── qwen3_asr_runner.py    # Qwen3-ASR-1.7B + ForcedAligner-0.6B 远场多语种字词对齐器
│   ├── voiceprint.py          # 抗串音声纹引擎 v2（信道均值消偏投影、边界裁剪与多原型聚类）
│   └── dt_agent.py            # CLI 与标准 stdio MCP Server 双通道入口
├── frontend/                  # React 19 + TypeScript + Tailwind CSS v4 + 离线 KaTeX 前端工程
├── docs/
│   ├── DEPLOYMENT.md          # 硬件档位、模型一键下载与便携包 / Setup.exe 构建指南
│   └── showcase/              # 基于 ?demo=1 脱敏沙箱实拍的 v1.1.0 界面与长 PDF 展板
├── examples/
│   ├── Sample_Long_Handout_Mechanics.pdf  # 实测导出的单页连续全矢量超长讲义样例
│   └── demo_workspace/                    # 开箱即用的脱敏示例课表与本地档案模板
├── installer/DayTrace.iss     # Windows Inno Setup 桌面安装程序脚本
├── plugins/                   # 内置开源 Mod 示例（生词速刷、专注计时、ESP32 底座、访谈核查台等）
└── scripts/                   # 模型下载、便携打包、隐私门禁 (privacy_guard) 与冒烟测试 (smoke_test)
```

</details>

## 🔒 隐私保护与开源许可

DayTrace 从架构层将**公开代码仓**与**个人数据仓**彻底分离：真实配置写在本地 `config.local.json`（Git 永久忽略），原声与数据库均存于仓库外部目录。每次提交前均执行 `python scripts/privacy_guard.py --strict-disk` 与 `python scripts/smoke_test.py` 双重校验（详见 [SECURITY.md](SECURITY.md) 与 [CONTRIBUTING.md](CONTRIBUTING.md)）。

本项目基于 [MIT License](LICENSE) 开源。
