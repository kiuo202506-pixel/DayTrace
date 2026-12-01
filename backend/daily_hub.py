# -*- coding: utf-8 -*-
"""
daily_hub.py —— All-Day Aggregated Lifelog Dashboard (Daily Hub) + Standalone Single-File HTML Exporter.

Design synthesis inspired by:
  - Limitless Pendant: 24-hour chronological Timeline Chapters across fragmented sessions
  - Plaud Web: Multi-view Executive Summary + Hierarchical Mind Map Tree
  - Lark Minutes / Tingwu: Speaker Talk-Time Breakdown + Bidirectional Action & Commitment Matrix
  - Granola: Voice-Trigger Highlights elevated as primary structural anchors

Also defines the standardized `DayPacket` <-> `DayReport` JSON schema so external Desktop Agents
(Antigravity / Tencent WorkBuddy / Claude Code) or multi-vendor LLM APIs can read/write seamlessly.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .db import Database, now_iso
from .postprocess import _call_llm_json, _read_focus_snippet, build_wearer_speech_diagnostics

SCENE_LABELS = {
    "classroom": "课堂学习",
    "fde_research": "业务调研",
    "team_sync": "项目协作",
    "creator_topic": "内容选题",
    "daily_review": "日常复盘",
    "auto": "日常对话",
}

PRIVATE_CATEGORIES = {"focus_audit", "speech_coach", "agent_task"}


def _effective_scene_key(sess: Dict[str, Any]) -> str:
    if sess.get("matched_course") or sess.get("mode") == "classroom":
        return "classroom"
    hint = (sess.get("scene_hint") or "auto").strip()
    if hint and hint != "auto":
        return hint
    return "daily_review"


def _fmt_hm_duration(ms: int) -> str:
    sec = max(int(round(ms / 1000.0)), 0)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}h {m:02d}m"
    if m > 0:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def list_recorded_days(db: Database, include_study: bool = False) -> List[Dict[str, Any]]:
    """
    Return recorded dates ordered newest first.
    - When `include_study=False` (default): returns dates with general/both sessions, plus `study_count` metadata.
    - When `include_study=True`: unifies segmented classroom/study lectures on the same date into Daily Hub too.
    """
    with db.connect() as conn:
        all_rows = conn.execute(
            "SELECT id, record_date, title, duration_ms, speech_duration_ms, start_wall_time, end_wall_time, "
            "COALESCE(analysis_track, 'general') AS track, COALESCE(subject_name, '') AS subject_name, "
            "COALESCE(matched_course, '') AS matched_course "
            "FROM sessions ORDER BY record_date DESC, start_wall_time ASC, created_at ASC"
        ).fetchall()

        rep_rows = {
            r["record_date"]: r["headline"]
            for r in conn.execute("SELECT record_date, headline FROM daily_reports").fetchall()
        }
        tag_rows = conn.execute(
            "SELECT s.record_date, COALESCE(s.analysis_track, 'general') AS track, COUNT(*) AS cnt "
            "FROM segments g JOIN sessions s ON s.id = g.session_id WHERE g.voice_tag != '' "
            "GROUP BY s.record_date, COALESCE(s.analysis_track, 'general')"
        ).fetchall()
        todo_rows = conn.execute(
            "SELECT s.record_date, COALESCE(s.analysis_track, 'general') AS track, COUNT(*) AS cnt "
            "FROM insight_cards c JOIN sessions s ON s.id = c.session_id WHERE c.category IN ('todo', 'commitment') "
            "GROUP BY s.record_date, COALESCE(s.analysis_track, 'general')"
        ).fetchall()

    tag_map: Dict[str, Dict[str, int]] = {}
    for r in tag_rows:
        tag_map.setdefault(r["record_date"], {})[r["track"]] = int(r["cnt"])
    todo_map: Dict[str, Dict[str, int]] = {}
    for r in todo_rows:
        todo_map.setdefault(r["record_date"], {})[r["track"]] = int(r["cnt"])

    by_date: Dict[str, List[Dict[str, Any]]] = {}
    for r in all_rows:
        by_date.setdefault(r["record_date"], []).append(dict(r))

    out: List[Dict[str, Any]] = []
    for rdate in sorted(by_date.keys(), reverse=True):
        day_all = by_date[rdate]
        study_list = [x for x in day_all if x["track"] == "study"]
        gen_list = [x for x in day_all if x["track"] != "study"]
        selected = day_all if include_study else gen_list
        if not selected:
            continue

        courses = sorted({(x["subject_name"] or x["matched_course"]).strip() for x in day_all if (x["subject_name"] or x["matched_course"]).strip()})
        cache_key = f"{rdate}::study" if (include_study and study_list) else rdate
        headline = (rep_rows.get(cache_key) or "").strip()
        if not headline and not include_study:
            headline = (rep_rows.get(rdate) or "").strip()
        if not headline and include_study and study_list and not gen_list:
            c_txt = "、".join(f"《{c}》" for c in courses[:2]) if courses else "分段课程"
            headline = f"{c_txt}共 {len(study_list)} 讲同日合辑"

        t_counts = tag_map.get(rdate, {})
        td_counts = todo_map.get(rdate, {})
        tag_total = sum(v for k, v in t_counts.items() if include_study or k != "study")
        todo_total = sum(v for k, v in td_counts.items() if include_study or k != "study")

        starts = [x["start_wall_time"] for x in selected if x.get("start_wall_time")]
        ends = [x["end_wall_time"] for x in selected if x.get("end_wall_time")]
        out.append(
            {
                "record_date": rdate,
                "session_count": len(selected),
                "general_count": len(gen_list),
                "study_count": len(study_list),
                "course_names": courses,
                "total_duration_ms": sum(int(x["duration_ms"] or 0) for x in selected),
                "speech_duration_ms": sum(int(x["speech_duration_ms"] or 0) for x in selected),
                "first_time": min(starts) if starts else "",
                "last_time": max(ends) if ends else "",
                "headline": headline,
                "voice_tag_count": tag_total,
                "todo_count": todo_total,
            }
        )
    return out


def build_day_packet(db: Database, record_date: str, include_study: bool = False) -> Dict[str, Any]:
    """
    Exportable `DayPacket` structure containing sessions, speaker-labeled segments,
    voice triggers, and per-session cards/study_notes for a given date.
    """
    with db.connect() as conn:
        if include_study:
            s_rows = conn.execute(
                "SELECT * FROM sessions WHERE record_date = ? "
                "ORDER BY start_wall_time ASC, title ASC, created_at ASC",
                (record_date,),
            ).fetchall()
        else:
            s_rows = conn.execute(
                "SELECT * FROM sessions WHERE record_date = ? AND COALESCE(analysis_track, 'general') != 'study' "
                "ORDER BY start_wall_time ASC, created_at ASC",
                (record_date,),
            ).fetchall()
    sessions = [db.get_session_detail(r["id"]) for r in s_rows]
    sessions = [s for s in sessions if s is not None]
    speakers = db.list_speakers()
    return {
        "schema": "daytrace.day_packet.v1",
        "record_date": record_date,
        "include_study": include_study,
        "speakers": speakers,
        "sessions": sessions,
    }


def _build_course_rollup(sessions: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    study_sessions = [
        s for s in sessions
        if (s.get("analysis_track") in {"study", "both"} or s.get("mode") == "classroom" or s.get("study_notes"))
        and isinstance(s.get("study_notes"), dict)
    ]
    if not study_sessions:
        return None

    by_subj: Dict[str, List[Dict[str, Any]]] = {}
    for s in study_sessions:
        sn = s.get("study_notes") or {}
        subj = (s.get("subject_name") or sn.get("subject_name") or s.get("matched_course") or "课堂讲义").strip()
        by_subj.setdefault(subj, []).append(s)

    subj_groups: List[Dict[str, Any]] = []
    for subj, s_list in by_subj.items():
        lectures = []
        signals = []
        formulas = []
        assignments = []
        seen_sig = set()
        seen_fm = set()
        seen_hw = set()
        for s in s_list:
            sn = s.get("study_notes") or {}
            lectures.append(
                {
                    "session_id": s["id"],
                    "title": s["title"],
                    "lecture_title": (sn.get("lecture_title") or s["title"]).strip(),
                    "start_time": (s.get("start_wall_time") or "")[:5],
                    "duration_ms": int(s.get("speech_duration_ms") or s.get("duration_ms") or 0),
                    "one_line_takeaway": (sn.get("one_line_takeaway") or "").strip(),
                }
            )
            for sig in sn.get("exam_signals") or []:
                pt = (sig.get("point") or "").strip()
                if pt and pt[:36] not in seen_sig:
                    seen_sig.add(pt[:36])
                    signals.append(
                        {
                            "session_id": s["id"],
                            "session_title": s["title"],
                            "importance": sig.get("importance") or "重点",
                            "point": pt,
                            "pitfall": (sig.get("pitfall") or "").strip(),
                            "time_label": sig.get("time_label") or "",
                            "start_ms": int(sig.get("start_ms") or 0),
                        }
                    )
            for fm in sn.get("formulas_and_theorems") or []:
                nm = (fm.get("name") or "").strip()
                ltx = (fm.get("latex") or "").strip()
                if (nm or ltx) and (nm, ltx[:30]) not in seen_fm:
                    seen_fm.add((nm, ltx[:30]))
                    formulas.append(
                        {
                            "session_id": s["id"],
                            "session_title": s["title"],
                            "name": nm or "核心公式",
                            "latex": ltx,
                            "condition": (fm.get("condition") or "").strip(),
                            "time_label": fm.get("time_label") or "",
                            "start_ms": int(fm.get("start_ms") or 0),
                        }
                    )
            for hw in sn.get("assignments_and_deadlines") or []:
                tk = (hw.get("task") or "").strip()
                if tk and tk[:32] not in seen_hw:
                    seen_hw.add(tk[:32])
                    assignments.append(
                        {
                            "session_id": s["id"],
                            "session_title": s["title"],
                            "task": tk,
                            "deadline": (hw.get("deadline") or "").strip(),
                            "time_label": hw.get("time_label") or "",
                            "start_ms": int(hw.get("start_ms") or 0),
                        }
                    )

        subj_groups.append(
            {
                "subject_name": subj,
                "lecture_count": len(s_list),
                "total_duration_ms": sum(int(x.get("speech_duration_ms") or x.get("duration_ms") or 0) for x in s_list),
                "lectures": lectures,
                "exam_signals": signals[:10],
                "formulas": formulas[:8],
                "assignments": assignments[:8],
            }
        )

    return {
        "lecture_count": len(study_sessions),
        "subjects": subj_groups,
    }


def synthesize_daily_report(
    db: Database,
    record_date: str,
    cfg: Dict[str, Any],
    force_llm: bool = False,
    allow_live_llm: bool = True,
    include_study: bool = False,
) -> Dict[str, Any]:
    """
    Aggregate sessions on `record_date` into a unified `DayReport` (Daily Hub).
    When `include_study=True`, unifies segmented classroom lectures on the same date into a single-day panorama.
    """
    packet = build_day_packet(db, record_date, include_study=include_study)
    sessions: List[Dict[str, Any]] = packet["sessions"]
    speakers: List[Dict[str, Any]] = packet["speakers"]
    spk_color_map = {s["name"]: s["color"] for s in speakers}
    wearer = next((s for s in speakers if s.get("is_wearer")), None)
    wearer_name = wearer["name"] if wearer else ""
    has_study_sessions = any((s.get("analysis_track") or "general") == "study" for s in sessions)
    cache_key = f"{record_date}::study" if (include_study and has_study_sessions) else record_date
    course_rollup = _build_course_rollup(sessions) if include_study else None

    if not sessions:
        return {
            "schema": "daytrace.day_report.v1",
            "record_date": record_date,
            "include_study": include_study,
            "headline": f"{record_date} 暂无录音记录",
            "executive_summary": [],
            "metrics": {
                "session_count": 0,
                "segment_count": 0,
                "total_duration_ms": 0,
                "speech_duration_ms": 0,
                "voice_trigger_count": 0,
                "verified_ratio": 0.0,
                "scene_breakdown": [],
                "speaker_breakdown": [],
            },
            "course_rollup": None,
            "timeline_chapters": [],
            "commitments": {"mine": [], "theirs": []},
            "highlights_and_ideas": [],
            "mindmap_tree": {"label": f"{record_date} 全天脉络", "children": []},
            "private_diagnostics": {"focus_audit": [], "speech_summary": ""},
            "updated_at": now_iso(),
        }

    # Check cached LLM synthesis if not forcing refresh
    cached_llm: Dict[str, Any] = {}
    if not force_llm:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT report_json FROM daily_reports WHERE record_date = ?", (cache_key,)
            ).fetchone()
            if row and row["report_json"]:
                try:
                    cached_llm = json.loads(row["report_json"])
                    if cached_llm.get("schema") == "daytrace.day_report.v1" and cached_llm.get("metrics"):
                        cached_llm["record_date"] = record_date
                        cached_llm["include_study"] = include_study
                        cached_llm["course_rollup"] = course_rollup
                        return cached_llm
                except Exception:
                    cached_llm = {}

    # 1. Exact Factual Metrics: Talk-Time Breakdown & Scene Breakdown
    all_segments: List[Dict[str, Any]] = []
    all_cards: List[Dict[str, Any]] = []
    scene_dur: Dict[str, Dict[str, Any]] = {}
    spk_dur: Dict[str, Dict[str, Any]] = {}

    total_dur_ms = 0
    speech_dur_ms = 0
    palette_fallback = ["#2563EB", "#0D9488", "#D97706", "#7C3AED", "#E11D48", "#4F46E5"]

    for sess in sessions:
        total_dur_ms += int(sess.get("duration_ms") or 0)
        s_speech = int(sess.get("speech_duration_ms") or 0)
        speech_dur_ms += s_speech

        sc_key = _effective_scene_key(sess)
        sc_lbl = sess.get("matched_course") or SCENE_LABELS.get(sc_key, "日常复盘")
        bucket = scene_dur.setdefault(
            sc_lbl, {"scene_key": sc_key, "label": sc_lbl, "duration_ms": 0, "session_count": 0}
        )
        bucket["duration_ms"] += max(s_speech, int(sess.get("duration_ms") or 0))
        bucket["session_count"] += 1

        for seg in sess.get("segments") or []:
            seg_copy = dict(seg)
            seg_copy["session_title"] = sess["title"]
            all_segments.append(seg_copy)
            dur = max(int(seg["end_ms"]) - int(seg["start_ms"]), 300)
            sname = seg.get("speaker_name") or "未分轨"
            sb = spk_dur.setdefault(
                sname,
                {
                    "speaker_name": sname,
                    "color": spk_color_map.get(sname)
                    or palette_fallback[len(spk_dur) % len(palette_fallback)],
                    "is_wearer": 1 if (wearer_name and sname == wearer_name) else 0,
                    "duration_ms": 0,
                    "segment_count": 0,
                    "char_count": 0,
                },
            )
            sb["duration_ms"] += dur
            sb["segment_count"] += 1
            sb["char_count"] += len(seg.get("text") or "")

        for card in sess.get("insights") or []:
            c_copy = dict(card)
            c_copy["session_title"] = sess["title"]
            all_cards.append(c_copy)

    sum_spk_ms = max(sum(v["duration_ms"] for v in spk_dur.values()), 1)
    speaker_breakdown = sorted(spk_dur.values(), key=lambda x: x["duration_ms"], reverse=True)
    for item in speaker_breakdown:
        item["ratio"] = round(item["duration_ms"] / sum_spk_ms, 4)

    sum_sc_ms = max(sum(v["duration_ms"] for v in scene_dur.values()), 1)
    scene_breakdown = sorted(scene_dur.values(), key=lambda x: x["duration_ms"], reverse=True)
    for item in scene_breakdown:
        item["ratio"] = round(item["duration_ms"] / sum_sc_ms, 4)

    verified_cnt = sum(
        1 for s in all_segments if s.get("is_manual_verified") or s.get("match_state") in {"auto", "classroom"}
    )
    trig_segs = [s for s in all_segments if s.get("voice_tag")]

    # 2. Chronological Chapters (Limitless-style Day Ribbon)
    timeline_chapters: List[Dict[str, Any]] = []
    for sess in sessions:
        s_cards = sess.get("insights") or []
        public_cards = [c for c in s_cards if c["category"] not in PRIVATE_CATEGORIES]
        bullets: List[str] = []
        sn = sess.get("study_notes") if isinstance(sess.get("study_notes"), dict) else None
        if sn:
            if sn.get("one_line_takeaway"):
                bullets.append(str(sn["one_line_takeaway"]).strip())
            for sig in (sn.get("exam_signals") or [])[:3]:
                pt = (sig.get("point") or "").strip()
                if pt:
                    bullets.append(f"[{sig.get('importance') or '重点'}] {pt}")
        if not bullets:
            for c in public_cards[:4]:
                first_line = (c.get("body") or "").splitlines()[0].strip().lstrip("•-* ")
                bullets.append(f"{c['title']}：{first_line[:90]}" if first_line else c["title"])
        if not bullets:
            for seg in (sess.get("segments") or [])[:3]:
                bullets.append(f"{seg['speaker_name']}：{seg['text'][:75]}")

        quotes = []
        for seg in sess.get("segments") or []:
            if seg.get("voice_tag") or len(quotes) < 2:
                quotes.append(
                    {
                        "segment_id": seg["id"],
                        "session_id": sess["id"],
                        "wall_start": seg["wall_start"],
                        "speaker_name": seg["speaker_name"],
                        "text": seg["text"],
                        "voice_tag": seg.get("voice_tag") or "",
                    }
                )
            if len(quotes) >= 4:
                break

        sc_key = _effective_scene_key(sess)
        timeline_chapters.append(
            {
                "id": sess["id"],
                "session_id": sess["id"],
                "start_time": sess["start_wall_time"],
                "end_time": sess["end_wall_time"],
                "duration_ms": int(sess.get("speech_duration_ms") or sess.get("duration_ms") or 0),
                "title": sess["title"],
                "scene_key": sc_key,
                "scene_label": sess.get("subject_name") or sess.get("matched_course") or SCENE_LABELS.get(sc_key, "日常复盘"),
                "analysis_track": sess.get("analysis_track") or "general",
                "segment_count": len(sess.get("segments") or []),
                "summary_bullets": bullets,
                "key_quotes": quotes,
            }
        )

    # 3. Deterministic Baseline Extraction of Bidirectional Commitments, Highlights & Private Diagnostics
    mine_todos: List[Dict[str, Any]] = []
    their_todos: List[Dict[str, Any]] = []
    highlights_and_ideas: List[Dict[str, Any]] = []
    focus_audit_notes: List[str] = []

    other_spk_names = [s["name"] for s in speakers if not s.get("is_wearer")]

    for c in all_cards:
        cat = c["category"]
        txt_combined = f"{c['title']} {c['body']}"
        if cat in {"todo", "commitment"}:
            # Attribute to counterparty if another known person is subject of commitment
            matched_other = next(
                (
                    nm
                    for nm in other_spk_names
                    if (
                        f"{nm}承诺" in txt_combined
                        or f"{nm}负责" in txt_combined
                        or f"{nm}答应" in txt_combined
                        or (c.get("evidence_quote", "").startswith(f"{nm}:"))
                    )
                ),
                "",
            )
            entry = {
                "id": f"card_{c['id']}",
                "title": c["title"],
                "detail": c["body"],
                "owner": matched_other or (wearer_name or "我方"),
                "session_id": c["session_id"],
                "session_title": c["session_title"],
                "wall_time": c.get("wall_time") or "",
                "evidence_quote": c.get("evidence_quote") or "",
            }
            if matched_other:
                their_todos.append(entry)
            else:
                mine_todos.append(entry)
        elif cat in {"highlight", "idea", "course_card", "fde_factcheck"}:
            highlights_and_ideas.append(
                {
                    "id": f"hl_{c['id']}",
                    "category": cat,
                    "title": c["title"],
                    "body": c["body"],
                    "session_id": c["session_id"],
                    "wall_time": c.get("wall_time") or "",
                    "evidence_quote": c.get("evidence_quote") or "",
                }
            )
        elif cat == "focus_audit":
            focus_audit_notes.append(f"{c['title']}：{c['body']}")

    # Surface classroom assignments/notices when unifying segmented courses into Daily Hub
    if course_rollup:
        seen_mine_titles = {x["title"][:24] for x in mine_todos}
        hw_idx = 0
        for sg in course_rollup.get("subjects") or []:
            for hw in sg.get("assignments") or []:
                hw_idx += 1
                hw_title = f"[{sg['subject_name']}] {hw['task']}"
                if hw_title[:24] not in seen_mine_titles:
                    seen_mine_titles.add(hw_title[:24])
                    mine_todos.append(
                        {
                            "id": f"study_hw_{hw_idx}",
                            "title": hw_title,
                            "detail": f"时间节点：{hw['deadline']}" if hw.get("deadline") else f"来自《{hw['session_title']}》",
                            "owner": wearer_name or "我方",
                            "session_id": hw["session_id"],
                            "session_title": hw["session_title"],
                            "wall_time": hw.get("time_label") or "",
                            "evidence_quote": "",
                        }
                    )

    # Ensure every voice-triggered segment is surfaced if not already covered
    seen_quotes = {h.get("evidence_quote", "")[:20] for h in highlights_and_ideas}
    for ts_seg in trig_segs:
        if ts_seg["text"][:20] not in seen_quotes:
            highlights_and_ideas.append(
                {
                    "id": f"trig_{ts_seg['id']}",
                    "category": "highlight",
                    "title": f"口令标记「{ts_seg['voice_tag']}」",
                    "body": f"{ts_seg['speaker_name']}：{ts_seg['text']}",
                    "session_id": ts_seg["session_id"],
                    "wall_time": ts_seg["wall_start"],
                    "evidence_quote": ts_seg["text"],
                }
            )

    # All-day wearer speech diagnostics (strictly kept in private_diagnostics)
    speech_diag = build_wearer_speech_diagnostics(all_segments, wearer_name) if wearer_name else None
    speech_summary = speech_diag["body"] if speech_diag else ""

    # 4. Optional Map-Reduce LLM Synthesis for Headline, Executive Summary, Clean Commitments & Mindmap
    llm_cfg = cfg.get("llm") or {}
    headline = cached_llm.get("headline") or ""
    exec_summary: List[str] = cached_llm.get("executive_summary") or []
    mindmap_tree: Dict[str, Any] = cached_llm.get("mindmap_tree") or {}
    llm_commitments = cached_llm.get("commitments")

    llm_pending = False
    if (force_llm or not headline) and llm_cfg.get("api_key"):
        if not allow_live_llm:
            llm_pending = True
        else:
            try:
                focus_ctx = _read_focus_snippet(cfg.get("context_plugins") or {})
                chapter_digest = []
                for ch in timeline_chapters:
                    q_lines = "\n".join(
                        f"  [{q['wall_start']}] {q['speaker_name']}: {q['text']}" for q in ch["key_quotes"]
                    )
                    b_lines = "\n".join(f"  - {b}" for b in ch["summary_bullets"])
                    chapter_digest.append(
                        f"### 时段 {ch['start_time']}–{ch['end_time']} 《{ch['title']}》 ({ch['scene_label']})\n"
                        f"要点：\n{b_lines}\n关键原话：\n{q_lines}"
                    )
                prompt = (
                    f"请将 {record_date} 全天的多段随身录音汇总为一份结论先行、事实清晰的「单日总看板 JSON」。\n"
                    "要求：直白说人话，严禁公文套话和抽象管理黑话，数字和时间点必须忠实于原记录。\n"
                    "严格输出如下 JSON 结构：\n"
                    "{\n"
                    '  "headline": "一句话定调今日最核心进展与待推进重点（不超过36字）",\n'
                    '  "executive_summary": ["核心事实结论1", "核心事实结论2", "核心事实结论3"],\n'
                    '  "commitments": {\n'
                    '    "mine": [{"title": "我方待办动作", "detail": "具体交付要求与对象", "owner": "本人", "wall_time": "HH:MM:SS", "evidence_quote": "原话"}],\n'
                    '    "theirs": [{"title": "协作方承诺事项", "detail": "对方答应提供的条件或动作", "owner": "对方姓名", "wall_time": "HH:MM:SS", "evidence_quote": "原话"}]\n'
                    "  },\n"
                    '  "mindmap_tree": {\n'
                    '    "label": "今日复盘总览",\n'
                    '    "children": [\n'
                    '      {"label": "议题/时段名", "children": [{"label": "关键结论或行动项"}]}\n'
                    "    ]\n"
                    "  },\n"
                    '  "focus_audit": ["对照个人主线的偏航提醒或取舍建议（仅内部复盘可见）"]\n'
                    "}\n\n"
                    f"{focus_ctx}\n\n"
                    "【全天分段记录摘要】\n" + "\n\n".join(chapter_digest)
                )
                llm_out = _call_llm_json(prompt, llm_cfg)
                if llm_out:
                    headline = (llm_out.get("headline") or "").strip() or headline
                    if isinstance(llm_out.get("executive_summary"), list) and llm_out["executive_summary"]:
                        exec_summary = [str(x).strip() for x in llm_out["executive_summary"] if str(x).strip()]
                    if isinstance(llm_out.get("mindmap_tree"), dict) and llm_out["mindmap_tree"].get("children"):
                        mindmap_tree = llm_out["mindmap_tree"]
                    if isinstance(llm_out.get("commitments"), dict):
                        llm_commitments = llm_out["commitments"]
                    if isinstance(llm_out.get("focus_audit"), list) and llm_out["focus_audit"]:
                        focus_audit_notes = [str(x).strip() for x in llm_out["focus_audit"] if str(x).strip()]
            except Exception:
                pass

    # Deterministic fallbacks if offline / no LLM
    if not headline:
        top_titles = "、".join(ch["title"] for ch in timeline_chapters[:2])
        headline = f"完成 {len(sessions)} 段音轨归档（{top_titles}），共提取 {len(mine_todos) + len(their_todos)} 项行动待办"

    if not exec_summary:
        for ch in timeline_chapters[:4]:
            lead = ch["summary_bullets"][0] if ch["summary_bullets"] else ch["title"]
            exec_summary.append(f"[{ch['start_time'][:5]}] {lead}")

    if llm_commitments and (llm_commitments.get("mine") or llm_commitments.get("theirs")):
        final_commitments = {
            "mine": [
                {
                    "id": f"lm_{i}",
                    "title": it.get("title") or "待办事项",
                    "detail": it.get("detail") or "",
                    "owner": it.get("owner") or wearer_name or "我方",
                    "session_id": sessions[0]["id"],
                    "wall_time": it.get("wall_time") or "",
                    "evidence_quote": it.get("evidence_quote") or "",
                }
                for i, it in enumerate(llm_commitments.get("mine") or [])
            ],
            "theirs": [
                {
                    "id": f"lt_{i}",
                    "title": it.get("title") or "外部协同项",
                    "detail": it.get("detail") or "",
                    "owner": it.get("owner") or "协作方",
                    "session_id": sessions[0]["id"],
                    "wall_time": it.get("wall_time") or "",
                    "evidence_quote": it.get("evidence_quote") or "",
                }
                for i, it in enumerate(llm_commitments.get("theirs") or [])
            ],
        }
    else:
        final_commitments = {"mine": mine_todos, "theirs": their_todos}

    if not mindmap_tree or not mindmap_tree.get("children"):
        mindmap_tree = {
            "label": f"{record_date} 全天脉络",
            "children": [
                {
                    "label": f"{ch['start_time'][:5]} {ch['title'][:18]}",
                    "children": [{"label": b[:42]} for b in ch["summary_bullets"][:3]],
                }
                for ch in timeline_chapters
            ],
        }

    report = {
        "schema": "daytrace.day_report.v1",
        "record_date": record_date,
        "include_study": include_study,
        "headline": headline,
        "executive_summary": exec_summary,
        "metrics": {
            "session_count": len(sessions),
            "segment_count": len(all_segments),
            "total_duration_ms": total_dur_ms,
            "speech_duration_ms": speech_dur_ms,
            "voice_trigger_count": len(trig_segs),
            "verified_ratio": round(verified_cnt / max(len(all_segments), 1), 4),
            "scene_breakdown": scene_breakdown,
            "speaker_breakdown": speaker_breakdown,
        },
        "course_rollup": course_rollup,
        "timeline_chapters": timeline_chapters,
        "commitments": final_commitments,
        "highlights_and_ideas": highlights_and_ideas,
        "mindmap_tree": mindmap_tree,
        "private_diagnostics": {
            "focus_audit": focus_audit_notes,
            "speech_summary": speech_summary,
        },
        "llm_pending": llm_pending,
        "updated_at": now_iso(),
    }

    if not llm_pending:
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO daily_reports (record_date, headline, executive_summary, report_json, updated_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(record_date) DO UPDATE SET headline=excluded.headline, "
                "executive_summary=excluded.executive_summary, report_json=excluded.report_json, updated_at=excluded.updated_at",
                (
                    cache_key,
                    headline,
                    "\n".join(exec_summary),
                    json.dumps(report, ensure_ascii=False),
                    report["updated_at"],
                ),
            )

    return report


def _render_mindmap_html(node: Dict[str, Any], depth: int = 0) -> str:
    label = html.escape(str(node.get("label") or ""))
    children = node.get("children") or []
    if not children:
        return f'<li class="mm-leaf"><span>{label}</span></li>'
    inner = "".join(_render_mindmap_html(ch, depth + 1) for ch in children)
    open_attr = "open" if depth < 2 else ""
    return (
        f'<li class="mm-branch">'
        f"<details {open_attr}><summary><span>{label}</span></summary>"
        f"<ul>{inner}</ul></details></li>"
    )


def render_standalone_daily_html(
    db: Database,
    record_date: str,
    cfg: Dict[str, Any],
    preset: str = "personal",  # 'personal' | 'external'
    custom_title: str = "",
    included_session_ids: Optional[List[str]] = None,
    include_transcript: bool = False,
    include_mindmap: bool = True,
    include_study: bool = False,
) -> Dict[str, Any]:
    """
    Build a zero-dependency, offline-ready, print-friendly single-file `.html` dashboard.
    - `personal`: Full daily lifelog review including private focus audit & speech diagnostics.
    - `external`: Clean executive/team report — filters to checked sessions, strips private diagnostics & raw chatter.
    """
    report = synthesize_daily_report(db, record_date, cfg, force_llm=False, include_study=include_study)
    packet = build_day_packet(db, record_date, include_study=include_study)
    all_sessions = packet["sessions"]

    selected_set = set(included_session_ids) if included_session_ids is not None else {s["id"] for s in all_sessions}
    filtered_sessions = [s for s in all_sessions if s["id"] in selected_set]
    filtered_chapters = [ch for ch in report["timeline_chapters"] if ch["session_id"] in selected_set]

    is_external = preset == "external"
    mode_badge = "对外精简汇报" if is_external else "个人全量复盘"
    doc_title = custom_title.strip() or (
        f"{record_date} 事项进展与行动对齐汇报" if is_external else f"{record_date} DayTrace 每日音轨总看板"
    )

    # Recompute speaker bar & duration strictly over selected sessions so external report numbers match 100%!
    total_speech_ms = sum(int(s.get("speech_duration_ms") or s.get("duration_ms") or 0) for s in filtered_sessions)
    spk_totals: Dict[str, Dict[str, Any]] = {}
    palette = ["#2563EB", "#0D9488", "#D97706", "#7C3AED", "#E11D48", "#4F46E5"]
    spk_colors = {s["name"]: s["color"] for s in packet["speakers"]}
    total_segs = 0
    for s in filtered_sessions:
        for seg in s.get("segments") or []:
            total_segs += 1
            nm = seg.get("speaker_name") or "未分轨"
            dur = max(int(seg["end_ms"]) - int(seg["start_ms"]), 300)
            entry = spk_totals.setdefault(
                nm,
                {
                    "name": nm,
                    "color": spk_colors.get(nm) or palette[len(spk_totals) % len(palette)],
                    "dur": 0,
                    "cnt": 0,
                },
            )
            entry["dur"] += dur
            entry["cnt"] += 1

    sum_spk = max(sum(x["dur"] for x in spk_totals.values()), 1)
    spk_list = sorted(spk_totals.values(), key=lambda x: x["dur"], reverse=True)

    mine_list = [
        c for c in report["commitments"]["mine"] if (not c.get("session_id") or c["session_id"] in selected_set)
    ]
    theirs_list = [
        c for c in report["commitments"]["theirs"] if (not c.get("session_id") or c["session_id"] in selected_set)
    ]
    hl_list = [
        h for h in report["highlights_and_ideas"] if (not h.get("session_id") or h["session_id"] in selected_set)
    ]

    # Build HTML fragments
    exec_items_html = "".join(f"<li>{html.escape(line)}</li>" for line in report["executive_summary"])

    spk_bar_segs = "".join(
        f'<div style="width:{max(x["dur"]/sum_spk*100, 2):.1f}%;background:{html.escape(x["color"])}" '
        f'title="{html.escape(x["name"])}: {_fmt_hm_duration(x["dur"])}"></div>'
        for x in spk_list
    )
    spk_legend_html = "".join(
        f'<span class="legend-pill"><i style="background:{html.escape(x["color"])}"></i>'
        f'<b>{html.escape(x["name"])}</b> {round(x["dur"]/sum_spk*100)}% ({x["cnt"]}句)</span>'
        for x in spk_list
    )

    chapters_html_parts = []
    for ch in filtered_chapters:
        b_html = "".join(f"<li>{html.escape(b)}</li>" for b in ch["summary_bullets"])
        q_html = ""
        if not is_external or ch["key_quotes"]:
            q_rows = "".join(
                f'<div class="quote-row"><span class="mono">{html.escape(q["wall_start"])}</span> '
                f'<strong>{html.escape(q["speaker_name"])}</strong>：{html.escape(q["text"])}</div>'
                for q in ch["key_quotes"][: (2 if is_external else 4)]
            )
            if q_rows:
                q_html = f'<div class="quotes-box">{q_rows}</div>'
        chapters_html_parts.append(
            f'<article class="chapter-card searchable">'
            f'<div class="ch-time"><span class="mono">{html.escape(ch["start_time"][:5])} – {html.escape(ch["end_time"][:5])}</span>'
            f'<span class="scene-tag">{html.escape(ch["scene_label"])}</span></div>'
            f'<div class="ch-body"><h3>{html.escape(ch["title"])}</h3>'
            f"<ul>{b_html}</ul>{q_html}</div></article>"
        )
    chapters_html = "".join(chapters_html_parts) or '<p class="muted">未勾选任何时段章节。</p>'

    def _todo_rows(items: List[Dict[str, Any]], prefix: str) -> str:
        if not items:
            return '<p class="muted">暂无记录项</p>'
        out = []
        for idx, it in enumerate(items):
            cid = f"{record_date}_{prefix}_{idx}"
            meta = f"{it.get('owner') or ''} · {it.get('wall_time') or ''}".strip(" ·")
            quote = (
                f'<div class="todo-quote">原话：{html.escape(it["evidence_quote"])}</div>'
                if it.get("evidence_quote") and not is_external
                else ""
            )
            out.append(
                f'<label class="todo-item searchable">'
                f'<input type="checkbox" data-store-id="{html.escape(cid)}" />'
                f'<div><div class="todo-title">{html.escape(it["title"])}'
                f'{f" <span class=todo-meta>({html.escape(meta)})</span>" if meta else ""}</div>'
                f'<div class="todo-detail">{html.escape(it.get("detail") or "")}</div>{quote}</div></label>'
            )
        return "".join(out)

    highlights_html = ""
    if hl_list:
        cards = "".join(
            f'<div class="hl-card searchable"><div class="hl-head"><b>{html.escape(h["title"])}</b>'
            f'<span class="mono">{html.escape(h.get("wall_time") or "")}</span></div>'
            f'<p>{html.escape(h["body"])}</p></div>'
            for h in hl_list
        )
        highlights_html = f'<section class="section-block"><h2>三、重点标记与核查记录</h2><div class="hl-grid">{cards}</div></section>'

    mindmap_section = ""
    if include_mindmap and report.get("mindmap_tree"):
        mm_html = _render_mindmap_html(report["mindmap_tree"])
        mindmap_section = (
            f'<section class="section-block"><h2>四、事项脉络结构树</h2>'
            f'<div class="mm-container"><ul class="mm-root">{mm_html}</ul></div></section>'
        )

    private_section = ""
    if not is_external:
        priv = report.get("private_diagnostics") or {}
        audits = "".join(f"<li>{html.escape(a)}</li>" for a in (priv.get("focus_audit") or []))
        sp_txt = html.escape(priv.get("speech_summary") or "").replace("\n", "<br/>")
        if audits or sp_txt:
            private_section = (
                f'<section class="section-block private-box"><h2>五、个人内审与表达复盘（仅个人版可见）</h2>'
                f'{f"<ul>{audits}</ul>" if audits else ""}'
                f'{f"<p class=speech-box>{sp_txt}</p>" if sp_txt else ""}</section>'
            )

    transcript_section = ""
    if include_transcript and filtered_sessions:
        sess_blocks = []
        for s in filtered_sessions:
            lines = "".join(
                f'<div class="tr-line searchable"><span class="mono">{html.escape(g["wall_start"])}</span>'
                f'<b>{html.escape(g["speaker_name"])}</b><span>{html.escape(g["text"])}</span></div>'
                for g in (s.get("segments") or [])
            )
            sess_blocks.append(
                f'<details class="tr-details"><summary>{html.escape(s["start_wall_time"][:5])} '
                f'{html.escape(s["title"])}（共 {len(s.get("segments") or [])} 句）</summary>'
                f'<div class="tr-list">{lines}</div></details>'
            )
        transcript_section = (
            f'<section class="section-block"><h2>附录：分轨原话备查</h2>{"".join(sess_blocks)}</section>'
        )

    full_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{html.escape(doc_title)}</title>
<style>
  :root {{
    --bg: #F8FAFC; --surface: #FFFFFF; --text: #0F172A; --muted: #64748B;
    --border: #E2E8F0; --accent: #2563EB; --accent-soft: #EFF6FF; --subtle: #F1F5F9;
  }}
  html.dark {{
    --bg: #0B0C0E; --surface: #131519; --text: #F1F5F9; --muted: #94A3B8;
    --border: #23272F; --accent: #3B82F6; --accent-soft: rgba(59,130,246,0.12); --subtle: #1A1D24;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
    background: var(--bg); color: var(--text); line-height: 1.6; -webkit-font-smoothing: antialiased;
  }}
  .container {{ max-width: 1040px; margin: 0 auto; padding: 36px 24px 72px; }}
  .topbar {{
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px;
    margin-bottom: 24px; padding-bottom: 16px; border-bottom: 1px solid var(--border);
  }}
  .badge {{
    display: inline-flex; align-items: center; padding: 3px 10px; border-radius: 999px;
    font-size: 12px; font-weight: 600; background: var(--accent-soft); color: var(--accent);
  }}
  .toolbar {{ display: flex; align-items: center; gap: 8px; }}
  .toolbar input {{
    padding: 6px 12px; border-radius: 999px; border: 1px solid var(--border);
    background: var(--surface); color: var(--text); font-size: 12px; width: 190px;
  }}
  .btn {{
    padding: 6px 12px; border-radius: 10px; border: 1px solid var(--border);
    background: var(--surface); color: var(--text); font-size: 12px; font-weight: 500; cursor: pointer;
  }}
  .hero {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 20px;
    padding: 28px; margin-bottom: 24px; box-shadow: 0 1px 3px rgba(15,23,42,0.03);
  }}
  .hero h1 {{ margin: 8px 0 10px; font-size: 24px; letter-spacing: -0.02em; }}
  .headline {{ font-size: 15px; font-weight: 600; color: var(--accent); margin: 0 0 14px; }}
  .exec-list {{ margin: 0; padding-left: 18px; font-size: 14px; }}
  .exec-list li {{ margin-bottom: 6px; }}
  .kpi-row {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-top: 20px;
  }}
  .kpi {{ background: var(--subtle); border-radius: 14px; padding: 12px 16px; }}
  .kpi span {{ display: block; font-size: 11px; color: var(--muted); }}
  .kpi strong {{ font-size: 18px; font-variant-numeric: tabular-nums; }}
  .spk-bar {{
    display: flex; height: 10px; border-radius: 999px; overflow: hidden; margin: 18px 0 10px; gap: 2px;
  }}
  .legend-wrap {{ display: flex; flex-wrap: wrap; gap: 8px; }}
  .legend-pill {{
    display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted);
    background: var(--subtle); padding: 3px 10px; border-radius: 999px;
  }}
  .legend-pill i {{ width: 8px; height: 8px; border-radius: 50%; display: inline-block; }}
  .section-block {{ margin-top: 28px; }}
  .section-block h2 {{ font-size: 16px; margin: 0 0 14px; letter-spacing: -0.01em; }}
  .chapter-card {{
    display: grid; grid-template-columns: 150px 1fr; gap: 18px; background: var(--surface);
    border: 1px solid var(--border); border-radius: 16px; padding: 18px 20px; margin-bottom: 12px;
  }}
  @media (max-width: 680px) {{ .chapter-card {{ grid-template-columns: 1fr; gap: 8px; }} }}
  .ch-time {{ display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: var(--muted); }}
  .scene-tag {{
     align-self: flex-start; background: var(--subtle); color: var(--text);
    padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 500;
  }}
  .ch-body h3 {{ margin: 0 0 8px; font-size: 15px; }}
  .ch-body ul {{ margin: 0; padding-left: 18px; font-size: 13.5px; }}
  .quotes-box {{
    margin-top: 10px; padding: 10px 12px; background: var(--subtle); border-radius: 10px; font-size: 12px;
  }}
  .quote-row {{ margin-bottom: 4px; color: var(--muted); }}
  .quote-row:last-child {{ margin-bottom: 0; }}
  .todo-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
  @media (max-width: 760px) {{ .todo-grid {{ grid-template-columns: 1fr; }} }}
  .todo-col {{ background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 18px; }}
  .todo-col h3 {{ margin: 0 0 12px; font-size: 14px; }}
  .todo-item {{
    display: flex; align-items: flex-start; gap: 10px; padding: 10px 0;
    border-top: 1px solid var(--border); cursor: pointer; font-size: 13px;
  }}
  .todo-item:first-of-type {{ border-top: none; padding-top: 2px; }}
  .todo-item input:checked + div .todo-title {{ text-decoration: line-through; opacity: 0.55; }}
  .todo-title {{ font-weight: 600; }}
  .todo-meta {{ font-weight: 400; font-size: 11px; color: var(--muted); }}
  .todo-detail {{ color: var(--muted); font-size: 12.5px; margin-top: 2px; }}
  .todo-quote {{ font-size: 11.5px; color: var(--muted); margin-top: 4px; font-style: italic; }}
  .hl-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; }}
  .hl-card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px; }}
  .hl-head {{ display: flex; justify-content: space-between; gap: 8px; font-size: 13.5px; margin-bottom: 6px; }}
  .hl-card p {{ margin: 0; font-size: 12.5px; color: var(--muted); white-space: pre-line; }}
  .mm-container {{ background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 18px 22px; }}
  .mm-root, .mm-root ul {{ list-style: none; padding-left: 20px; margin: 6px 0; border-left: 1.5px solid var(--border); }}
  .mm-root {{ border-left: none; padding-left: 0; }}
  .mm-branch summary {{ cursor: pointer; font-weight: 600; font-size: 13.5px; padding: 3px 0; }}
  .mm-leaf {{ font-size: 13px; color: var(--muted); padding: 3px 0; position: relative; }}
  .private-box {{
    background: var(--surface); border: 1px dashed var(--border); border-radius: 16px; padding: 18px 22px;
  }}
  .speech-box {{ font-size: 13px; color: var(--muted); margin: 10px 0 0; }}
  .tr-details {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 12px 16px; margin-bottom: 8px; }}
  .tr-details summary {{ cursor: pointer; font-weight: 600; font-size: 13px; }}
  .tr-list {{ margin-top: 10px; font-size: 12.5px; }}
  .tr-line {{ display: flex; gap: 10px; padding: 4px 0; border-top: 1px solid var(--subtle); }}
  .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-variant-numeric: tabular-nums; }}
  .muted {{ color: var(--muted); font-size: 13px; }}
  @media print {{
    body {{ background: #fff; color: #000; }}
    .toolbar {{ display: none !important; }}
    .container {{ max-width: 100%; padding: 0; }}
    .hero, .chapter-card, .todo-col, .hl-card, .mm-container {{ break-inside: avoid; box-shadow: none; }}
  }}
</style>
</head>
<body>
  <div class="container">
    <div class="topbar">
      <div>
        <span class="badge">{mode_badge}</span>
        <span class="mono muted" style="margin-left:8px">生成于 {html.escape(now_iso()[:16].replace("T", " "))}</span>
      </div>
      <div class="toolbar">
        <input type="search" id="kwFilter" placeholder="筛选关键字..." oninput="filterReport(this.value)" />
        <button class="btn" onclick="document.documentElement.classList.toggle('dark')">切换深浅色</button>
        <button class="btn" onclick="window.print()">打印 / 存为 PDF</button>
      </div>
    </div>

    <section class="hero">
      <div class="mono muted">{html.escape(record_date)} · 共纳入 {len(filtered_sessions)} 段记录</div>
      <h1>{html.escape(doc_title)}</h1>
      <p class="headline">{html.escape(report["headline"])}</p>
      <ul class="exec-list">{exec_items_html}</ul>

      <div class="kpi-row">
        <div class="kpi"><span>有效对话时长</span><strong>{_fmt_hm_duration(total_speech_ms)}</strong></div>
        <div class="kpi"><span>纳入时段批次</span><strong>{len(filtered_sessions)} 段 / {total_segs} 句</strong></div>
        <div class="kpi"><span>我方待办事项</span><strong>{len(mine_list)} 项</strong></div>
        <div class="kpi"><span>外部协同承诺</span><strong>{len(theirs_list)} 项</strong></div>
      </div>

      <div class="spk-bar">{spk_bar_segs}</div>
      <div class="legend-wrap">{spk_legend_html}</div>
    </section>

    <section class="section-block">
      <h2>一、全天时段章节纪要</h2>
      {chapters_html}
    </section>

    <section class="section-block">
      <h2>二、双向行动待办与协同承诺</h2>
      <div class="todo-grid">
        <div class="todo-col">
          <h3>我方推进事项 ({len(mine_list)})</h3>
          {_todo_rows(mine_list, "m")}
        </div>
        <div class="todo-col">
          <h3>协作方承诺配合 ({len(theirs_list)})</h3>
          {_todo_rows(theirs_list, "t")}
        </div>
      </div>
    </section>

    {highlights_html}
    {mindmap_section}
    {private_section}
    {transcript_section}
  </div>

  <script>
    (function() {{
      document.querySelectorAll('input[data-store-id]').forEach(function(cb) {{
        var key = 'dt_todo_' + cb.getAttribute('data-store-id');
        cb.checked = localStorage.getItem(key) === '1';
        cb.addEventListener('change', function() {{
          localStorage.setItem(key, cb.checked ? '1' : '0');
        }});
      }});
    }})();
    function filterReport(q) {{
      var kw = (q || '').trim().toLowerCase();
      document.querySelectorAll('.searchable').forEach(function(el) {{
        el.style.display = (!kw || el.textContent.toLowerCase().indexOf(kw) !== -1) ? '' : 'none';
      }});
    }}
  </script>
</body>
</html>
"""

    suffix = "对外汇报" if is_external else "个人复盘"
    filename = f"DayTrace_{record_date}_{suffix}.html"
    exports_dir = Path(cfg["data_dir"]) / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    out_path = exports_dir / filename
    out_path.write_text(full_html, encoding="utf-8")

    return {
        "path": str(out_path),
        "filename": filename,
        "preset": preset,
        "html": full_html,
    }
