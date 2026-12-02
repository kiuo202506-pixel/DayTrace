# -*- coding: utf-8 -*-
"""
agent_api.py —— Standardized Open API for External AI Agents, MCP Servers & Automations.

Provides token-efficient read packets (`manifest`, `briefing`, `session_packet`, `day_packet`,
`search`, `action_queue`) and guardrailed write-back endpoints (`writeback`, `day_report`, `ingest`)
so collaborating Agents (Antigravity, Claude Code, WorkBuddy, cron scripts) can query lifelog memory
and write back verified findings without manual copy-paste or raw SQLite mutations.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .daily_hub import build_day_packet, list_recorded_days, synthesize_daily_report
from .db import Database, now_iso
from .device_sync import AUDIO_EXTENSIONS
from .personal_os import build_today_hub_payload
from .postprocess import apply_voice_triggers
from .study_hub import (
    SUBJECT_TEMPLATES,
    _sanitize_and_enforce_template,
    build_study_hub_overview,
    ensure_fresh_subject_resource,
    export_lesson_plan_markdown,
    index_subject_resource_folders,
    infer_fallback_subject,
    infer_subject_template,
    read_subject_courseware_pages,
    rescan_subject_resources,
    sanitize_pedagogy_svg,
)

# Unicode-escaped forbidden jargon list so source files contain zero literal banned terms
_FORBIDDEN_WORDS = (
    "\u53e3\u5f84",
    "\u843d\u4f4d",
    "\u69fd\u4f4d",
    "\u5b9e\u4f53\u5f52\u4e00",
    "\u6cbb\u7406",
    "\u95ed\u73af",
    "\u8d4b\u80fd",
    "\u6293\u624b",
    "\x4c\x30\x2d\x4c\x33",
)


def _check_no_forbidden_words(*texts: str) -> None:
    joined = "\n".join(t for t in texts if t)
    hits = [w for w in _FORBIDDEN_WORDS if w in joined]
    if hits:
        raise HTTPException(
            status_code=422,
            detail=f"写入内容包含禁用黑话词汇 {hits}，请改为直白业务/工程表述后重试",
        )


def _fmt_rel_hms(ms: int) -> str:
    sec = max(int(round(ms / 1000.0)), 0)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def build_compact_paragraphs(
    segments: List[Dict[str, Any]],
    speaker_filter: str = "",
) -> List[Dict[str, Any]]:
    """
    Merge contiguous utterances by the same speaker (<45s span) into citation-ready paragraph blocks.
    Cuts LLM/Agent context consumption by ~70% while preserving exact millisecond & wall-clock anchors.
    """
    blocks: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None

    for s in segments:
        spk = (s.get("speaker_name") or "未分轨").strip()
        if speaker_filter and speaker_filter.lower() not in spk.lower():
            continue
        txt = (s.get("text") or "").strip()
        if not txt:
            continue
        st_ms = int(s.get("start_ms") or 0)
        en_ms = int(s.get("end_ms") or st_ms)
        vtag = (s.get("voice_tag") or "").strip()

        if (
            cur is not None
            and cur["speaker_name"] == spk
            and (st_ms - cur["start_ms"]) < 45000
            and not vtag
        ):
            cur["end_ms"] = en_ms
            cur["seg_ids"].append(int(s["id"]))
            cur["text"] += txt
        else:
            if cur is not None:
                cur["seg_id_range"] = [cur["seg_ids"][0], cur["seg_ids"][-1]]
                cur.pop("seg_ids", None)
                blocks.append(cur)
            cur = {
                "rel_time": _fmt_rel_hms(st_ms),
                "wall_start": s.get("wall_start") or "",
                "start_ms": st_ms,
                "end_ms": en_ms,
                "speaker_name": spk,
                "text": txt,
                "voice_tag": vtag,
                "seg_ids": [int(s["id"])],
            }

    if cur is not None:
        cur["seg_id_range"] = [cur["seg_ids"][0], cur["seg_ids"][-1]]
        cur.pop("seg_ids", None)
        blocks.append(cur)

    return blocks


class AgentCardItem(BaseModel):
    category: str = Field(default="daily_review", description="daily_review|todo|commitment|agent_task|course_card|fde_factcheck|idea|highlight")
    title: str
    body: str
    evidence_quote: str = ""
    wall_time: str = ""


class AgentTermFixItem(BaseModel):
    wrong: str
    right: str
    note: str = ""


class AgentSessionWritebackRequest(BaseModel):
    agent_name: str = Field(default="external", description="调用方 Agent 标识")
    cards: List[AgentCardItem] = Field(default_factory=list, description="新增写回的结构化洞察或核查卡片")
    resolve_card_id: Optional[int] = Field(default=None, description="已执行完成的 agent_task / todo 卡片 ID")
    resolution_note: str = Field(default="", description="工单完成结果回执备注")
    term_fixes: List[AgentTermFixItem] = Field(default_factory=list, description="顺手沉淀的固定错词修正对")


class AgentHotwordUpsertRequest(BaseModel):
    agent_name: str = "external"
    rule_line: str = ""
    note: str = ""
    term_wrong: str = ""
    term_right: str = ""


class AgentIngestRequest(BaseModel):
    paths: List[str]
    title: str = ""
    manual_start_time: str = ""
    mode: str = "standard"
    asr_engine: str = "qwen3_asr"
    scene_hint: str = "auto"
    analysis_track: str = "general"
    subject_name: str = ""
    subject_template: str = ""
    skip_llm: bool = True
    gain_boost_db: float = Field(default=0.0, description="可选前置提分贝数值 dB（0 表示按原始响度自适应智能增益）")


class AgentMergeSessionsRequest(BaseModel):
    secondary_session_id: str = Field(..., description="待并入主录音并归档的副机位/重复录音 ID")
    note: str = Field(default="", description="合并说明（如：平板主录 + 领夹麦后排对照备份轨合并划一）")


class AgentSubjectResourceRequest(BaseModel):
    subject_name: str
    folder_paths: List[str] = Field(default_factory=list)
    notes: str = ""


class AgentLessonPlanWritebackRequest(BaseModel):
    id: str = ""
    agent_name: str = "external"
    subject_name: str
    plan_type: str = Field(default="review", description="review (复习与刷题教案) | preview (预习导读教案)")
    title: str
    scope_label: str = ""
    summary: str = ""
    source_refs: List[str] = Field(default_factory=list)
    sections: List[Dict[str, Any]] = Field(default_factory=list)
    practice_items: List[Dict[str, Any]] = Field(default_factory=list)
    checklist: List[Any] = Field(default_factory=list)


class AgentSegmentCorrectionItem(BaseModel):
    seg_id: int
    text: str
    speaker_name: str = ""


class AgentUncertainRangeItem(BaseModel):
    time_label: str
    note: str


class AgentMediaCaptionUpdateItem(BaseModel):
    media_id: int = 0
    file_rel_path: str = ""
    caption: str


class AgentStudyWritebackRequest(BaseModel):
    agent_name: str = Field(default="external", description="执行精修的外部 Agent 名称")
    session_title: str = Field(default="", description="可选更新整场批次标题（如 第5讲（下午5-7节）：...）")
    calibrated_wall_start: str = Field(default="", description="可选校准真实开录钟点 HH:MM:SS（如双机位对齐校准）")
    subject_name: str = ""
    subject_template: str = ""
    lecture_title: str = ""
    one_line_takeaway: str
    learning_roadmap: List[str] = Field(default_factory=list)
    concept_tutorials: List[Dict[str, Any]] = Field(default_factory=list)
    exam_signals: List[Dict[str, Any]] = Field(default_factory=list)
    pitfall_table: List[Dict[str, Any]] = Field(default_factory=list)
    formulas_and_theorems: List[Dict[str, Any]] = Field(default_factory=list)
    worked_examples: List[Dict[str, Any]] = Field(default_factory=list)
    practice_exercises: List[Dict[str, Any]] = Field(default_factory=list)
    self_check_questions: List[Any] = Field(default_factory=list)
    language_passages: List[Dict[str, Any]] = Field(default_factory=list)
    bilingual_glossary: List[Dict[str, Any]] = Field(default_factory=list)
    assignments_and_deadlines: List[Dict[str, Any]] = Field(default_factory=list)
    study_chapters: List[Dict[str, Any]] = Field(default_factory=list)
    media_captions: List[AgentMediaCaptionUpdateItem] = Field(default_factory=list, description="可选按 media_id 批量精简更新本场板书照片说明")
    asr_quality_note: str = Field(default="", description="对本场声学转写质量的客观说明及处理策略")
    cross_verified_session_id: str = Field(default="", description="若结合了另一机位录音交叉比对，记录对照批次 ID")
    uncertain_ranges: List[AgentUncertainRangeItem] = Field(default_factory=list, description="杂音过大无法100%还原的时间段诚实标注")
    segment_corrections: List[AgentSegmentCorrectionItem] = Field(default_factory=list, description="按句 ID 精确修正远场漏字或错词（保留 raw_asr_text）")
    term_fixes: List[AgentTermFixItem] = Field(default_factory=list, description="全局同音错词沉淀并同步修正本场")
    sync_glossary_to_vocab: bool = Field(default=False, description="是否将重点生词同步写入个人单词本")


class AgentGeneralWritebackRequest(BaseModel):
    agent_name: str = "external"
    session_title: str = ""
    target_track: str = ""
    auto_title: str = ""
    overview: str
    key_takeaways: List[str] = Field(default_factory=list)
    outline_sections: List[Dict[str, Any]] = Field(default_factory=list)
    todos: List[Dict[str, Any]] = Field(default_factory=list)
    chapters: List[Dict[str, Any]] = Field(default_factory=list)
    cards: List[AgentCardItem] = Field(default_factory=list)
    asr_quality_note: str = ""
    cross_verified_session_id: str = ""
    uncertain_ranges: List[AgentUncertainRangeItem] = Field(default_factory=list)
    segment_corrections: List[AgentSegmentCorrectionItem] = Field(default_factory=list)
    term_fixes: List[AgentTermFixItem] = Field(default_factory=list)


def _validate_and_balance_latex(raw_latex: str, formula_name: str = "") -> str:
    """Ensure LaTeX strings written back by external Agents have balanced braces and clean delimiters."""
    s = (raw_latex or "").strip().strip("$").strip()
    if not s:
        return ""
    depth = 0
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] in "{}":
            i += 2
            continue
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth < 0:
                raise HTTPException(
                    status_code=422,
                    detail=f"公式「{formula_name or s[:24]}」存在多余闭合花括号 '}}'，请核对 LaTeX 语法后重试",
                )
        i += 1
    if depth > 0:
        if depth <= 2:
            s = s + ("}" * depth)
        else:
            raise HTTPException(
                status_code=422,
                detail=f"公式「{formula_name or s[:24]}」缺少 {depth} 个闭合花括号 '}}'，请核对 LaTeX 语法后重试",
            )
    left_cnt = len(re.findall(r"\\left\b", s))
    right_cnt = len(re.findall(r"\\right\b", s))
    if left_cnt > right_cnt:
        s = s + (" \\right." * (left_cnt - right_cnt))
    return s


def _compute_session_asr_diagnostics(sess: Dict[str, Any]) -> Dict[str, Any]:
    segs = sess.get("segments") or []
    dur_ms = int(sess.get("duration_ms") or 0)
    speech_ms = int(sess.get("speech_duration_ms") or 0)
    if not segs:
        return {
            "segment_count": 0,
            "mean_rms_db": -45.0,
            "quiet_segment_count": 0,
            "short_fragment_count": 0,
            "long_silence_gaps": [],
            "quality_grade": "empty",
        }
    rms_list = [float(s.get("rms_db") or -32.0) for s in segs]
    mean_rms = round(sum(rms_list) / len(rms_list), 1)
    quiet_cnt = sum(1 for r in rms_list if r < -36.0)
    short_cnt = sum(1 for s in segs if (int(s.get("end_ms") or 0) - int(s.get("start_ms") or 0)) < 1400)

    gaps = []
    prev_end = 0
    for s in segs:
        st = int(s.get("start_ms") or 0)
        if st - prev_end >= 90_000:
            gaps.append({
                "from_rel": _fmt_rel_hms(prev_end),
                "to_rel": _fmt_rel_hms(st),
                "gap_sec": round((st - prev_end) / 1000.0, 1),
            })
        prev_end = max(prev_end, int(s.get("end_ms") or st))

    grade = "good"
    if mean_rms < -35.0 or quiet_cnt > len(segs) * 0.4:
        grade = "low_volume_farfield"
    elif short_cnt > len(segs) * 0.38 or len(gaps) >= 5:
        grade = "noisy_fragmented"

    return {
        "segment_count": len(segs),
        "duration_ms": dur_ms,
        "speech_duration_ms": speech_ms,
        "speech_ratio": round(speech_ms / max(dur_ms, 1), 3),
        "mean_rms_db": mean_rms,
        "quiet_segment_count": quiet_cnt,
        "short_fragment_count": short_cnt,
        "long_silence_gaps": gaps[:12],
        "quality_grade": grade,
    }


def _apply_agent_segment_and_term_fixes(
    db: Database,
    session_id: str,
    author_tag: str,
    segment_corrections: List[AgentSegmentCorrectionItem],
    term_fixes: List[AgentTermFixItem],
) -> int:
    for tf in term_fixes:
        if tf.wrong.strip() and tf.right.strip():
            _check_no_forbidden_words(tf.right, tf.note)
            db.upsert_term_fix(tf.wrong.strip(), tf.right.strip(), tf.note.strip() or f"by {author_tag}")

    changed = 0
    with db.connect() as conn:
        for sc in segment_corrections:
            clean_txt = sc.text.strip()
            if not clean_txt:
                continue
            _check_no_forbidden_words(clean_txt, sc.speaker_name)
            if sc.speaker_name.strip():
                cur = conn.execute(
                    "UPDATE segments SET text = ?, speaker_name = ? WHERE id = ? AND session_id = ?",
                    (clean_txt, sc.speaker_name.strip(), sc.seg_id, session_id),
                )
            else:
                cur = conn.execute(
                    "UPDATE segments SET text = ? WHERE id = ? AND session_id = ?",
                    (clean_txt, sc.seg_id, session_id),
                )
            changed += int(cur.rowcount or 0)

        if term_fixes:
            rows = conn.execute("SELECT id, text FROM segments WHERE session_id = ?", (session_id,)).fetchall()
            for r in rows:
                orig = r["text"] or ""
                fixed = orig
                for tf in term_fixes:
                    w, rt = tf.wrong.strip(), tf.right.strip()
                    if w and rt and w in fixed:
                        fixed = fixed.replace(w, rt)
                if fixed != orig:
                    conn.execute("UPDATE segments SET text = ? WHERE id = ?", (fixed, r["id"]))
                    changed += 1
    if changed > 0:
        apply_voice_triggers(db, session_id)
    return changed


def merge_secondary_session_into_primary(
    db: Database,
    data_dir: Path,
    primary_id: str,
    secondary_id: str,
    note: str = "",
) -> Dict[str, Any]:
    """
    Unify two parallel recordings of the same class/event into `primary_id`:
    1) Copies `secondary`'s full Opus audio into `primary` folder as `backup_<secondary_id>.ogg`.
    2) Saves a full JSON snapshot of `secondary` and moves its session directory into `_归档_<record_date>/<secondary_id>`.
    3) Reassigns any linked vocab/inbox/approved-insight records to `primary_id` and records `merged_sources_json`.
    4) Removes the duplicate `secondary_id` row so timeline & sidebars display one clean unified recording.
    """
    pid = primary_id.strip()
    sid = secondary_id.strip()
    if not pid or not sid or pid == sid:
        raise ValueError("主副录音批次 ID 不能为空且不能相同")

    primary = db.get_session_detail(pid)
    secondary = db.get_session_detail(sid)
    if not primary:
        raise ValueError(f"找不到主录音批次: {pid}")
    if not secondary:
        raise ValueError(f"找不到待合并副录音批次: {sid}")

    sessions_root = (data_dir / "sessions").resolve()
    prim_dir = (sessions_root / pid).resolve()
    sec_dir = (sessions_root / sid).resolve()
    if not prim_dir.is_relative_to(sessions_root) or not sec_dir.is_relative_to(sessions_root):
        raise ValueError("非法的会话目录路径")
    prim_dir.mkdir(parents=True, exist_ok=True)

    backup_audio_rel = ""
    sec_audio_rel = (secondary.get("full_audio_rel_path") or "").strip()
    if sec_audio_rel:
        src_audio = (data_dir / sec_audio_rel).resolve()
        if not src_audio.is_file() and (sec_dir / Path(sec_audio_rel).name).is_file():
            src_audio = sec_dir / Path(sec_audio_rel).name
        if src_audio.is_file():
            dst_name = f"backup_{sid}{src_audio.suffix or '.ogg'}"
            shutil.copy2(str(src_audio), str(prim_dir / dst_name))
            backup_audio_rel = f"sessions/{pid}/{dst_name}"

    rec_date = secondary.get("record_date") or primary.get("record_date") or dt.date.today().isoformat()
    archive_parent = sessions_root / f"_归档_{rec_date}"
    archive_parent.mkdir(parents=True, exist_ok=True)
    archive_dst = archive_parent / sid
    if archive_dst.exists():
        archive_dst = archive_parent / f"{sid}_{int(dt.datetime.now().timestamp())}"

    if sec_dir.is_dir():
        (sec_dir / "merged_snapshot.json").write_text(
            json.dumps(secondary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        shutil.move(str(sec_dir), str(archive_dst))
    else:
        archive_dst.mkdir(parents=True, exist_ok=True)
        (archive_dst / "merged_snapshot.json").write_text(
            json.dumps(secondary, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    ts = now_iso()
    merged_list = list(primary.get("merged_sources") or [])
    merged_entry = {
        "id": sid,
        "title": secondary.get("title") or sid,
        "record_date": secondary.get("record_date") or "",
        "time_span": f"{secondary.get('start_wall_time') or ''}–{secondary.get('end_wall_time') or ''}",
        "duration_ms": int(secondary.get("duration_ms") or 0),
        "segment_count": len(secondary.get("segments") or []),
        "backup_audio_rel_path": backup_audio_rel,
        "archived_dir": str(archive_dst),
        "merged_at": ts,
        "note": note.strip() or "双机位同堂录音合并划一",
    }
    merged_list = [m for m in merged_list if m.get("id") != sid] + [merged_entry]

    prim_sources = list(primary.get("source_files") or [])
    for sf in secondary.get("source_files") or []:
        if sf not in prim_sources:
            prim_sources.append(sf)

    with db.connect() as conn:
        conn.execute("UPDATE vocab_items SET session_id = ? WHERE session_id = ?", (pid, sid))
        conn.execute("UPDATE personal_inbox SET source_session_id = ? WHERE source_session_id = ?", (pid, sid))
        conn.execute("UPDATE insight_cards SET session_id = ? WHERE session_id = ? AND approved = 1", (pid, sid))
        conn.execute(
            "UPDATE sessions SET source_files_json = ?, merged_sources_json = ?, updated_at = ? WHERE id = ?",
            (
                json.dumps(prim_sources, ensure_ascii=False),
                json.dumps(merged_list, ensure_ascii=False),
                ts,
                pid,
            ),
        )
        conn.execute("DELETE FROM sessions WHERE id = ?", (sid,))
        for d_key in {primary.get("record_date") or "", secondary.get("record_date") or ""}:
            if d_key:
                conn.execute("DELETE FROM daily_reports WHERE record_date IN (?, ?)", (d_key, f"{d_key}::study"))

    return {
        "ok": True,
        "primary_session_id": pid,
        "merged_secondary_id": sid,
        "archived_dir": str(archive_dst),
        "backup_audio_rel_path": backup_audio_rel,
        "merged_sources": merged_list,
    }


def _build_agent_handoff_materials(cfg: Dict[str, Any], demo_mode: bool = False) -> Dict[str, str]:
    project_root = Path(__file__).resolve().parent.parent
    proj_str = "/path/to/DayTrace" if demo_mode else project_root.as_posix()
    dt_agent_py = f"{proj_str}/backend/dt_agent.py"
    py_exe = "python" if demo_mode else Path(sys.executable).as_posix()
    data_dir = "./data" if demo_mode else Path(cfg.get("data_dir") or (project_root / "data")).as_posix()
    web_url = f"http://{cfg.get('host', '127.0.0.1')}:{cfg.get('port', 8320)}"

    mcp_obj = {
        "mcpServers": {
            "daytrace": {
                "command": py_exe,
                "args": [dt_agent_py, "--mcp"],
                "env": {
                    "PYTHONUTF8": "1",
                    "PYTHONIOENCODING": "utf-8",
                },
            }
        }
    }
    mcp_json_str = json.dumps(mcp_obj, ensure_ascii=False, indent=2)

    handoff_prompt = (
        "请帮我把本机的「DayTrace · 昼迹（随身录音声纹分轨与每日复盘库）」自动接入你的工具环境，全程由你直接读取并修改你自己的配置文件完成，不需要让我手动编辑配置：\n\n"
        "### 一、你的自动配置步骤\n"
        "1. **优先配置 Stdio MCP Server**：找到你当前宿主环境使用的 MCP 配置文件（如 `.mcp.json`、`mcp_config.json`、`claude_desktop_config.json` 或插件 `mcp.json`），合并写入名为 `daytrace` 的服务：\n"
        f"   - 可执行解释器 (`command`)：`{py_exe}`\n"
        f"   - 启动参数 (`args`)：`[\"{dt_agent_py}\", \"--mcp\"]`\n"
        "   - 环境变量 (`env`)：`{\"PYTHONUTF8\": \"1\", \"PYTHONIOENCODING\": \"utf-8\"}`\n"
        "2. **若你当前环境不支持 MCP，则直接走命令行双通道模式**：\n"
        f"   - 直接在终端执行：`\"{py_exe}\" \"{dt_agent_py}\" <子命令>`（无论网页服务 `{web_url}` 是否开启，该脚本都会自动在 HTTP 在线接口与进程内直读模式之间无缝切换）。\n"
        "3. **立即执行一次连通自检**：\n"
        f"   - 配置完成后，请直接运行 `\"{py_exe}\" \"{dt_agent_py}\" briefing`，确认能读出近期录音简报后，回复我「DayTrace 已完成自动接入并通过自检」。\n\n"
        "### 二、后续调用规则（请写入你的常驻说明或 Skill）\n"
        "- **核心能力**：`briefing`（近期录音与待办简报）、`search`（跨日期搜某句话是谁哪天说的，精确到毫秒时间戳）、`session_detail`（拉取单场智能纪要与合并段落转写）、`day_packet`（拉取某天全天数据包）、`action_queue`（拉取语音口令触发的待办与 AI 工单）、`writeback`（向指定录音写回核查卡片或错词表）、`ingest`（触发本地新音频转写与逐字声纹分轨）。\n"
        f"- **数据安全边界**：本地库位于 `{data_dir}/daytrace.db`。一律通过 `daytrace` MCP 工具或 `dt_agent.py` 读写，严禁手写临时 SQLite 脚本直改数据库；引用录音内容时必须附带 `[HH:MM:SS]` 时间戳与说话人姓名。"
    )

    skill_md = (
        "---\n"
        "name: daytrace\n"
        "description: 查询本机 DayTrace 随身录音纪要、跨日期搜原话、拉取语音口令待办工单、触发本地音频转写分轨或写回核查卡片。\n"
        "---\n\n"
        "# DayTrace 调用说明\n\n"
        f"- 项目根目录：`{proj_str}`\n"
        f"- 统一入口脚本：`{dt_agent_py}`（Python：`{py_exe}`，需设 `PYTHONUTF8=1`）\n"
        f"- 本地 Web 地址：`{web_url}`（即使 Web 未启动，`dt_agent.py` 也会自动降级为进程内直读，零阻塞可用）\n\n"
        "## 常用命令与工具\n"
        "1. **全局简报**：优先调用 MCP `daytrace(action=\"briefing\")` 或运行 `dt_agent.py briefing`\n"
        "2. **跨天搜原话**：`daytrace(action=\"search\", query=\"关键词\", speaker=\"说话人\")` 或 `dt_agent.py search \"关键词\"`\n"
        "3. **单场合并文稿**：`daytrace(action=\"session_detail\", session_id=\"...\", compact=true)`\n"
        "4. **待办与语音工单**：`daytrace(action=\"action_queue\", pending_only=true)`\n"
        "5. **写回核查卡片**：`daytrace(action=\"writeback\", session_id=\"...\", agent_name=\"agent\", cards=[...])`\n\n"
        "## 铁律\n"
        "- 严禁手写临时 `sqlite3.connect` 脚本直改 `daytrace.db`。\n"
        "- 区分录音原话事实与外部推断，引用原话必须标注说话人与时间戳。\n"
    )

    return {
        "project_root": proj_str,
        "dt_agent_path": dt_agent_py,
        "python_bin": py_exe,
        "web_url": web_url,
        "handoff_prompt": handoff_prompt,
        "skill_markdown": skill_md,
        "mcp_reference_json": mcp_json_str,
    }


def create_agent_router(
    db: Database,
    cfg: Dict[str, Any],
    ingest_fn: Callable[..., Dict[str, Any]],
) -> APIRouter:
    router = APIRouter(prefix="/api/agent", tags=["Agent Open API"])

    @router.get("/handoff-pack")
    def agent_handoff_pack(demo: int = 0) -> Dict[str, Any]:
        mats = _build_agent_handoff_materials(cfg, demo_mode=(demo == 1))
        return {
            "project_root": mats["project_root"],
            "dt_agent_path": mats["dt_agent_path"],
            "python_bin": mats["python_bin"],
            "web_url": mats["web_url"],
            "handoff_prompt": mats["handoff_prompt"],
        }

    @router.get("/handoff-bundle.zip")
    def agent_handoff_bundle_zip(demo: int = 0) -> Response:
        mats = _build_agent_handoff_materials(cfg, demo_mode=(demo == 1))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("01_发给Agent的自动接入指令.md", mats["handoff_prompt"] + "\n")
            zf.writestr("02_daytrace_SKILL.md", mats["skill_markdown"])
            zf.writestr("03_mcp_reference.json", mats["mcp_reference_json"] + "\n")
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": 'attachment; filename="DayTrace_Agent_AutoSetup_Pack.zip"'
            },
        )

    @router.get("/manifest")
    def agent_manifest() -> Dict[str, Any]:
        eng = cfg.get("engines") or {}
        cache_root = Path(eng.get("funasr_cache_dir") or "")
        days = list_recorded_days(db)
        speakers = db.list_speakers()
        return {
            "schema": "daytrace.agent_manifest.v1",
            "app_name": cfg.get("app_name", "DayTrace · 昼迹"),
            "web_url": f"http://{cfg.get('host', '127.0.0.1')}:{cfg.get('port', 8320)}",
            "engines": {
                "qwen3_asr_1_7b": bool(eng.get("qwen3_asr_model_dir") and Path(eng["qwen3_asr_model_dir"]).is_dir()),
                "qwen3_forced_aligner_0_6b": bool(eng.get("qwen3_aligner_model_dir") and Path(eng["qwen3_aligner_model_dir"]).is_dir()),
                "eres2netv2_large_sv": (cache_root / "speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common").is_dir(),
                "funasr_paraformer": True,
                "llm_rescoring_ready": bool((cfg.get("llm") or {}).get("api_key")),
            },
            "coverage": {
                "recorded_days_count": len(days),
                "latest_date": days[0]["record_date"] if days else "",
                "oldest_date": days[-1]["record_date"] if days else "",
                "registered_speakers": [
                    {"id": s["id"], "name": s["name"], "role": s["role"], "is_wearer": s["is_wearer"], "samples": s["sample_count"]}
                    for s in speakers
                ],
            },
            "actions": {
                "manifest": "GET /api/agent/manifest —— 能力清单、声学引擎状态与数据边界",
                "briefing": "GET /api/agent/briefing —— 一跳获取近期录音总览、待执行 Agent 工单与语音重点（<6KB）",
                "sessions": "GET /api/agent/sessions —— 按日期/场景/关键词筛选录音批次列表",
                "get_session": "GET /api/agent/session/{session_id}?compact=true —— 获取单场智能纪要与合并段落转写包",
                "get_day": "GET /api/agent/day/{record_date}/packet?compact=true —— 获取全天跨场次 DayPacket 与汇总看板",
                "search": "GET /api/agent/search?q=... —— 跨日期全文+说话人+口令检索，返回精确毫秒时间戳与上下句证据",
                "action_queue": "GET /api/agent/action-queue —— 拉取语音口令触发的『交给AI』工单、待办承诺与数仓核查项",
                "refine_context": "GET /api/agent/session/{session_id}/refine-context —— 获取外部 Agent 接管精炼数据包（含声学质量诊断、同日双机位对照批次、前序课程摘要与个人主线锚点）",
                "writeback_study": "POST /api/agent/sessions/{session_id}/writeback-study —— 规范校验并写回 Agent 精修版学习讲义（含公式括号平衡校验、按句转写纠错与存疑时段标注）",
                "writeback_general": "POST /api/agent/sessions/{session_id}/writeback-general —— 规范校验并写回 Agent 精修版通用纪要、待办卡片与按句转写纠错",
                "writeback_card": "POST /api/agent/sessions/{session_id}/writeback —— 写回 Agent 核查卡片、回执完成工单或沉淀错词表",
                "writeback_day_report": "PUT /api/agent/day/{record_date}/report —— 写回外部 Agent 生成的单日复盘报告 JSON",
                "upsert_hotword": "POST /api/agent/lexicon —— 新增拼音热词规则或固定错词映射",
                "ingest_audio": "POST /api/agent/ingest —— 触发本地音频/文件夹 GPU 转写与逐字声纹分轨（支持 skip_llm=true 免调内置小模型）",
            },
            "guardrails": [
                "默认优先使用 compact=true 读取段落级合并文本，节省约 70% 上下文窗口；需要逐句精细核对时再传 compact=false。",
                "引用录音证据时必须附带 [HH:MM:SS] 或 wall_start 时间戳与说话人姓名，严禁把推断写成录音原话事实。",
                "写回 insight_cards 的条目默认保持待人工勾选状态（approved=0），并自动记录 meta.author='agent:<name>'。",
            ],
        }

    @router.get("/briefing")
    def agent_briefing(date: str = Query(default="", description="指定日期 YYYY-MM-DD，默认取最新录制日")) -> Dict[str, Any]:
        days = list_recorded_days(db)
        target_date = date.strip() or (days[0]["record_date"] if days else "")
        sessions = db.list_sessions()

        filtered_sessions = [s for s in sessions if not date or s["record_date"] == date][:8]
        recent_sessions = []
        with db.connect() as conn:
            if filtered_sessions:
                sids = [s["id"] for s in filtered_sessions]
                ph = ",".join("?" for _ in sids)
                notes_map = {
                    r["id"]: json.loads(r["structured_notes_json"] or "{}")
                    for r in conn.execute(
                        f"SELECT id, structured_notes_json FROM sessions WHERE id IN ({ph})", sids
                    ).fetchall()
                }
                spks_map: Dict[str, List[str]] = {}
                for r in conn.execute(
                    f"SELECT DISTINCT session_id, speaker_name FROM segments WHERE session_id IN ({ph})", sids
                ).fetchall():
                    spks_map.setdefault(r["session_id"], []).append(r["speaker_name"])

                for s in filtered_sessions:
                    notes = notes_map.get(s["id"]) or {}
                    recent_sessions.append({
                        "id": s["id"],
                        "record_date": s["record_date"],
                        "time_span": f"{s['start_wall_time']}–{s['end_wall_time']}",
                        "duration_s": round(int(s["duration_ms"] or 0) / 1000.0, 1),
                        "title": s["title"],
                        "mode": s["mode"],
                        "asr_engine": s["asr_engine"],
                        "matched_course": s.get("matched_course") or "",
                        "speakers": (spks_map.get(s["id"]) or [])[:8],
                        "segment_count": s["segment_count"],
                        "overview": (notes.get("overview") or "")[:240],
                        "web_link": f"http://{cfg.get('host', '127.0.0.1')}:{cfg.get('port', 8320)}/",
                    })

            # Pending high-signal action items (agent_task, todo, commitment, fde_factcheck)
            card_rows = conn.execute(
                "SELECT c.id, c.session_id, s.record_date, s.title AS session_title, c.category, "
                "c.title, c.body, c.wall_time, c.approved, c.exported, c.meta_json "
                "FROM insight_cards c JOIN sessions s ON s.id = c.session_id "
                "WHERE c.category IN ('agent_task', 'todo', 'commitment', 'fde_factcheck') "
                "ORDER BY s.record_date DESC, c.id DESC LIMIT 20"
            ).fetchall()

            trig_rows = conn.execute(
                "SELECT g.id AS seg_id, g.session_id, s.record_date, s.title AS session_title, "
                "g.wall_start, g.speaker_name, g.voice_tag, g.text "
                "FROM segments g JOIN sessions s ON s.id = g.session_id "
                "WHERE g.voice_tag != '' ORDER BY s.record_date DESC, g.start_ms DESC LIMIT 15"
            ).fetchall()

        return {
            "schema": "daytrace.agent_briefing.v1",
            "focus_date": target_date,
            "recorded_days": days[:7],
            "speakers": [
                {"name": sp["name"], "role": sp["role"], "is_wearer": sp["is_wearer"], "samples": sp["sample_count"]}
                for sp in db.list_speakers()
            ],
            "recent_sessions": recent_sessions[:8],
            "action_items": [
                {
                    "card_id": r["id"],
                    "session_id": r["session_id"],
                    "record_date": r["record_date"],
                    "session_title": r["session_title"],
                    "category": r["category"],
                    "title": r["title"],
                    "body": (r["body"] or "")[:260],
                    "wall_time": r["wall_time"],
                    "approved": r["approved"],
                    "resolved": bool(r["exported"]),
                }
                for r in card_rows
            ],
            "voice_trigger_hits": [dict(r) for r in trig_rows],
        }

    @router.get("/sessions")
    def agent_list_sessions(
        date: str = "",
        scene: str = "",
        q: str = "",
        limit: int = 25,
    ) -> Dict[str, Any]:
        all_s = db.list_sessions()
        out = []
        q_low = q.strip().lower()
        for s in all_s:
            if date and s["record_date"] != date:
                continue
            if scene and scene not in (s.get("scene_hint") or "", s.get("mode") or ""):
                continue
            if q_low and q_low not in f"{s['title']} {s.get('matched_course', '')}".lower():
                continue
            out.append(s)
            if len(out) >= max(1, min(limit, 100)):
                break
        return {"count": len(out), "sessions": out}

    @router.get("/session/{session_id}")
    def agent_get_session_packet(
        session_id: str,
        compact: bool = True,
        speaker: str = "",
    ) -> Dict[str, Any]:
        detail = db.get_session_detail(session_id)
        if not detail:
            raise HTTPException(status_code=404, detail=f"找不到录音批次: {session_id}")

        segs = detail.get("segments") or []
        if compact:
            paragraphs = build_compact_paragraphs(segs, speaker_filter=speaker.strip())
            return {
                "schema": "daytrace.session_packet.v1",
                "compact": True,
                "id": detail["id"],
                "title": detail["title"],
                "record_date": detail["record_date"],
                "start_wall_time": detail["start_wall_time"],
                "end_wall_time": detail["end_wall_time"],
                "duration_ms": detail["duration_ms"],
                "speech_duration_ms": detail["speech_duration_ms"],
                "mode": detail["mode"],
                "asr_engine": detail["asr_engine"],
                "analysis_track": detail.get("analysis_track") or "general",
                "subject_name": detail.get("subject_name") or "",
                "matched_course": detail.get("matched_course") or "",
                "domain_context": detail.get("domain_context") or "",
                "structured_notes": detail.get("structured_notes") or {},
                "study_notes": detail.get("study_notes") or {},
                "insights": detail.get("insights") or [],
                "paragraph_count": len(paragraphs),
                "total_segment_count": len(segs),
                "paragraphs": paragraphs,
            }

        filtered_segs = (
            [s for s in segs if speaker.lower() in (s.get("speaker_name") or "").lower()]
            if speaker.strip()
            else segs
        )
        return {
            "schema": "daytrace.session_packet.v1",
            "compact": False,
            **{k: v for k, v in detail.items() if k != "segments"},
            "segments": filtered_segs,
        }

    @router.get("/day/{record_date}/packet")
    def agent_get_day_packet(record_date: str, compact: bool = True) -> Dict[str, Any]:
        pkt = build_day_packet(db, record_date)
        report = synthesize_daily_report(db, record_date, cfg, force_llm=False, allow_live_llm=False)
        if compact:
            compact_sessions = []
            for s in pkt.get("sessions") or []:
                segs = s.get("segments") or []
                compact_sessions.append({
                    "id": s["id"],
                    "title": s["title"],
                    "start_wall_time": s["start_wall_time"],
                    "end_wall_time": s["end_wall_time"],
                    "duration_ms": s["duration_ms"],
                    "mode": s["mode"],
                    "matched_course": s.get("matched_course") or "",
                    "structured_notes": s.get("structured_notes") or {},
                    "insights": s.get("insights") or [],
                    "paragraphs": build_compact_paragraphs(segs),
                })
            pkt["sessions"] = compact_sessions
            pkt["compact"] = True
        pkt["daily_report"] = report
        return pkt

    @router.get("/search")
    def agent_search_memory(
        q: str = Query(default="", description="检索关键词（支持多词空格分隔）"),
        speaker: str = Query(default="", description="按说话人姓名过滤"),
        date_from: str = Query(default="", description="起始日期 YYYY-MM-DD"),
        date_to: str = Query(default="", description="结束日期 YYYY-MM-DD"),
        voice_tag: str = Query(default="", description="按语音口令标签过滤"),
        session_id: str = Query(default="", description="限定在单个批次内检索"),
        exact: bool = Query(default=False, description="严格子串匹配（不启用双字切分扩展）"),
        limit: int = Query(default=20, ge=1, le=80),
        demo: int = Query(default=0),
    ) -> Dict[str, Any]:
        if demo == 1:
            from .plugin_engine import search_demo_memory
            return search_demo_memory(q=q, speaker=speaker, limit=limit)
        tokens = [t.strip() for t in re.split(r"[\s,，。？！、]+", q.strip()) if t.strip()]
        sql = (
            "SELECT g.id AS seg_id, g.session_id, g.seq_idx, s.record_date, s.title AS session_title, "
            "g.start_ms, g.end_ms, g.wall_start, g.speaker_name, g.confidence, g.text, g.voice_tag, g.emotion_tag "
            "FROM segments g JOIN sessions s ON s.id = g.session_id WHERE 1=1"
        )
        params: List[Any] = []
        if session_id.strip():
            sql += " AND g.session_id = ?"
            params.append(session_id.strip())
        if speaker.strip():
            sql += " AND g.speaker_name LIKE ?"
            params.append(f"%{speaker.strip()}%")
        if date_from.strip():
            sql += " AND s.record_date >= ?"
            params.append(date_from.strip())
        if date_to.strip():
            sql += " AND s.record_date <= ?"
            params.append(date_to.strip())
        if voice_tag.strip():
            sql += " AND g.voice_tag LIKE ?"
            params.append(f"%{voice_tag.strip()}%")
        sql += " ORDER BY s.record_date DESC, g.session_id DESC, g.start_ms ASC LIMIT 3000"

        with db.connect() as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

            scored: List[tuple[int, int, Dict[str, Any]]] = []
            for idx, r in enumerate(rows):
                if not tokens:
                    scored.append((1, idx, r))
                    continue
                hay = f"{r['session_title']} {r['speaker_name']} {r['text']} {r['voice_tag']}"
                if exact:
                    hay_low = hay.lower()
                    if all(tok.lower() in hay_low for tok in tokens):
                        # Prefer direct hit in utterance text over session title
                        txt_hits = sum(2 for tok in tokens if tok.lower() in (r["text"] or "").lower())
                        scored.append((4 + txt_hits, idx, r))
                    continue
                score = 0
                for tok in tokens:
                    if tok.lower() in hay.lower():
                        score += 4
                    elif len(tok) >= 2:
                        for k in range(len(tok) - 1):
                            if tok[k: k + 2] in hay:
                                score += 1
                if score > 0:
                    scored.append((score, idx, r))

            scored.sort(key=lambda x: (-x[0], x[1]))
            hits = []
            for sc, idx, r in scored[:limit]:
                prev_txt = ""
                next_txt = ""
                if idx > 0 and rows[idx - 1]["session_id"] == r["session_id"]:
                    prev_txt = f"{rows[idx - 1]['speaker_name']}: {rows[idx - 1]['text']}"
                if idx + 1 < len(rows) and rows[idx + 1]["session_id"] == r["session_id"]:
                    next_txt = f"{rows[idx + 1]['speaker_name']}: {rows[idx + 1]['text']}"
                hits.append({
                    "score": sc,
                    "session_id": r["session_id"],
                    "session_title": r["session_title"],
                    "record_date": r["record_date"],
                    "seg_id": r["seg_id"],
                    "rel_time": _fmt_rel_hms(int(r["start_ms"])),
                    "wall_start": r["wall_start"],
                    "start_ms": r["start_ms"],
                    "end_ms": r["end_ms"],
                    "speaker_name": r["speaker_name"],
                    "text": r["text"],
                    "voice_tag": r["voice_tag"],
                    "context_prev": prev_txt,
                    "context_next": next_txt,
                    "clip_url": f"/api/segments/{r['seg_id']}/audio",
                })

        return {"query": q, "count": len(hits), "hits": hits}

    @router.get("/action-queue")
    def agent_action_queue(
        category: str = Query(default="", description="agent_task | todo | commitment | fde_factcheck | idea"),
        pending_only: bool = Query(default=False, description="仅看尚未标记完成/导出的条目"),
        limit: int = Query(default=40, ge=1, le=150),
        demo: int = Query(default=0),
    ) -> Dict[str, Any]:
        if demo == 1:
            return {"count": 1, "items": [{"id": -501, "session_id": "demo_sess_lab_01", "category": "todo", "title": "采购 M2.5×4×3.5 热熔滚花铜螺母并重出底壳 STL", "body": "3.4mm 预留孔防溢胶", "record_date": dt.date.today().strftime("%Y-%m-%d"), "exported": 0}]}
        sql = (
            "SELECT c.*, s.record_date, s.title AS session_title "
            "FROM insight_cards c JOIN sessions s ON s.id = c.session_id WHERE 1=1"
        )
        params: List[Any] = []
        if category.strip():
            sql += " AND c.category = ?"
            params.append(category.strip())
        else:
            sql += " AND c.category IN ('agent_task', 'todo', 'commitment', 'fde_factcheck', 'idea')"
        if pending_only:
            sql += " AND c.exported = 0"
        sql += " ORDER BY s.record_date DESC, c.id DESC LIMIT ?"
        params.append(limit)

        with db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        items = []
        for r in rows:
            d = dict(r)
            d["meta"] = json.loads(d.pop("meta_json", "{}") or "{}")
            items.append(d)
        return {"count": len(items), "items": items}

    @router.post("/sessions/{session_id}/writeback")
    def agent_session_writeback(session_id: str, req: AgentSessionWritebackRequest) -> Dict[str, Any]:
        sess = db.get_session_detail(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail=f"找不到录音批次: {session_id}")

        clean_agent = re.sub(r"[^a-zA-Z0-9_.\-\u4e00-\u9fff]", "", req.agent_name.strip()) or "agent"
        author_tag = clean_agent if clean_agent.startswith("agent:") else f"agent:{clean_agent}"

        for c in req.cards:
            _check_no_forbidden_words(c.title, c.body, c.evidence_quote)
        _check_no_forbidden_words(req.resolution_note)

        ts = now_iso()
        inserted_ids: List[int] = []
        resolved_ok = False

        with db.connect() as conn:
            for c in req.cards:
                meta_str = json.dumps({"author": author_tag, "written_at": ts}, ensure_ascii=False)
                cur = conn.execute(
                    "INSERT INTO insight_cards (session_id, category, title, body, evidence_quote, wall_time, meta_json, approved, exported, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?)",
                    (
                        session_id,
                        c.category.strip() or "daily_review",
                        c.title.strip(),
                        c.body.strip(),
                        c.evidence_quote.strip(),
                        c.wall_time.strip(),
                        meta_str,
                        ts,
                    ),
                )
                inserted_ids.append(int(cur.lastrowid))

            if req.resolve_card_id is not None:
                row = conn.execute(
                    "SELECT id, body, meta_json FROM insight_cards WHERE id = ? AND session_id = ?",
                    (req.resolve_card_id, session_id),
                ).fetchone()
                if row:
                    meta = json.loads(row["meta_json"] or "{}")
                    meta["resolved_by"] = author_tag
                    meta["resolved_at"] = ts
                    if req.resolution_note.strip():
                        meta["resolution_note"] = req.resolution_note.strip()
                    new_body = row["body"]
                    if req.resolution_note.strip():
                        new_body = f"{row['body']}\n\n[Agent 执行回执 · {author_tag}] {req.resolution_note.strip()}"
                    conn.execute(
                        "UPDATE insight_cards SET body = ?, meta_json = ?, exported = 1 WHERE id = ?",
                        (new_body, json.dumps(meta, ensure_ascii=False), req.resolve_card_id),
                    )
                    resolved_ok = True

            conn.execute("DELETE FROM daily_reports WHERE record_date = ?", (sess["record_date"],))

        for tf in req.term_fixes:
            if tf.wrong.strip() and tf.right.strip():
                db.upsert_term_fix(tf.wrong.strip(), tf.right.strip(), tf.note.strip() or f"by {author_tag}")

        return {
            "ok": True,
            "author": author_tag,
            "inserted_card_ids": inserted_ids,
            "resolved_card": resolved_ok,
            "term_fixes_added": len(req.term_fixes),
        }

    @router.put("/day/{record_date}/report")
    def agent_writeback_day_report(record_date: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        _check_no_forbidden_words(json.dumps(payload, ensure_ascii=False))
        payload["record_date"] = record_date
        payload["updated_at"] = now_iso()
        headline = str(payload.get("headline") or f"{record_date} 全天复盘")
        exec_lines = payload.get("executive_summary") or []
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO daily_reports (record_date, headline, executive_summary, report_json, updated_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(record_date) DO UPDATE SET headline=excluded.headline, "
                "executive_summary=excluded.executive_summary, report_json=excluded.report_json, updated_at=excluded.updated_at",
                (record_date, headline, "\n".join(exec_lines), json.dumps(payload, ensure_ascii=False), payload["updated_at"]),
            )
        return {"ok": True, "record_date": record_date, "headline": headline}

    @router.post("/lexicon")
    def agent_upsert_lexicon(req: AgentHotwordUpsertRequest) -> Dict[str, Any]:
        _check_no_forbidden_words(req.rule_line, req.note, req.term_right)
        added_hw = False
        added_tf = False
        if req.rule_line.strip():
            db.upsert_hotword_rule(req.rule_line.strip(), req.note.strip() or f"by agent:{req.agent_name}")
            added_hw = True
        if req.term_wrong.strip() and req.term_right.strip():
            db.upsert_term_fix(req.term_wrong.strip(), req.term_right.strip(), req.note.strip() or f"by agent:{req.agent_name}")
            added_tf = True
        return {
            "ok": True,
            "added_hotword": added_hw,
            "added_term_fix": added_tf,
            "hotword_count": len(db.list_hotword_rules()),
            "term_fix_count": len(db.list_term_fixes()),
        }

    @router.get("/study")
    def agent_get_study_hub(subject: str = "") -> Dict[str, Any]:
        return build_study_hub_overview(db, subject_filter=subject.strip())

    @router.get("/today")
    def agent_get_today_hub(date: str = "") -> Dict[str, Any]:
        return build_today_hub_payload(db, cfg.get("context_plugins") or {}, target_date_str=date.strip())

    @router.get("/vocab")
    def agent_get_vocab(subject: str = "") -> Dict[str, Any]:
        return {"vocab_items": db.list_vocab_items(subject_filter=subject.strip())}

    @router.post("/inbox")
    def agent_add_inbox(payload: Dict[str, Any]) -> Dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise HTTPException(status_code=400, detail="待办标题不能为空")
        bucket = str(payload.get("bucket") or "personal_todo").strip()
        note = str(payload.get("note") or "").strip()
        priority = str(payload.get("priority") or "normal").strip()
        _check_no_forbidden_words(title, note)
        items = db.add_inbox_item(
            title=title,
            bucket=bucket,
            note=note,
            priority=priority,
            source_session_id=str(payload.get("source_session_id") or ""),
            source_seg_id=int(payload.get("source_seg_id") or 0),
            source_start_ms=int(payload.get("source_start_ms") or 0),
            source_time_label=str(payload.get("source_time_label") or ""),
            source_quote=str(payload.get("source_quote") or ""),
            source_title=str(payload.get("source_title") or ""),
        )
        return {"ok": True, "count": len(items), "inbox_items": items[:25]}

    @router.patch("/inbox/{item_id}")
    def agent_patch_inbox(item_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        _check_no_forbidden_words(
            str(payload.get("title") or ""),
            str(payload.get("note") or ""),
        )
        items = db.update_inbox_item(
            item_id,
            status=payload.get("status"),
            bucket=payload.get("bucket"),
            title=payload.get("title"),
            note=payload.get("note"),
            priority=payload.get("priority"),
            source_session_id=payload.get("source_session_id"),
            source_seg_id=payload.get("source_seg_id"),
            source_start_ms=payload.get("source_start_ms"),
            source_time_label=payload.get("source_time_label"),
            source_quote=payload.get("source_quote"),
            source_title=payload.get("source_title"),
        )
        return {
            "ok": True,
            "inbox_items": items[:25],
            "archived_inbox_items": db.list_archived_inbox_items()[:25],
        }

    @router.get("/session/{session_id}/refine-context")
    def agent_get_refine_context(session_id: str, include_paragraphs: bool = True) -> Dict[str, Any]:
        """Build a complete, self-contained External Agent Takeover context & acoustic diagnostic pack."""
        sess = db.get_session_detail(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail=f"找不到录音批次: {session_id}")

        diag = _compute_session_asr_diagnostics(sess)
        all_sessions = db.list_sessions()

        # 1. Auto-discover same-day sibling recordings (e.g., Mic Pro + Tablet dual-device backup!)
        sibling_sessions = []
        for s in all_sessions:
            if s["id"] != session_id and s["record_date"] == sess["record_date"]:
                sib_detail = db.get_session_detail(s["id"])
                sib_diag = _compute_session_asr_diagnostics(sib_detail) if sib_detail else {}
                sibling_sessions.append({
                    "id": s["id"],
                    "title": s["title"],
                    "time_span": f"{s['start_wall_time']}–{s['end_wall_time']}",
                    "duration_ms": s["duration_ms"],
                    "segment_count": s["segment_count"],
                    "mean_rms_db": sib_diag.get("mean_rms_db"),
                    "quality_grade": sib_diag.get("quality_grade"),
                })

        # 2. Cross-day course continuity (prior lectures of the same subject)
        subj = (sess.get("subject_name") or "").strip() or infer_fallback_subject(
            sess.get("matched_course") or "", sess.get("title") or "", sess.get("domain_context") or ""
        )
        tpl = (sess.get("subject_template") or "").strip()
        if tpl not in SUBJECT_TEMPLATES:
            tpl = infer_subject_template(subj, sess.get("title") or "", sess.get("domain_context") or "")

        prior_lectures = []
        if (sess.get("analysis_track") or "general") in ("study", "both") or subj:
            sh = build_study_hub_overview(db, subject_filter=subj)
            for lec in (sh.get("lectures") or []):
                if lec["id"] != session_id:
                    prior_lectures.append({
                        "id": lec["id"],
                        "record_date": lec["record_date"],
                        "title": lec["title"],
                        "one_line_takeaway": lec["one_line_takeaway"],
                    })
                    if len(prior_lectures) >= 5:
                        break

        # 3. Compact 4-line personal focus anchor (from focus_md when configured)
        try:
            th = build_today_hub_payload(db, cfg.get("context_plugins") or {}, target_date_str=sess["record_date"])
            focus_anchor = (th.get("focus_card") or {}).get("focus") or {}
        except Exception:
            focus_anchor = {}

        segs = sess.get("segments") or []
        suspect_segments = [
            {
                "seg_id": int(s["id"]),
                "rel_time": _fmt_rel_hms(int(s["start_ms"])),
                "wall_start": s.get("wall_start") or "",
                "rms_db": round(float(s.get("rms_db") or -32.0), 1),
                "text": s.get("text") or "",
            }
            for s in segs
            if float(s.get("rms_db") or -30.0) < -37.5
        ][:40]

        subj_res = ensure_fresh_subject_resource(db, subj) if subj else None
        raw_indexed = (subj_res or {}).get("indexed_files") or []
        courseware_docs = [f for f in raw_indexed if f.get("role") != "board_photo"]
        board_folder_files = [f for f in raw_indexed if f.get("role") == "board_photo"]

        data_dir_root = Path(cfg.get("data_dir") or "./data").resolve()
        sess_board_photos = []
        for m in (sess.get("media") or []):
            abs_m = str((data_dir_root / "sessions" / session_id / str(m.get("file_rel_path") or "")).resolve())
            sess_board_photos.append({
                "id": m.get("id"),
                "time_label": m.get("time_label") or "00:00:00",
                "offset_ms": m.get("offset_ms") or 0,
                "caption": m.get("caption") or "",
                "ocr_text": m.get("ocr_text") or "",
                "abs_path": abs_m,
            })

        return {
            "schema": "daytrace.refine_context.v2",
            "session": {
                "id": sess["id"],
                "title": sess["title"],
                "record_date": sess["record_date"],
                "start_wall_time": sess["start_wall_time"],
                "end_wall_time": sess["end_wall_time"],
                "analysis_track": sess.get("analysis_track") or "general",
                "subject_name": subj,
                "subject_template": tpl,
                "matched_course": sess.get("matched_course") or "",
                "active_study_version": sess.get("active_study_version") or 1,
                "merged_sources": sess.get("merged_sources") or [],
                "existing_study_notes": sess.get("study_notes") or {},
                "existing_structured_notes": sess.get("structured_notes") or {},
            },
            "asr_diagnostics": diag,
            "sibling_sessions": sibling_sessions,
            "prior_lectures": prior_lectures,
            "subject_resources": {
                **(subj_res or {}),
                "courseware_docs": courseware_docs,
                "board_photo_count": len(board_folder_files),
                "read_pages_endpoint": f"GET /api/agent/study/resource-content?subject={subj}&file_index=0&start_page=1&end_page=15",
            } if subj_res else None,
            "session_board_photos": sess_board_photos,
            "personal_focus": focus_anchor,
            "suspect_low_volume_segments": suspect_segments,
            "paragraphs": build_compact_paragraphs(segs) if include_paragraphs else [],
            "writeback_instructions": {
                "study_endpoint": f"POST /api/agent/sessions/{session_id}/writeback-study (MCP action='writeback_study')",
                "general_endpoint": f"POST /api/agent/sessions/{session_id}/writeback-general (MCP action='writeback_general')",
                "merge_endpoint": f"POST /api/agent/sessions/{session_id}/merge-secondary (MCP action='merge_sessions')",
                "courseware_endpoint": f"GET /api/agent/study/resource-content?subject={subj} (MCP action='read_courseware')",
                "rules": [
                    "凡属课程学习录音（有 subject_name 或 mode='classroom'），默认采用双产出（analysis_track='both'）：请务必同时写回「学科讲义」(writeback-study) 与「课堂纪要」(writeback-general，传 target_track='both')，绝不可只写讲义漏掉纪要！",
                    "【强制跨资料引证】subject_resources.courseware_docs 已提供本科目全部绑定课件/习题集/参考笔记的逐页索引 (page_index) 与短卷全文 (full_text_excerpt)，session_board_photos 提供了本堂课按时间挂载的黑板实拍路径。生成讲义前必须对照课件对应页（可调用 read_courseware 读取指定页全文或直接检视 PDF/板书原图），将老师的口述与官方课件符号、原题数值、板书推导严密对齐，并在 source_ref 标注精确页码！",
                    "【渐进式白话教学五铁律（反天书压缩规范）】① 严禁电报式压缩长句（绝不允许把三四个陌生术语塞进一句话）；② 必须在 concept_tutorials 中按『为什么学它 -> 日常实物直觉画面(+可选 svg_diagram 受力/几何图) -> 公式每个符号与单位逐一认脸 -> 大白话一步不跳推导 -> 10 秒简单数字小试手』从零讲透核心概念；③ 例题 worked_examples 严禁跳步合并计算，必须写清 given/find、svg_diagram、structured_steps 纵向对齐推导、加框结论与 physical_check！",
                    "所有 time_label 必须取自 paragraphs 真实出现的 [HH:MM:SS] 时间戳，严禁编造。",
                    "通用纪要 (writeback-general) 的 overview、outline_sections.items.points 等所有文字中凡出现数学符号或向量公式，同样必须用 $...$ 包裹以便 KaTeX 渲染。",
                    "若 sibling_sessions 存在同堂双机位备份录音，比对补全漏字后可调用 merge-secondary 将副录音安全归档并合入主录音。",
                    "对杂音过大确实听不清的片段，切勿脑补编造，直接填入 uncertain_ranges 诚实标注时间点与原因。",
                    "所有数学公式字段必须保持花括号 {} 与 \\left/\\right 严格配对，禁止使用任何全局禁用黑话词。",
                ],
            },
        }

    @router.post("/sessions/{session_id}/writeback-study")
    def agent_writeback_study_notes(session_id: str, req: AgentStudyWritebackRequest) -> Dict[str, Any]:
        """Validate, normalize, and persist External Agent refined Study Notes as a new version (`V_N · Agent 精修`)."""
        sess = db.get_session_detail(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail=f"找不到录音批次: {session_id}")

        _check_no_forbidden_words(
            req.session_title,
            req.lecture_title,
            req.one_line_takeaway,
            req.asr_quality_note,
            json.dumps(req.learning_roadmap, ensure_ascii=False),
            json.dumps(req.concept_tutorials, ensure_ascii=False),
            json.dumps(req.exam_signals, ensure_ascii=False),
            json.dumps(req.pitfall_table, ensure_ascii=False),
            json.dumps(req.formulas_and_theorems, ensure_ascii=False),
            json.dumps(req.worked_examples, ensure_ascii=False),
            json.dumps(req.practice_exercises, ensure_ascii=False),
            json.dumps(req.self_check_questions, ensure_ascii=False),
            json.dumps(req.language_passages, ensure_ascii=False),
            json.dumps(req.bilingual_glossary, ensure_ascii=False),
            json.dumps(req.assignments_and_deadlines, ensure_ascii=False),
            json.dumps(req.study_chapters, ensure_ascii=False),
            json.dumps([m.caption for m in req.media_captions], ensure_ascii=False),
        )

        if not req.one_line_takeaway.strip():
            raise HTTPException(status_code=422, detail="one_line_takeaway（一句话核心结论）不能为空")

        clean_agent = re.sub(r"[^a-zA-Z0-9_.\-\u4e00-\u9fff]", "", req.agent_name.strip()) or "agent"
        author_tag = clean_agent if clean_agent.startswith("agent:") else f"agent:{clean_agent}"

        validated_concepts = []
        for c in req.concept_tutorials:
            if not isinstance(c, dict):
                continue
            c_copy = dict(c)
            if c_copy.get("formula_latex"):
                c_copy["formula_latex"] = _validate_and_balance_latex(
                    str(c_copy.get("formula_latex") or ""), str(c_copy.get("title") or "")
                )
            if isinstance(c_copy.get("structured_steps"), list):
                s_clean = []
                for st in c_copy["structured_steps"]:
                    if isinstance(st, dict):
                        st_c = dict(st)
                        if st_c.get("latex_block"):
                            st_c["latex_block"] = _validate_and_balance_latex(
                                str(st_c["latex_block"]), str(c_copy.get("title") or "概念推导")
                            )
                        s_clean.append(st_c)
                c_copy["structured_steps"] = s_clean
            validated_concepts.append(c_copy)

        # Validate & balance every LaTeX formula before persisting
        validated_formulas = []
        for f in req.formulas_and_theorems:
            if not isinstance(f, dict):
                continue
            f_copy = dict(f)
            f_copy["latex"] = _validate_and_balance_latex(str(f.get("latex") or ""), str(f.get("name") or ""))
            validated_formulas.append(f_copy)

        validated_examples = []
        for ex in req.worked_examples:
            if not isinstance(ex, dict):
                continue
            ex_copy = dict(ex)
            if isinstance(ex_copy.get("structured_steps"), list):
                s_clean = []
                for st in ex_copy["structured_steps"]:
                    if isinstance(st, dict):
                        st_c = dict(st)
                        if st_c.get("latex_block"):
                            st_c["latex_block"] = _validate_and_balance_latex(
                                str(st_c["latex_block"]), str(ex_copy.get("problem") or "例题推导")
                            )
                        s_clean.append(st_c)
                ex_copy["structured_steps"] = s_clean
            if isinstance(ex_copy.get("comparison_cases"), list):
                cs_clean = []
                for cs in ex_copy["comparison_cases"]:
                    if isinstance(cs, dict):
                        cs_c = dict(cs)
                        if isinstance(cs_c.get("steps"), list):
                            cst_clean = []
                            for cst in cs_c["steps"]:
                                if isinstance(cst, dict):
                                    cst_c = dict(cst)
                                    if cst_c.get("latex_block"):
                                        cst_c["latex_block"] = _validate_and_balance_latex(
                                            str(cst_c["latex_block"]), str(cs_c.get("title") or "对照推导")
                                        )
                                    cst_clean.append(cst_c)
                            cs_c["steps"] = cst_clean
                        cs_clean.append(cs_c)
                ex_copy["comparison_cases"] = cs_clean
            if isinstance(ex_copy.get("variant_drill"), dict) and ex_copy["variant_drill"].get("latex_block"):
                vd_copy = dict(ex_copy["variant_drill"])
                vd_copy["latex_block"] = _validate_and_balance_latex(
                    str(vd_copy["latex_block"]), str(ex_copy.get("problem") or "补充变式")
                )
                ex_copy["variant_drill"] = vd_copy
            validated_examples.append(ex_copy)

        validated_practices = []
        for pe in req.practice_exercises:
            if not isinstance(pe, dict):
                continue
            pe_copy = dict(pe)
            if pe_copy.get("answer_latex"):
                pe_copy["answer_latex"] = _validate_and_balance_latex(
                    str(pe_copy["answer_latex"]), str(pe_copy.get("topic") or "巩固练习答案")
                )
            if isinstance(pe_copy.get("structured_steps"), list):
                ps_clean = []
                for pst in pe_copy["structured_steps"]:
                    if isinstance(pst, dict):
                        pst_c = dict(pst)
                        if pst_c.get("latex_block"):
                            pst_c["latex_block"] = _validate_and_balance_latex(
                                str(pst_c["latex_block"]), str(pe_copy.get("topic") or "巩固练习解析")
                            )
                        ps_clean.append(pst_c)
                pe_copy["structured_steps"] = ps_clean
            validated_practices.append(pe_copy)

        final_subj = (
            req.subject_name.strip()
            or (sess.get("subject_name") or "").strip()
            or infer_fallback_subject(sess.get("matched_course") or "", sess.get("title") or "", sess.get("domain_context") or "")
        )
        tpl_key = req.subject_template.strip()
        if tpl_key not in SUBJECT_TEMPLATES:
            tpl_key = (
                sess.get("subject_template")
                if sess.get("subject_template") in SUBJECT_TEMPLATES
                else infer_subject_template(final_subj, sess.get("title") or "", sess.get("domain_context") or "")
            )

        # Apply transcript segment corrections & global phonetic term fixes first
        corrected_cnt = _apply_agent_segment_and_term_fixes(
            db, session_id, author_tag, req.segment_corrections, req.term_fixes
        )

        synth_label = (
            f"Agent 精修（{clean_agent} · 双机位交叉核验）"
            if req.cross_verified_session_id.strip()
            else f"Agent 精修（{clean_agent} · 结合背景与上下文）"
        )
        raw_dict = {
            "lecture_title": req.lecture_title.strip() or req.session_title.strip() or sess.get("title") or "",
            "one_line_takeaway": req.one_line_takeaway.strip(),
            "learning_roadmap": req.learning_roadmap,
            "concept_tutorials": validated_concepts,
            "exam_signals": req.exam_signals,
            "pitfall_table": req.pitfall_table,
            "formulas_and_theorems": validated_formulas,
            "worked_examples": validated_examples,
            "practice_exercises": validated_practices,
            "self_check_questions": req.self_check_questions,
            "language_passages": req.language_passages,
            "bilingual_glossary": req.bilingual_glossary,
            "assignments_and_deadlines": req.assignments_and_deadlines,
            "study_chapters": req.study_chapters,
        }
        study_notes = _sanitize_and_enforce_template(
            raw_dict,
            template_key=tpl_key,
            final_subj=final_subj,
            fallback_title=sess.get("title") or "",
            synthesis_mode=synth_label,
        )

        ts = now_iso()
        study_notes["quality_audit"] = {
            "refined_by": author_tag,
            "refined_at": ts,
            "asr_quality_note": req.asr_quality_note.strip(),
            "cross_verified_session_id": req.cross_verified_session_id.strip(),
            "corrected_segment_count": corrected_cnt,
            "uncertain_ranges": [
                {"time_label": u.time_label.strip(), "note": u.note.strip()}
                for u in req.uncertain_ranges
                if u.time_label.strip() and u.note.strip()
            ],
        }

        existing_versions: List[Dict[str, Any]] = list(sess.get("study_versions") or [])
        if not existing_versions and (sess.get("study_notes") or {}).get("schema"):
            old_v1 = dict(sess["study_notes"])
            old_v1.setdefault("version_no", 1)
            old_v1.setdefault("version_label", "V1 · 初始提炼")
            existing_versions.append(old_v1)

        next_ver_no = max((int(v.get("version_no") or 0) for v in existing_versions), default=0) + 1
        study_notes["version_no"] = next_ver_no
        study_notes["version_label"] = (
            f"V{next_ver_no} · 双源精修" if req.cross_verified_session_id.strip() else f"V{next_ver_no} · Agent精修"
        )
        existing_versions.append(study_notes)

        cur_track = (sess.get("analysis_track") or "general").strip()
        has_gen = bool((sess.get("structured_notes") or {}).get("overview"))
        if cur_track == "general" or (cur_track == "study" and has_gen):
            new_track = "both"
        elif cur_track in ("study", "both"):
            new_track = cur_track
        else:
            new_track = "both"
        new_title = req.session_title.strip() or sess.get("title") or study_notes["lecture_title"]

        cal_start = req.calibrated_wall_start.strip()
        new_wall_start = sess["start_wall_time"]
        new_wall_end = sess["end_wall_time"]
        if cal_start and re.match(r"^\d{2}:\d{2}:\d{2}$", cal_start):
            new_wall_start = cal_start
            base_dt = dt.datetime.fromisoformat(f"{sess['record_date']}T{cal_start}")
            end_dt = base_dt + dt.timedelta(milliseconds=int(sess.get("duration_ms") or 0))
            new_wall_end = end_dt.strftime("%H:%M:%S")

        with db.connect() as conn:
            conn.execute(
                "UPDATE sessions SET title=?, start_wall_time=?, end_wall_time=?, subject_name=?, subject_template=?, analysis_track=?, "
                "study_notes_json=?, study_versions_json=?, active_study_version=?, updated_at=? WHERE id=?",
                (
                    new_title,
                    new_wall_start,
                    new_wall_end,
                    final_subj,
                    tpl_key,
                    new_track,
                    json.dumps(study_notes, ensure_ascii=False),
                    json.dumps(existing_versions, ensure_ascii=False),
                    next_ver_no,
                    ts,
                    session_id,
                ),
            )
            if new_wall_start != sess["start_wall_time"]:
                base_dt = dt.datetime.fromisoformat(f"{sess['record_date']}T{new_wall_start}")
                seg_rows = conn.execute(
                    "SELECT id, start_ms, end_ms FROM segments WHERE session_id = ?", (session_id,)
                ).fetchall()
                conn.executemany(
                    "UPDATE segments SET wall_start = ?, wall_end = ? WHERE id = ?",
                    [
                        (
                            (base_dt + dt.timedelta(milliseconds=int(sr["start_ms"]))).strftime("%H:%M:%S"),
                            (base_dt + dt.timedelta(milliseconds=int(sr["end_ms"]))).strftime("%H:%M:%S"),
                            sr["id"],
                        )
                        for sr in seg_rows
                    ],
                )
            for mc in req.media_captions:
                cap_txt = mc.caption.strip()
                if not cap_txt:
                    continue
                if mc.media_id > 0:
                    conn.execute(
                        "UPDATE session_media SET caption = ? WHERE id = ? AND session_id = ?",
                        (cap_txt, mc.media_id, session_id),
                    )
                elif mc.file_rel_path.strip():
                    conn.execute(
                        "UPDATE session_media SET caption = ? WHERE file_rel_path = ? AND session_id = ?",
                        (cap_txt, mc.file_rel_path.strip(), session_id),
                    )
            conn.execute("DELETE FROM daily_reports WHERE record_date IN (?, ?)", (sess["record_date"], f"{sess['record_date']}::study"))

        vocab_synced = 0
        if req.sync_glossary_to_vocab:
            for g in study_notes.get("bilingual_glossary") or []:
                if g.get("term"):
                    db.upsert_vocab_item({
                        "term": g["term"],
                        "phonetic": g.get("phonetic") or "",
                        "lang_note": g.get("lang_note") or "",
                        "meaning": g.get("meaning") or "",
                        "collocation": g.get("collocation") or "",
                        "context_sentence": g.get("context_sentence") or "",
                        "subject_name": final_subj,
                        "session_id": session_id,
                        "record_date": sess["record_date"],
                        "time_label": g.get("time_label") or "00:00:00",
                        "start_ms": int(g.get("start_ms") or 0),
                    })
                    vocab_synced += 1

        return {
            "ok": True,
            "session_id": session_id,
            "title": new_title,
            "version_no": next_ver_no,
            "version_label": study_notes["version_label"],
            "corrected_segment_count": corrected_cnt,
            "concept_count": len(study_notes.get("concept_tutorials") or []),
            "exam_signal_count": len(study_notes.get("exam_signals") or []),
            "formula_count": len(study_notes.get("formulas_and_theorems") or []),
            "vocab_synced": vocab_synced,
        }

    @router.post("/sessions/{session_id}/writeback-general")
    def agent_writeback_general_notes(session_id: str, req: AgentGeneralWritebackRequest) -> Dict[str, Any]:
        """Validate and persist External Agent refined General Review structured notes & cards."""
        sess = db.get_session_detail(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail=f"找不到录音批次: {session_id}")

        _check_no_forbidden_words(
            req.session_title,
            req.auto_title,
            req.overview,
            req.asr_quality_note,
            json.dumps(req.key_takeaways, ensure_ascii=False),
            json.dumps(req.outline_sections, ensure_ascii=False),
            json.dumps(req.todos, ensure_ascii=False),
        )
        for c in req.cards:
            _check_no_forbidden_words(c.title, c.body, c.evidence_quote)

        clean_agent = re.sub(r"[^a-zA-Z0-9_.\-\u4e00-\u9fff]", "", req.agent_name.strip()) or "agent"
        author_tag = clean_agent if clean_agent.startswith("agent:") else f"agent:{clean_agent}"
        corrected_cnt = _apply_agent_segment_and_term_fixes(
            db, session_id, author_tag, req.segment_corrections, req.term_fixes
        )

        ts = now_iso()
        structured_notes = {
            "auto_title": req.auto_title.strip() or req.session_title.strip() or sess.get("title") or "",
            "overview": req.overview.strip(),
            "key_takeaways": [str(x).strip() for x in req.key_takeaways if str(x).strip()],
            "outline_sections": req.outline_sections,
            "todos": req.todos,
            "chapters": req.chapters,
            "quality_audit": {
                "refined_by": author_tag,
                "refined_at": ts,
                "asr_quality_note": req.asr_quality_note.strip(),
                "cross_verified_session_id": req.cross_verified_session_id.strip(),
                "corrected_segment_count": corrected_cnt,
                "uncertain_ranges": [
                    {"time_label": u.time_label.strip(), "note": u.note.strip()}
                    for u in req.uncertain_ranges
                    if u.time_label.strip() and u.note.strip()
                ],
            },
            "updated_at": ts,
        }

        new_title = req.session_title.strip() or sess.get("title") or structured_notes["auto_title"]
        inserted_ids: List[int] = []
        with db.connect() as conn:
            if req.cards:
                conn.execute("DELETE FROM insight_cards WHERE session_id = ? AND approved = 0", (session_id,))
                for c in req.cards:
                    meta_str = json.dumps({"author": author_tag, "written_at": ts}, ensure_ascii=False)
                    cur = conn.execute(
                        "INSERT INTO insight_cards (session_id, category, title, body, evidence_quote, wall_time, meta_json, approved, exported, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?)",
                        (
                            session_id,
                            c.category.strip() or "daily_review",
                            c.title.strip(),
                            c.body.strip(),
                            c.evidence_quote.strip(),
                            c.wall_time.strip(),
                            meta_str,
                            ts,
                        ),
                    )
                    inserted_ids.append(int(cur.lastrowid))
            next_track = (
                req.target_track.strip()
                if req.target_track.strip() in ("general", "study", "both")
                else (sess.get("analysis_track") or "general")
            )
            conn.execute(
                "UPDATE sessions SET title = ?, analysis_track = ?, structured_notes_json = ?, updated_at = ? WHERE id = ?",
                (new_title, next_track, json.dumps(structured_notes, ensure_ascii=False), ts, session_id),
            )
            conn.execute("DELETE FROM daily_reports WHERE record_date = ?", (sess["record_date"],))

        return {
            "ok": True,
            "session_id": session_id,
            "title": new_title,
            "corrected_segment_count": corrected_cnt,
            "inserted_card_ids": inserted_ids,
        }

    @router.post("/ingest")
    def agent_ingest_audio(req: AgentIngestRequest) -> Dict[str, Any]:
        collected: List[Path] = []
        for raw_p in req.paths:
            p = Path(raw_p.strip().strip('"'))
            if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS:
                collected.append(p)
            elif p.is_dir():
                for child in sorted(p.rglob("*")):
                    if child.is_file() and child.suffix.lower() in AUDIO_EXTENSIONS and not child.name.startswith("._"):
                        collected.append(child)
        if not collected:
            raise HTTPException(status_code=400, detail="指定路径下未找到受支持的音频文件")
        eff_track = req.analysis_track
        if (req.subject_name.strip() or req.mode == "classroom") and eff_track in ("general", "study"):
            eff_track = "both"
        detail = ingest_fn(
            collected,
            title=req.title,
            manual_start_time=req.manual_start_time,
            mode=req.mode,
            asr_engine=req.asr_engine,
            scene_hint=req.scene_hint,
            analysis_track=eff_track,
            subject_name=req.subject_name,
            subject_template=req.subject_template,
            delete_device_originals=False,
            skip_llm=req.skip_llm,
            gain_boost_db=req.gain_boost_db,
        )
        return {
            "ok": True,
            "session_id": detail["id"],
            "title": detail["title"],
            "record_date": detail["record_date"],
            "duration_ms": detail["duration_ms"],
            "segment_count": len(detail.get("segments") or []),
            "insight_count": len(detail.get("insights") or []),
        }

    @router.post("/sessions/{primary_id}/merge-secondary")
    def agent_merge_secondary_session(primary_id: str, req: AgentMergeSessionsRequest) -> Dict[str, Any]:
        _check_no_forbidden_words(req.note)
        data_dir = Path(cfg.get("data_dir") or (Path(__file__).resolve().parent.parent / "data"))
        try:
            return merge_secondary_session_into_primary(
                db,
                data_dir=data_dir,
                primary_id=primary_id,
                secondary_id=req.secondary_session_id,
                note=req.note,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/study/resources")
    def agent_bind_subject_resources(req: AgentSubjectResourceRequest) -> Dict[str, Any]:
        _check_no_forbidden_words(req.subject_name, req.notes)
        try:
            res = index_subject_resource_folders(
                db,
                subject_name=req.subject_name,
                folder_paths=req.folder_paths,
                notes=req.notes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "resource": res}

    @router.post("/study/resources/rescan")
    def agent_rescan_subject_resources(payload: Dict[str, Any]) -> Dict[str, Any]:
        subj = str(payload.get("subject_name") or "").strip()
        try:
            res = rescan_subject_resources(db, subj)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, **res}

    @router.get("/study/resource-content")
    def agent_read_subject_courseware(
        subject: str = Query(..., description="目标科目名称"),
        file_index: int = Query(default=0, ge=0, description="在 courseware_docs 中的序号"),
        start_page: int = Query(default=1, ge=1),
        end_page: int = Query(default=15, ge=1),
        q: str = Query(default="", description="可选跨全部绑定课件/笔记全文检索关键词"),
    ) -> Dict[str, Any]:
        try:
            return read_subject_courseware_pages(
                db,
                subject_name=subject,
                file_index=file_index,
                start_page=start_page,
                end_page=end_page,
                query=q,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.get("/study/lesson-context")
    def agent_get_lesson_plan_context(subject: str = Query(..., description="目标科目名称")) -> Dict[str, Any]:
        subj = subject.strip()
        if not subj:
            raise HTTPException(status_code=400, detail="subject 不能为空")
        hub = build_study_hub_overview(db, subject_filter=subj)
        lecture_details = []
        for lec in reversed(hub.get("lectures") or []):
            det = db.get_session_detail(lec["id"])
            sn = (det or {}).get("study_notes") or {}
            lecture_details.append({
                "id": lec["id"],
                "record_date": lec["record_date"],
                "title": lec["title"],
                "lecture_title": sn.get("lecture_title") or lec["title"],
                "one_line_takeaway": sn.get("one_line_takeaway") or "",
                "concept_tutorials": sn.get("concept_tutorials") or [],
                "exam_signals": sn.get("exam_signals") or [],
                "formulas_and_theorems": sn.get("formulas_and_theorems") or [],
                "worked_examples": sn.get("worked_examples") or [],
                "bilingual_glossary": sn.get("bilingual_glossary") or [],
            })
        return {
            "schema": "daytrace.lesson_context.v2",
            "subject_name": subj,
            "subject_resources": ensure_fresh_subject_resource(db, subj),
            "lecture_count": len(lecture_details),
            "lectures_chronological": lecture_details,
            "existing_lesson_plans": db.list_lesson_plans(subject_filter=subj),
            "pedagogy_rules": [
                "教案 sections 必须先讲 intuition（物理直觉比喻 + 可选 svg_diagram 示意图）与 symbols（每个符号含义与单位），再给公式与 key_points，绝不堆砌裸公式。",
                "刷题 practice_items 的 solution_steps 严禁跳步合并计算！必须先给 concept_recap（本题用到的原理回顾），再把建系读坐标、三角函数代值、叉积对角相乘、移项化简逐行拆开写清。",
                "同一科目若有按章节拆分的复习教案（如 Ch.1 与 Ch.2），title 开头写清章节（如 '第2章复习与靶向刷题：...'）以便前端标签栏直观切换。",
            ],
        }

    @router.post("/study/lesson-plan")
    def agent_writeback_lesson_plan(req: AgentLessonPlanWritebackRequest) -> Dict[str, Any]:
        _check_no_forbidden_words(
            req.subject_name,
            req.title,
            req.scope_label,
            req.summary,
            json.dumps(req.source_refs, ensure_ascii=False),
            json.dumps(req.sections, ensure_ascii=False),
            json.dumps(req.practice_items, ensure_ascii=False),
            json.dumps(req.checklist, ensure_ascii=False),
        )
        ptype = req.plan_type.strip().lower()
        if ptype not in ("review", "preview"):
            raise HTTPException(status_code=422, detail="plan_type 必须为 'review' 或 'preview'")

        clean_agent = re.sub(r"[^a-zA-Z0-9_.\-\u4e00-\u9fff]", "", req.agent_name.strip()) or "external"
        author_tag = clean_agent if clean_agent.startswith("agent:") else f"agent:{clean_agent}"

        norm_sections = []
        for sec in req.sections:
            if not isinstance(sec, dict) or not str(sec.get("title") or "").strip():
                continue
            sc = dict(sec)
            if sc.get("formula_latex"):
                sc["formula_latex"] = _validate_and_balance_latex(str(sc["formula_latex"]), str(sc.get("title") or ""))
            if sc.get("svg_diagram"):
                sc["svg_diagram"] = sanitize_pedagogy_svg(sc["svg_diagram"])
            if isinstance(sc.get("structured_steps"), list):
                for st in sc["structured_steps"]:
                    if isinstance(st, dict) and st.get("latex_block"):
                        st["latex_block"] = _validate_and_balance_latex(str(st["latex_block"]), str(sc.get("title") or ""))
            norm_sections.append(sc)

        norm_practice = []
        for idx, item in enumerate(req.practice_items, 1):
            if not isinstance(item, dict) or not str(item.get("question") or "").strip():
                continue
            pi = dict(item)
            pi.setdefault("id", f"q_{idx}")
            if pi.get("answer_latex"):
                pi["answer_latex"] = _validate_and_balance_latex(str(pi["answer_latex"]), f"练习题{idx}")
            if pi.get("svg_diagram"):
                pi["svg_diagram"] = sanitize_pedagogy_svg(pi["svg_diagram"])
            if isinstance(pi.get("structured_steps"), list):
                for st in pi["structured_steps"]:
                    if isinstance(st, dict) and st.get("latex_block"):
                        st["latex_block"] = _validate_and_balance_latex(str(st["latex_block"]), f"练习题{idx}")
            if isinstance(pi.get("comparison_cases"), list):
                for cs in pi["comparison_cases"]:
                    if isinstance(cs, dict) and isinstance(cs.get("steps"), list):
                        for cst in cs["steps"]:
                            if isinstance(cst, dict) and cst.get("latex_block"):
                                cst["latex_block"] = _validate_and_balance_latex(str(cst["latex_block"]), f"练习题{idx}")
            norm_practice.append(pi)

        saved = db.save_lesson_plan({
            "id": req.id.strip(),
            "subject_name": req.subject_name.strip(),
            "plan_type": ptype,
            "title": req.title.strip(),
            "scope_label": req.scope_label.strip(),
            "summary": req.summary.strip(),
            "source_refs": [str(x).strip() for x in req.source_refs if str(x).strip()],
            "sections": norm_sections,
            "practice_items": norm_practice,
            "checklist": req.checklist,
            "author": author_tag,
        })
        return {
            "ok": True,
            "lesson_plan": saved,
            "section_count": len(norm_sections),
            "practice_count": len(norm_practice),
        }

    return router
