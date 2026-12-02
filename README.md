# DayTrace · 昼迹 (`v1.1.0`)

**为日常学习与言行装上「可观测性底座」——白天低摩擦留存真实轨迹，夜晚完成高信噪比蒸馏、教材级讲义精修与去滤镜复盘。**  
*Observability for your daily life & learning — capture ambient audio traces by day, distill textbook-grade knowledge and reflect without filters at night.*

[![Release: v1.1.0](https://img.shields.io/badge/Release-v1.1.0-1D4ED8.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-0071E3.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)
[![Frontend: React 19 + Tailwind v4](https://img.shields.io/badge/Frontend-React_19_%2B_Tailwind_v4-06B6D4.svg)](frontend/package.json)
[![Architecture: Local-First SQLite](https://img.shields.io/badge/Privacy-100%25_Local--First_SQLite-10B981.svg)](SECURITY.md)
[![MCP Server Ready](https://img.shields.io/badge/Agent-MCP_%2B_CLI_Ready-7C3AED.svg)](mcp.example.json)

[**为什么做 DayTrace**](#为什么做-daytrace不止于录音转文字) · [**查看单页矢量长 PDF 实测样例**](examples/Sample_Long_Handout_Mechanics.pdf) · [**界面与核心特性导览**](#界面与核心特性导览) · [**快速开始**](#快速开始) · [**接入外部 Agent (MCP)**](#接入外部高阶-agentmcp--cli) · [**部署与打包规范**](docs/DEPLOYMENT.md) · [**更新日志**](CHANGELOG.md)

![DayTrace 今日概览与流光玻璃工作台](docs/showcase/01_today_hub_frosted.png)

---

## 为什么做 DayTrace？（不止于「录音转文字」）

市面上的日常记录工具长期裂成两半：

1. **主流 AI 录音硬件与纪要应用（Plaud、Limitless、各类会议妙记）本质上是「速记压缩秘书」**：它们擅长把两小时的硬核理工课或半天的项目沟通，压成干瘪的三五条摘要子弹点。课堂黑板上的关键正负号辨析、推导跳步被一并抹平；日常沟通里的语气犹豫、过度承诺与跑偏细节也随之蒸发。
2. **传统晚间日记与复盘软件依赖人的「主观回忆滤镜」**：到了深夜精力耗尽时，人既记不清白天说过的原话，也很难靠意志力写出诚实、具体的复盘。

**DayTrace 借用了软件工程中「可观测性（Observability / Trace）」的思想**：  
**白天只管高吞吐投入，不内耗**——领夹麦、手机/平板备份录音与黑板随手拍只负责安静留存客观轨迹；**夜晚交由本地声学底座与顶配外部 Agent 去伪存真**——剥离数小时静音与走廊噪声，分离说话人声纹，结合本地官方教材逐页核验，沉淀出真正能直接拿来自学刷题的长页讲义、带毫秒原声出处的待办清单，以及不带主观滤镜的晚间复盘。

### 四大真实痛点与工程解法对照

| 现实场景中的核心阻碍 | 传统「录音转文字 + 自动摘要」的做法 | DayTrace (`v1.1.0`) 的工程实装解法 |
| :--- | :--- | :--- |
| **1. 白天高频记录打断心流，远场与多机位素材割裂** | 频繁掏手机打字记备忘；教室后排录音极轻听不清；双设备录音产生重复记录；黑板照片与录音时间脱节 | **全天候低摩擦留痕**：`32-bit Float` 远场头室直通动态均衡 + 网页端 `100%–300%` 防破音实时前级放大；同堂主副机位双源交叉补全并归档划一；黑板实拍按 `EXIF` 拍摄时间自动对齐录音毫秒位置 |
| **2. 全天长音频信噪比灾难，邻座插话污染声纹库** | 几小时静音与翻书底噪直接喂给转写模型引发重复计数幻觉；邻座插话导致个人或讲师声纹越聚越偏 | **高信噪比蒸馏与抗串音声纹 v2**：`FSMN-VAD` 静音剥离 + `Qwen3-ASR` 底噪幻觉门禁；**192 维抗串音声纹引擎 v2**（同场信道均值消偏投影、`180ms` 轮次交界裁剪、句内插话纯度门禁、负向排斥样本）纯本地分离佩戴者、讲师与旁人 |
| **3. 廉价云端小模型乱改公式、生成正确的废话** | 入库强行调用低上下文小模型自动总结，既持续消耗 API 费用，又把外语理工推导写成错漏百出的流水账 | **本地声学底座 + 外部高阶 Agent 协同**：入库默认 `skip_llm=true`（零云端 API 消耗）；通过标准 **MCP / CLI** 将声学诊断、板书与逐页索引后的官方教材（`read_courseware`）交给 Claude Code / Antigravity / Cursor 深度精修 |
| **4. 晚间精力见底，笔记像备课草稿、待办靠手抄** | 讲义色框层层嵌套、公式挤在散文里无法遮挡自算；复盘感悟停留在口头，第二天照旧遗忘 | **零疲劳的知行转化链路**：语音口令（「记进待办」「交给 AI」）自动提取**带原话引用与毫秒级回放**的待办；讲义按「看懂—跟做—变式—独立自测」编排，一键离线导出**单页连续全矢量超长 PDF** |

---

## 全链路工作流架构

```mermaid
flowchart LR
    subgraph Day["☀️ 白天：零打扰客观留痕"]
        A1["随身领夹麦 / 平板双机位原声"]
        A2["黑板实拍照片 (EXIF 时间戳)"]
        A3["口头触发锚点 (记进待办 / 交给AI)"]
    end

    subgraph Acoustic["🔊 本地离线声学蒸馏底座 (GPU / CPU)"]
        B1["32-bit Float 远场均衡 + 88Hz 高通"]
        B2["FSMN-VAD 静音剥离 + 幻觉门禁"]
        B3["Qwen3-ASR 毫秒级字词对齐"]
        B4["192D ERes2NetV2 抗串音声纹 v2"]
        B1 --> B2 --> B3 --> B4
    end

    subgraph Store["🗄️ 100% 本地数据仓 (仓库外部隔离)"]
        C1[("SQLite 轨迹与声纹库")]
        C2["分科官方教材 / 习题 PDF 逐页索引"]
    end

    subgraph Night["🌙 夜晚：外部高阶 Agent 精修与行动转化"]
        D1["标准 MCP / CLI 双通道接口"]
        D2["教材级单页全矢量超长讲义 PDF"]
        D3["原话毫秒溯源待办 + 5s 原子撤销"]
        D4["去滤镜晚间复盘 + 直白话术改写"]
        D1 --> D2
        D1 --> D3
        D1 --> D4
    end

    Day --> Acoustic --> Store --> D1
```

---

## 界面与核心特性导览

### 1. 教材级连续超长页讲义 v3 与单页全矢量 PDF 导出

针对理工科双语课堂与深度技术培训，DayTrace 摒弃了「堆砌彩色卡片与课堂口水话」的摘要样式，采用符合认知顺序的连续超长页讲义结构（`daytrace.study_notes.v3`）：

- **清晰三级视觉层次与极简容器**：按「本讲核心问题与知识路线 → 关键公式速查表 → 基本概念与公式推导 → 典型例题与随题变式 → 巩固练习与自检（**正文仅放题目，参考答案与核验集中附后**） → 三列防错速查表 → 考核与任务 → 专业外语词汇表 → 课堂板书档案」一气呵成；普通例题严格限制外框数量，多步推导按等号纵向对齐，配套双色矢量受力/几何示意图。
- **严守课堂事实与教材增强边界**：每节显式标注 `课堂原题`、`优化讲解` 或 `补充变式` 徽章；讲师口误或板书笔误通过独立灰字「校对说明」订正，既保留课堂真实溯源时间戳，又不误导课后自学。
- **单页连续不断裂的全矢量长 PDF**：内置离线 KaTeX 字体包 + 本地 Chromium/Edge 自适应打印缩放 + `PyMuPDF` 矢量合成器，无论单讲多长均严格输出为 **`1` 页连续全矢量 PDF**（严格控制在 ISO 32000 阅读器 `14,400 pt` 坐标上限内，平板无限放大不糊、公式文字均可检索复制），同时支持导出阶段「含详解版 / 空白手算题卷版」及带目录书签的整科合集。

> 📄 **直接检阅真实导出的单页矢量超长讲义样例**：  
> 点击打开仓库内置脱敏实测文件 👉 **[examples/Sample_Long_Handout_Mechanics.pdf](examples/Sample_Long_Handout_Mechanics.pdf)**（`1` 页连续全矢量 · `615 × 5048 pt` · `356 KB`，含双色矢量受力图、等号对齐推导、正答分离巩固题与三列防错速查表）。

![单页连续超长矢量讲义导出实测展板](docs/showcase/03_vector_long_pdf_showcase.png)

| 双栏讲义精读（左 64% 讲义 SVG/KaTeX + 右 36% 逐字稿与前级放大） | 分科外部资料书架（PDF 逐页大纲索引 + 靶向复习刷题教案） |
| :---: | :---: |
| ![课堂双栏讲义与逐字稿对照](docs/showcase/03_bilingual_mechanics_katex.png) | ![课程分科书架与靶向刷题](docs/showcase/04_study_hub_subjects.png) |

---

### 2. 独立待办中心（原话毫秒溯源）与昼夜双色今日概览

- **说一句话即入池，绝不丢失上下文**：白天录音中随口说出「记进待办」「重点标记」或「交给 AI」，入库时自动分流至**个人待办**与**夜间 Agent 工单**。每条待办完整保留触发该事项的**录音原话出处**，点击 `听原声` 或 `跳转原录音` 即可毫秒级回到当时语境核实细节。
- **5 秒全站无损原子撤销**：待办勾选归档、说话人批改、片段合并或会话删除均由 `undo_manager` 提供 5 秒底部胶囊一键回滚，防误触零心理负担。
- **昼迹声波轴与智能课表路由**：`6:00–23:00` 声波轴直观呈现全天录音分布与专业课排程，自动将通识课降噪标记为 `免录通识`，聚焦核心专业课程与阶段主线。

| 独立待办中心（原话出处引用 + 交给 AI 工单 + 一键听原声） | 深色流光模式下的今日概览与声波时间轴 |
| :---: | :---: |
| ![原话溯源待办中心](docs/showcase/07_todos_verbatim_provenance.png) | ![深色流光今日概览](docs/showcase/06_dark_mode_today.png) |

---

### 3. 192 维抗串音声纹档案、直白话术改写与声明式 Mod 工坊

- **复杂声学环境下的声纹进化**：基于 `ERes2NetV2` 192 维嵌入构建多原型声纹库，针对后排教室与多人讨论场景专项引入**同场信道均值消偏投影**与**负向排斥样本机制**；在逐字稿中将任意片段一键更正为某位讲师或同伴，即可自动切取高信噪比音频扩充其声纹档案并回溯重判同场未知片段。
- **「去术语黑话」直白汇报改写台**：针对不同沟通对象（如课程导师、实验室负责人、业务合作方）绑定沟通准则，将堆满技术缩写与工程细节的草稿一键改写为「先摆客观现象与关键数字」的直白话术。
- **四档光学材质与声明式插件扩展**：内置「流光玻璃 / 静谧磨砂 / 实色 / 宣纸」四档表面材质与 8 组 OKLab 感知均匀色盘；通过 `plugins/<id>/manifest.json` 即可零侵入挂载自定义桌面小组件、复盘模板与行业核查台。

| 人物多原型声纹档案与「按对方背景直白改写汇报」 | 外观定制（四档光学材质 / 8 色盘）与声明式 Mod 插件工坊 |
| :---: | :---: |
| ![人物声纹与直白话术转译](docs/showcase/05_people_translator.png) | ![外观定制与Mod插件工坊](docs/showcase/02_extension_studio_palette.png) |

---

## 快速开始

### 方式一：本地标准部署（推荐，支持挂载本地 GPU 声学与声纹模型）

```bash
# 1. 复制本地配置模板（config.local.json 已被 Git 忽略，绝不入库）
cp config.example.json config.local.json

# 2. 安装 Git 提交前隐私守卫钩子（强烈推荐）
python scripts/install_hooks.py

# 3. 安装后端核心依赖（Python 3.10+）
pip install -r requirements.txt

# 4. 构建前端静态资源（Node.js 20+）
cd frontend && npm install && npm run build && cd ..

# 5. 启动服务（Windows 可直接运行 ./start.ps1，macOS/Linux 运行 ./start.sh）
python cli.py serve --host 127.0.0.1 --port 8320
```

启动后即可访问多种工作视图：
- **主工作台**：`http://127.0.0.1:8320/`（空库首次进入可一键切换演示沙箱体验完整流程）
- **空气隔离演示沙箱**：`http://127.0.0.1:8320/?demo=1`（全链路读写隔离，适合功能体验与录屏展示）
- **桌面迷你悬浮条**：`http://127.0.0.1:8320/?widget=1`（Windows 可运行 `./start-widget.ps1` 唤起无框置顶小窗）
- **独立原生桌面应用窗**：运行 `python cli.py app` 直接启动无浏览器地址栏的桌面窗口

### 标准化声学模型一键体检与下载

无需手动寻找权重路径，运行内置体检与下载向导即可按本机硬件档位自动配置：

```bash
# 自检 Python、FFmpeg、CUDA 显存与本地长 PDF 矢量渲染浏览器
python cli.py doctor

# 按硬件档位从 ModelScope（国内默认高速源）或 HuggingFace 自动断点续传下载并写入 config.local.json
python cli.py setup-models --tier flagship   # 可选 lite | fast | flagship，加 --source hf 切换 HuggingFace
```

| 硬件档位 (`--tier`) | 适用设备 | 自动配置的本地模型组合 | 典型表现 |
| :--- | :--- | :--- | :--- |
| `lite` | 纯核显轻薄本 / 免 GPU 快速体验 | Web 管理台 + PDF 导出 + 外部 Agent 精修 | 零显存占用，支持浏览、批注、手工导入与长 PDF 导出 |
| `fast` | `4 GB+` 显存或现代多核 CPU | `Paraformer-zh` + `FSMN-VAD` + `CAM++` 声纹 | 中文会议与日常复盘极速转写，显存占用低 |
| `flagship` | `8 GB+` NVIDIA 独显（如 RTX 4060 / 5070） | `Qwen3-ASR-1.7B` + `ForcedAligner-0.6B` + `ERes2NetV2` 192D 声纹 | 远场中英法混杂专业课、毫秒级字词对齐与抗串音声纹最佳精度 |

> 📦 **免 Node 便携包与 Windows `Setup.exe` 安装程序打包**：运行 `python scripts/build_release_bundle.py` 可一键构建开箱即用的便携压缩包或 Inno Setup 桌面安装程序，完整说明见 **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**。

### 方式二：Docker Compose 一键启动（免配本地环境）

```bash
docker compose up -d --build
```

容器默认监听 `http://127.0.0.1:8320/`，持久化数据挂载于宿主机 `./user_data`。若需对局域网移动设备开放访问，请配置环境变量 `DAYTRACE_API_TOKEN=your_secret_token`（非回环地址未显式配置时将自动生成一次性随机鉴权令牌并输出至终端日志）。

---

## 接入外部高阶 Agent（MCP / CLI）

在 Claude Code、Antigravity、Cursor 等支持 MCP 协议的客户端中加入 [`mcp.example.json`](mcp.example.json) 配置（或在界面左下角 **设置 → API 与 Agent 接入** 一键下载自动配置包）：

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

核心 Agent 协同工具链：
- `briefing` / `search`：跨日期检索某句话是谁在几点几分说的，直接返回上下文与毫秒级时间戳；
- `refine_context` → `writeback_study` / `writeback_general`：拉取课堂或日常录音转写、EXIF 板书清单与声学信噪比诊断，写回经 KaTeX 语法平衡校验的 `v3` 精修讲义或复盘报告；
- `rescan_resources` / `read_courseware`：扫描科目绑定的外部教材目录建立逐页索引，按页码范围或关键词读取官方课件原文与习题；
- `merge_sessions`：将同堂副机位备份录音交叉核对后合并入主会话并安全归档；
- `lesson_context` → `writeback_lesson_plan`：跨讲次生成「复习与刷题教案」或「超前预习导读」。

---

## 目录结构

```text
DayTrace/
├── backend/
│   ├── app.py                 # FastAPI 主服务、鉴权与 ?demo=1 沙箱空气隔离中间件、REST 路由
│   ├── agent_api.py           # 外部 Agent 上下文诊断、课件按页读取、讲义/教案写回与双源合并接口
│   ├── study_hub.py           # 连续超长页讲义 v3 规范、外部教材逐页索引、Markdown 与生词本
│   ├── pdf_exporter.py        # 离线 KaTeX + Chromium/Edge + PyMuPDF 单页全矢量超长 PDF 导出引擎
│   ├── personal_os.py         # 今日概览、智能课表过滤、本地 Markdown 增量同步与直白话术改写
│   ├── undo_manager.py        # 全站删除、说话人批改与待办归档 5 秒无损原子撤销管理器
│   ├── plugin_engine.py       # 声明式 Mod 引擎、小组件编排与脱敏沙箱数据生成器
│   ├── worker_asr.py          # 独立声学子进程（32-bit Float 远场均衡 + FSMN-VAD + 192D 声纹）
│   ├── qwen3_asr_runner.py    # Qwen3-ASR-1.7B + ForcedAligner-0.6B 远场多语种字词对齐器
│   ├── voiceprint.py          # 抗串音声纹引擎 v2（信道均值消偏投影、边界裁剪与多原型聚类）
│   └── dt_agent.py            # CLI 与标准 stdio MCP Server 双通道入口
├── frontend/                  # React 19 + TypeScript + Tailwind CSS v4 + 离线 KaTeX 前端工程
├── docs/
│   ├── DEPLOYMENT.md          # 硬件档位、模型一键下载与便携包 / Setup.exe 安装包构建指南
│   └── showcase/              # 基于 ?demo=1 脱敏沙箱实拍的 v1.1.0 高清界面与矢量长 PDF 展板
├── examples/
│   ├── Sample_Long_Handout_Mechanics.pdf  # 实测导出的单页连续全矢量超长讲义样例（可直接检阅）
│   └── demo_workspace/                    # 零配置开箱即用的脱敏示例课表与本地档案模板
├── installer/DayTrace.iss     # Windows Inno Setup 桌面安装程序构建脚本
├── plugins/                   # 内置开源 Mod 示例（生词速刷、专注计时、ESP32 底座、访谈核查台等）
├── scripts/
│   ├── setup_models.py        # ModelScope / HuggingFace 三档模型断点续传下载器
│   ├── build_release_bundle.py# 免 Node 便携包与桌面安装器自动化构建脚本
│   ├── privacy_guard.py       # 提交前密钥、本机绝对路径、数据库音频与禁用词扫描门禁
│   ├── smoke_test.py          # 空库冷启动、演示沙箱写隔离与防 SSRF/CSRF 自动化冒烟测试
│   └── install_hooks.py       # Git pre-commit 自动隐私门禁安装脚本
├── models.manifest.json       # 标准声学与声纹模型清单（lite / fast / flagship）
├── requirements.txt           # 轻量 Web 核心依赖
├── requirements-gpu.txt       # 本地 GPU 语音转写与声纹推理依赖
├── Dockerfile                 # 多阶段轻量容器构建定义
├── docker-compose.yml         # 一键容器编排配置
└── config.example.json        # 本地配置示例模板
```

---

## 隐私保护与发布门禁

DayTrace 从底层架构将**公开代码仓**与**个人数据仓**彻底物理隔离：
1. 个人配置仅存于本地 `config.local.json`（Git 永久忽略），将 `data_dir` 与 `private_plugins_dir` 指向仓库外部独立磁盘路径，录音原声、声纹向量与复盘记录 100% 留在本机；
2. 每次提交或打包前均通过双重自动化门禁校验（零真实音频/数据库入库、零本机路径与密钥泄露、沙箱全链路隔离通过）：

```bash
python scripts/privacy_guard.py --strict-disk
python scripts/smoke_test.py
```

安全策略与贡献指南请参阅 [SECURITY.md](SECURITY.md) 与 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 开源许可

本项目基于 [MIT License](LICENSE) 开源。
