# DayTrace · 昼迹 (`v1.0.0`)

**本地优先的随身音频记忆、192 维声纹分轨、多维教材引证与外部高阶 Agent 精修工作台。**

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

### 2. 分科目教材外部引用、靶向刷题与预习教案
- **分科外部资料书架**：每个科目可绑定本地课件、习题集与高分参考笔记目录，自动提取 PDF 页码与目录大纲供 Agent 多维引证；网页端点击资料卡片可直接预览原 PDF，所有考点、公式、例题均带 `source_ref` 出处角标。
- **交互式「复习与刷题」训练场**：围绕已授课程串联知识脉络，生成带审题提示、折叠式分步 KaTeX 推导、防坑标签与「待刷 / 需二刷 / 已掌握」三态追踪的靶向题集。
- **超前「预习导读教案」**：结合官方讲义与参考笔记，提前拆解下一章核心概念、外教符号体系、标准解题四步模板与课前 10 分钟热身题。

| 双语理工 KaTeX 讲义与复习刷题 | 课程分科书架与预习导读教案 |
| :---: | :---: |
| ![复习与刷题工作台](docs/showcase/03_bilingual_mechanics_katex.png) | ![课程书架与预习教案](docs/showcase/04_study_hub_subjects.png) |

### 3. 四大日常模块与长期声纹人物库
- **今日概览 (`Today Hub`)**：整合 `6:00–23:00` 昼迹声波轴、智能过滤通识免录课的专业课表、单日联动健身打卡、简洁待办与课堂重要通知折叠捕手。
- **通用复盘 (`General Review`)**：毫秒级波形对齐回放、说话人快捷键 `1–9` 批改归并、5 秒全站无损撤销与零依赖单文件 HTML 汇报看板导出。
- **人物与声纹建档 (`People & Voiceprints`)**：将 192 维多原型声纹库与人物沟通档案深度融合，支持自定义新建/编辑/归档人物、查看关联原声承诺，并内置「工程记录转直白沟通话术」改写台。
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

> **可选本地 GPU 语音加速**：未安装 PyTorch / FunASR / Qwen3-ASR 时，Web 工作台、待办课表、资料库与外部 Agent 读写功能均可 **100% 正常运行**。如需启用本机离线长音频转写与 192 维声纹提取，请安装 `ffmpeg` 并在独立虚拟环境中配置 `funasr` 或 `qwen-asr`，将路径填入 `config.local.json` 的 `engines` 字段。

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
- `refine_context` → `writeback_study` / `writeback_general`：拉取课堂或会议转写与声学诊断，写回带 KaTeX 括号平衡校验的 `V2` 精修讲义；
- `merge_sessions`：将同堂副机位备份录音合并入主会话并安全归档；
- `bind_resources` / `lesson_context` → `writeback_lesson_plan`：绑定科目教材目录，生成阶段「复习与刷题」或「预习导读教案」。

---

## 目录结构

```text
DayTrace/
├── backend/
│   ├── app.py                 # FastAPI 主服务、安全与演示沙箱中间件、REST 路由
│   ├── agent_api.py           # 外部 Agent 上下文诊断、讲义/教案写回校验与双源合并接口
│   ├── study_hub.py           # 分科讲义规范、外部教材 PDF 目录索引、教案导出与原声生词本
│   ├── personal_os.py         # 今日概览、智能课表路由、本地 Markdown 增量同步与话术改写
│   ├── plugin_engine.py       # 声明式 Mod 引擎、小组件编排与 ?demo=1 沙箱数据生成器
│   ├── worker_asr.py          # 独立声学子进程（FSMN-VAD + Paraformer / SenseVoice + 192D 声纹）
│   ├── qwen3_asr_runner.py    # Qwen3-ASR-1.7B + ForcedAligner-0.6B 远场多语种对齐器
│   ├── voiceprint.py          # 192 维多原型声纹中心更新与时序分轨匹配
│   └── dt_agent.py            # CLI 与 MCP Server 双通道入口
├── frontend/                  # React 19 + TypeScript + Tailwind CSS v4 + KaTeX 前端工程
├── plugins/                   # 内置开源 Mod 示例（生词速刷、专注计时、ESP32 底座、访谈核查台等）
├── examples/demo_workspace/   # 零配置开箱即用的脱敏示例课表与本地档案模板
├── scripts/
│   ├── privacy_guard.py       # 提交前密钥、本机绝对路径、数据库音频与禁用词扫描守卫
│   ├── smoke_test.py          # 空库冷启动、演示模式隔离与防 SSRF/CSRF 自动化冒烟测试
│   └── install_hooks.py       # Git pre-commit 自动隐私钩子安装脚本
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
