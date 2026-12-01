# -*- coding: utf-8 -*-
"""
study_hub.py —— Subject-Normalized Study Handout Engine (Dual-Pass Parallel Compare & Merge + Version History).

Four Subject-Specific Structural Norms (`subject_template`):
  1. `math_physics`   — 数理推导类（线性代数、高等数学、工程力学、大学物理）：
                        必考信号与扣分坑 + 核心公式定理(KaTeX) + 例题分步拆解 + (仅双语外教课保留词汇)
  2. `language`       — 外语听说读写译类（大学英语四级/六级、法语课）：
                        严禁出现数学公式卡与计算例题！专为「听辨/翻译得分技巧 + 精听语篇拆解 + 深度词汇短语精讲(可一键入单词本)」
  3. `engineering`    — 工科制图与电路实操类（机械制图、电子电路基础、PCB 硬件设计、机械设计）：
                        国标规范/读图硬规矩 + 工程作图/排障实操步骤 + 按需参数公式与术语
  4. `theory_general` — 理论通识速背类（微专业、选修理论课）：
                        零公式零计算！只抓期末划重点必背概念、简答得分关键词与结课考核日期
"""

from __future__ import annotations

import concurrent.futures
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .db import Database, now_iso
from .postprocess import _call_llm_json, _fmt_rel_hms, _parse_hms_to_ms, match_course_from_schedule

SUBJECT_TEMPLATES: Dict[str, Dict[str, str]] = {
    "bilingual_stem": {
        "key": "bilingual_stem",
        "label": "外教双语理工规范（双语力学 / 双语数理）",
        "desc": "兼顾受力与数学公式推导(KaTeX) + 例题拆解 + 英/法专业术语精讲（支持一键入单词本）",
    },
    "math_physics": {
        "key": "math_physics",
        "label": "数理推导规范（线代 / 高数 / 物理）",
        "desc": "考点防坑 + KaTeX 公式定理适用前提 + 例题分步拆解",
    },
    "language": {
        "key": "language",
        "label": "外语精听与词汇规范（英语四六级 / 第二外语）",
        "desc": "无数学公式与计算题 · 专抓听辨翻译技巧 + 语篇复盘 + 词汇短语精讲（支持入单词本）",
    },
    "engineering": {
        "key": "engineering",
        "label": "工科制图与实操规范（机械制图 / 电路 / 嵌入式）",
        "desc": "国标读图作图硬规矩 + 实操分步流程 + 关键工程参数",
    },
    "theory_general": {
        "key": "theory_general",
        "label": "理论通识速背规范（通识 / 理论课）",
        "desc": "零公式零计算 · 只抓期末必背概念框架、简答得分词与考试节点",
    },
}


def infer_fallback_subject(matched_course: str, title: str, domain_context: str) -> str:
    if matched_course:
        base = matched_course.split("+")[0].strip()
        base = re.sub(r"\s*\([^)]*\)", "", base)
        base = re.sub(r"\s*@.*$", "", base).strip()
        if base:
            return base
    blob = f"{title} {domain_context}".lower()
    if any(k in blob for k in ("矩阵", "二次型", "特征值", "线性代数", "行列式", "向量空间")):
        return "线性代数"
    if any(k in blob for k in ("四级", "六级", "cet", "听力", "英语", "english")):
        return "大学英语四级"
    if any(k in blob for k in ("法语", "français", "francais")):
        return "法语"
    if any(k in blob for k in ("力学", "mécanique", "mecanique", "弯矩", "应力", "静力", "动力学")):
        return "工程力学"
    if any(k in blob for k in ("制图", "三视图", "公差", "剖视", "solidworks", "工程图")):
        return "机械制图"
    if any(k in blob for k in ("电路", "单片机", "eda", "电容", "电阻", "嵌入式")):
        return "电子电路基础"
    if any(k in blob for k in ("工业设计", "微专业", "造型", "人机")):
        return "工业设计"
    return "课程讲义"


def infer_subject_template(subject_name: str, title: str = "", domain_context: str = "") -> str:
    blob = f"{subject_name} {title} {domain_context}".lower()
    if any(k in blob for k in ("双语", "bilingual", "mechanics", "mécanique", "mecanique", "torseur", "statique", "orthonormal")):
        return "bilingual_stem"
    if any(k in blob for k in ("英语", "四级", "六级", "cet", "听力", "口语", "阅读", "翻译", "法语", "english", "français")):
        return "language"
    if any(k in blob for k in ("制图", "工程图", "solidworks", "电路", "eda", "单片机", "工艺", "机械设计", "公差")):
        return "engineering"
    if any(k in blob for k in ("工业设计", "微专业", "思政", "近代史", "马原", "毛概", "管理", "导论", "概论", "形势与政策")):
        return "theory_general"
    return "math_physics"


def _build_timestamped_lecture_transcript(segments: List[Dict[str, Any]], max_chars: int = 28000) -> str:
    if not segments:
        return ""
    blocks: List[str] = []
    cur_start_ms: Optional[int] = None
    cur_spk = ""
    cur_texts: List[str] = []

    for seg in segments:
        txt = (seg.get("text") or "").strip()
        if not txt:
            continue
        st = int(seg.get("start_ms") or 0)
        spk = (seg.get("speaker_name") or "").strip()
        if (
            cur_start_ms is not None
            and spk == cur_spk
            and (st - cur_start_ms) < 42000
            and sum(len(x) for x in cur_texts) < 260
        ):
            cur_texts.append(txt)
        else:
            if cur_start_ms is not None and cur_texts:
                blocks.append(f"[{_fmt_rel_hms(cur_start_ms)}] {''.join(cur_texts)}")
            cur_start_ms = st
            cur_spk = spk
            cur_texts = [txt]

    if cur_start_ms is not None and cur_texts:
        blocks.append(f"[{_fmt_rel_hms(cur_start_ms)}] {''.join(cur_texts)}")

    full = "\n".join(blocks)
    if len(full) <= max_chars:
        return full
    keep = max(20, int(len(blocks) * (max_chars / len(full))))
    step = len(blocks) / keep
    sampled = [blocks[min(int(i * step), len(blocks) - 1)] for i in range(keep)]
    return "\n".join(sampled)[:max_chars]


def _normalize_tl(raw_tl: Any) -> tuple[str, int]:
    s = str(raw_tl or "00:00:00").strip().strip("[]")
    ms = _parse_hms_to_ms(s)
    return _fmt_rel_hms(ms), ms


def _template_specific_instructions(template_key: str) -> str:
    if template_key == "bilingual_stem":
        return (
            "【外教双语理工课专属规范（双语力学 / 外教数理，严格执行！）】\n"
            "0. **讲义正文一律中文直白精讲 + 关键术语附英/法原词**：即使讲师全程用英文或法文授课（含浓重法国口音），`lecture_title`、`one_line_takeaway`、`exam_signals`、`formulas_and_theorems`、`worked_examples`、`study_chapters` 的解释文字必须全部用清晰易懂的中文撰写，并在核心概念首次出现时括号附注外教用的英/法原词（如 `参考系 (reference frame)`、`正交规范基 (orthonormal basis)`、`力矩 (moment of a force)`、`力螺旋 (torseur / wrench)`），既让你秒懂物理推导，又能在英文/法文考卷上精准认题！\n"
            "1. **行内公式一律用 `$...$` 包裹**：所有文字字段中出现的矢量、力矩、矩阵、上下标与等式（如 `$\\sum \\vec{F} = \\vec{0}$`、`$\\vec{M}_O(\\vec{F}) = \\vec{O A} \\times \\vec{F}$`）必须包裹 `$...$` 以供 KaTeX 渲染。\n"
            "2. **必考题型与审题防坑 (`exam_signals`)**：提取 5~10 条外教强调的受力分析/建模规范、坐标系符号正负号陷阱，以及英文/法文题干常见误读坑。\n"
            "3. **核心力学/数学定理与公式 (`formulas_and_theorems`)**：提取 5~12 张公式定理卡，`latex` 填纯 LaTeX 源码，写明物理适用前提（如刚体静力平衡、光滑铰链无摩擦）与解题代入步骤。\n"
            "4. **课堂建模与例题分步拆解 (`worked_examples`)**：将外教板书/PPT 讲授的受力图或计算题拆解为步骤 1、2、3 及 `key_trap`。\n"
            "5. **英/法专业术语对照 (`bilingual_glossary`)**：重点提取 10~18 个外教反复使用的英/法学科词汇（如 `rigid body`、`moment of a force`、`free-body diagram`、`equilibrium`、`torseur`），包含词性音标、精准中文力学译名、对应公式符号说明（`collocation`）与课堂原句（`context_sentence`），方便一键收入单词本避免考试看不懂题干！`language_passages` 返回 `[]`。\n"
        )
    if template_key == "language":
        return (
            "【外语学科专属规范（严格执行！）】\n"
            "1. **严禁输出数学公式与理工科例题**：`formulas_and_theorems` 和 `worked_examples` 两个数组必须严格返回空数组 `[]`！\n"
            "2. **听辨 / 阅读 / 翻译应试技巧 (`exam_signals`)**：提取 5~10 条本堂课讲到的听力抓词规律（如数字单位换算、转折信号词、同义替换）、语法/单复数易错坑（如不可数名词误加 s、中式直译误区）。\n"
            "3. **精听语篇与材料拆解 (`language_passages`)**：按课堂训练的听力片段或短文分段复盘（2~6 段），每段含 `topic`（材料主题）、`key_takeaway`（核心大意与设问答案线索）、`listening_trap`（易漏听连读/数字换算/干扰项陷阱）、`time_label`。\n"
            "4. **核心词汇与地道短语精讲 (`bilingual_glossary`)**：重点提取 10~18 个课堂高频词、高分替换短语或固定搭配！每条必须包含：\n"
            "   - `term`：英文/法文原词或词组（如 `pave the way for`、`endangered`）\n"
            "   - `phonetic`：词性或简明音标说明（如 `phr.`、`adj.`、`n. [不可数]`）\n"
            "   - `lang_note`：考试题型标签（如 `CET-4听力高频`、`CET-4翻译核心`、`同义替换词`）\n"
            "   - `meaning`：精准中文释义\n"
            "   - `collocation`：固定搭配、同义替换词（如 `替换 rise/increase`）或易混辨析（如 `不等于 extinct 灭绝`）\n"
            "   - `context_sentence`：课堂出现的原句或简短实用例句\n"
            "   - `time_label`：对应时间戳 `HH:MM:SS`\n"
        )
    if template_key == "engineering":
        return (
            "【工科制图与电路实操规范（严格执行！）】\n"
            "1. **国标规范 / 工程硬规矩与扣分坑 (`exam_signals`)**：提取读图作图标准、公差配合准则、元器件选型边界或判卷必扣分细节（行内符号公式一律用 `$...$` 包裹）。\n"
            "2. **实操 / 作图 / 电路分析分步流程 (`worked_examples`)**：将课堂演示的画图步骤、装配约束顺序或电路排查过程拆成清晰的步骤 1、2、3 及 `key_trap` 防错提醒。\n"
            "3. **定量公式 (`formulas_and_theorems`)**：仅当课堂确有计算公式或物理定律时提取；纯画图规范课无公式则返回 `[]`。\n"
            "4. **专业缩写与双语词 (`bilingual_glossary`)**：仅在出现外文工程缩写或外教术语时提取，否则返回 `[]`；`language_passages` 返回 `[]`。\n"
        )
    if template_key == "theory_general":
        return (
            "【理论通识速背规范（严格执行！）】\n"
            "1. **零公式零计算**：`formulas_and_theorems`、`worked_examples`、`bilingual_glossary` 若无必要均返回 `[]`。\n"
            "2. **期末划重点必背考点 (`exam_signals`)**：只抓考试简答/论述得分关键词、概念边界与易混说法。\n"
            "3. **核心概念模块归纳 (`language_passages`)**：将各章节理论框架或经典案例整理为 3~6 个结构化模块（`topic` 为模块名，`key_takeaway` 为核心背诵要点，`listening_trap` 填易混淆概念辨析）。\n"
        )
    # Default: `math_physics`
    return (
        "【数理推导学科专属规范（严格执行！）】\n"
        "1. **行内公式一律加 `$...$` 包裹**：在 `one_line_takeaway`、`exam_signals.point`、`exam_signals.pitfall`、`condition`、`usage`、`worked_examples.problem/steps/key_trap` 等所有文字字段中，凡出现矩阵、上下标、希腊字母或等式（如 `$Q^T Q = I$`、`$A = P D P^{-1}$`、`$a_{ij}$`、`$|\\lambda E - A| = 0$`），必须用单美元符 `$...$` 包裹以便前端直接用 KaTeX 渲染！\n"
        "2. **敲黑板考点与扣分大坑 (`exam_signals`)**：提取 5~10 条必考题型、得分关键步与最容易算错/漏验的陷阱（如重特征值漏做施密特正交化、忘记单位化、矩阵乘法顺序颠倒）。\n"
        "3. **核心公式与定理适用前提 (`formulas_and_theorems`)**：提取 5~12 张核心定理与公式卡，`latex` 字段填纯 LaTeX 源码（不含外层 `$`），并写清 `condition`（什么前提下才成立）与 `usage`（做题怎么套）。\n"
        "4. **课堂例题分步拆解 (`worked_examples`)**：提取 3~6 道典型课堂例题或题型模板，给出清晰计算步骤与 `key_trap` 防翻车点。\n"
        "5. **双语专业词 (`bilingual_glossary`)**：仅当外教双语课出现英语/法语专业词时提取；纯中文数学物理课必须返回 `[]`；`language_passages` 返回 `[]`。\n"
    )


def _schema_json_guide() -> str:
    return (
        "{\n"
        '  "subject_name": "标准科目名",\n'
        '  "lecture_title": "本堂课精准主题标题（10~24字）",\n'
        '  "one_line_takeaway": "一句话说透本节课核心题型与通关方法",\n'
        '  "exam_signals": [\n'
        '    {"point": "具体考点或得分技巧", "importance": "必考|高频|易错", "pitfall": "最容易丢分或混淆的陷阱", "time_label": "00:12:30"}\n'
        "  ],\n"
        '  "formulas_and_theorems": [\n'
        '    {"name": "定理/公式名称", "latex": "Q^{T}AQ = \\\\Lambda", "condition": "适用前提", "usage": "解题代入套路", "time_label": "00:08:15"}\n'
        "  ],\n"
        '  "worked_examples": [\n'
        '    {"problem": "课堂例题或实操题目", "steps": ["步骤1：...", "步骤2：..."], "key_trap": "本题易错细节", "time_label": "00:22:00"}\n'
        "  ],\n"
        '  "language_passages": [\n'
        '    {"topic": "精听语篇或理论模块主题", "key_takeaway": "核心大意与设问线索", "listening_trap": "易漏听点或易混辨析", "time_label": "00:10:05"}\n'
        "  ],\n"
        '  "bilingual_glossary": [\n'
        '    {"term": "词汇或短语", "phonetic": "词性或音标", "lang_note": "题型/场景标签", "meaning": "精准中文释义", "collocation": "固定搭配/同义替换/辨析", "context_sentence": "课堂原句或实用例句", "time_label": "00:15:20"}\n'
        "  ],\n"
        '  "assignments_and_deadlines": [\n'
        '    {"task": "老师明确点名的随堂测验/考试安排、点名考勤规矩、平台登录要求或课后作业（未提及则返回 []）", "deadline": "截止或考试节点", "time_label": "00:48:10"}\n'
        "  ],\n"
        '  "study_chapters": [\n'
        '    {"time_label": "00:00:00", "title": "课堂推进阶段标题", "summary": "本段核心内容概述"}\n'
        "  ]\n"
        "}"
    )


def _sanitize_and_enforce_template(
    res: Dict[str, Any],
    template_key: str,
    final_subj: str,
    fallback_title: str,
    synthesis_mode: str,
) -> Dict[str, Any]:
    signals_clean = []
    for it in res.get("exam_signals") or []:
        if not isinstance(it, dict) or not it.get("point"):
            continue
        tl, ms = _normalize_tl(it.get("time_label"))
        imp = str(it.get("importance") or "高频").strip()
        if imp not in ("必考", "高频", "易错"):
            imp = "高频"
        signals_clean.append({
            "point": str(it.get("point") or "").strip(),
            "importance": imp,
            "pitfall": str(it.get("pitfall") or "").strip(),
            "source_ref": str(it.get("source_ref") or "").strip(),
            "time_label": tl,
            "start_ms": ms,
        })

    formulas_clean = []
    if template_key not in ("language", "theory_general"):
        for it in res.get("formulas_and_theorems") or []:
            if not isinstance(it, dict) or not (it.get("name") or it.get("latex")):
                continue
            tl, ms = _normalize_tl(it.get("time_label"))
            raw_ltx = str(it.get("latex") or "").strip().strip("$").strip()
            formulas_clean.append({
                "name": str(it.get("name") or "核心公式").strip(),
                "latex": raw_ltx,
                "condition": str(it.get("condition") or "").strip(),
                "usage": str(it.get("usage") or "").strip(),
                "source_ref": str(it.get("source_ref") or "").strip(),
                "time_label": tl,
                "start_ms": ms,
            })

    examples_clean = []
    if template_key not in ("language", "theory_general"):
        for it in res.get("worked_examples") or []:
            if not isinstance(it, dict) or not it.get("problem"):
                continue
            tl, ms = _normalize_tl(it.get("time_label"))
            steps = [str(s).strip() for s in (it.get("steps") or []) if str(s).strip()]
            examples_clean.append({
                "problem": str(it.get("problem") or "").strip(),
                "steps": steps,
                "key_trap": str(it.get("key_trap") or "").strip(),
                "source_ref": str(it.get("source_ref") or "").strip(),
                "time_label": tl,
                "start_ms": ms,
            })

    passages_clean = []
    if template_key in ("language", "theory_general"):
        for it in res.get("language_passages") or []:
            if not isinstance(it, dict) or not it.get("topic"):
                continue
            tl, ms = _normalize_tl(it.get("time_label"))
            passages_clean.append({
                "topic": str(it.get("topic") or "").strip(),
                "key_takeaway": str(it.get("key_takeaway") or "").strip(),
                "listening_trap": str(it.get("listening_trap") or "").strip(),
                "time_label": tl,
                "start_ms": ms,
            })

    glossary_clean = []
    for it in res.get("bilingual_glossary") or []:
        if not isinstance(it, dict) or not it.get("term"):
            continue
        tl, ms = _normalize_tl(it.get("time_label"))
        glossary_clean.append({
            "term": str(it.get("term") or "").strip(),
            "phonetic": str(it.get("phonetic") or "").strip(),
            "lang_note": str(it.get("lang_note") or "").strip(),
            "meaning": str(it.get("meaning") or "").strip(),
            "collocation": str(it.get("collocation") or "").strip(),
            "context_sentence": str(it.get("context_sentence") or "").strip(),
            "time_label": tl,
            "start_ms": ms,
        })

    assigns_clean = []
    for it in res.get("assignments_and_deadlines") or []:
        if not isinstance(it, dict) or not it.get("task"):
            continue
        tl, ms = _normalize_tl(it.get("time_label"))
        assigns_clean.append({
            "task": str(it.get("task") or "").strip(),
            "deadline": str(it.get("deadline") or "").strip(),
            "time_label": tl,
            "start_ms": ms,
        })

    chapters_clean = []
    for it in res.get("study_chapters") or []:
        if not isinstance(it, dict) or not it.get("title"):
            continue
        tl, ms = _normalize_tl(it.get("time_label"))
        chapters_clean.append({
            "start_ms": ms,
            "time_label": tl,
            "title": str(it.get("title") or "").strip(),
            "summary": str(it.get("summary") or "").strip(),
        })

    return {
        "schema": "daytrace.study_notes.v2",
        "subject_name": final_subj,
        "subject_template": template_key,
        "synthesis_mode": synthesis_mode,
        "lecture_title": str(res.get("lecture_title") or fallback_title).strip(),
        "one_line_takeaway": str(res.get("one_line_takeaway") or "").strip(),
        "exam_signals": signals_clean,
        "formulas_and_theorems": formulas_clean,
        "worked_examples": examples_clean,
        "language_passages": passages_clean,
        "bilingual_glossary": glossary_clean,
        "assignments_and_deadlines": assigns_clean,
        "study_chapters": chapters_clean,
        "updated_at": now_iso(),
    }


def run_session_study_postprocess(
    db: Database,
    session_id: str,
    cfg: Dict[str, Any],
    subject_override: str = "",
    template_override: str = "",
    target_track: Optional[str] = None,
    dual_pass: bool = True,
) -> Dict[str, Any]:
    """
    Run Dual-Pass Parallel Extraction + Referee Compare-and-Merge Synthesis to generate
    a subject-normalized `StudyNotes` version, preserving all prior versions in `study_versions_json`.
    """
    sess = db.get_session_detail(session_id)
    if not sess:
        raise ValueError(f"找不到录音批次: {session_id}")

    segments = sess.get("segments") or []
    ctx_cfg = cfg.get("context_plugins") or {}
    llm_cfg = cfg.get("llm") or {}

    matched_course = sess.get("matched_course") or match_course_from_schedule(
        sess["record_date"], sess["start_wall_time"], sess["end_wall_time"], ctx_cfg
    )
    existing_subj = (subject_override or sess.get("subject_name") or "").strip()
    fallback_subj = existing_subj or infer_fallback_subject(
        matched_course, sess.get("title") or "", sess.get("domain_context") or ""
    )
    template_key = (
        template_override.strip()
        if template_override.strip() in SUBJECT_TEMPLATES
        else (
            sess.get("subject_template")
            if (sess.get("subject_template") in SUBJECT_TEMPLATES and not subject_override)
            else infer_subject_template(fallback_subj, sess.get("title") or "", sess.get("domain_context") or "")
        )
    )

    compact_tx = _build_timestamped_lecture_transcript(segments, max_chars=28000)
    total_end_ms = max((int(s["end_ms"]) for s in segments), default=int(sess.get("duration_ms") or 0))
    tpl_rules = _template_specific_instructions(template_key)
    schema_guide = _schema_json_guide()

    study_notes: Optional[Dict[str, Any]] = None
    if compact_tx and (llm_cfg.get("api_key") or "").strip():
        subj_directive = (
            f"所属科目已锁定为：「{existing_subj}」，`subject_name` 字段直接填 `{existing_subj}`。"
            if existing_subj
            else f"请归类标准科目名称（如 `线性代数`、`大学英语四级`、`工程力学`、`机械制图`，参考：{matched_course or fallback_subj}）。"
        )
        base_header = (
            f"【科目要求】{subj_directive}\n"
            f"【学科规范类型】{SUBJECT_TEMPLATES[template_key]['label']}\n"
            f"【原录音标题】{sess.get('title') or ''}\n"
            f"【学科术语线索】{sess.get('domain_context') or '无'}\n\n"
            f"{tpl_rules}\n"
            "【通用硬规矩】所有 `time_label` 必须取自下方转写原文真实出现的 `[HH:MM:SS]` 时间戳，严禁编造。\n"
        )

        prompt_a = (
            "你正在执行课堂讲义双路提炼的【第一路：考点严审与防丢分扫描视角】。\n"
            "请从头到尾地毯式扫描课堂前中后段（尤其注意后半堂容易被忽略的细节），重点确保不漏掉任何一个考点、边界条件、易错陷阱、高频生词与随堂作业。\n\n"
            f"{base_header}\n请严格输出如下 JSON 格式：\n{schema_guide}\n\n【课堂转写全文】\n{compact_tx}"
        )
        prompt_b = (
            "你正在执行课堂讲义双路提炼的【第二路：结构化拆解与实战好懂视角】。\n"
            "请站在学生考前高效复习的角度，把抽象内容拆解得最清晰直白（数理课把公式适用前提与例题步骤拆透，外语课把语篇逻辑、地道搭配与同义替换讲透）。\n\n"
            f"{base_header}\n请严格输出如下 JSON 格式：\n{schema_guide}\n\n【课堂转写全文】\n{compact_tx}"
        )

        try:
            if dual_pass:
                def _run_draft(args: tuple[str, float]) -> Optional[Dict[str, Any]]:
                    p_txt, temp = args
                    try:
                        return _call_llm_json(p_txt, llm_cfg, timeout_s=115.0, temperature_override=temp)
                    except Exception as e:
                        print(f"[study_hub] Draft warning: {e}", file=sys.stderr)
                        return None

                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    draft_a, draft_b = list(pool.map(_run_draft, [(prompt_a, 0.12), (prompt_b, 0.36)]))

                if draft_a and draft_b:
                    merge_prompt = (
                        "你是课堂讲义总审校官。下面是由两位助教针对同一堂课独立提炼出的【初稿 A（严审防漏版）】与【初稿 B（清晰拆解版）】。\n"
                        "请将两份初稿逐项比对、去重互补、择优融合，输出一份质量最高的最终定稿：\n"
                        "1. **查漏补缺与精选去重**：合并 A 与 B 各自抓到的有效考点、公式/语篇、高频词汇与作业，去掉近义重复项（必考防坑精选 8–12 条，公式定理最多 12 条，例题或语篇拆解精选 4–6 处，核心词汇短语精选 12–18 个，章节 5–8 个），绝不机械堆砌。\n"
                        "2. **精度与转义校验**：核对时间戳合理性；数理/工科文字中的行内数学符号确保全部用 `$...$` 包裹；外语课确保 `formulas_and_theorems` 与 `worked_examples` 为空数组 `[]`；JSON 字符串内部若引用词语一律用中文书名号或单引号（避免未转义英文双引号破坏 JSON）。\n\n"
                        f"{tpl_rules}\n"
                        f"严格输出如下 JSON 格式：\n{schema_guide}\n\n"
                        f"【初稿 A】\n{json.dumps(draft_a, ensure_ascii=False)}\n\n"
                        f"【初稿 B】\n{json.dumps(draft_b, ensure_ascii=False)}"
                    )
                    merged = None
                    try:
                        merged = _call_llm_json(merge_prompt, llm_cfg, timeout_s=115.0, temperature_override=0.15)
                    except Exception as e:
                        print(f"[study_hub] Merge warning (falling back to best draft): {e}", file=sys.stderr)
                    chosen_raw = merged or draft_a or draft_b
                    synth_label = "双路并行提炼 · 比对融合终稿" if merged else "双路提炼 · 择优定稿"
                else:
                    chosen_raw = draft_a or draft_b
                    synth_label = "单路提炼定稿"
            else:
                chosen_raw = _call_llm_json(prompt_a, llm_cfg, timeout_s=115.0)
                synth_label = "快速单路提炼"

            if chosen_raw:
                final_subj = existing_subj or str(chosen_raw.get("subject_name") or fallback_subj).strip() or fallback_subj
                study_notes = _sanitize_and_enforce_template(
                    chosen_raw,
                    template_key=template_key,
                    final_subj=final_subj,
                    fallback_title=sess.get("title") or "",
                    synthesis_mode=synth_label,
                )
        except Exception as exc:
            print(f"[study_hub] LLM study extraction warning for {session_id}: {exc}", file=sys.stderr)
            study_notes = None

    if study_notes is None:
        preview_txt = " ".join((s.get("text") or "") for s in segments[:6])[:140]
        study_notes = {
            "schema": "daytrace.study_notes.v2",
            "subject_name": fallback_subj,
            "subject_template": template_key,
            "synthesis_mode": "离线基础归档",
            "lecture_title": sess.get("title") or f"{fallback_subj} 课堂记录",
            "one_line_takeaway": f"已完成本地离线课堂分轨（共 {len(segments)} 句，时长 {_fmt_rel_hms(total_end_ms)}）。配置大模型 API 后点击重提即可生成双路比对精炼讲义。",
            "exam_signals": [],
            "formulas_and_theorems": [],
            "worked_examples": [],
            "language_passages": [],
            "bilingual_glossary": [],
            "assignments_and_deadlines": [],
            "study_chapters": [
                {
                    "start_ms": int(segments[0]["start_ms"]) if segments else 0,
                    "time_label": _fmt_rel_hms(int(segments[0]["start_ms"]) if segments else 0),
                    "title": "课堂开场记录",
                    "summary": preview_txt,
                }
            ]
            if segments
            else [],
            "updated_at": now_iso(),
        }

    # Append as a new non-destructive version (`V1`, `V2`, `V3`...)!
    existing_versions: List[Dict[str, Any]] = list(sess.get("study_versions") or [])
    next_ver_no = (max((int(v.get("version_no") or 0) for v in existing_versions), default=0)) + 1
    tpl_short = {
        "bilingual_stem": "外教理工版",
        "math_physics": "数理版",
        "language": "外语版",
        "engineering": "工科版",
        "theory_general": "速背版",
    }.get(template_key, "标准版")
    study_notes["version_no"] = next_ver_no
    study_notes["version_label"] = f"V{next_ver_no} · {tpl_short}"
    existing_versions.append(study_notes)

    final_subject = study_notes["subject_name"]
    cur_track = (sess.get("analysis_track") or "general").strip()
    if target_track in ("study", "both", "general"):
        new_track = target_track
    else:
        new_track = "study" if cur_track == "study" else "both"

    cur_title = sess.get("title") or ""
    lec_title = study_notes.get("lecture_title") or ""
    m_slot = re.match(r"^(第\s*\d+\s*讲[^·：:]*?)\s*[·：:]\s*待提炼$", cur_title.strip())
    if m_slot and lec_title:
        clean_lt = re.sub(r"^第\s*\d+\s*讲\s*[·：:\-]?\s*", "", lec_title).strip()
        new_title = f"{m_slot.group(1)}：{clean_lt}" if clean_lt else lec_title
    else:
        is_generic_title = bool(
            lec_title
            and (
                "随身录音" in cur_title
                or "课堂实录" in cur_title
                or "record_audio" in cur_title.lower()
                or "自动收件箱" in cur_title
                or re.match(r"^\d{6,}", cur_title)
            )
        )
        new_title = lec_title if is_generic_title else cur_title

    ts = now_iso()
    with db.connect() as conn:
        conn.execute(
            "UPDATE sessions SET title=?, subject_name=?, subject_template=?, analysis_track=?, matched_course=?, "
            "study_notes_json=?, study_versions_json=?, active_study_version=?, updated_at=? WHERE id=?",
            (
                new_title,
                final_subject,
                template_key,
                new_track,
                matched_course or "",
                json.dumps(study_notes, ensure_ascii=False),
                json.dumps(existing_versions, ensure_ascii=False),
                next_ver_no,
                ts,
                session_id,
            ),
        )
        if cur_track != new_track:
            conn.execute("DELETE FROM daily_reports WHERE record_date = ?", (sess["record_date"],))

    return study_notes


def switch_session_study_version(db: Database, session_id: str, version_no: int) -> Dict[str, Any]:
    """Switch active study handout version (`V1` <-> `V2`...) without losing any version."""
    sess = db.get_session_detail(session_id)
    if not sess:
        raise ValueError("找不到该批次")
    versions: List[Dict[str, Any]] = sess.get("study_versions") or []
    target = next((v for v in versions if int(v.get("version_no") or 0) == int(version_no)), None)
    if not target:
        raise ValueError(f"找不到版本 V{version_no}")
    subj = target.get("subject_name") or sess.get("subject_name") or ""
    tpl = target.get("subject_template") or sess.get("subject_template") or ""
    with db.connect() as conn:
        conn.execute(
            "UPDATE sessions SET active_study_version=?, study_notes_json=?, subject_name=?, subject_template=?, updated_at=? WHERE id=?",
            (
                int(version_no),
                json.dumps(target, ensure_ascii=False),
                subj,
                tpl,
                now_iso(),
                session_id,
            ),
        )
    out = db.get_session_detail(session_id)
    assert out is not None
    return out


def build_study_hub_overview(db: Database, subject_filter: str = "") -> Dict[str, Any]:
    """Build cross-day Subject Archive, Vocabulary Book count, and Exam-Pass Hub."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, title, record_date, start_wall_time, end_wall_time, duration_ms, speech_duration_ms, "
            "mode, asr_engine, analysis_track, subject_name, subject_template, active_study_version, "
            "matched_course, domain_context, study_notes_json, study_versions_json, "
            "created_at, updated_at "
            "FROM sessions ORDER BY record_date DESC, start_wall_time DESC, created_at DESC"
        ).fetchall()

    subjects_map: Dict[str, Dict[str, Any]] = {}
    lectures: List[Dict[str, Any]] = []
    assignments: List[Dict[str, Any]] = []
    exam_signals: List[Dict[str, Any]] = []
    formulas: List[Dict[str, Any]] = []
    glossary: List[Dict[str, Any]] = []
    untracked_sessions: List[Dict[str, Any]] = []

    for r in rows:
        track = (r["analysis_track"] or "general").strip()
        if track not in ("study", "both"):
            untracked_sessions.append({
                "id": r["id"],
                "title": r["title"],
                "record_date": r["record_date"],
                "duration_ms": r["duration_ms"],
                "speech_duration_ms": r["speech_duration_ms"],
                "matched_course": r["matched_course"] or "",
            })
            continue

        raw_versions = json.loads(r["study_versions_json"] or "[]")
        notes = json.loads(r["study_notes_json"] or "{}")
        active_ver = int(r["active_study_version"] or 1)
        if raw_versions:
            picked = next((v for v in raw_versions if int(v.get("version_no") or 0) == active_ver), None)
            if picked:
                notes = picked

        subj = (
            (r["subject_name"] or "").strip()
            or (notes.get("subject_name") or "").strip()
            or infer_fallback_subject(r["matched_course"] or "", r["title"] or "", r["domain_context"] or "")
        )
        tpl = (
            (notes.get("subject_template") or "").strip()
            or (r["subject_template"] or "").strip()
            or infer_subject_template(subj, r["title"] or "", r["domain_context"] or "")
        )

        sigs = notes.get("exam_signals") or []
        fms = (notes.get("formulas_and_theorems") or []) if tpl not in ("language", "theory_general") else []
        exs = (notes.get("worked_examples") or []) if tpl not in ("language", "theory_general") else []
        psgs = notes.get("language_passages") or []
        asgs = notes.get("assignments_and_deadlines") or []
        gls = notes.get("bilingual_glossary") or []
        chs = notes.get("study_chapters") or []
        ver_cnt = max(len(raw_versions), 1 if notes.get("schema") else 0)

        sb = subjects_map.setdefault(
            subj,
            {
                "subject_name": subj,
                "subject_template": tpl,
                "session_count": 0,
                "total_duration_ms": 0,
                "speech_duration_ms": 0,
                "exam_signal_count": 0,
                "formula_count": 0,
                "example_count": 0,
                "passage_count": 0,
                "assignment_count": 0,
                "vocab_count": 0,
                "latest_date": r["record_date"],
            },
        )
        sb["session_count"] += 1
        sb["total_duration_ms"] += int(r["duration_ms"] or 0)
        sb["speech_duration_ms"] += int(r["speech_duration_ms"] or 0)
        sb["exam_signal_count"] += len(sigs)
        sb["formula_count"] += len(fms)
        sb["example_count"] += len(exs)
        sb["passage_count"] += len(psgs)
        sb["assignment_count"] += len(asgs)
        sb["vocab_count"] += len(gls)
        if r["record_date"] > sb["latest_date"]:
            sb["latest_date"] = r["record_date"]

        if subject_filter and subj != subject_filter:
            continue

        lectures.append({
            "id": r["id"],
            "title": r["title"],
            "lecture_title": notes.get("lecture_title") or r["title"],
            "subject_name": subj,
            "subject_template": tpl,
            "version_count": ver_cnt,
            "active_version": active_ver,
            "record_date": r["record_date"],
            "start_wall_time": r["start_wall_time"],
            "end_wall_time": r["end_wall_time"],
            "duration_ms": int(r["duration_ms"] or 0),
            "speech_duration_ms": int(r["speech_duration_ms"] or 0),
            "asr_engine": r["asr_engine"],
            "analysis_track": track,
            "one_line_takeaway": notes.get("one_line_takeaway") or "",
            "exam_signal_count": len(sigs),
            "formula_count": len(fms),
            "example_count": len(exs),
            "passage_count": len(psgs),
            "assignment_count": len(asgs),
            "vocab_count": len(gls),
            "chapter_count": len(chs),
            "has_study_notes": bool(notes.get("schema")),
        })

        for idx, a in enumerate(asgs):
            assignments.append({
                "id": f"{r['id']}_asg_{idx}",
                "session_id": r["id"],
                "session_title": r["title"],
                "subject_name": subj,
                "record_date": r["record_date"],
                "task": a.get("task") or "",
                "deadline": a.get("deadline") or "",
                "time_label": a.get("time_label") or "00:00:00",
                "start_ms": int(a.get("start_ms") or 0),
            })

        for idx, s in enumerate(sigs):
            exam_signals.append({
                "id": f"{r['id']}_sig_{idx}",
                "session_id": r["id"],
                "session_title": r["title"],
                "subject_name": subj,
                "record_date": r["record_date"],
                "point": s.get("point") or "",
                "importance": s.get("importance") or "高频",
                "pitfall": s.get("pitfall") or "",
                "source_ref": s.get("source_ref") or "",
                "time_label": s.get("time_label") or "00:00:00",
                "start_ms": int(s.get("start_ms") or 0),
            })

        for idx, f in enumerate(fms):
            formulas.append({
                "id": f"{r['id']}_fm_{idx}",
                "session_id": r["id"],
                "session_title": r["title"],
                "subject_name": subj,
                "record_date": r["record_date"],
                "name": f.get("name") or "",
                "latex": f.get("latex") or "",
                "condition": f.get("condition") or "",
                "usage": f.get("usage") or "",
                "source_ref": f.get("source_ref") or "",
                "time_label": f.get("time_label") or "00:00:00",
                "start_ms": int(f.get("start_ms") or 0),
            })

        for idx, g in enumerate(gls):
            glossary.append({
                "id": f"{r['id']}_gl_{idx}",
                "session_id": r["id"],
                "session_title": r["title"],
                "subject_name": subj,
                "record_date": r["record_date"],
                "term": g.get("term") or "",
                "phonetic": g.get("phonetic") or "",
                "lang_note": g.get("lang_note") or "",
                "meaning": g.get("meaning") or "",
                "collocation": g.get("collocation") or "",
                "context_sentence": g.get("context_sentence") or "",
                "time_label": g.get("time_label") or "00:00:00",
                "start_ms": int(g.get("start_ms") or 0),
            })

    all_resources = db.list_subject_resources()
    all_plans = db.list_lesson_plans(subject_filter=subject_filter)

    # Ensure any subject that already has bound resources or lesson plans also appears on the shelf
    for r_subj in all_resources.keys():
        subjects_map.setdefault(
            r_subj,
            {
                "subject_name": r_subj,
                "subject_template": infer_subject_template(r_subj),
                "session_count": 0,
                "total_duration_ms": 0,
                "speech_duration_ms": 0,
                "exam_signal_count": 0,
                "formula_count": 0,
                "example_count": 0,
                "passage_count": 0,
                "assignment_count": 0,
                "vocab_count": 0,
                "latest_date": "",
            },
        )

    all_plans_unfiltered = db.list_lesson_plans() if subject_filter else all_plans
    for sb in subjects_map.values():
        sname = sb["subject_name"]
        res_cfg = all_resources.get(sname)
        sb["resource_file_count"] = len((res_cfg or {}).get("indexed_files") or [])
        sb["has_review_plan"] = any(p["subject_name"] == sname and p["plan_type"] == "review" for p in all_plans_unfiltered)
        sb["has_preview_plan"] = any(p["subject_name"] == sname and p["plan_type"] == "preview" for p in all_plans_unfiltered)

    subjects_list = sorted(
        subjects_map.values(),
        key=lambda x: (x["latest_date"], x["session_count"]),
        reverse=True,
    )

    cram_sheets: Dict[str, Any] = {}
    for sb in subjects_list:
        cs = db.get_cram_sheet(sb["subject_name"])
        if cs:
            cram_sheets[sb["subject_name"]] = cs

    return {
        "schema": "daytrace.study_hub.v3",
        "active_subject": subject_filter,
        "templates": list(SUBJECT_TEMPLATES.values()),
        "subjects": subjects_list,
        "lectures": lectures,
        "assignments": assignments,
        "exam_signals": exam_signals,
        "formulas": formulas,
        "glossary": glossary,
        "cram_sheets": cram_sheets,
        "subject_resources": all_resources,
        "lesson_plans": all_plans,
        "vocab_book": db.list_vocab_items(),
        "untracked_sessions": untracked_sessions,
    }


def export_study_markdown(
    db: Database,
    data_dir: Path,
    subject_name: str = "",
    session_id: str = "",
) -> Dict[str, str]:
    """Export subject-normalized Markdown handout (or Vocabulary Book if `subject_name == '__vocab__'`)."""
    if subject_name == "__vocab__":
        items = db.list_vocab_items()
        lines = [
            "---",
            'title: "DayTrace 个人生词与高频词组本"',
            "tags: [daytrace, vocab_book]",
            "---",
            "",
            f"# 个人课堂生词与词组本（共 {len(items)} 条）",
            "",
            "| 状态 | 词汇 / 短语 | 词性/标签 | 中文释义 | 搭配与同义辨析 | 课堂出处 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        state_lbl = {0: "待记", 1: "巩固中", 2: "已掌握"}
        for it in items:
            tag = " · ".join(x for x in (it.get("phonetic"), it.get("lang_note")) if x)
            src = f"{it.get('subject_name') or ''} {it.get('record_date') or ''} `{it.get('time_label') or ''}`".strip()
            lines.append(
                f"| {state_lbl.get(int(it.get('mastery') or 0), '待记')} | **{it['term']}** | {tag} | {it['meaning']} | {it.get('collocation') or ''} | {src} |"
            )
        md = "\n".join(lines) + "\n"
        out_path = data_dir / "exports" / "DayTrace_个人单词本.md"
        out_path.write_text(md, encoding="utf-8")
        return {"path": str(out_path), "markdown": md}

    if session_id:
        sess = db.get_session_detail(session_id)
        if not sess:
            raise ValueError("找不到该课堂批次")
        notes = sess.get("study_notes") or {}
        subj = sess.get("subject_name") or notes.get("subject_name") or "课程讲义"
        tpl = notes.get("subject_template") or infer_subject_template(subj, sess["title"])
        title = notes.get("lecture_title") or sess["title"]
        ver_lbl = notes.get("version_label") or f"V{sess.get('active_study_version') or 1}"
        lines = [
            "---",
            f'title: "{title}"',
            f'subject: "{subj}"',
            f'version: "{ver_lbl}"',
            f"date: {sess['record_date']}",
            "tags: [daytrace, study_notes]",
            "---",
            "",
            f"# [{subj}] {title}（{ver_lbl}）",
            "",
            f"- **上课时间**：{sess['record_date']}（{sess['start_wall_time']} – {sess['end_wall_time']}）",
            f"- **提炼方式**：{notes.get('synthesis_mode') or '双路比对精炼'}",
            f"- **一句话通关结论**：{notes.get('one_line_takeaway') or '无'}",
            "",
        ]
        if notes.get("exam_signals"):
            sec_hdr = "听辨 / 阅读 / 翻译得分技巧与防坑" if tpl == "language" else "敲黑板考点与扣分大坑"
            lines.extend([f"## {sec_hdr}", ""])
            for s in notes["exam_signals"]:
                ref_tag = f" `[{s['source_ref']}]`" if s.get("source_ref") else ""
                lines.append(f"- **【{s.get('importance', '高频')}】`{s.get('time_label', '')}`**{ref_tag} {s.get('point', '')}")
                if s.get("pitfall"):
                    lines.append(f"  - 防坑提醒：{s['pitfall']}")
            lines.append("")
        if tpl not in ("language", "theory_general") and notes.get("formulas_and_theorems"):
            lines.extend(["## 核心公式与定理适用前提", ""])
            for f in notes["formulas_and_theorems"]:
                ref_tag = f" · `{f['source_ref']}`" if f.get("source_ref") else ""
                lines.append(f"### {f.get('name', '公式')}（`{f.get('time_label', '')}`{ref_tag}）")
                if f.get("latex"):
                    lines.extend(["$$", f["latex"], "$$"])
                if f.get("condition"):
                    lines.append(f"- **适用前提**：{f['condition']}")
                if f.get("usage"):
                    lines.append(f"- **解题套路**：{f['usage']}")
                lines.append("")
        if tpl not in ("language", "theory_general") and notes.get("worked_examples"):
            ex_hdr = "工程作图与实操分步流程" if tpl == "engineering" else "课堂例题分步解法"
            lines.extend([f"## {ex_hdr}", ""])
            for idx, ex in enumerate(notes["worked_examples"], 1):
                ref_tag = f" · `{ex['source_ref']}`" if ex.get("source_ref") else ""
                lines.append(f"### 例 {idx}：{ex.get('problem', '')}（`{ex.get('time_label', '')}`{ref_tag}）")
                for st in ex.get("steps") or []:
                    lines.append(f"- {st}")
                if ex.get("key_trap"):
                    lines.append(f"- **易错步**：{ex['key_trap']}")
                lines.append("")
        if notes.get("language_passages"):
            p_hdr = "精听语篇与材料拆解" if tpl == "language" else "核心概念模块归纳"
            lines.extend([f"## {p_hdr}", ""])
            for idx, p in enumerate(notes["language_passages"], 1):
                lines.append(f"### {idx}. {p.get('topic', '')}（`{p.get('time_label', '')}`）")
                if p.get("key_takeaway"):
                    lines.append(f"- **核心要点**：{p['key_takeaway']}")
                if p.get("listening_trap"):
                    lines.append(f"- **易漏/辨析**：{p['listening_trap']}")
                lines.append("")
        if notes.get("bilingual_glossary"):
            lines.extend(["## 核心词汇与地道短语精讲", ""])
            lines.append("| 词汇 / 短语 | 词性/标签 | 中文释义 | 搭配与同义辨析 | 时间锚点 |")
            lines.append("| --- | --- | --- | --- | --- |")
            for g in notes["bilingual_glossary"]:
                tag = " ".join(x for x in (g.get("phonetic"), g.get("lang_note")) if x)
                lines.append(
                    f"| **{g.get('term', '')}** | {tag} | {g.get('meaning', '')} | {g.get('collocation', '')} | `{g.get('time_label', '')}` |"
                )
            lines.append("")
        if notes.get("assignments_and_deadlines"):
            lines.extend(["## 课后作业与考核提醒", ""])
            for a in notes["assignments_and_deadlines"]:
                lines.append(f"- [ ] {a.get('task', '')}（节点：{a.get('deadline') or '近期'}，`{a.get('time_label', '')}`）")
            lines.append("")
        md = "\n".join(lines) + "\n"
        slug = re.sub(r'[\\/:*?"<>|\s]+', "_", f"{subj}_{title}")[:56]
        out_path = data_dir / "exports" / f"{sess['record_date']}_学习讲义_{slug}.md"
        out_path.write_text(md, encoding="utf-8")
        return {"path": str(out_path), "markdown": md}

    hub = build_study_hub_overview(db, subject_filter=subject_name)
    label = subject_name or "全部科目"
    lines = [
        "---",
        f'title: "{label} 保过实战复习总讲义"',
        "tags: [daytrace, study_hub]",
        "---",
        "",
        f"# {label} · 期末保过实战总讲义",
        "",
    ]
    if hub["assignments"]:
        lines.extend(["## 待办作业与考核提醒", ""])
        for a in hub["assignments"]:
            lines.append(
                f"- [ ] **[{a['subject_name']} · {a['record_date']}]** {a['task']}（{a['deadline'] or '近期'}，`{a['time_label']}`）"
            )
        lines.append("")
    if hub["exam_signals"]:
        lines.extend(["## 历次课堂必考信号与扣分大坑", ""])
        for s in hub["exam_signals"]:
            lines.append(
                f"- **【{s['importance']} · {s['subject_name']}】** {s['point']}（{s['record_date']} `{s['time_label']}`）"
            )
            if s.get("pitfall"):
                lines.append(f"  - 防坑：{s['pitfall']}")
        lines.append("")
    if hub["formulas"]:
        lines.extend(["## 核心公式与定理速查", ""])
        for f in hub["formulas"]:
            lines.append(f"### [{f['subject_name']}] {f['name']}（{f['record_date']} `{f['time_label']}`）")
            if f.get("latex"):
                lines.extend(["$$", f["latex"], "$$"])
            if f.get("condition"):
                lines.append(f"- **适用前提**：{f['condition']}")
            if f.get("usage"):
                lines.append(f"- **解题套路**：{f['usage']}")
            lines.append("")
    if hub["glossary"]:
        lines.extend(["## 外语与专业高频词汇汇总", ""])
        lines.append("| 科目 | 词汇 / 短语 | 中文释义 | 搭配与辨析 | 出处时间 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for g in hub["glossary"]:
            lines.append(
                f"| {g['subject_name']} | **{g['term']}** | {g['meaning']} | {g.get('collocation', '')} | {g['record_date']} `{g['time_label']}` |"
            )
        lines.append("")
    md = "\n".join(lines) + "\n"
    slug = re.sub(r'[\\/:*?"<>|\s]+', "_", label)[:48]
    out_path = data_dir / "exports" / f"学习模块汇总_{slug}.md"
    out_path.write_text(md, encoding="utf-8")
    return {"path": str(out_path), "markdown": md}


# ---------- Courseware Term Pre-Warmup, Board/PDF Media Timeline Sync & Pre-Exam Cram Synthesizer ----------
def extract_courseware_terms(
    file_bytes: bytes,
    filename: str,
    subject_name: str,
    db: Database,
    llm_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    """Extract domain terminology & bilingual glossary from an uploaded PDF / TXT / MD courseware file to warm up ASR & Vocab."""
    ext = Path(filename).suffix.lower()
    raw_text = ""
    if ext == ".pdf":
        import fitz

        doc = fitz.open(stream=file_bytes, filetype="pdf")
        try:
            pages_txt = [doc[i].get_text("text") for i in range(min(len(doc), 35))]
            raw_text = "\n".join(pages_txt)
        finally:
            doc.close()
    else:
        raw_text = file_bytes.decode("utf-8", errors="replace")

    raw_text = re.sub(r"\s+", " ", raw_text).strip()
    if len(raw_text) < 10:
        raise ValueError("课件未提取到有效文字（若是纯图片扫描版，请直接在单场讲义中拖入板书/课件配图）")

    extracted_terms: List[Dict[str, str]] = []
    if llm_cfg.get("api_key"):
        prompt = (
            f"下面是一份《{subject_name or '专业课'}》的课件或讲义文本摘录。\n"
            "请从中提取 10~20 个上课时语音识别最容易听错的**核心专业术语、外教英/法学科词汇或固定缩写**：\n"
            "- 中文专业词：给出 `term`（标准写法）与 `phonetic_hint`（常见同音误写词，用 `|` 分隔，无则留空）\n"
            "- 外文专业词：给出 `term`（原词）、`meaning`（中文专业译名）、`collocation`（公式符号或常见搭配）\n"
            '严格输出 JSON: {"terms": [{"term": "术语或外文词", "is_foreign": true, "meaning": "中文释义", "collocation": "符号或搭配", "wrong_variants": "常见误听同音词"}]}\n\n'
            f"【课件文本摘录】\n{raw_text[:12000]}"
        )
        res = _call_llm_json(prompt, llm_cfg, timeout_s=60.0, temperature_override=0.15)
        if res and isinstance(res.get("terms"), list):
            extracted_terms = [t for t in res["terms"] if isinstance(t, dict) and t.get("term")]

    if not extracted_terms:
        # Deterministic fallback: extract capitalized English/French technical phrases >= 4 chars
        cands = list(dict.fromkeys(re.findall(r"\b[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-]{4,24}\b", raw_text)))[:16]
        extracted_terms = [{"term": w, "is_foreign": True, "meaning": f"{subject_name} 课件高频词", "collocation": "", "wrong_variants": ""} for w in cands]

    added_hotwords = 0
    added_vocab = 0
    for item in extracted_terms:
        term = str(item.get("term") or "").strip()
        if not term:
            continue
        wrongs = str(item.get("wrong_variants") or "").strip()
        rule_line = f"{term} | {wrongs}" if wrongs else term
        db.upsert_hotword_rule(rule_line, f"{subject_name or '课件'}预热词")
        added_hotwords += 1
        if item.get("is_foreign") and item.get("meaning"):
            db.upsert_vocab_item({
                "term": term,
                "phonetic": "课件预热",
                "lang_note": subject_name or "外教专业词",
                "meaning": str(item.get("meaning") or ""),
                "collocation": str(item.get("collocation") or ""),
                "subject_name": subject_name or "专业课程",
            })
            added_vocab += 1

    return {
        "filename": filename,
        "added_hotwords": added_hotwords,
        "added_vocab": added_vocab,
        "terms": extracted_terms[:20],
        "hotword_rules": db.list_hotword_rules(),
        "vocab_items": db.list_vocab_items(),
    }


def _extract_image_exif_dt(file_bytes: bytes) -> Optional[str]:
    try:
        import io
        from PIL import Image

        with Image.open(io.BytesIO(file_bytes)) as img:
            exif = img.getexif()
            if exif:
                # 36867 = DateTimeOriginal, 306 = DateTime
                raw_dt = exif.get(36867) or exif.get(306)
                if raw_dt and isinstance(raw_dt, str):
                    # Standard EXIF format: "YYYY:MM:DD HH:MM:SS"
                    parts = raw_dt.strip().split(" ")
                    if len(parts) == 2:
                        d_part = parts[0].replace(":", "-")
                        return f"{d_part}T{parts[1]}"
    except Exception:
        pass
    return None


def ingest_session_board_media(
    db: Database,
    data_dir: Path,
    session_id: str,
    uploaded_items: List[Tuple[str, bytes, Optional[int]]],
    manual_offset_ms: Optional[int] = None,
    caption_hint: str = "",
) -> List[Dict[str, Any]]:
    """
    Attach classroom blackboard photos (`.jpg/.png/.webp` via EXIF timestamp alignment)
    or courseware PDF slides (`.pdf` rendered via PyMuPDF `fitz` + matched to transcript timestamps)
    onto a session's timeline!
    `uploaded_items`: list of `(filename, raw_bytes, client_last_modified_ms)`.
    """
    import datetime as dt

    sess = db.get_session_detail(session_id)
    if not sess:
        raise ValueError("找不到该课堂批次")

    sess_dir = data_dir / "sessions" / session_id
    media_dir = sess_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    duration_ms = max(int(sess.get("duration_ms") or 0), 1000)
    segs = sess.get("segments") or []

    sess_start_dt: Optional[dt.datetime] = None
    try:
        if sess.get("record_date") and sess.get("start_wall_time"):
            wt = sess["start_wall_time"]
            if len(wt) == 5:
                wt += ":00"
            sess_start_dt = dt.datetime.fromisoformat(f"{sess['record_date']}T{wt}")
    except Exception:
        sess_start_dt = None

    created: List[Dict[str, Any]] = []
    stamp = int(dt.datetime.now().timestamp() * 1000) % 100000

    for idx, (fname, fbytes, last_mod_ms) in enumerate(uploaded_items):
        ext = Path(fname).suffix.lower()
        if ext == ".pdf":
            import fitz

            doc = fitz.open(stream=fbytes, filetype="pdf")
            try:
                total_pages = min(len(doc), 16)
                for p_idx in range(total_pages):
                    page = doc[p_idx]
                    p_txt = re.sub(r"\s+", " ", page.get_text("text")).strip()
                    pix = page.get_pixmap(dpi=135)
                    rel_name = f"media/slide_{stamp}_p{p_idx + 1}.png"
                    pix.save(str(sess_dir / rel_name))

                    # Match slide text tokens against session transcript segments to find best timestamp!
                    tokens = [t.lower() for t in re.findall(r"[A-Za-zÀ-ÿ]{4,}|[\u4e00-\u9fff]{2,5}", p_txt)[:18]]
                    best_ms = int((p_idx / max(total_pages, 1)) * duration_ms)
                    best_hits = 0
                    if tokens and segs:
                        for sg in segs:
                            hay = (sg.get("text") or "").lower()
                            hits = sum(1 for tok in tokens if tok in hay)
                            if hits > best_hits:
                                best_hits = hits
                                best_ms = int(sg["start_ms"])
                    tl = _fmt_rel_hms(best_ms)
                    short_title = p_txt[:46] + ("…" if len(p_txt) > 46 else "")
                    cap = caption_hint.strip() or f"课件 P{p_idx + 1}" + (f" · {short_title}" if short_title else "")
                    rec = db.add_session_media(
                        session_id=session_id,
                        kind="slide_page",
                        file_rel_path=rel_name,
                        caption=cap,
                        ocr_text=p_txt[:500],
                        offset_ms=best_ms,
                        time_label=tl,
                        page_no=p_idx + 1,
                    )
                    created.append(rec)
            finally:
                doc.close()
        elif ext in (".jpg", ".jpeg", ".png", ".webp"):
            safe_ext = ext if ext != ".jpeg" else ".jpg"
            rel_name = f"media/board_{stamp}_{idx + 1}{safe_ext}"
            (sess_dir / rel_name).write_bytes(fbytes)

            offset_ms = manual_offset_ms if manual_offset_ms is not None else 0
            align_note = "手动锚点"
            if manual_offset_ms is None and sess_start_dt is not None:
                exif_iso = _extract_image_exif_dt(fbytes)
                photo_dt: Optional[dt.datetime] = None
                if exif_iso:
                    try:
                        photo_dt = dt.datetime.fromisoformat(exif_iso)
                        align_note = "EXIF拍摄时刻对齐"
                    except Exception:
                        photo_dt = None
                if photo_dt is None and last_mod_ms:
                    photo_dt = dt.datetime.fromtimestamp(last_mod_ms / 1000.0)
                    align_note = "文件时间对齐"
                if photo_dt is not None:
                    delta_ms = int((photo_dt - sess_start_dt).total_seconds() * 1000)
                    if 0 <= delta_ms <= duration_ms + 300000:
                        offset_ms = min(max(0, delta_ms), duration_ms)
                    else:
                        offset_ms = min(idx * 300000, duration_ms)
                        align_note = "非同日拍摄 · 默认按序挂载"

            tl = _fmt_rel_hms(offset_ms)
            cap = caption_hint.strip() or f"板书实拍 ({align_note})"
            rec = db.add_session_media(
                session_id=session_id,
                kind="board_photo",
                file_rel_path=rel_name,
                caption=cap,
                ocr_text="",
                offset_ms=offset_ms,
                time_label=tl,
                page_no=0,
            )
            created.append(rec)

    return created


def synthesize_subject_cram_sheet(
    db: Database,
    subject_name: str,
    llm_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    """Synthesize all lectures of a single subject into a deduplicated '考前两小时保底突击卷'."""
    subj = subject_name.strip()
    if not subj:
        raise ValueError("请先选择一个具体科目再生成考前浓缩卷")

    hub = build_study_hub_overview(db, subject_filter=subj)
    if not hub["lectures"]:
        raise ValueError(f"科目《{subj}》下暂无课堂讲义")

    subj_meta = next((s for s in hub["subjects"] if s["subject_name"] == subj), None)
    tpl = (subj_meta or {}).get("subject_template") or infer_subject_template(subj)

    bundle = {
        "lecture_count": len(hub["lectures"]),
        "lectures": [{"date": l["record_date"], "title": l["lecture_title"], "takeaway": l["one_line_takeaway"]} for l in hub["lectures"]],
        "exam_signals": hub["exam_signals"][:35],
        "formulas": hub["formulas"][:30],
        "glossary": hub["glossary"][:40],
    }

    sheet_obj: Optional[Dict[str, Any]] = None
    if llm_cfg.get("api_key"):
        prompt = (
            f"你是大学期末保底冲刺教练。下面是《{subj}》课程累计 {len(hub['lectures'])} 讲的考点、公式与高频词汇总。\n"
            "请跨讲次去重、合并同类项、按考频优先级重排，合成一份【考前两小时保底突击卷】：\n"
            "1. `pass_strategy`：3~4 句话点明本门课稳拿及格/高分的抓大放小策略。\n"
            "2. `must_memorize_points`：精选最重要的 6~12 条核心得分点与必避扣分坑（数理公式行内一律用 `$...$` 包裹）。\n"
            "3. `core_formulas`：若为外语/纯理论课返回 `[]`；若为理工课精选最核心的 5~10 条必背公式（`name`, `latex`, `when_to_use`）。\n"
            "4. `top_vocab`：精选最关键的 8~16 个高频词或外教专业术语（纯中文课无外文词则返回 `[]`）。\n"
            "严格输出 JSON:\n"
            "{\n"
            '  "title": "科目考前两小时保底突击卷",\n'
            '  "pass_strategy": "通关策略",\n'
            '  "must_memorize_points": [{"point": "核心必拿分点", "trap": "绝不能踩的扣分坑"}],\n'
            '  "core_formulas": [{"name": "公式名", "latex": "LaTeX源码", "when_to_use": "看到什么题型立刻套用"}],\n'
            '  "top_vocab": [{"term": "词条", "meaning": "释义与搭配"}]\n'
            "}\n\n"
            f"【跨讲次素材包】\n{json.dumps(bundle, ensure_ascii=False)[:18000]}"
        )
        res = _call_llm_json(prompt, llm_cfg, timeout_s=90.0, temperature_override=0.18)
        if res and res.get("pass_strategy"):
            sheet_obj = {
                "subject_name": subj,
                "subject_template": tpl,
                "lecture_count": len(hub["lectures"]),
                "title": str(res.get("title") or f"《{subj}》考前两小时保底突击卷"),
                "pass_strategy": str(res.get("pass_strategy") or ""),
                "must_memorize_points": res.get("must_memorize_points") or [],
                "core_formulas": [] if tpl in ("language", "theory_general") else (res.get("core_formulas") or []),
                "top_vocab": res.get("top_vocab") or [],
            }

    if sheet_obj is None:
        sheet_obj = {
            "subject_name": subj,
            "subject_template": tpl,
            "lecture_count": len(hub["lectures"]),
            "title": f"《{subj}》考前两小时保底突击卷",
            "pass_strategy": f"基于 {len(hub['lectures'])} 讲课堂记录自动归并：优先吃透标【必考】的防坑点与高频题型。",
            "must_memorize_points": [{"point": s["point"], "trap": s["pitfall"]} for s in hub["exam_signals"][:10]],
            "core_formulas": [
                {"name": f["name"], "latex": f["latex"], "when_to_use": f["usage"] or f["condition"]}
                for f in hub["formulas"][:8]
            ]
            if tpl not in ("language", "theory_general")
            else [],
            "top_vocab": [{"term": g["term"], "meaning": f"{g['meaning']} {g.get('collocation', '')}".strip()} for g in hub["glossary"][:12]],
        }

    return db.save_cram_sheet(subj, sheet_obj)


# ---------- External Agent Pending Stub, Subject Reference Folder Indexer & Lesson Plan Exporter ----------
def init_pending_agent_general_notes(db: Database, session_id: str) -> Optional[Dict[str, Any]]:
    """Initialize a clean pending `structured_notes` shell when `skip_llm=True` so DeepSeek is never called."""
    sess = db.get_session_detail(session_id)
    if not sess:
        return None
    existing_gen = sess.get("structured_notes") or {}
    if existing_gen.get("overview"):
        return existing_gen
    segments = sess.get("segments") or []
    total_end_ms = max((int(s["end_ms"]) for s in segments), default=int(sess.get("duration_ms") or 0))
    preview_txt = " ".join((s.get("text") or "") for s in segments[:6])[:160]
    ts = now_iso()
    pending_gen = {
        "auto_title": sess.get("title") or "待精修记录",
        "overview": (
            f"已完成本地 GPU 转写与声纹分轨（共 {len(segments)} 句，时长 {_fmt_rel_hms(total_end_ms)}）。"
            "默认交由外部高阶 Agent（如 Antigravity）结合个人主线与上下文精修纪要、大纲与待办。"
        ),
        "key_takeaways": [],
        "outline_sections": [],
        "todos": [],
        "chapters": [
            {
                "start_ms": int(segments[0]["start_ms"]) if segments else 0,
                "time_label": _fmt_rel_hms(int(segments[0]["start_ms"]) if segments else 0),
                "title": "原声开场锚点",
                "summary": preview_txt,
            }
        ]
        if segments
        else [],
        "updated_at": ts,
    }
    with db.connect() as conn:
        conn.execute(
            "UPDATE sessions SET structured_notes_json=?, updated_at=? WHERE id=?",
            (json.dumps(pending_gen, ensure_ascii=False), ts, session_id),
        )
    return pending_gen


def init_pending_agent_study_notes(
    db: Database,
    session_id: str,
    cfg: Dict[str, Any],
    subject_override: str = "",
    template_override: str = "",
) -> Optional[Dict[str, Any]]:
    """
    When `skip_llm=True` (Default External Agent Takeover mode), initialize a clean pending `study_notes`
    (and `structured_notes` when `analysis_track == 'both'`) shell so newly transcribed classroom recordings
    immediately appear under their subject in `StudyHub` with both tabs ready without invoking DeepSeek.
    """
    sess = db.get_session_detail(session_id)
    if not sess:
        return None
    segments = sess.get("segments") or []
    ctx_cfg = cfg.get("context_plugins") or {}
    matched_course = sess.get("matched_course") or match_course_from_schedule(
        sess["record_date"], sess["start_wall_time"], sess["end_wall_time"], ctx_cfg
    )
    final_subj = (
        subject_override.strip()
        or (sess.get("subject_name") or "").strip()
        or infer_fallback_subject(matched_course, sess.get("title") or "", sess.get("domain_context") or "")
    )
    tpl_key = (
        template_override.strip()
        if template_override.strip() in SUBJECT_TEMPLATES
        else (
            sess.get("subject_template")
            if sess.get("subject_template") in SUBJECT_TEMPLATES
            else infer_subject_template(final_subj, sess.get("title") or "", sess.get("domain_context") or "")
        )
    )
    total_end_ms = max((int(s["end_ms"]) for s in segments), default=int(sess.get("duration_ms") or 0))
    preview_txt = " ".join((s.get("text") or "") for s in segments[:6])[:160]
    ts = now_iso()

    res_cfg = db.get_subject_resource(final_subj)
    ref_cnt = len((res_cfg or {}).get("indexed_files") or [])
    ref_hint = f"（已关联 {ref_cnt} 份本科目外部教材与笔记资料）" if ref_cnt > 0 else ""

    pending_notes = {
        "schema": "daytrace.study_notes.v2",
        "version_no": 1,
        "version_label": "V1 · 待Agent精修",
        "subject_name": final_subj,
        "subject_template": tpl_key,
        "synthesis_mode": "待外部高阶 Agent 精修",
        "lecture_title": sess.get("title") or f"{final_subj} 课堂实录",
        "one_line_takeaway": (
            f"已完成本地 GPU 转写与分轨（共 {len(segments)} 句，时长 {_fmt_rel_hms(total_end_ms)}）{ref_hint}。"
            "默认交由外部高阶 Agent 结合跨日课程脉络与外部教材同时精修「课堂纪要 + 学科讲义」。"
        ),
        "exam_signals": [],
        "formulas_and_theorems": [],
        "worked_examples": [],
        "language_passages": [],
        "bilingual_glossary": [],
        "assignments_and_deadlines": [],
        "study_chapters": [
            {
                "start_ms": int(segments[0]["start_ms"]) if segments else 0,
                "time_label": _fmt_rel_hms(int(segments[0]["start_ms"]) if segments else 0),
                "title": "课堂原声开场锚点",
                "summary": preview_txt,
            }
        ]
        if segments
        else [],
        "updated_at": ts,
    }
    with db.connect() as conn:
        conn.execute(
            "UPDATE sessions SET subject_name=?, subject_template=?, matched_course=?, "
            "study_notes_json=?, study_versions_json=?, active_study_version=1, updated_at=? WHERE id=?",
            (
                final_subj,
                tpl_key,
                matched_course or "",
                json.dumps(pending_notes, ensure_ascii=False),
                json.dumps([pending_notes], ensure_ascii=False),
                ts,
                session_id,
            ),
        )
    if (sess.get("analysis_track") or "general") == "both":
        init_pending_agent_general_notes(db, session_id)
    return pending_notes


SUPPORTED_RESOURCE_EXTS = {
    ".pdf", ".md", ".txt", ".docx", ".pptx", ".png", ".jpg", ".jpeg", ".webp"
}


def _classify_resource_role(filename: str) -> str:
    low = filename.lower()
    if any(k in low for k in ("笔记", "note", "notes", "handwritten", "高分", "讲义手稿")):
        return "notes"
    if any(k in low for k in ("tutorial", "exercise", "problem", "td", "习题", "练习", "题库")):
        return "tutorial"
    if any(k in low for k in ("exam", "midterm", "final", "真题", "试卷", "考题")):
        return "exam"
    if any(k in low for k in ("course", "material", "lecture", "textbook", "课件", "教材", "讲义", "slide")):
        return "textbook"
    return "reference"


_SENSITIVE_DIR_SEGMENTS = {
    ".ssh", ".aws", ".gnupg", ".kube", ".docker", "system32", "windows", "etc", "proc", "sys"
}


def index_subject_resource_folders(
    db: Database,
    subject_name: str,
    folder_paths: List[str],
    notes: str = "",
) -> Dict[str, Any]:
    """
    Scan local courseware / textbook / reference-notes folders bound to a subject, extracting lightweight
    page counts, TOC headings, and clean text previews so external Agents can cite them accurately.
    """
    subj = subject_name.strip()
    if not subj:
        raise ValueError("科目名称不能为空")

    clean_folders: List[str] = []
    indexed_files: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()

    for raw_p in folder_paths:
        s_p = str(raw_p or "").strip().strip('"')
        if not s_p:
            continue
        p = Path(s_p).expanduser().resolve()
        if not p.exists():
            raise ValueError("指定的资料目录不存在，请检查路径拼写")
        if p.parent == p:
            raise ValueError("不允许直接绑定磁盘根目录，请选择具体的课程资料文件夹")
        low_parts = {pt.lower() for pt in p.parts}
        if low_parts & _SENSITIVE_DIR_SEGMENTS or p.name.lower() in ("config.local.json", ".env", ".env.local"):
            raise ValueError("不允许绑定系统敏感目录或配置文件")
        clean_folders.append(str(p))

        candidates: List[Path] = []
        if p.is_file():
            candidates = [p]
        else:
            for item in sorted(p.rglob("*")):
                if item.is_file() and not item.name.startswith((".", "~$")):
                    rel_parts = item.relative_to(p).parts
                    if len(rel_parts) <= 3 and item.suffix.lower() in SUPPORTED_RESOURCE_EXTS:
                        candidates.append(item)
                        if len(candidates) >= 60:
                            break

        for fp in candidates:
            norm_str = str(fp.resolve())
            if norm_str in seen_paths:
                continue
            seen_paths.add(norm_str)

            ext = fp.suffix.lower()
            stat = fp.stat()
            page_count = 0
            toc_items: List[str] = []
            outline_preview = ""

            if ext == ".pdf":
                try:
                    import fitz

                    doc = fitz.open(str(fp))
                    try:
                        page_count = len(doc)
                        raw_toc = doc.get_toc() or []
                        for entry in raw_toc[:18]:
                            if len(entry) >= 3 and str(entry[1]).strip():
                                toc_items.append(f"{str(entry[1]).strip()} (p.{entry[2]})")
                        sample_pages = []
                        for pidx in range(min(page_count, 5)):
                            ptxt = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", doc[pidx].get_text("text") or "")
                            ptxt = re.sub(r"\s+", " ", ptxt).strip()
                            if ptxt:
                                sample_pages.append(f"[P{pidx + 1}] {ptxt[:220]}")
                        outline_preview = " | ".join(sample_pages)[:900]
                    finally:
                        doc.close()
                except Exception:
                    pass
            elif ext in (".md", ".txt"):
                try:
                    txt = fp.read_text(encoding="utf-8", errors="replace")
                    headings = [
                        line.strip().lstrip("#").strip()
                        for line in txt.splitlines()
                        if line.strip().startswith("#")
                    ]
                    toc_items = headings[:15]
                    outline_preview = re.sub(r"\s+", " ", txt).strip()[:700]
                except Exception:
                    pass

            indexed_files.append({
                "name": fp.name,
                "path": norm_str,
                "ext": ext.lstrip("."),
                "role": _classify_resource_role(fp.name),
                "size_bytes": int(stat.st_size),
                "page_count": page_count,
                "toc": toc_items,
                "outline_preview": outline_preview,
            })

    return db.save_subject_resource(
        subject_name=subj,
        folder_paths=clean_folders,
        notes=notes,
        indexed_files=indexed_files,
    )


def export_lesson_plan_markdown(db: Database, data_dir: Path, plan_id: str) -> Dict[str, str]:
    plan = db.get_lesson_plan(plan_id)
    if not plan:
        raise ValueError(f"找不到教案: {plan_id}")

    ptype_label = "复习与刷题教案" if plan["plan_type"] == "review" else "预习导读教案"
    lines = [
        "---",
        f'title: "{plan["title"]}"',
        f'subject: "{plan["subject_name"]}"',
        f'plan_type: "{plan["plan_type"]}"',
        f"version: V{plan['version_no']}",
        "tags: [daytrace, lesson_plan]",
        "---",
        "",
        f"# [{plan['subject_name']} · {ptype_label}] {plan['title']}（V{plan['version_no']}）",
        "",
    ]
    if plan.get("scope_label"):
        lines.append(f"- **覆盖范围**：{plan['scope_label']}")
    if plan.get("source_refs"):
        lines.append(f"- **结合资料**：{' / '.join(str(x) for x in plan['source_refs'])}")
    if plan.get("summary"):
        lines.extend(["", f"> {plan['summary']}", ""])

    for idx, sec in enumerate(plan.get("sections") or [], 1):
        lines.extend([f"## {idx}. {sec.get('title', '核心模块')}", ""])
        if sec.get("source_ref"):
            lines.append(f"_资料锚点：`{sec['source_ref']}`_")
            lines.append("")
        if sec.get("summary"):
            lines.extend([str(sec["summary"]), ""])
        if sec.get("formula_latex"):
            lines.extend(["$$", str(sec["formula_latex"]), "$$", ""])
        for pt in sec.get("key_points") or []:
            lines.append(f"- {pt}")
        if sec.get("pitfall"):
            lines.append(f"- **防坑提醒**：{sec['pitfall']}")
        lines.append("")

    if plan.get("practice_items"):
        lines.extend(["## 靶向刷题训练（先动笔算，再展开核对）", ""])
        for idx, q in enumerate(plan["practice_items"], 1):
            diff = q.get("difficulty") or "核心"
            qtype = q.get("kind") or "计算推导"
            src = f" · `{q['source_ref']}`" if q.get("source_ref") else ""
            lines.append(f"### 题 {idx} 【{diff} · {qtype}】{src}")
            lines.extend(["", str(q.get("question") or ""), ""])
            if q.get("options"):
                for opt in q["options"]:
                    lines.append(f"- {opt}")
                lines.append("")
            if q.get("hint"):
                lines.extend([f"> **审题提示**：{q['hint']}", ""])
            lines.append("<details><summary>点击展开标准分步解答与防坑点</summary>")
            lines.append("")
            for st_idx, st in enumerate(q.get("solution_steps") or [], 1):
                lines.append(f"{st_idx}. {st}")
            if q.get("answer_latex"):
                lines.extend(["", "$$", str(q["answer_latex"]), "$$"])
            if q.get("answer_text"):
                lines.extend(["", f"**最终结论**：{q['answer_text']}"])
            if q.get("trap"):
                lines.extend(["", f"**判卷扣分坑**：{q['trap']}"])
            lines.extend(["", "</details>", ""])

    if plan.get("checklist"):
        lines.extend(["## 考前 / 课前自检清单", ""])
        for c in plan["checklist"]:
            txt = c.get("text") if isinstance(c, dict) else str(c)
            lines.append(f"- [ ] {txt}")
        lines.append("")

    md = "\n".join(lines) + "\n"
    slug = re.sub(r'[\\/:*?"<>|\s]+', "_", f"{plan['subject_name']}_{ptype_label}_V{plan['version_no']}")[:56]
    out_path = data_dir / "exports" / f"{slug}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")
    return {"path": str(out_path), "markdown": md}


