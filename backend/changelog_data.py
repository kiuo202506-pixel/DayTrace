# -*- coding: utf-8 -*-
"""Structured semantic version history & live milestone statistics for DayTrace · 昼迹."""

from __future__ import annotations

from typing import Any, Dict, List

from .db import Database

CURRENT_VERSION = "v1.1.0"

CHANGELOG_RELEASES: List[Dict[str, Any]] = [
    {
        "version": "v1.1.0",
        "date": "2026-12-03",
        "title": "连续超长页讲义 v3、单页全矢量长 PDF 引擎、抗串音声纹 v2、远场/播放器增强与一键部署套件",
        "tag": "当前版本",
        "summary": "保留一份讲义一张连续超长页全矢量 PDF 形态，全面去除套娃边框并补齐「理解—跟做—变式—独立完成」训练链路；上线课堂板书 EXIF 自动挂载、资料库显式刷新与逐页读取、抗串音声纹 v2、远场 32-bit Float 头室直通与网页 300% 防破音前级放大器，并规范模型下载与桌面安装打包工程。",
        "items": [
            {"kind": "连续超长页讲义 v3", "text": "消除公式、配图、条件与物理判断的多重边框，普通例题最多保留外框、最终结论框与必要易错框；开篇前置核心问题、知识路线与公式速查表，新增「课堂原题 / 优化讲解 / 补充变式」标签、板书校对说明、后置详解的巩固练习及三列防错速查表。"},
            {"kind": "单页全矢量长 PDF 导出", "text": "基于内置离线 KaTeX 字体包与本地 Chromium/Edge + PyMuPDF 合成器，支持一键导出单讲连续超长页 PDF（同宽比例缩放 + 公式自适应微缩 + 页底裁齐，严格保证单讲 1 页全矢量）、复习刷题教案（详解版/空白卷）与整科书签合集长 PDF。"},
            {"kind": "网页交互自算与板书档案", "text": "例题支持「逐步遮挡自算」，双栏工作台按讲义/复盘分轨记忆比例并支持 @container 全屏适配，生词本支持行内 KaTeX 公式渲染；支持读取黑板实拍 EXIF 时间自动挂载原声时间轴与灯箱翻页对照。"},
            {"kind": "资料刷新识别与逐页读取", "text": "新增资料目录显式「刷新识别」按钮建立全量 PDF 逐页大纲索引，MCP 与 CLI 新增 rescan_resources 与 read_courseware 供外部 Agent 按页精确核对官方课件原文。"},
            {"kind": "抗串音声纹引擎 v2", "text": "引入同场信道均值消偏判别轴投影、轮次交界 180ms 防串音裁剪、句内插话纯度门禁、同场负样本排斥与跨会话样本提纯接口，支持课堂讲师一键建档回溯。"},
            {"kind": "远场增强与网页前级放大", "text": "后端保留 32-bit Float 头室直通，叠加 88Hz 高通、邻座突发人声预压缩、快恢复增益与底噪数数幻觉拦截；网页播放器内置 100%–300% 四档防破音实时增益放大器。"},
            {"kind": "标准化模型与安装打包", "text": "新增 models.manifest.json 三档硬件规范、cli.py doctor / setup-models 断点续传下载、cli.py app 原生独立桌面窗，以及免 Node 便携包与 Inno Setup 安装程序构建脚本。"},
        ],
    },
    {
        "version": "v1.0.1",
        "date": "2026-12-02",
        "title": "第五主模块「独立待办工作台」、录音原话毫秒级溯源与原子归档撤销",
        "tag": "体验升级",
        "summary": "新增独立待办工作台主模块，打通从语音口令触发到原话引用、毫秒级跳回原声核对、已完成批量归档与 5 秒原子撤销的完整日常待办链路，并补齐 Python 3.10/3.11 跨版本语法兼容。",
        "items": [
            {"kind": "独立待办工作台与原话溯源", "text": "侧边栏新增独立「待办」模块与未办角标，支持多桶筛选、状态流转以及保留录音原话引用、来源会话标题与毫秒级一键跳回原声。"},
            {"kind": "批量归档与 5 秒原子撤销", "text": "支持一键归档已完成事项、历史归档列表回查恢复，以及归档与课堂通知批量忽略的无损原子撤销。"},
            {"kind": "双轨杂志风排版与兼容加固", "text": "升级通用复盘与课堂学习双轨杂志风阅读版式，修复 Python 3.10/3.11 嵌套 f-string 兼容性并扩充端到端冒烟测试。"},
        ],
    },
    {
        "version": "v1.0.0",
        "date": "2026-12-01",
        "title": "正式开源版：外部 Agent 接管精修、多维教材资料库、复习刷题与预习教案",
        "tag": "正式版",
        "summary": "确立「本地 GPU 转写声纹底座 + 外部高阶 Agent 深度精修」协同工作流，上线分科目外部课件/高分笔记引用库、交互式靶向刷题与预习导读教案，并完成零配置首启引导、全链路安全隔离与 Docker 一键部署打包。",
        "items": [
            {"kind": "Agent 接管与双源合并", "text": "录音导入全局默认仅跑本地声学转写与声纹分轨，交由外部高阶 Agent 结合跨日上下文精修定稿；支持同堂双设备录音一键对比纠偏与归档合并划一。"},
            {"kind": "分科外部资料引用库", "text": "每个学习科目支持绑定本地课件、习题册与高分参考笔记目录，自动提取页码与大纲供 Agent 多维引证，网页端支持点击直开原 PDF 与展示出处角标。"},
            {"kind": "复习刷题与预习教案", "text": "单科空间新增「复习与刷题」（先做题再展开分步 KaTeX 推导与防坑提示、三态掌握度追踪）与「预习教案」（超前拆解后续章节重点、解题四步模板与课前热身）。"},
            {"kind": "SaaS 级安全与开源就绪", "text": "新增首启零数据交互引导横幅、全接口 ?demo=1 沙箱空气隔离、LAN 访问令牌与防 SSRF/DNS 重绑定保护、React 错误边界兜底、GitHub Actions CI 与 Docker 镜像构建。"},
        ],
    },
    {
        "version": "v0.7.1",
        "date": "2026-12-01",
        "title": "流光液态玻璃光学底座、鼠标镜面追光倒角与四档材质切换",
        "tag": "光学升级",
        "summary": "零外部重型依赖实现原生硬件加速「真玻璃四件套」：SVG 液态透镜微折射、多源弥散流光底景、rAF 鼠标追光镜面倒角与 2% 亚克力微磨砂纹理，并在双栏讲义阅读页自动屏蔽动态光球。",
        "items": [
            {"kind": "液态透镜微折射", "text": "基于内联 SVG feTurbulence + feDisplacementMap 构建 #dt-liquid-refract 滤镜并叠加 198% 色彩增艳模糊与 2% 石英微磨砂纹理，消除数码塑料感。"},
            {"kind": "鼠标追光镜面倒角", "text": "通过 requestAnimationFrame 零 React 重绘指针追踪引擎实时驱动卡片 1.25px 圆角边缘镜面高光与表面漫反射光斑。"},
            {"kind": "多源流光与阅读保护", "text": "在非长文阅读页底层铺设随主题强调色与昼夜时段联动的弥散流光舞台；进入双栏讲义与逐字稿阅读页时自动静默，长期看公式不眼花。"},
            {"kind": "四档材质预设", "text": "外观工坊升级「流光玻璃 / 静谧磨砂 / 极简实色 / 温润宣纸」四档实时切换，兼顾旗舰出片质感与低配核显续航。"},
        ],
    },
    {
        "version": "v0.7.0",
        "date": "2026-12-01",
        "title": "Apple 空间毛玻璃精修、声波昼迹线与全字重排版升级",
        "tag": "视觉重构",
        "summary": "统一全站设计变量与一层通透毛玻璃视觉层级，上线带真实语音包络起伏与课程色带的声波昼迹线、定制学科几何图形徽标与 Windows 可变全字重无衬线字栈。",
        "items": [
            {"kind": "空间毛玻璃层级", "text": "确立「云母侧栏 → 柔和雾光主舞台 → 一层悬浮毛玻璃卡片」空间结构，卡片内置镜面高光顶边与环境天光折射，内部零套娃冗余灰框。"},
            {"kind": "声波昼迹线", "text": "6:00–23:00 全天时间轴整合谐波声柱包络、排课时段色带与当前时刻呼吸光针，点击任意声波段直接跳转原声与讲义。"},
            {"kind": "学科徽标与侧栏", "text": "绘制立体深空昼迹主标志、四模块设置风彩标及五类学科专属双色调几何图形徽标；声纹库、热词与外观工坊恢复侧栏一键直达。"},
            {"kind": "排版与双栏减负", "text": "接通可变全字重无衬线字体栈解决字重断层，合并讲义双栏顶部多层标签并统一时间戳锚点与荧光笔标记样式。"},
        ],
    },
    {
        "version": "v0.6.0",
        "date": "2026-11-30",
        "title": "开源可编排架构、多色主题工作坊与课堂重要通知捕手",
        "tag": "架构升级",
        "summary": "完成个人私有数据与公开代码仓解耦，上线类 DSH 声明式 Mod 插件与首页卡片编排器、8 色主题色盘与材质定制，并将课堂老师点名强调的重要事项自动送入待确认抽屉。",
        "items": [
            {"kind": "Mod 与编排工坊", "text": "新增 plugins/<id>/manifest.json 拓展协议与可视化编排中心，支持自由开关与排序首页小组件（生词速刷、专注计时器、ESP32 联调卡）及挂载第四格领域工作台。"},
            {"kind": "主题调色盘", "text": "内置 8 款高对比度主题强调色盘 + 自定义取色器，支持「苹果毛玻璃 / 极简纯平 / 温润宣纸」三套表面材质与圆角风格实时切换，并预留自定义 CSS 变量接口。"},
            {"kind": "课堂重点待确认", "text": "打通课程讲义中的随堂测验、点名考勤规矩、平台登录与作业截止提醒，统一汇入今日概览底部的「录音识别到的待确认事项」折叠栏，保持主待办整洁的同时不错漏关键节点。"},
            {"kind": "开源隐私防护", "text": "个人数据与私有 Mod 支持完全外置，内置 examples/demo_workspace 开箱即用演示包、一键出镜录制脱敏模式与 scripts/privacy_guard.py 自动提交检查脚本。"},
        ],
    },
    {
        "version": "v0.5.0",
        "date": "2026-11-30",
        "title": "Apple 毛玻璃极简设计重构、鸿蒙中文字体校准与多端组件接口",
        "tag": "设计升级",
        "summary": "重构全站视觉层级与今日概览信息密度，切换中英同基线现代黑体与 OpenType 等宽数字，补齐手机端自适应、桌面小组件模式与 ESP32 硬件同步接口。",
        "items": [
            {"kind": "视觉与字体", "text": "全面采用浅灰毛玻璃层叠卡片与单一主强调色；全局切换 PingFang SC / HarmonyOS Sans SC / Noto Sans SC 字体栈与 tabular-nums 等宽数字对齐。"},
            {"kind": "今日概览减负", "text": "精简为清爽的「待办事项 + 今日课程 + 阶段主线」看板；后台排队任务移入顶栏动态胶囊，彻底消除左下角悬浮遮挡。"},
            {"kind": "专业课智能筛选", "text": "课表自动区分专业核心课与通识免录课，思政/体育/社会实践等课程弱化显示「通识免录」，避免无效录音入口干扰。"},
            {"kind": "多端与硬件预留", "text": "完成手机端底部毛玻璃导航栏与单栏讲义阅读适配，上线 /?widget=1 桌面独立小窗组件与 ESP32 硬件同步接口。"},
        ],
    },
    {
        "version": "v0.4.0",
        "date": "2026-11-30",
        "title": "双语课堂雪花时间戳还原、本地 Markdown 增量同步与访谈核查桥",
        "tag": "里程碑",
        "summary": "打通本地 Markdown 档案按修改时间增量索引与外部业务数据脚本交叉联查，支持浓重外语口音术语二遍精修与全中文公式讲义合成。",
        "items": [
            {"kind": "双语课堂适配", "text": "支持从录音文件 64 位雪花 ID 精确还原真实上课时刻，针对外教口音定制二遍近音术语精修与中文 + 外文卷面原词对照讲义。"},
            {"kind": "本地档案联动", "text": "按 mtime_ns 增量索引焦点、长期决定与人物沟通档案，支持行级精准写回与 5 秒字节级无损撤销。"},
            {"kind": "人物与调研台", "text": "上线人物去术语沟通转译器与可插拔访谈核查台，自动提取口述数字与客观数据源并排核对。"},
        ],
    },
    {
        "version": "v0.3.0",
        "date": "2026-11-29",
        "title": "先选科目再看分区的独立学习模块、双路讲义与生词本",
        "tag": "核心模块",
        "summary": "确立「先按课程分类隔离 → 再进单科专属分区 → 单讲精读」三层学习架构，引入双路并行比对讲义合成与原声联动单词本。",
        "items": [
            {"kind": "分科专属规范", "text": "按学科自动切换讲义结构：数理工科展示必考防坑、KaTeX 公式定理与例题拆解；语言学科专抓听辨得分技巧、精听语篇与高频词组。"},
            {"kind": "双路比对与多版本", "text": "讲义提炼采用双路独立初稿 + 审校择优融合；重提新版本时完整保留历史版本（V1 / V2 随时无损切换）。"},
            {"kind": "原声生词本", "text": "讲义词汇支持一键「+」收入个人单词本，绑定课堂讲解毫秒级原声回放与中英双向遮罩自测。"},
            {"kind": "多厂商 API 接入", "text": "内置主流国内外大模型 API 预设与原生协议连通性测试。"},
        ],
    },
    {
        "version": "v0.2.0",
        "date": "2026-11-28",
        "title": "Qwen3-ASR 远场零幻觉转写、字级声纹分轨与单日总看板",
        "tag": "声学底座",
        "summary": "升级两阶段本地 GPU 语音与 192 维声纹流水线，上线左右自由调宽阅读界面与单文件 HTML 汇报导出。",
        "items": [
            {"kind": "声学与字级分轨", "text": "集成 Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B 毫秒级字词对齐 + ERes2NetV2 192 维多原型声纹 Viterbi 分轨。"},
            {"kind": "审校交互体验", "text": "支持左右分栏自由拖拽调宽、精修稿与原始初稿一键对照、说话人整轨/单句归属学习及全站重要操作 5 秒底部撤销。"},
            {"kind": "单日全景复盘", "text": "聚合全天多段录音生成时间轴章节、双向承诺清单与层级脉络树，支持导出零外部依赖的单文件 HTML 看板。"},
        ],
    },
    {
        "version": "v0.1.0",
        "date": "2026-11-28",
        "title": "DayTrace · 昼迹 本地优先音频记忆底座立项",
        "tag": "初代原型",
        "summary": "跑通本地 FastAPI + SQLite 离线存储、按需唤醒即用即释显存的 GPU 转写子进程与拼音音素热词纠错。",
        "items": [
            {"kind": "零常驻显存架构", "text": "遵守不做开机自启与不常驻占显存原则，GPU 子进程仅在导入音频时拉起，转写结束立即释放显存。"},
            {"kind": "热词与语音口令", "text": "上线拼音模糊音素匹配热词纠错引擎与随身语音口令自动打标。"},
            {"kind": "Agent 双通道协议", "text": "提供 dt_agent.py 在线 HTTP / 离线直读自适应接口与外部 Agent 自动接入指令。"},
        ],
    },
]


def build_changelog_payload(db: Database, demo_mode: bool = False) -> Dict[str, Any]:
    if demo_mode:
        return {
            "current_version": CURRENT_VERSION,
            "stats": {
                "session_count": 12,
                "segment_count": 5680,
                "total_hours": 9.4,
                "study_lecture_count": 8,
                "vocab_count": 64,
                "voiceprint_samples": 185,
                "release_count": len(CHANGELOG_RELEASES),
            },
            "releases": CHANGELOG_RELEASES,
        }

    with db.connect() as conn:
        session_cnt = int(conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
        seg_cnt = int(conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0])
        total_dur_ms = int(conn.execute("SELECT COALESCE(SUM(duration_ms), 0) FROM sessions").fetchone()[0])
        study_cnt = int(
            conn.execute("SELECT COUNT(*) FROM sessions WHERE analysis_track IN ('study', 'both')").fetchone()[0]
        )
        vocab_cnt = int(conn.execute("SELECT COUNT(*) FROM vocab_items").fetchone()[0])
        vp_samples = int(conn.execute("SELECT COUNT(*) FROM voice_samples").fetchone()[0])

    return {
        "current_version": CURRENT_VERSION,
        "stats": {
            "session_count": session_cnt,
            "segment_count": seg_cnt,
            "total_hours": round(total_dur_ms / 3600000.0, 1),
            "study_lecture_count": study_cnt,
            "vocab_count": vocab_cnt,
            "voiceprint_samples": vp_samples,
            "release_count": len(CHANGELOG_RELEASES),
        },
        "releases": CHANGELOG_RELEASES,
    }
