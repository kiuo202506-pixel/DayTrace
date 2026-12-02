# -*- coding: utf-8 -*-
"""
plugin_engine.py —— Declarative Mod / Extension Registry, Bento Layout Composer,
Theme Token Store, Classroom Notice Collector & 100% Isolated Demo Mode Engine.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .db import Database
from .postprocess import _fmt_rel_hms

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILTIN_PLUGINS_DIR = REPO_ROOT / "plugins"

DEFAULT_TODAY_WIDGETS: List[Dict[str, Any]] = [
    {"id": "todo", "title": "待办事项与录音待确认抽屉", "column": "left", "enabled": True, "builtin": True},
    {"id": "schedule", "title": "今日排课与日程", "column": "right", "enabled": True, "builtin": True},
    {"id": "focus", "title": "阶段主线概览", "column": "right", "enabled": True, "builtin": True},
    {"id": "vocab_flash", "title": "课堂生词速刷卡", "column": "left", "enabled": False, "mod_id": "widget-vocab-flash"},
    {"id": "focus_timer", "title": "深度专注计时器", "column": "right", "enabled": False, "mod_id": "widget-focus-timer"},
    {"id": "esp32_dock", "title": "ESP32 桌面底座联调卡", "column": "right", "enabled": False, "mod_id": "widget-esp32-dock"},
]

DEFAULT_THEME_PREFS: Dict[str, Any] = {
    "accent": "#0071E3",
    "surface": "frosted",   # frosted | flat | warm
    "radius": "rounded",    # rounded | sharp
}


def state_file_path(cfg: Dict[str, Any]) -> Path:
    data_dir = Path(cfg.get("data_dir") or (REPO_ROOT / "data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "ui_and_mods_state.json"


def _scan_mod_manifests(cfg: Dict[str, Any], demo_mode: bool = False) -> List[Dict[str, Any]]:
    roots: List[tuple[Path, str]] = [(BUILTIN_PLUGINS_DIR, "builtin")]
    priv_dir_str = (cfg.get("private_plugins_dir") or "").strip()
    if priv_dir_str and not demo_mode:
        priv_p = Path(priv_dir_str)
        if priv_p.is_dir():
            roots.append((priv_p, "private"))

    manifests: List[Dict[str, Any]] = []
    seen_ids = set()
    for r_path, scope in roots:
        if not r_path.is_dir():
            continue
        for sub in sorted(r_path.iterdir()):
            mf = sub / "manifest.json"
            if not (sub.is_dir() and mf.is_file()):
                continue
            try:
                meta = json.loads(mf.read_text(encoding="utf-8"))
            except Exception:
                continue
            mid = str(meta.get("id") or sub.name).strip()
            if not mid or mid in seen_ids or not re.fullmatch(r"^[A-Za-z0-9_\-]{2,64}$", mid):
                continue
            seen_ids.add(mid)
            manifests.append({**meta, "id": mid, "_scope": scope})
    return manifests


def _build_all_widget_defs(cfg: Dict[str, Any], demo_mode: bool = False) -> List[Dict[str, Any]]:
    defs = [dict(d) for d in DEFAULT_TODAY_WIDGETS]
    known_ids = {d["id"] for d in defs}
    for meta in _scan_mod_manifests(cfg, demo_mode=demo_mode):
        if meta.get("kind") == "widget" and meta.get("widget_id"):
            wid = str(meta["widget_id"]).strip()
            if wid and wid not in known_ids:
                known_ids.add(wid)
                defs.append({
                    "id": wid,
                    "title": str(meta.get("name") or wid),
                    "column": "right",
                    "enabled": bool(meta.get("enabled_by_default", meta.get("_scope") == "private")),
                    "mod_id": meta["id"],
                })
    return defs


def load_ui_mods_state(cfg: Dict[str, Any]) -> Dict[str, Any]:
    fp = state_file_path(cfg)
    raw: Dict[str, Any] = {}
    if fp.is_file():
        try:
            raw = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            raw = {}

    enabled_mods: Dict[str, bool] = dict(raw.get("enabled_mods") or {})
    saved_widgets: List[Dict[str, Any]] = list(raw.get("today_widgets") or [])
    all_defs = _build_all_widget_defs(cfg, demo_mode=False)
    defs_by_id = {d["id"]: d for d in all_defs}

    # Ensure mod default_on is reflected in enabled_mods if never touched
    for meta in _scan_mod_manifests(cfg, demo_mode=False):
        mid = meta["id"]
        if mid not in enabled_mods:
            enabled_mods[mid] = bool(meta.get("enabled_by_default", meta.get("_scope") == "private"))

    merged_widgets: List[Dict[str, Any]] = []
    seen_ids = set()
    for w in saved_widgets:
        if not isinstance(w, dict):
            continue
        wid = str(w.get("id") or "")
        base = defs_by_id.get(wid)
        if base and wid not in seen_ids:
            seen_ids.add(wid)
            mod_id = base.get("mod_id")
            en = bool(enabled_mods.get(mod_id, w.get("enabled", base["enabled"]))) if mod_id else bool(w.get("enabled", base["enabled"]))
            merged_widgets.append({
                **base,
                "enabled": en,
                "column": w.get("column") if w.get("column") in ("left", "right") else base["column"],
            })

    for base in all_defs:
        if base["id"] not in seen_ids:
            mod_id = base.get("mod_id")
            en = bool(enabled_mods.get(mod_id, base["enabled"])) if mod_id else bool(base["enabled"])
            merged_widgets.append({**base, "enabled": en})

    theme = {**DEFAULT_THEME_PREFS, **(raw.get("theme") or {})}
    # Keep theme mod enabled flag strictly consistent with active theme tokens
    for meta in _scan_mod_manifests(cfg, demo_mode=False):
        if meta.get("kind") == "theme" and isinstance(meta.get("theme_preset"), dict):
            preset = meta["theme_preset"]
            matches = all(str(theme.get(k, "")).lower() == str(v).lower() for k, v in preset.items())
            enabled_mods[meta["id"]] = matches

    dismissed_notices = list(raw.get("dismissed_class_notices") or [])
    return {
        "enabled_mods": enabled_mods,
        "today_widgets": merged_widgets,
        "theme": theme,
        "dismissed_class_notices": dismissed_notices,
    }


def save_ui_mods_state(cfg: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
    fp = state_file_path(cfg)
    fp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def discover_all_mods(cfg: Dict[str, Any], demo_mode: bool = False) -> List[Dict[str, Any]]:
    state = load_ui_mods_state(cfg)
    enabled_map = state["enabled_mods"]

    mods: List[Dict[str, Any]] = []
    for meta in _scan_mod_manifests(cfg, demo_mode=demo_mode):
        mid = meta["id"]
        scope = meta["_scope"]
        default_on = bool(meta.get("enabled_by_default", scope == "private"))
        is_enabled = bool(enabled_map.get(mid, default_on))
        pub_bench = dict(meta.get("bench_config") or {})
        pub_bench.pop("wb_agent_script", None)
        pub_bench.pop("python_bin", None)
        mods.append({
            "id": mid,
            "name": meta.get("name") or mid,
            "version": meta.get("version") or "1.0.0",
            "author": meta.get("author") or "DayTrace Official",
            "kind": meta.get("kind") or "widget",
            "icon": meta.get("icon") or "Puzzle",
            "badge": meta.get("badge") or ("私有拓展" if scope == "private" else "官方内置"),
            "scope": scope,
            "description": meta.get("description") or "",
            "enabled": is_enabled,
            "widget_id": meta.get("widget_id") or "",
            "theme_preset": meta.get("theme_preset") or None,
            "extractor_template": meta.get("extractor_template") or None,
            "bench_config": pub_bench if meta.get("kind") == "bench" else None,
            "_raw_bench_config": meta.get("bench_config") or {},
        })
    return mods


def build_public_mods_payload(cfg: Dict[str, Any], demo_mode: bool = False) -> Dict[str, Any]:
    state = load_ui_mods_state(cfg)
    mods = discover_all_mods(cfg, demo_mode=demo_mode)
    clean_mods = [{k: v for k, v in m.items() if not k.startswith("_")} for m in mods]
    widgets = [dict(w) for w in state["today_widgets"] if demo_mode is False or w.get("id") in {d["id"] for d in _build_all_widget_defs(cfg, demo_mode=True)}]
    theme_out = dict(state["theme"])

    if demo_mode:
        # Consistent showcase state: vocab_flash enabled in BOTH Mod Hub and Widget Composer!
        demo_on_widgets = {"todo", "schedule", "focus", "vocab_flash"}
        widgets = [{**w, "enabled": (w["id"] in demo_on_widgets)} for w in widgets]
        for cm in clean_mods:
            if cm["id"] == "widget-vocab-flash":
                cm["enabled"] = True
            elif cm["kind"] == "widget":
                cm["enabled"] = False
            elif cm["kind"] == "theme":
                cm["enabled"] = False
        theme_out = dict(DEFAULT_THEME_PREFS)

    return {
        "mods": clean_mods,
        "today_widgets": widgets,
        "theme": theme_out,
        "sdk_spec": {
            "plugin_dir": "plugins/<your-mod-id>/manifest.json",
            "supported_kinds": ["widget", "bench", "extractor", "theme"],
            "css_tokens": ["--bg-canvas", "--surface-glass", "--accent", "--accent-soft", "--font-sans"],
        },
    }


def toggle_mod_enabled(cfg: Dict[str, Any], mod_id: str, enabled: bool) -> Dict[str, Any]:
    mods = discover_all_mods(cfg, demo_mode=False)
    hit = next((m for m in mods if m["id"] == mod_id), None)
    if not hit:
        raise ValueError(f"未找到拓展插件: {mod_id}")

    state = load_ui_mods_state(cfg)
    en = bool(enabled)
    state["enabled_mods"][mod_id] = en

    if hit.get("widget_id"):
        wid = hit["widget_id"]
        for w in state["today_widgets"]:
            if w["id"] == wid:
                w["enabled"] = en

    if hit.get("kind") == "theme":
        if en and isinstance(hit.get("theme_preset"), dict):
            # Disable any other theme mods first and apply preset
            for m in mods:
                if m.get("kind") == "theme" and m["id"] != mod_id:
                    state["enabled_mods"][m["id"]] = False
            state["theme"] = {**DEFAULT_THEME_PREFS, **hit["theme_preset"]}
        elif not en:
            state["theme"] = dict(DEFAULT_THEME_PREFS)

    save_ui_mods_state(cfg, state)
    return build_public_mods_payload(cfg, demo_mode=False)


def update_layout_and_theme(
    cfg: Dict[str, Any],
    today_widgets: Optional[List[Dict[str, Any]]] = None,
    theme: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    state = load_ui_mods_state(cfg)
    all_defs = _build_all_widget_defs(cfg, demo_mode=False)
    defs_by_id = {d["id"]: d for d in all_defs}

    if today_widgets is not None:
        cleaned: List[Dict[str, Any]] = []
        seen = set()
        for w in today_widgets:
            wid = str(w.get("id") or "")
            if wid in defs_by_id and wid not in seen:
                seen.add(wid)
                base = defs_by_id[wid]
                en = bool(w.get("enabled", base["enabled"]))
                cleaned.append({
                    **base,
                    "enabled": en,
                    "column": w.get("column") if w.get("column") in ("left", "right") else base["column"],
                })
                if base.get("mod_id"):
                    state["enabled_mods"][base["mod_id"]] = en
        for base in all_defs:
            if base["id"] not in seen:
                en = bool(state["enabled_mods"].get(base["mod_id"], base["enabled"])) if base.get("mod_id") else bool(base["enabled"])
                cleaned.append({**base, "enabled": en})
        state["today_widgets"] = cleaned

    if theme is not None:
        nxt_t = dict(state["theme"])
        if theme.get("accent"):
            nxt_t["accent"] = str(theme["accent"]).strip()[:24]
        if theme.get("surface") in ("frosted", "subtle", "flat", "warm"):
            nxt_t["surface"] = theme["surface"]
        if theme.get("radius") in ("rounded", "sharp"):
            nxt_t["radius"] = theme["radius"]
        state["theme"] = nxt_t
        # Keep theme mod flags synchronized with manual palette tweaks
        for meta in _scan_mod_manifests(cfg, demo_mode=False):
            if meta.get("kind") == "theme" and isinstance(meta.get("theme_preset"), dict):
                preset = meta["theme_preset"]
                matches = all(str(nxt_t.get(k, "")).lower() == str(v).lower() for k, v in preset.items())
                state["enabled_mods"][meta["id"]] = matches

    save_ui_mods_state(cfg, state)
    return build_public_mods_payload(cfg, demo_mode=False)


def get_effective_prompt_templates(
    db: Optional[Database],
    cfg: Dict[str, Any],
    demo_mode: bool = False,
) -> List[Dict[str, Any]]:
    """Merge built-in DB prompt templates with enabled `extractor` Mod templates."""
    if demo_mode or db is None:
        base_tpls = [
            {
                "key": "general_meeting",
                "name": "日常会议与团队复盘",
                "description": "提炼结论、分工待办与关键分歧点",
                "instruction": "重点提炼会议结论、明确责任人的行动待办与待核实问题。",
            },
            {
                "key": "user_interview",
                "name": "用户访谈与现场调研",
                "description": "提取真实痛点、报价敏感度与原话证据",
                "instruction": "聚焦受访者提到的具体痛点、数字与客观现象，保留时间戳原话。",
            },
        ]
    else:
        base_tpls = list(db.list_prompt_templates())

    seen_keys = {t["key"] for t in base_tpls}
    for m in discover_all_mods(cfg, demo_mode=demo_mode):
        if m.get("kind") == "extractor" and m.get("enabled") and isinstance(m.get("extractor_template"), dict):
            et = m["extractor_template"]
            tkey = f"mod:{m['id']}"
            if tkey not in seen_keys:
                seen_keys.add(tkey)
                base_tpls.append({
                    "key": tkey,
                    "name": str(et.get("name") or m["name"]),
                    "description": str(m.get("description") or "由拓展插件注入的场景纪要模板"),
                    "instruction": str(et.get("prompt_focus") or et.get("instruction") or ""),
                })
    return base_tpls


# ---------- Classroom Notice Extraction & Undoable Triage ----------
def make_class_notice_key(session_id: str, idx: int, task_text: str) -> str:
    digest = hashlib.sha1(f"{session_id}:{idx}:{task_text}".encode("utf-8")).hexdigest()[:12]
    return f"cls_notice_{digest}"


def collect_pending_classroom_notices(db: Database, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Surface teacher-announced deadlines, quizzes, and class rules from `study_notes_json` into the pending tray."""
    state = load_ui_mods_state(cfg)
    dismissed = set(state.get("dismissed_class_notices") or [])

    out: List[Dict[str, Any]] = []
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, record_date, subject_name, title, study_notes_json "
            "FROM sessions WHERE study_notes_json IS NOT NULL AND study_notes_json != '' "
            "ORDER BY record_date DESC, id DESC LIMIT 24"
        ).fetchall()
        sids = [r["id"] for r in rows]
        segs_by_sid: Dict[str, List[Dict[str, Any]]] = {}
        if sids:
            ph = ",".join("?" for _ in sids)
            for gr in conn.execute(
                f"SELECT id, session_id, start_ms, wall_start, speaker_name, text "
                f"FROM segments WHERE session_id IN ({ph}) ORDER BY session_id ASC, start_ms ASC, seq_idx ASC",
                sids,
            ).fetchall():
                segs_by_sid.setdefault(gr["session_id"], []).append(dict(gr))

    for r in rows:
        try:
            sn = json.loads(r["study_notes_json"] or "{}")
        except Exception:
            continue
        subj = r["subject_name"] or sn.get("subject_name") or "课堂讲义"
        items = sn.get("assignments_and_deadlines") or []
        seg_list = segs_by_sid.get(r["id"]) or []
        for idx, it in enumerate(items):
            if not isinstance(it, dict):
                continue
            task_txt = str(it.get("task") or "").strip()
            if not task_txt:
                continue
            n_key = make_class_notice_key(r["id"], idx, task_txt)
            if n_key in dismissed:
                continue
            ddl = str(it.get("deadline") or "").strip()
            tl = str(it.get("time_label") or "00:00:00").strip()
            start_ms = int(it.get("start_ms") or 0)
            matched_seg_id = 0
            evidence_quote = ""
            if seg_list:
                best_i = min(range(len(seg_list)), key=lambda k: abs(int(seg_list[k]["start_ms"]) - start_ms))
                if abs(int(seg_list[best_i]["start_ms"]) - start_ms) <= 45000:
                    matched_seg_id = int(seg_list[best_i]["id"])
                    lo = max(0, best_i - 1)
                    hi = min(len(seg_list), best_i + 2)
                    evidence_quote = " ".join((seg_list[k].get("text") or "").strip() for k in range(lo, hi) if (seg_list[k].get("text") or "").strip())
            display_title = f"[{subj}] {task_txt}" + (f"（截止：{ddl}）" if ddl and ddl not in task_txt else "")
            out.append({
                "id": -1000 - len(out),
                "notice_key": n_key,
                "source_kind": "classroom",
                "subject_name": subj,
                "session_id": r["id"],
                "seg_id": matched_seg_id,
                "category": "class_notice",
                "title": display_title,
                "body": task_txt,
                "evidence_quote": evidence_quote,
                "deadline": ddl,
                "wall_time": tl,
                "start_ms": start_ms,
                "record_date": r["record_date"],
                "session_title": r["title"],
            })
    return out


def triage_classroom_notice(
    db: Database,
    cfg: Dict[str, Any],
    notice_key: str,
    title: str,
    action: str,
    source_session_id: str = "",
    source_seg_id: int = 0,
    source_start_ms: int = 0,
    source_time_label: str = "",
    source_quote: str = "",
    source_title: str = "",
) -> Optional[int]:
    matched_notice: Optional[Dict[str, Any]] = None
    if action == "to_inbox" and notice_key and not source_session_id:
        for cand in collect_pending_classroom_notices(db, cfg):
            if cand.get("notice_key") == notice_key:
                matched_notice = cand
                break

    state = load_ui_mods_state(cfg)
    dismissed: List[str] = list(state.get("dismissed_class_notices") or [])
    if notice_key and notice_key not in dismissed:
        dismissed.append(notice_key)
    state["dismissed_class_notices"] = dismissed
    save_ui_mods_state(cfg, state)
    created_inbox_id: Optional[int] = None
    if action == "to_inbox" and title.strip():
        eff_sid = source_session_id or (matched_notice or {}).get("session_id") or ""
        eff_seg = int(source_seg_id or (matched_notice or {}).get("seg_id") or 0)
        eff_ms = int(source_start_ms or (matched_notice or {}).get("start_ms") or 0)
        eff_tl = source_time_label or (matched_notice or {}).get("wall_time") or ""
        eff_quote = source_quote or (matched_notice or {}).get("evidence_quote") or ""
        eff_stitle = source_title or (matched_notice or {}).get("session_title") or ""
        subj_lbl = (matched_notice or {}).get("subject_name") or ""
        ddl_lbl = (matched_notice or {}).get("deadline") or ""
        note_parts = [p for p in [f"来自《{subj_lbl}》课堂通知" if subj_lbl else "来自课堂重要通知识别", f"时间节点：{ddl_lbl}" if ddl_lbl else ""] if p]
        items = db.add_inbox_item(
            title=title.strip(),
            bucket="personal_todo",
            note=" · ".join(note_parts),
            source_session_id=eff_sid,
            source_seg_id=eff_seg,
            source_start_ms=eff_ms,
            source_time_label=eff_tl,
            source_quote=eff_quote,
            source_title=eff_stitle,
        )
        if items:
            created_inbox_id = max(int(x["id"]) for x in items)
    return created_inbox_id


def batch_dismiss_classroom_notices(cfg: Dict[str, Any], notice_keys: List[str]) -> None:
    state = load_ui_mods_state(cfg)
    dismissed: List[str] = list(state.get("dismissed_class_notices") or [])
    existing = set(dismissed)
    for k in notice_keys:
        ks = str(k or "").strip()
        if ks and ks not in existing:
            dismissed.append(ks)
            existing.add(ks)
    state["dismissed_class_notices"] = dismissed
    save_ui_mods_state(cfg, state)


# ---------- 100% Isolated Desensitized Demo Mode Payloads (Zero DB Touch!) ----------
def build_demo_bootstrap_payload(cfg: Dict[str, Any], app_version: str) -> Dict[str, Any]:
    today = dt.date.today()
    today_iso = today.strftime("%Y-%m-%d")
    yesterday_iso = (today - dt.timedelta(days=1)).strftime("%Y-%m-%d")
    wd_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    horizon = []
    for i in range(-1, 9):
        d = today + dt.timedelta(days=i)
        is_mon_wed = d.weekday() in (0, 2, 3)
        horizon.append({
            "record_date": d.strftime("%Y-%m-%d"),
            "mmdd": d.strftime("%m/%d"),
            "weekday_zh": wd_names[d.weekday()],
            "is_weekend": d.weekday() >= 5,
            "week_no": 14,
            "iso_week_key": f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}",
            "classes": [
                {
                    "course_id": "DEMO_WATER",
                    "raw_name": "形势与政策",
                    "subject_name": "形势与政策",
                    "recommended_template": "theory_general",
                    "is_core_course": False,
                    "imported_count": 0,
                    "teacher": "公共教研室",
                    "room": "公共楼 105",
                    "periods": [1, 2],
                    "start_hm": "08:30",
                    "end_hm": "10:10",
                    "start_min": 510,
                    "end_min": 610,
                },
                {
                    "course_id": "DEMO_MECH",
                    "raw_name": "高等工程力学（双语）",
                    "subject_name": "高等工程力学",
                    "recommended_template": "bilingual_stem",
                    "is_core_course": True,
                    "imported_count": 3,
                    "teacher": "Prof. Laurent",
                    "room": "理工楼 B-302",
                    "periods": [3, 4],
                    "start_hm": "10:25",
                    "end_hm": "12:00",
                    "start_min": 625,
                    "end_min": 720,
                },
                {
                    "course_id": "DEMO_EDA",
                    "raw_name": "嵌入式系统与 EDA 设计",
                    "subject_name": "嵌入式系统设计",
                    "recommended_template": "engineering",
                    "is_core_course": True,
                    "imported_count": 2,
                    "teacher": "林教授",
                    "room": "创新工坊 402",
                    "periods": [5, 6],
                    "start_hm": "14:30",
                    "end_hm": "16:10",
                    "start_min": 870,
                    "end_min": 970,
                },
            ] if (i == 0 or is_mon_wed) else [],
            "class_periods_count": 6 if (i == 0 or is_mon_wed) else 0,
            "free_windows": [],
            "flexible_blocks": [],
            "deep_work_hours": 4.5,
            "fragment_hours": 1.5,
        })

    demo_sessions = [
        {
            "id": "demo_sess_mech_03",
            "title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
            "record_date": today_iso,
            "start_wall_time": "10:25:00",
            "end_wall_time": "11:50:20",
            "duration_ms": 5120000,
            "speech_duration_ms": 4860000,
            "asr_engine": "qwen3_asr",
            "mode": "classroom",
            "analysis_track": "study",
            "subject_name": "高等工程力学",
            "matched_course": "高等工程力学（双语）",
            "segment_count": 286,
            "pending_review_count": 0,
            "voice_tag_count": 3,
        },
        {
            "id": "demo_sess_eda_02",
            "title": "第2讲：ESP32-S3 电源退耦、I2S 数字硅麦与射频净空规范",
            "record_date": today_iso,
            "start_wall_time": "14:30:00",
            "end_wall_time": "15:48:00",
            "duration_ms": 4680000,
            "speech_duration_ms": 4420000,
            "asr_engine": "qwen3_asr",
            "mode": "classroom",
            "analysis_track": "study",
            "subject_name": "嵌入式系统设计",
            "matched_course": "嵌入式系统与 EDA 设计",
            "segment_count": 241,
            "pending_review_count": 0,
            "voice_tag_count": 2,
        },
        {
            "id": "demo_sess_cet_01",
            "title": "大学英语听说：科技趋势新闻精听与同义替换词拆解",
            "record_date": yesterday_iso,
            "start_wall_time": "10:25:00",
            "end_wall_time": "11:18:00",
            "duration_ms": 3180000,
            "speech_duration_ms": 2980000,
            "asr_engine": "qwen3_asr",
            "mode": "classroom",
            "analysis_track": "study",
            "subject_name": "大学英语精听",
            "matched_course": "大学英语精听与听说",
            "segment_count": 174,
            "pending_review_count": 0,
            "voice_tag_count": 1,
        },
        {
            "id": "demo_sess_lab_01",
            "title": "硬件小组周会：桌面墨水屏底座外壳公差与 BOM 核准",
            "record_date": yesterday_iso,
            "start_wall_time": "19:30:00",
            "end_wall_time": "20:01:00",
            "duration_ms": 1860000,
            "speech_duration_ms": 1720000,
            "asr_engine": "qwen3_asr",
            "mode": "standard",
            "analysis_track": "general",
            "subject_name": "",
            "matched_course": "",
            "segment_count": 96,
            "pending_review_count": 0,
            "voice_tag_count": 2,
        },
    ]

    return {
        "app_name": "DayTrace · 昼迹",
        "app_version": app_version,
        "demo_mode": True,
        "has_qwen3_asr": True,
        "has_qwen3_aligner": True,
        "has_eres2netv2": True,
        "has_glm_asr": True,
        "has_sensevoice": True,
        "has_firered": False,
        "has_llm_key": True,
        "llm_model": "deepseek-chat",
        "inbox_watch_dir": "./data/inbox_watch",
        "active_tasks": [],
        "speakers": [
            {"id": "spk_demo_1", "name": "本人（佩戴者）", "role": "项目开发者", "color": "#0071E3", "is_wearer": 1, "sample_count": 48, "negative_count": 2},
            {"id": "spk_demo_2", "name": "林教授", "role": "嵌入式课程导师", "color": "#0D9488", "is_wearer": 0, "sample_count": 32, "negative_count": 0},
            {"id": "spk_demo_3", "name": "陈工", "role": "硬件结构顾问", "color": "#6366F1", "is_wearer": 0, "sample_count": 19, "negative_count": 1},
        ],
        "triggers": [
            {"id": -1, "phrase": "记进待办", "tag_type": "todo", "label": "待办口令", "description": "识别口令自动提取后续待办事项", "enabled": 1},
            {"id": -2, "phrase": "重点标记", "tag_type": "highlight", "label": "关键时间戳", "description": "标记课堂或会议核心讨论时刻", "enabled": 1},
        ],
        "hotword_rules": [
            {"id": -1, "rule_line": "衣二S => I2S", "note": "数字麦克风音频总线术语修正", "enabled": 1},
            {"id": -2, "rule_line": "力螺选 => 力螺旋", "note": "空间力系简化专有名词修正", "enabled": 1},
        ],
        "prompt_templates": get_effective_prompt_templates(None, cfg, demo_mode=True),
        "sessions": demo_sessions,
        "days": [
            {
                "record_date": yesterday_iso,
                "session_count": 1,
                "general_count": 1,
                "study_count": 1,
                "course_names": ["大学英语精听"],
                "total_duration_ms": 1860000,
                "speech_duration_ms": 1720000,
                "first_time": "19:30:00",
                "last_time": "20:01:00",
                "voice_tag_count": 2,
                "todo_count": 2,
                "headline": "敲定 ESP32-S3 底座热熔螺母公差与整机 54.6 元 BOM 成本",
            }
        ],
        "days_with_study": [
            {
                "record_date": today_iso,
                "session_count": 2,
                "general_count": 0,
                "study_count": 2,
                "course_names": ["嵌入式系统设计", "高等工程力学"],
                "total_duration_ms": 9800000,
                "speech_duration_ms": 9280000,
                "first_time": "10:25:00",
                "last_time": "15:48:00",
                "voice_tag_count": 5,
                "todo_count": 2,
                "headline": "《高等工程力学》《嵌入式系统设计》共 2 讲同日合辑",
            },
            {
                "record_date": yesterday_iso,
                "session_count": 2,
                "general_count": 1,
                "study_count": 1,
                "course_names": ["大学英语精听"],
                "total_duration_ms": 5040000,
                "speech_duration_ms": 4700000,
                "first_time": "10:25:00",
                "last_time": "20:01:00",
                "voice_tag_count": 3,
                "todo_count": 2,
                "headline": "敲定 ESP32-S3 底座热熔螺母公差并完成英语精听词组拆解",
            },
        ],
        "vocab_items": [
            {
                "id": -1,
                "term": "orthonormal basis",
                "phonetic": "n. phr.",
                "lang_note": "双语力学高频",
                "meaning": "标准正交基（两两正交且模长为 1）",
                "collocation": "叉积右手定则必须基于正向标准正交基",
                "context_sentence": "Check that your vectors are expressed in a direct orthonormal basis first.",
                "subject_name": "高等工程力学",
                "session_id": "demo_sess_mech_03",
                "record_date": today_iso,
                "time_label": "00:14:22",
                "start_ms": 862000,
                "mastery": 0,
            },
            {
                "id": -2,
                "term": "at our fingertips",
                "phonetic": "idiom",
                "lang_note": "精听高频短语",
                "meaning": "触手可及；随时可调用",
                "collocation": "put structured memory at our fingertips",
                "context_sentence": "Local voice indexing puts every lecture formula right at our fingertips.",
                "subject_name": "大学英语精听",
                "session_id": "demo_sess_cet_01",
                "record_date": yesterday_iso,
                "time_label": "00:21:10",
                "start_ms": 1270000,
                "mastery": 1,
            },
        ],
        "study_hub": {
            "schema": "daytrace.study_hub.v1",
            "active_subject": "",
            "subjects": [
                {
                    "subject_name": "高等工程力学",
                    "subject_template": "bilingual_stem",
                    "session_count": 3,
                    "total_duration_ms": 14800000,
                    "speech_duration_ms": 13900000,
                    "exam_signal_count": 24,
                    "formula_count": 28,
                    "example_count": 9,
                    "assignment_count": 1,
                    "vocab_count": 36,
                    "passage_count": 0,
                    "latest_date": today_iso,
                    "resource_file_count": 3,
                    "has_review_plan": True,
                    "has_preview_plan": True,
                },
                {
                    "subject_name": "嵌入式系统设计",
                    "subject_template": "engineering",
                    "session_count": 2,
                    "total_duration_ms": 9200000,
                    "speech_duration_ms": 8700000,
                    "exam_signal_count": 15,
                    "formula_count": 8,
                    "example_count": 4,
                    "assignment_count": 1,
                    "vocab_count": 12,
                    "passage_count": 0,
                    "latest_date": today_iso,
                },
                {
                    "subject_name": "大学英语精听",
                    "subject_template": "language",
                    "session_count": 1,
                    "total_duration_ms": 3180000,
                    "speech_duration_ms": 2980000,
                    "exam_signal_count": 9,
                    "formula_count": 0,
                    "example_count": 0,
                    "assignment_count": 0,
                    "vocab_count": 16,
                    "passage_count": 4,
                    "latest_date": yesterday_iso,
                },
            ],
            "lectures": [
                {
                    "id": "demo_sess_mech_03",
                    "subject_name": "高等工程力学",
                    "subject_template": "bilingual_stem",
                    "title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "lecture_title": "刚体空间力矩、叉积运算与力螺旋简化",
                    "one_line_takeaway": "用右手正交基行列式计算叉积力矩，平移参考点时严格遵循瓦里尼翁与力螺旋基点变换公式。",
                    "record_date": today_iso,
                    "start_wall_time": "10:25:00",
                    "end_wall_time": "11:50:20",
                    "duration_ms": 5120000,
                    "speech_duration_ms": 4860000,
                    "asr_engine": "qwen3_asr",
                    "analysis_track": "study",
                    "exam_signal_count": 8,
                    "formula_count": 9,
                    "example_count": 3,
                    "assignment_count": 1,
                    "vocab_count": 12,
                    "chapter_count": 3,
                    "has_study_notes": True,
                },
                {
                    "id": "demo_sess_eda_02",
                    "subject_name": "嵌入式系统设计",
                    "subject_template": "engineering",
                    "title": "第2讲：ESP32-S3 电源退耦、I2S 数字硅麦与射频净空规范",
                    "lecture_title": "ESP32-S3 硬件最小系统与 PCB 天线净空设计",
                    "one_line_takeaway": "Type-C 双 CC 脚必接 5.1kΩ 下拉电阻，板载天线正下方双层禁铺铜并外探 5mm。",
                    "record_date": today_iso,
                    "start_wall_time": "14:30:00",
                    "end_wall_time": "15:48:00",
                    "duration_ms": 4680000,
                    "speech_duration_ms": 4420000,
                    "asr_engine": "qwen3_asr",
                    "analysis_track": "study",
                    "exam_signal_count": 7,
                    "formula_count": 4,
                    "example_count": 2,
                    "assignment_count": 1,
                    "vocab_count": 6,
                    "chapter_count": 3,
                    "has_study_notes": True,
                },
                {
                    "id": "demo_sess_cet_01",
                    "subject_name": "大学英语精听",
                    "subject_template": "language",
                    "title": "大学英语听说：科技趋势新闻精听与同义替换词拆解",
                    "lecture_title": "科技新闻长难句弱读连读与同义词替换精讲",
                    "one_line_takeaway": "抓转折信号词 however / whereas 后的主句态度，高频动词短语采用同义意群记忆。",
                    "record_date": yesterday_iso,
                    "start_wall_time": "10:25:00",
                    "end_wall_time": "11:18:00",
                    "duration_ms": 3180000,
                    "speech_duration_ms": 2980000,
                    "asr_engine": "qwen3_asr",
                    "analysis_track": "study",
                    "exam_signal_count": 5,
                    "formula_count": 0,
                    "example_count": 0,
                    "assignment_count": 1,
                    "vocab_count": 8,
                    "chapter_count": 2,
                    "has_study_notes": True,
                },
            ],
            "assignments": [
                {
                    "id": "demo_hw_mech_1",
                    "session_id": "demo_sess_mech_03",
                    "session_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "subject_name": "高等工程力学",
                    "record_date": today_iso,
                    "task": "周三课堂前 20 分钟进行向量分量与叉积 MCQ 随堂小测（自备纸笔）",
                    "deadline": "周三 10:25",
                    "time_label": "00:46:15",
                    "start_ms": 2775000,
                },
                {
                    "id": "demo_hw_eda_1",
                    "session_id": "demo_sess_eda_02",
                    "session_title": "第2讲：ESP32-S3 电源退耦、I2S 数字硅麦与射频净空规范",
                    "subject_name": "嵌入式系统设计",
                    "record_date": today_iso,
                    "task": "周日晚 22:00 前提交 KiCad 原理图 ERC 零报错截图至课程平台",
                    "deadline": "周日 22:00",
                    "time_label": "01:08:40",
                    "start_ms": 4120000,
                },
            ],
            "exam_signals": [
                {
                    "id": "demo_sig_mech_1",
                    "session_id": "demo_sess_mech_03",
                    "session_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "subject_name": "高等工程力学",
                    "record_date": today_iso,
                    "point": "力对点 $O$ 之矩矢量顺序：$\\vec{M}_O(\\vec{F}) = \\vec{OA} \\times \\vec{F}$",
                    "importance": "必考",
                    "pitfall": "叉积顺序写反整题正负号全错",
                    "source_ref": "Course Material Ch.1.4 p.13",
                    "time_label": "00:18:10",
                    "start_ms": 1090000,
                },
                {
                    "id": "demo_sig_mech_2",
                    "session_id": "demo_sess_mech_03",
                    "session_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "subject_name": "高等工程力学",
                    "record_date": today_iso,
                    "point": "力螺旋换点公式：主矢 $\\vec{R}$ 与基点无关，主矩按 $\\vec{M}_B = \\vec{M}_A + \\vec{BA} \\times \\vec{R}$ 变换",
                    "importance": "必考",
                    "pitfall": "把 $\\vec{BA}$ 误写成 $\\vec{AB}$，或漏验基向量是否为右手正交规范基",
                    "source_ref": "Course Material Ch.2.2 p.18",
                    "time_label": "00:36:45",
                    "start_ms": 2205000,
                },
            ],
            "formulas": [
                {
                    "id": "demo_fm_mech_1",
                    "session_id": "demo_sess_mech_03",
                    "session_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "subject_name": "高等工程力学",
                    "record_date": today_iso,
                    "name": "空间力对参考点之矩",
                    "latex": "\\vec{M}_O(\\vec{F}) = \\vec{OA} \\times \\vec{F}",
                    "condition": "右手标准正交基，$A$ 为力作用线上任一点",
                    "usage": "按三阶行列式展开求各轴分量",
                    "source_ref": "Course Material Ch.1.4 p.13",
                    "time_label": "00:18:10",
                    "start_ms": 1090000,
                },
                {
                    "id": "demo_fm_mech_2",
                    "session_id": "demo_sess_mech_03",
                    "session_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "subject_name": "高等工程力学",
                    "record_date": today_iso,
                    "name": "力螺旋基点转移公式（Varignon Shift）",
                    "latex": "\\vec{M}_B = \\vec{M}_A + \\vec{BA} \\times \\vec{R}",
                    "condition": "同一刚体力系主矢为 $\\vec{R} = \\sum \\vec{F}_i$，已知对 $A$ 点主矩 $\\vec{M}_A$",
                    "usage": "记忆首字母对称 $B \\to A + \\vec{BA} \\times \\vec{R}$，无需对每个分力重新求矩",
                    "source_ref": "Course Material Ch.2.2 p.18",
                    "time_label": "00:36:45",
                    "start_ms": 2205000,
                },
            ],
            "glossary": [
                {
                    "id": "demo_gl_mech_1",
                    "session_id": "demo_sess_mech_03",
                    "session_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "subject_name": "高等工程力学",
                    "record_date": today_iso,
                    "term": "orthonormal basis",
                    "phonetic": "n. phr.",
                    "lang_note": "双语力学核心",
                    "meaning": "标准正交基",
                    "collocation": "direct orthonormal basis（右手正向标准正交基）",
                    "context_sentence": "Before computing any cross product, verify that the basis is direct and orthonormal.",
                    "time_label": "00:14:22",
                    "start_ms": 862000,
                }
            ],
            "subject_resources": {
                "高等工程力学": {
                    "subject_name": "高等工程力学",
                    "folder_paths": ["/Courseware/Engineering_Mechanics"],
                    "notes": "官方英文讲义 + 习题册 + 往届高分手写推导笔记",
                    "indexed_files": [
                        {"name": "Engineering_Mechanics_Course_Material.pdf", "ext": "pdf", "role": "textbook", "page_count": 70, "size_bytes": 4280000},
                        {"name": "Engineering_Mechanics_Tutorial_Problems.pdf", "ext": "pdf", "role": "tutorial", "page_count": 24, "size_bytes": 1150000},
                        {"name": "Reference_Handwritten_Notes_Full.pdf", "ext": "pdf", "role": "notes", "page_count": 77, "size_bytes": 18400000},
                    ],
                    "updated_at": today_iso,
                }
            },
            "lesson_plans": [
                {
                    "id": "demo_plan_review_01",
                    "subject_name": "高等工程力学",
                    "plan_type": "review",
                    "version_no": 1,
                    "title": "第1–3讲阶段复习与靶向刷题集：空间矢量代数、几何闭合与对点力矩",
                    "scope_label": "覆盖第1–3讲课堂实录 + Course Material Ch.1 + Tutorial 1.1",
                    "summary": "先在右手正交规范基下统一分量，再用几何闭合方程消去机构内角，叉积求矩严格按位矢在前、力在后展开。",
                    "source_refs": ["Course Material Ch.1 pp.5–15", "Tutorial 1.1 pp.4–7", "手写推导笔记 pp.4–10"],
                    "sections": [
                        {
                            "title": "右手正交规范基与极坐标四象限反解",
                            "source_ref": "Course Material p.11 / 手写笔记 p.6",
                            "summary": "平面单位方向矢量统一记作 $\\vec{u}(\\alpha)=\\cos\\alpha\\,\\vec{x}+\\sin\\alpha\\,\\vec{y}$；由分量反求角度时必须检查横坐标符号。",
                            "formula_latex": "\\vec{u}(\\alpha)\\cdot\\vec{u}(\\beta)=\\cos(\\beta-\\alpha),\\quad \\vec{u}(\\alpha)\\wedge\\vec{u}(\\beta)=\\sin(\\beta-\\alpha)\\,\\vec{z}",
                            "key_points": [
                                "当 $S_x < 0$（第二、三象限）时，方向角为 $\\arctan(S_y/S_x)+\\pi$",
                                "两非零矢量正交当且仅当点积 $\\vec{a}\\cdot\\vec{b}=0$；共线当且仅当叉积 $\\vec{a}\\wedge\\vec{b}=\\vec{0}$",
                            ],
                            "pitfall": "切勿把 $\\arccos(x/r)$ 直接当成全平面方向角，否则下半平面符号全反。",
                        }
                    ],
                    "practice_items": [
                        {
                            "id": "demo_q1",
                            "difficulty": "必拿分",
                            "kind": "计算题",
                            "source_ref": "Tutorial 1.1.4 Q6",
                            "question": "已知空间三点 $A(2,1,0)$、$B(4,1,0)$、$C(3,2,0)$（单位：$\\text{m}$），用叉积求 $\\triangle ABC$ 的面积 $S$。",
                            "hint": "先求共起点绑定矢量 $\\overrightarrow{AB}$ 与 $\\overrightarrow{AC}$，三角形面积等于叉积模的一半。",
                            "solution_steps": [
                                "写出绑定矢量：$\\overrightarrow{AB}=2\\vec{x}$，$\\overrightarrow{AC}=\\vec{x}+\\vec{y}$。",
                                "计算叉积：$\\overrightarrow{AB}\\wedge\\overrightarrow{AC}=2\\vec{x}\\wedge(\\vec{x}+\\vec{y})=2\\vec{z}$。",
                                "取模折半：$S=\\frac{1}{2}\\|2\\vec{z}\\|=1\\text{ m}^2$。",
                            ],
                            "answer_latex": "S = \\frac{1}{2}\\left\\|\\overrightarrow{AB}\\wedge\\overrightarrow{AC}\\right\\| = 1\\text{ m}^2",
                            "answer_text": "1 m²",
                            "trap": "漏乘 1/2 会算成平行四边形面积 2 m²。",
                        }
                    ],
                    "checklist": [
                        "答题纸开头先声明正交规范基，结果加框标出",
                        "所有点积结果不带箭头，叉积结果必带基底矢量",
                    ],
                    "author": "agent:external",
                    "updated_at": today_iso,
                },
                {
                    "id": "demo_plan_preview_01",
                    "subject_name": "高等工程力学",
                    "plan_type": "preview",
                    "version_no": 1,
                    "title": "下讲预习教案：力螺旋代数（Torsor）、中心轴与刚体静力平衡原理",
                    "scope_label": "预习 Course Material Ch.2–3 (pp.16–40) + 参考笔记 pp.15–28",
                    "summary": "从单力对点之矩升级到力系的等价简化对象——力螺旋（Torsor），掌握换点公式与静力学基本原理（FPS）。",
                    "source_refs": ["Course Material Ch.2–3", "Tutorial 2.1 & 3.1", "参考推导笔记 pp.15–28"],
                    "sections": [
                        {
                            "title": "力螺旋换点公式（瓦里尼翁关系）与等投影性",
                            "source_ref": "Course Material Ch.2.2 p.18 / 参考笔记 p.15",
                            "summary": "主矢 $\\vec{R}$ 与简化点无关；换到新点 $P$ 的主矩等于旧点 $Q$ 的主矩加上 $\\overrightarrow{PQ}\\wedge\\vec{R}$。",
                            "formula_latex": "\\vec{M}_P(\\mathcal{T}) = \\vec{M}_Q(\\mathcal{T}) + \\overrightarrow{PQ}\\wedge\\vec{R},\\quad \\vec{M}_P\\cdot\\overrightarrow{PQ}=\\vec{M}_Q\\cdot\\overrightarrow{PQ}",
                            "key_points": [
                                "两个力螺旋相加减前，必须先通过换点公式化归到同一个参考点！",
                                "中心轴 $\\Delta$ 上任一点满足 $\\vec{M}_H\\wedge\\vec{R}=\\vec{0}$，垂足 $\\overrightarrow{PH}=\\frac{\\vec{R}\\wedge\\vec{M}_P}{R^2}$。",
                            ],
                            "pitfall": "换点公式中首字母与左端下标严格一致（求 $P$ 点矩就写 $\\overrightarrow{PQ}\\wedge\\vec{R}$），写成 $\\overrightarrow{QP}$ 会直接反号。",
                        }
                    ],
                    "practice_items": [
                        {
                            "id": "demo_pre_q1",
                            "kind": "概念预演",
                            "difficulty": "热身",
                            "source_ref": "Tutorial 2.1.1",
                            "question": "若空间力系主矢 $\\vec{R}=\\vec{0}$ 而对某点主矩 $\\vec{M}_A \\neq \\vec{0}$，换到另一点 $B$ 后主矩 $\\vec{M}_B$ 是否改变？",
                            "hint": "代入换点公式 $\\vec{M}_B = \\vec{M}_A + \\overrightarrow{BA}\\wedge\\vec{R}$。",
                            "solution_steps": [
                                "因 $\\vec{R}=\\vec{0}$，附加叉积项 $\\overrightarrow{BA}\\wedge\\vec{0}=\\vec{0}$。",
                                "故对空间任意点均有 $\\vec{M}_B = \\vec{M}_A$（力偶力螺旋 Couple Torsor）。",
                            ],
                            "answer_text": "保持不变（M_B = M_A）",
                            "trap": "只有主矢为零时主矩才与参考点选择无关。",
                        }
                    ],
                    "checklist": [
                        "提前认熟英文/法文术语：resultant（主矢）、sliding torsor / glisseur（滑移矢）、central axis（中心轴）",
                    ],
                    "author": "agent:external",
                    "updated_at": today_iso,
                },
            ],
            "untracked_sessions": [],
        },
        "today_hub": {
            "today_iso": today_iso,
            "selected_date": today_iso,
            "selected_day": {**horizon[1], "workout_done": False},
            "horizon_days": [
                {**hd, "workout_done": (i in (0, 3))}
                for i, hd in enumerate(horizon)
            ],
            "workout_summary": {
                "week_key": f"{today.isocalendar()[0]}-W{today.isocalendar()[1]:02d}",
                "target_count": 3,
                "planned_count": 2,
                "done_count": 2,
                "selected_date": today_iso,
                "selected_day_done": False,
                "done_dates": [horizon[0]["record_date"], horizon[3]["record_date"]],
                "items": [],
            },
            "focus_card": {
                "exists": True,
                "focus": {
                    "doing": "DayTrace v1.0 开源发布准备 + ESP32-S3 桌面墨水屏底座 KiCad 原理图复核 + 工程力学第 14 周习题",
                    "next_step": "体验分科目外部课件引证与靶向刷题；提交首版四层板 Gerber 打样",
                    "deadlines": "工程力学随堂测验 **周三 10:25** | 嵌入式课程实验报告 **周日 22:00**",
                    "blocked": "待实测 0827 扁平震动马达在 3.3V LDO 下的瞬态电流余量",
                    "updated_at": today_iso,
                },
                "calendar_notes": [],
                "hard_todos": [],
                "waiting_external": [],
                "recent_flow": [
                    f"{today_iso} 上线外部 Agent 精修接管、分科目资料库与复习/预习教案",
                ],
            },
            "active_decisions": [
                {"no": "1", "date": "11-30", "decision": "本地优先架构：声纹与录音库默认不出本机，保护日常对话与课堂录音安全", "overturn_if": "无"},
                {"no": "2", "date": "11-28", "decision": "主待办减负：主待办只进人工确认事项，课堂与语音自动识别项统一收纳进折叠抽屉", "overturn_if": "无"},
            ],
            "projects": [],
            "inbox_items": [
                {
                    "id": -101,
                    "title": "核对 KiCad Type-C CC1/CC2 5.1kΩ 下拉电阻封装",
                    "bucket": "personal_todo",
                    "status": "pending",
                    "priority": "normal",
                    "note": "来自《嵌入式系统设计》课堂通知 · 检查 0402 焊盘间距",
                    "source_session_id": "demo_sess_eda_02",
                    "source_seg_id": -301,
                    "source_start_ms": 4120000,
                    "source_time_label": "01:08:40",
                    "source_title": "第2讲：ESP32-S3 电源退耦、I2S 数字硅麦与射频净空规范",
                    "source_subject": "嵌入式系统设计",
                    "source_date": today_iso,
                    "source_quote": "Type-C 母座的 CC1 和 CC2 引脚必须各自独立接一颗 5.1k 欧姆下拉电阻到地，千万别共用一颗，否则 C-to-C 快充线插上去完全不供电。",
                    "source_context_lines": [
                        {
                            "seg_id": -301,
                            "speaker_name": "林教授",
                            "time_label": "01:08:40",
                            "wall_start": "15:38:40",
                            "start_ms": 4120000,
                            "clip_rel_path": "",
                            "text": "Type-C 母座的 CC1 和 CC2 引脚必须各自独立接一颗 5.1k 欧姆下拉电阻到地，千万别共用一颗，否则 C-to-C 快充线插上去完全不供电。",
                            "is_anchor": True,
                        }
                    ],
                    "created_at": today_iso,
                    "updated_at": today_iso,
                },
                {
                    "id": -102,
                    "title": "完成工程力学第 3 讲空间力矩叉积推导题",
                    "bucket": "personal_todo",
                    "status": "pending",
                    "priority": "normal",
                    "note": "来自《高等工程力学》课堂通知 · 周三 10:25 小测",
                    "source_session_id": "demo_sess_mech_03",
                    "source_seg_id": -102,
                    "source_start_ms": 2775000,
                    "source_time_label": "00:46:15",
                    "source_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "source_subject": "高等工程力学",
                    "source_date": today_iso,
                    "source_quote": "Wednesday morning we start with a 15-minute MCQ quiz on vector cross products and moment shifting. Bring paper and pen, no tablets.",
                    "source_context_lines": [
                        {
                            "seg_id": -102,
                            "speaker_name": "授课讲师",
                            "time_label": "00:46:15",
                            "wall_start": "11:11:15",
                            "start_ms": 2775000,
                            "clip_rel_path": "",
                            "text": "Wednesday morning we start with a 15-minute MCQ quiz on vector cross products and moment shifting. Bring paper and pen, no tablets.",
                            "is_anchor": True,
                        }
                    ],
                    "created_at": today_iso,
                    "updated_at": today_iso,
                },
                {
                    "id": -103,
                    "title": "整理 DayTrace GitHub 开源 README 与 Mod 开发示例",
                    "bucket": "personal_todo",
                    "status": "done",
                    "priority": "normal",
                    "note": "",
                    "source_session_id": "",
                    "source_seg_id": 0,
                    "created_at": today_iso,
                    "updated_at": today_iso,
                },
            ],
            "archived_inbox_items": [
                {
                    "id": -104,
                    "title": "登录课程平台确认已下载高等工程力学全套讲义 PDF",
                    "bucket": "personal_todo",
                    "status": "archived",
                    "priority": "normal",
                    "note": "来自《高等工程力学》课堂通知",
                    "source_session_id": "demo_sess_mech_03",
                    "source_seg_id": 0,
                    "source_start_ms": 320000,
                    "source_time_label": "00:05:20",
                    "source_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "source_subject": "高等工程力学",
                    "source_date": today_iso,
                    "source_quote": "Please check Moodle tonight and make sure everyone can open the Course Material and Tutorial PDFs.",
                    "archived_at": today_iso,
                    "created_at": yesterday_iso,
                    "updated_at": today_iso,
                }
            ],
            "voice_captured_cards": [
                {
                    "id": -1001,
                    "notice_key": "demo_notice_1",
                    "source_kind": "classroom",
                    "subject_name": "高等工程力学",
                    "session_id": "demo_sess_mech_03",
                    "category": "class_notice",
                    "title": "[高等工程力学] 周三课堂前 20 分钟进行向量分量与叉积 MCQ 随堂小测（禁止用平板，自备纸笔）",
                    "body": "周三课堂做 MCQ 小测",
                    "deadline": "周三 10:25",
                    "wall_time": "00:46:15",
                    "start_ms": 2775000,
                    "record_date": today_iso,
                    "session_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                },
                {
                    "id": -1002,
                    "notice_key": "demo_notice_2",
                    "source_kind": "classroom",
                    "subject_name": "嵌入式系统设计",
                    "session_id": "demo_sess_eda_02",
                    "category": "class_notice",
                    "title": "[嵌入式系统设计] 林教授点名提醒：周日晚 22:00 前提交原理图 ERC 检查截图至课程平台",
                    "body": "提交原理图 ERC 检查截图",
                    "deadline": "周日 22:00",
                    "wall_time": "01:08:40",
                    "start_ms": 4120000,
                    "record_date": today_iso,
                    "session_title": "第2讲：ESP32-S3 电源退耦、I2S 数字硅麦与射频净空规范",
                },
                {
                    "id": -901,
                    "source_kind": "voice",
                    "session_id": "demo_sess_lab_01",
                    "category": "todo",
                    "title": "采购 M2.5×4×3.5 热熔滚花铜螺母一包供外壳试装",
                    "body": "硬件小组周会口令提取",
                    "wall_time": "19:42:18",
                    "start_ms": 738000,
                    "record_date": yesterday_iso,
                    "session_title": "硬件小组周会：桌面墨水屏底座外壳公差与 BOM 核准",
                },
            ],
            "indexed_files": [
                {"key": "focus_md", "label": "focus_demo.md", "path": "focus_demo.md", "exists": True},
                {"key": "decisions_md", "label": "decisions_demo.md", "path": "decisions_demo.md", "exists": True},
            ],
        },
    }


def get_demo_session_detail(session_id: str) -> Dict[str, Any]:
    today = dt.date.today()
    today_iso = today.strftime("%Y-%m-%d")
    yesterday_iso = (today - dt.timedelta(days=1)).strftime("%Y-%m-%d")

    if session_id == "demo_sess_lab_01":
        return {
            "id": "demo_sess_lab_01",
            "title": "硬件小组周会：桌面墨水屏底座外壳公差与 BOM 核准",
            "record_date": yesterday_iso,
            "start_wall_time": "19:30:00",
            "end_wall_time": "20:01:00",
            "duration_ms": 1860000,
            "speech_duration_ms": 1720000,
            "asr_engine": "qwen3_asr",
            "mode": "standard",
            "analysis_track": "general",
            "subject_name": "",
            "matched_course": "",
            "active_study_version": 0,
            "media": [],
            "insights": [
                {
                    "id": -501,
                    "session_id": "demo_sess_lab_01",
                    "category": "todo",
                    "title": "采购 M2.5×4×3.5 热熔滚花铜螺母并重出底壳 STL",
                    "body": "把螺柱内孔从 3.2mm 改为 3.4mm 防止热压溢胶顶歪主板。",
                    "evidence_quote": "记进待办，明天买一包 M2.5 乘 4 乘 3.5 的热熔铜螺母，底壳孔径放大到 3.4 毫米。",
                    "wall_time": "19:42:18",
                    "approved": 1,
                    "exported": 0,
                },
                {
                    "id": -502,
                    "session_id": "demo_sess_lab_01",
                    "category": "commitment",
                    "title": "陈工周五前提供 2.13 寸墨水屏 FPC 弯折半径实测模型",
                    "body": "确保屏幕排线槽留足 1.8mm 安全净空，不挤压背面电池仓。",
                    "evidence_quote": "FPC 弯折槽我周五中午前把 STEP 模型发群里，留足 1.8 毫米净空。",
                    "wall_time": "19:51:04",
                    "approved": 1,
                    "exported": 0,
                },
            ],
            "structured_notes": {
                "scene_label": "硬件评审周会",
                "overview": "核对了 ESP32-S3 桌面墨水屏伴侣底座的首版 3D 打印外壳装配间隙，敲定热熔铜螺母底孔尺寸、FPC 排线让位槽与单机 BOM 成本目标（控制在 58 元以内）。",
                "chapters": [
                    {"start_ms": 0, "time_label": "00:00:00", "title": "外壳首版试装公差复盘", "summary": "定位热熔螺母溢胶与按键回弹问题"},
                    {"start_ms": 738000, "time_label": "00:12:18", "title": "螺母孔径修正与硅麦密封圈方案", "summary": "改为 3.4mm 预留孔并加 0.8mm 泡棉圈"},
                    {"start_ms": 1264000, "time_label": "00:21:04", "title": "墨水屏排线净空与单套 BOM 核算", "summary": "确认小批量 20 套打样单套成本 54.6 元"},
                ],
                "outline_sections": [
                    {
                        "title": "结构公差与声学密封改进",
                        "items": [
                            {
                                "subtitle": "底壳热熔螺母与拾音腔体",
                                "points": [
                                    "底壳四颗 M2.5 热熔螺母预留底孔由 3.2mm 调整为 3.4mm，消除溢胶顶起 PCB 问题。",
                                    "I2S 硅麦拾音孔内侧增加 0.8mm 背胶泡棉密封环，抑制腔体共振。",
                                ],
                            }
                        ],
                    },
                    {
                        "title": "供应链与 BOM 成本核实",
                        "items": [
                            {
                                "subtitle": "小批量 20 套打样报价",
                                "points": [
                                    "2.13 寸黑白双色墨水屏含驱动元件小批单价 21.5 元，ESP32-S3-WROOM-1U 模组 16.8 元，整机 BOM 合计 54.6 元。",
                                ],
                            }
                        ],
                    },
                ],
                "todos": [],
            },
            "study_notes": None,
            "study_versions": [],
            "segments": [
                {
                    "id": -201,
                    "session_id": "demo_sess_lab_01",
                    "seq_idx": 1,
                    "speaker_id": "spk_demo_3",
                    "speaker_name": "陈工",
                    "cluster_label": "SPK_0",
                    "start_ms": 120000,
                    "end_ms": 136000,
                    "wall_start": "19:32:00",
                    "wall_end": "19:32:16",
                    "text": "这版光固化外壳装上去整体很紧凑，就是四角热熔螺母压进去的时候有点溢胶，把主板顶高了大概零点三毫米。",
                    "raw_asr_text": "",
                    "confidence": 0.96,
                    "match_state": "auto",
                    "is_manual_verified": 1,
                    "voice_tag": "",
                },
                {
                    "id": -202,
                    "session_id": "demo_sess_lab_01",
                    "seq_idx": 2,
                    "speaker_id": "spk_demo_1",
                    "speaker_name": "本人（佩戴者）",
                    "cluster_label": "SPK_1",
                    "start_ms": 738000,
                    "end_ms": 754000,
                    "wall_start": "19:42:18",
                    "wall_end": "19:42:34",
                    "text": "记进待办，明天买一包 M2.5 乘 4 乘 3.5 的热熔铜螺母，我今晚把底壳孔径放大到 3.4 毫米再加一圈导胶倒角。",
                    "raw_asr_text": "",
                    "confidence": 0.97,
                    "match_state": "auto",
                    "is_manual_verified": 1,
                    "voice_tag": "todo",
                },
                {
                    "id": -203,
                    "session_id": "demo_sess_lab_01",
                    "seq_idx": 3,
                    "speaker_id": "spk_demo_3",
                    "speaker_name": "陈工",
                    "cluster_label": "SPK_0",
                    "start_ms": 1264000,
                    "end_ms": 1281000,
                    "wall_start": "19:51:04",
                    "wall_end": "19:51:21",
                    "text": "FPC 弯折槽我周五中午前把 STEP 模型发群里，留足 1.8 毫米净空，这样整机小批量 BOM 能稳稳压在五十五块以内。",
                    "raw_asr_text": "",
                    "confidence": 0.95,
                    "match_state": "auto",
                    "is_manual_verified": 1,
                    "voice_tag": "",
                },
            ],
        }

    if session_id == "demo_sess_eda_02":
        return {
            "id": "demo_sess_eda_02",
            "title": "第2讲：ESP32-S3 电源退耦、I2S 数字硅麦与射频净空规范",
            "record_date": today_iso,
            "start_wall_time": "14:30:00",
            "end_wall_time": "15:48:00",
            "duration_ms": 4680000,
            "speech_duration_ms": 4420000,
            "asr_engine": "qwen3_asr",
            "mode": "classroom",
            "analysis_track": "study",
            "subject_name": "嵌入式系统设计",
            "matched_course": "嵌入式系统与 EDA 设计",
            "active_study_version": 1,
            "media": [],
            "insights": [],
            "structured_notes": {
                "overview": "拆解 ESP32-S3 硬件最小系统：Type-C CC 受电识别电阻、3.3V LDO 射频峰值供电余量、I2S 数字硅麦时钟走线包地，以及 PCB 板载天线净空规则。",
                "chapters": [
                    {"start_ms": 0, "time_label": "00:00:00", "title": "USB Type-C 5.1kΩ 受电识别与防呆"},
                    {"start_ms": 1820000, "time_label": "00:30:20", "title": "Wi-Fi 发射突发电流与去耦电容布局"},
                    {"start_ms": 4120000, "time_label": "01:08:40", "title": "PCB 天线净空区与周日实验报告提交要求"},
                ],
                "outline_sections": [],
                "todos": [],
            },
            "study_notes": {
                "schema": "daytrace.study_notes.v2",
                "version_no": 1,
                "synthesis_mode": "dual_pass_merged",
                "subject_name": "嵌入式系统设计",
                "subject_template": "engineering",
                "lecture_title": "ESP32-S3 硬件最小系统与 PCB 天线净空设计",
                "one_line_takeaway": "Type-C 受电端 CC1 与 CC2 必须各自独立接 $5.1\\,\\text{k}\\Omega$ 下拉电阻到 GND（不可共用一颗），Wi-Fi 天线下方所有层严禁铺铜与走线。",
                "exam_signals": [
                    {
                        "point": "Type-C 母座受电端（Sink）必须在 CC1、CC2 分别独立接一颗 $5.1\\,\\text{k}\\Omega$ 下拉电阻至 GND",
                        "importance": "必考",
                        "pitfall": "若偷懒将 CC1 与 CC2 短接共用一颗 $5.1\\,\\text{k}\\Omega$，使用双 C 口快充线时充电器将拒绝供电！",
                        "time_label": "00:12:40",
                        "start_ms": 760000,
                    },
                    {
                        "point": "ESP32-S3 Wi-Fi 射频瞬态峰值电流可达 $500\\,\\text{mA}$ 以上，禁止使用 AMS1117 空载高静态功耗方案做锂电供电",
                        "importance": "高频",
                        "pitfall": "LDO 压差过大或输出端漏放 $22\\,\\mu\\text{F}$ 储能电容会导致联网瞬间芯片欠压复位（Brownout）",
                        "time_label": "00:32:15",
                        "start_ms": 1935000,
                    },
                ],
                "formulas_and_theorems": [
                    {
                        "name": "LDO 导通功耗与温升估算",
                        "latex": "P_{\\text{loss}} = (V_{\\text{in}} - V_{\\text{out}}) \\cdot I_{\\text{load}}",
                        "condition": "线性稳压器工作于非饱和区，忽略微安级静态电流 $I_q$",
                        "usage": "5V 转 3.3V 在 $300\\,\\text{mA}$ 平均电流下发热约 $0.51\\,\\text{W}$，需铺铜打散热过孔",
                        "time_label": "00:34:00",
                        "start_ms": 2040000,
                    }
                ],
                "worked_examples": [],
                "language_passages": [],
                "bilingual_glossary": [],
                "assignments_and_deadlines": [
                    {
                        "task": "周日晚 22:00 前提交 KiCad 原理图 ERC 零报错截图至课程平台",
                        "deadline": "周日 22:00",
                        "time_label": "01:08:40",
                        "start_ms": 4120000,
                    }
                ],
                "study_chapters": [
                    {"time_label": "00:00:00", "start_ms": 0, "title": "Type-C 双 CC 下拉电阻实操防坑", "summary": "C-to-C 线受电握手原理"},
                    {"time_label": "00:30:20", "start_ms": 1820000, "title": "3.3V 射频供电与 I2S 走线规范", "summary": "SCK/WS/SD 信号远离天线净空区"},
                ],
            },
            "study_versions": [{"version_no": 1, "created_at": today_iso, "synthesis_mode": "dual_pass_merged"}],
            "segments": [
                {
                    "id": -301,
                    "session_id": "demo_sess_eda_02",
                    "seq_idx": 1,
                    "speaker_id": "spk_demo_2",
                    "speaker_name": "林教授",
                    "cluster_label": "SPK_0",
                    "start_ms": 760000,
                    "end_ms": 779000,
                    "wall_start": "14:42:40",
                    "wall_end": "14:42:59",
                    "text": "大家画 Type-C 接口时千万注意，CC1 和 CC2 必须各自独立挂一颗 5.1k 下拉电阻到地，绝对不能省一颗短接在一起，否则插双头 C 线直接没电。",
                    "raw_asr_text": "",
                    "confidence": 0.96,
                    "match_state": "auto",
                    "is_manual_verified": 1,
                    "voice_tag": "",
                },
                {
                    "id": -302,
                    "session_id": "demo_sess_eda_02",
                    "seq_idx": 2,
                    "speaker_id": "spk_demo_2",
                    "speaker_name": "林教授",
                    "cluster_label": "SPK_0",
                    "start_ms": 4120000,
                    "end_ms": 4138000,
                    "wall_start": "15:38:40",
                    "wall_end": "15:38:58",
                    "text": "最后强调一下作业时间，这周日晚上十点前把原理图 ERC 检查零报错的截图上传到课程平台。",
                    "raw_asr_text": "",
                    "confidence": 0.97,
                    "match_state": "auto",
                    "is_manual_verified": 1,
                    "voice_tag": "",
                },
            ],
        }

    if session_id == "demo_sess_cet_01":
        return {
            "id": "demo_sess_cet_01",
            "title": "大学英语听说：科技趋势新闻精听与同义替换词拆解",
            "record_date": yesterday_iso,
            "start_wall_time": "10:25:00",
            "end_wall_time": "11:18:00",
            "duration_ms": 3180000,
            "speech_duration_ms": 2980000,
            "asr_engine": "qwen3_asr",
            "mode": "classroom",
            "analysis_track": "study",
            "subject_name": "大学英语精听",
            "matched_course": "大学英语精听与听说",
            "active_study_version": 1,
            "media": [],
            "insights": [],
            "structured_notes": {"overview": "精听科技新闻语篇中的转折信号词与同义替换结构。", "chapters": [], "outline_sections": [], "todos": []},
            "study_notes": {
                "schema": "daytrace.study_notes.v2",
                "version_no": 1,
                "synthesis_mode": "dual_pass_merged",
                "subject_name": "大学英语精听",
                "subject_template": "language",
                "lecture_title": "科技新闻长难句弱读连读与同义词替换精讲",
                "one_line_takeaway": "听力正确选项极少原词照搬，盯紧转折连词后的同义动词短语替换。",
                "exam_signals": [
                    {
                        "point": "转折词 however / yet / whereas 之后紧跟的往往是主旨题答案出处",
                        "importance": "必考",
                        "pitfall": "听到前半句举例数字就急着勾选包含原数字的干扰项",
                        "time_label": "00:11:30",
                        "start_ms": 690000,
                    }
                ],
                "formulas_and_theorems": [],
                "worked_examples": [],
                "language_passages": [
                    {
                        "topic": "On-Device Speech Recognition & Local-First Privacy",
                        "key_takeaway": "轻量级端侧模型无需将每段对话实时流式上传远程服务器，即可在本地实现可检索的原声记忆（put searchable memory right at our fingertips）。",
                        "listening_trap": "注意 right at our fingertips 中 right at 的辅音连读 /raɪt æt/，以及 instead of streaming 后动名词从句作为对比背景而非主旨结论。",
                        "time_label": "00:21:10",
                        "start_ms": 1270000,
                    }
                ],
                "bilingual_glossary": [
                    {
                        "term": "at our fingertips",
                        "phonetic": "idiom",
                        "lang_note": "高频短语",
                        "meaning": "触手可及；随时可用",
                        "collocation": "put information at our fingertips",
                        "context_sentence": "Lightweight on-device models put searchable memory right at our fingertips.",
                        "time_label": "00:21:10",
                        "start_ms": 1270000,
                    }
                ],
                "assignments_and_deadlines": [],
                "study_chapters": [
                    {"time_label": "00:00:00", "start_ms": 0, "title": "新闻导语抓主干与同义替换拆解", "summary": "识别题干同义改写"},
                ],
            },
            "study_versions": [{"version_no": 1, "created_at": yesterday_iso, "synthesis_mode": "dual_pass_merged"}],
            "segments": [
                {
                    "id": -401,
                    "session_id": "demo_sess_cet_01",
                    "seq_idx": 1,
                    "speaker_id": "spk_demo_2",
                    "speaker_name": "外语讲师",
                    "cluster_label": "SPK_0",
                    "start_ms": 1270000,
                    "end_ms": 1286000,
                    "wall_start": "10:46:10",
                    "wall_end": "10:46:26",
                    "text": "Instead of streaming every conversation to remote servers, lightweight on-device models put searchable memory right at our fingertips.",
                    "raw_asr_text": "",
                    "confidence": 0.95,
                    "match_state": "auto",
                    "is_manual_verified": 1,
                    "voice_tag": "",
                }
            ],
        }

    # Default: demo_sess_mech_03 (Bilingual Mechanics with KaTeX)
    return {
        "id": "demo_sess_mech_03",
        "title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
        "record_date": today_iso,
        "start_wall_time": "10:25:00",
        "end_wall_time": "11:50:20",
        "duration_ms": 5120000,
        "speech_duration_ms": 4860000,
        "asr_engine": "qwen3_asr",
        "mode": "classroom",
        "analysis_track": "study",
        "subject_name": "高等工程力学",
        "matched_course": "高等工程力学（双语）",
        "active_study_version": 2,
        "media": [],
        "insights": [],
        "structured_notes": {
            "overview": "本讲系统推导了空间力对点之矩的矢量叉积定义、瓦里尼翁定理适用前提，以及任意空间力系向指定基点简化为力螺旋（主矢与主矩）的标准步骤。",
            "chapters": [
                {"start_ms": 0, "time_label": "00:00:00", "title": "正向标准正交基与向量叉积右手定则"},
                {"start_ms": 1420000, "time_label": "00:23:40", "title": "力对点之矩与瓦里尼翁定理"},
                {"start_ms": 2775000, "time_label": "00:46:15", "title": "力螺旋基点平移变换与周三随堂测验说明"},
            ],
            "outline_sections": [],
            "todos": [],
        },
        "study_notes": {
            "schema": "daytrace.study_notes.v2",
            "version_no": 2,
            "synthesis_mode": "dual_pass_merged",
            "subject_name": "高等工程力学",
            "subject_template": "bilingual_stem",
            "lecture_title": "刚体空间力矩、叉积运算与力螺旋简化",
            "one_line_takeaway": "把一堆杂乱的力简化到同一个观察点 $A$ 时，只需要算清两件事：所有力合起来往哪推（主矢 $\\vec{R}$），以及绕 $A$ 点产生多大的拧转劲（主矩 $\\vec{M}_A$）；换观察点时不必重算每个分力，直接套换点公式即可。",
            "concept_tutorials": [
                {
                    "title": "力对点之矩（Moment of a Force）与右手叉积",
                    "why_it_matters": "同样用 $40\\,\\text{N}$ 的力推门，推门把手轻松推开，推门轴却纹丝不动——光有力矢量不够，必须定量算出『绕某点拧转的效果』。",
                    "intuition": "把扳手套在原点 $O$ 的螺母上，手握在 $A$ 点施力 $\\vec{F}$。从螺母 $O$ 指向手握点 $A$ 的有向线段 $\\overrightarrow{OA}$ 就是力臂位矢，拧转效果由 $\\overrightarrow{OA}$ 叉乘 $\\vec{F}$ 决定，顺序绝不能反。",
                    "formula_latex": "\\vec{M}_O(\\vec{F}) = \\overrightarrow{OA} \\times \\vec{F}",
                    "symbols": [
                        "$O$：你选定的矩心（观察参考点，如螺母中心）",
                        "$A$：力 $\\vec{F}$ 作用线上任意已知点（如手握扳手的位置）",
                        "$\\overrightarrow{OA}$：从矩心 $O$ 指向作用点 $A$ 的位置矢量（单位 $\\text{m}$）",
                        "$\\vec{M}_O(\\vec{F})$：力对 $O$ 点的力矩矢量（单位 $\\text{N}\\cdot\\text{m}$，方向遵循右手螺旋）"
                    ],
                    "derivation_steps": [
                        "第一步：在右手标准正交基 $(\\vec{x},\\vec{y},\\vec{z})$ 下写出位矢 $\\overrightarrow{OA}=(x_A,y_A,z_A)$ 与力 $\\vec{F}=(F_x,F_y,F_z)$。",
                        "第二步：遮住第 1 行算 $x$ 分量：$y_A F_z - z_A F_y$；遮住第 2 行算 $y$ 分量：$z_A F_x - x_A F_z$；遮住第 3 行算 $z$ 分量：$x_A F_y - y_A F_x$。"
                    ],
                    "mini_example": "若扳手沿 $x$ 轴长 $0.2\\,\\text{m}$ 即 $\\overrightarrow{OA}=(0.2,0,0)$，手沿 $+y$ 推 $50\\,\\text{N}$ 即 $\\vec{F}=(0,50,0)$，则 $\\vec{M}_O = 0.2\\vec{x}\\times 50\\vec{y} = +10\\vec{z}\\,\\text{N}\\cdot\\text{m}$（逆时针拧紧）。",
                    "common_confusion": "千万别写成 $\\overrightarrow{AO}\\times\\vec{F}$ 或 $\\vec{F}\\times\\overrightarrow{OA}$，两者都会让整道题正负号全反！",
                    "time_label": "00:18:10",
                    "start_ms": 1090000
                }
            ],
            "exam_signals": [
                {
                    "point": "力对点 $O$ 之矩矢量顺序：$\\vec{M}_O(\\vec{F}) = \\vec{OA} \\times \\vec{F}$（位矢在前、力在后）",
                    "importance": "必考",
                    "pitfall": "叉积满足反交换律 $\\vec{F} \\times \\vec{OA} = -\\vec{M}_O(\\vec{F})$，顺序写反整题正负号全错",
                    "time_label": "00:18:10",
                    "start_ms": 1090000,
                },
                {
                    "point": "力螺旋（wrench / torseur）换点公式：主矢 $\\vec{R}$ 与基点无关，主矩按 $\\vec{M}_B = \\vec{M}_A + \\vec{BA} \\times \\vec{R}$ 变换",
                    "importance": "必考",
                    "pitfall": "把 $\\vec{BA}$ 误写成 $\\vec{AB}$，或漏验基向量是否为右手正交规范基",
                    "time_label": "00:36:45",
                    "start_ms": 2205000,
                },
            ],
            "formulas_and_theorems": [
                {
                    "name": "空间力对参考点之矩（Moment of a Force）",
                    "latex": "\\vec{M}_O(\\vec{F}) = \\vec{OA} \\times \\vec{F}",
                    "condition": "$A$ 为力 $\\vec{F}$ 作用线上任意已知点，坐标系为右手标准正交基",
                    "usage": "将 $\\vec{OA}$ 与 $\\vec{F}$ 投影为三轴分量后按三阶行列式展开",
                    "time_label": "00:18:10",
                    "start_ms": 1090000,
                },
                {
                    "name": "力螺旋基点转移公式（BABAR / Varignon Shift）",
                    "latex": "\\vec{M}_B = \\vec{M}_A + \\vec{BA} \\times \\vec{R}",
                    "condition": "同一刚体力系主矢为 $\\vec{R} = \\sum \\vec{F}_i$，已知对 $A$ 点主矩 $\\vec{M}_A$",
                    "usage": "记忆口诀 $B \\to A + \\vec{BA} \\times \\vec{R}$，无需对每个分力重新求矩",
                    "time_label": "00:36:45",
                    "start_ms": 2205000,
                },
            ],
            "worked_examples": [
                {
                    "problem": "三维支架端点 $A(2, 1, 0)\\,\\text{m}$ 受拉力 $\\vec{F} = (0, -30, 40)\\,\\text{N}$，求对底座原点 $O$ 的力矩 $\\vec{M}_O(\\vec{F})$。",
                    "steps": [
                        "步骤 1：写出从矩心指向作用点的位矢 $\\vec{OA} = (2, 1, 0)\\,\\text{m}$",
                        "步骤 2：按右手正交基列叉积 $(2, 1, 0) \\times (0, -30, 40) = (40, -80, -60)\\,\\text{N}\\cdot\\text{m}$",
                    ],
                    "key_trap": "$y$ 分量符号含负号 $(-1)^{1+2}$，务必核对 $2 \\times 40$ 前的负号",
                    "time_label": "00:28:12",
                    "start_ms": 1692000,
                }
            ],
            "language_passages": [],
            "bilingual_glossary": [
                {
                    "term": "orthonormal basis",
                    "phonetic": "n. phr.",
                    "lang_note": "双语力学核心",
                    "meaning": "标准正交基",
                    "collocation": "direct orthonormal basis（右手正向标准正交基）",
                    "context_sentence": "Before computing any cross product, verify that the basis is direct and orthonormal.",
                    "time_label": "00:14:22",
                    "start_ms": 862000,
                },
                {
                    "term": "moment of a force",
                    "phonetic": "n. phr.",
                    "lang_note": "静力学必考",
                    "meaning": "力矩（力对某点或某轴之矩）",
                    "collocation": "M_O(F) = OA × F（对参考点 O 的力矩叉积表达式）",
                    "context_sentence": "The moment of a force about point O depends on the choice of reference point O.",
                    "time_label": "00:18:10",
                    "start_ms": 1090000,
                },
            ],
            "assignments_and_deadlines": [
                {
                    "task": "周三课堂前 20 分钟进行向量分量与叉积 MCQ 随堂小测，禁止用平板，自备纸笔",
                    "deadline": "周三 10:25",
                    "time_label": "00:46:15",
                    "start_ms": 2775000,
                }
            ],
            "study_chapters": [
                {"time_label": "00:00:00", "start_ms": 0, "title": "右手标准正交基与叉积回顾", "summary": "确认基向量模长与正交性"},
                {"time_label": "00:18:10", "start_ms": 1090000, "title": "空间力矩叉积定义与符号陷阱", "summary": "推导位矢叉乘力矢量"},
                {"time_label": "00:36:45", "start_ms": 2205000, "title": "力螺旋基点平移公式与随堂测验通知", "summary": "主矩换点公式与周三测验要求"},
            ],
        },
        "study_versions": [
            {
                "version_no": 1,
                "version_label": "V1 · 声学初稿",
                "created_at": today_iso,
                "synthesis_mode": "single_pass",
                "subject_name": "高等工程力学",
                "subject_template": "bilingual_stem",
                "lecture_title": "空间力矩与叉积基础初稿",
                "one_line_takeaway": "记录课堂讲述的叉积右手定则与力矩基本定义（未经课件交叉核对前的初稿）。",
                "exam_signals": [
                    {
                        "point": "力对点 $O$ 之矩等于位矢与力的叉积",
                        "importance": "高频",
                        "pitfall": "注意叉积方向符合右手螺旋",
                        "time_label": "00:18:10",
                        "start_ms": 1090000,
                    }
                ],
                "formulas_and_theorems": [
                    {
                        "name": "力对点之矩",
                        "latex": "\\vec{M}_O(\\vec{F}) = \\vec{OA} \\times \\vec{F}",
                        "condition": "三维笛卡尔坐标系",
                        "usage": "按行列式展开计算",
                        "time_label": "00:18:10",
                        "start_ms": 1090000,
                    }
                ],
                "worked_examples": [],
                "language_passages": [],
                "bilingual_glossary": [],
                "assignments_and_deadlines": [],
                "study_chapters": [
                    {"time_label": "00:00:00", "start_ms": 0, "title": "叉积与空间力矩导论", "summary": "初稿章节切分"},
                ],
            },
            {
                "version_no": 2,
                "version_label": "V2 · Agent多维精修",
                "created_at": today_iso,
                "synthesis_mode": "外部 Agent 结合课件与笔记精修",
                "subject_name": "高等工程力学",
                "subject_template": "bilingual_stem",
                "lecture_title": "刚体空间力矩、叉积运算与力螺旋简化",
                "one_line_takeaway": "求力矩先认准正向标准正交基（direct orthonormal basis），用位矢 $\\vec{OA} \\times \\vec{F}$ 切勿颠倒叉积顺序；换参考点直接套基点变换公式。",
                "exam_signals": [
                    {
                        "point": "力对点 $O$ 之矩矢量顺序：$\\vec{M}_O(\\vec{F}) = \\vec{OA} \\times \\vec{F}$（位矢在前、力在后）",
                        "importance": "必考",
                        "pitfall": "叉积满足反交换律 $\\vec{F} \\times \\vec{OA} = -\\vec{M}_O(\\vec{F})$，顺序写反整题正负号全错",
                        "source_ref": "Course Material Ch.1.4 p.13",
                        "time_label": "00:18:10",
                        "start_ms": 1090000,
                    },
                    {
                        "point": "力螺旋（wrench / torseur）换点公式：主矢 $\\vec{R}$ 与基点无关，主矩按 $\\vec{M}_B = \\vec{M}_A + \\vec{BA} \\times \\vec{R}$ 变换",
                        "importance": "必考",
                        "pitfall": "把 $\\vec{BA}$ 误写成 $\\vec{AB}$，或漏验基向量是否为右手正交规范基",
                        "source_ref": "Course Material Ch.2.2 p.18",
                        "time_label": "00:36:45",
                        "start_ms": 2205000,
                    },
                ],
                "formulas_and_theorems": [
                    {
                        "name": "空间力对参考点之矩（Moment of a Force）",
                        "latex": "\\vec{M}_O(\\vec{F}) = \\vec{OA} \\times \\vec{F}",
                        "condition": "$A$ 为力 $\\vec{F}$ 作用线上任意已知点，坐标系为右手标准正交基",
                        "usage": "将 $\\vec{OA}$ 与 $\\vec{F}$ 投影为三轴分量后按三阶行列式展开",
                        "source_ref": "Course Material Ch.1.4 p.13",
                        "time_label": "00:18:10",
                        "start_ms": 1090000,
                    },
                    {
                        "name": "力螺旋基点转移公式（BABAR / Varignon Shift）",
                        "latex": "\\vec{M}_B = \\vec{M}_A + \\vec{BA} \\times \\vec{R}",
                        "condition": "同一刚体力系主矢为 $\\vec{R} = \\sum \\vec{F}_i$，已知对 $A$ 点主矩 $\\vec{M}_A$",
                        "usage": "记忆口诀 $B \\to A + \\vec{BA} \\times \\vec{R}$，无需对每个分力重新求矩",
                        "source_ref": "Course Material Ch.2.2 p.18",
                        "time_label": "00:36:45",
                        "start_ms": 2205000,
                    },
                ],
                "worked_examples": [
                    {
                        "problem": "三维支架端点 $A(2, 1, 0)\\,\\text{m}$ 受拉力 $\\vec{F} = (0, -30, 40)\\,\\text{N}$，求对底座原点 $O$ 的力矩 $\\vec{M}_O(\\vec{F})$。",
                        "steps": [
                            "步骤 1：写出从矩心指向作用点的位矢 $\\vec{OA} = (2, 1, 0)\\,\\text{m}$",
                            "步骤 2：按右手正交基列叉积 $(2, 1, 0) \\times (0, -30, 40) = (40, -80, -60)\\,\\text{N}\\cdot\\text{m}$",
                        ],
                        "key_trap": "$y$ 分量符号含负号 $(-1)^{1+2}$，务必核对 $2 \\times 40$ 前的负号",
                        "source_ref": "Tutorial 1.1.4",
                        "time_label": "00:28:12",
                        "start_ms": 1692000,
                    }
                ],
                "language_passages": [],
                "bilingual_glossary": [],
                "assignments_and_deadlines": [],
                "study_chapters": [
                    {"time_label": "00:00:00", "start_ms": 0, "title": "右手标准正交基与叉积回顾", "summary": "确认基向量模长与正交性"},
                    {"time_label": "00:18:10", "start_ms": 1090000, "title": "空间力矩叉积定义与符号陷阱", "summary": "推导位矢叉乘力矢量"},
                    {"time_label": "00:36:45", "start_ms": 2205000, "title": "力螺旋基点平移公式与随堂测验通知", "summary": "主矩换点公式与周三测验要求"},
                ],
            },
        ],
        "segments": [
            {
                "id": -101,
                "session_id": "demo_sess_mech_03",
                "seq_idx": 1,
                "speaker_id": "spk_demo_2",
                "speaker_name": "Prof. Laurent",
                "cluster_label": "SPK_0",
                "start_ms": 862000,
                "end_ms": 878000,
                "wall_start": "10:39:22",
                "wall_end": "10:39:38",
                "text": "Before computing any cross product in 3D statics, always check that your vectors are expressed in a direct orthonormal basis.",
                "raw_asr_text": "",
                "confidence": 0.94,
                "match_state": "auto",
                "is_manual_verified": 1,
                "voice_tag": "",
            },
            {
                "id": -102,
                "session_id": "demo_sess_mech_03",
                "seq_idx": 2,
                "speaker_id": "spk_demo_2",
                "speaker_name": "Prof. Laurent",
                "cluster_label": "SPK_0",
                "start_ms": 1090000,
                "end_ms": 1108000,
                "wall_start": "10:43:10",
                "wall_end": "10:43:28",
                "text": "Remember: the moment of a force about O is OA cross F — position vector first, force vector second. Never flip the order.",
                "raw_asr_text": "",
                "confidence": 0.96,
                "match_state": "auto",
                "is_manual_verified": 1,
                "voice_tag": "highlight",
            },
            {
                "id": -103,
                "session_id": "demo_sess_mech_03",
                "seq_idx": 3,
                "speaker_id": "spk_demo_2",
                "speaker_name": "Prof. Laurent",
                "cluster_label": "SPK_0",
                "start_ms": 2775000,
                "end_ms": 2792000,
                "wall_start": "11:11:15",
                "wall_end": "11:11:32",
                "text": "Next Wednesday we will have a 20-minute MCQ quiz on vector components and cross products. Bring pen and paper only, no tablets.",
                "raw_asr_text": "",
                "confidence": 0.95,
                "match_state": "auto",
                "is_manual_verified": 1,
                "voice_tag": "",
            },
        ],
    }


def build_demo_fde_bench_payload() -> Dict[str, Any]:
    yesterday_iso = (dt.date.today() - dt.timedelta(days=1)).strftime("%Y-%m-%d")
    mods = discover_all_mods({}, demo_mode=True)
    mod = next((m for m in mods if m["id"] == "bench-interview-research"), None) or {}
    return {
        "mod_id": "bench-interview-research",
        "mod_name": mod.get("name") or "用户访谈与需求核查台",
        "bench_config": mod.get("bench_config") or {
            "tab_label": "访谈需求核查台",
            "header_title": "用户访谈与现场调研核查台",
            "header_subtitle": "将访谈原话中的需求痛点、成本数字与客观记录逐条并排比对",
            "search_title": "历史访谈与纪要关键词速查",
            "search_placeholder": "输入模块名或关键词（如：螺母、BOM、净空、成本）…",
            "quick_tags": ["核心痛点", "BOM", "螺母", "净空"],
        },
        "wb_available": False,
        "wb_briefing": None,
        "fde_cards": [
            {
                "id": -601,
                "session_id": "demo_sess_lab_01",
                "session_title": "硬件小组周会：桌面墨水屏底座外壳公差与 BOM 核准",
                "record_date": yesterday_iso,
                "title": "【公差核实】热熔铜螺母底孔 3.2mm 偏紧导致溢胶顶高 PCB 0.3mm",
                "body": "• 口述现象：M2.5 热熔螺母压入 3.2mm 底孔时溢胶顶高主板。\n• 核对结论：已对照铜螺母规格书标准孔径（3.4±0.05mm），调整底壳图纸并加导胶倒角。",
                "evidence_quote": "四角热熔螺母压进去的时候有点溢胶，把主板顶高了大概零点三毫米。",
                "wall_time": "00:02:00",
                "meta": {"entity_q": "螺母"},
            },
            {
                "id": -602,
                "session_id": "demo_sess_lab_01",
                "session_title": "硬件小组周会：桌面墨水屏底座外壳公差与 BOM 核准",
                "record_date": yesterday_iso,
                "title": "【成本核实】20 套小批打样整机 BOM 54.6 元，满足 58 元目标上限",
                "body": "• 口述数字：整机小批 BOM 压在 55 元以内。\n• 明细拆解：2.13 寸墨水屏 21.5 元 + ESP32-S3 模组 16.8 元 + 结构与阻容 16.3 元 = 54.6 元。",
                "evidence_quote": "整机小批量 BOM 能稳稳压在五十五块以内。",
                "wall_time": "00:21:04",
                "meta": {"entity_q": "BOM"},
            },
        ],
        "candidate_sessions": [
            {
                "id": "demo_sess_lab_01",
                "title": "硬件小组周会：桌面墨水屏底座外壳公差与 BOM 核准",
                "record_date": yesterday_iso,
                "duration_ms": 1860000,
                "speech_duration_ms": 1720000,
            }
        ],
    }


def query_demo_bench_entity(q: str) -> Dict[str, Any]:
    kw = q.strip().lower()
    all_sids = ["demo_sess_lab_01", "demo_sess_eda_02", "demo_sess_mech_03", "demo_sess_cet_01"]
    hits = []
    for sid in all_sids:
        detail = get_demo_session_detail(sid)
        for seg in detail.get("segments") or []:
            blob = f"{detail['title']} {seg['speaker_name']} {seg['text']}".lower()
            if not kw or kw in blob:
                hits.append({
                    "id": seg["id"],
                    "session_id": sid,
                    "speaker_name": seg["speaker_name"],
                    "wall_start": seg["wall_start"],
                    "text": seg["text"],
                    "record_date": detail["record_date"],
                    "session_title": detail["title"],
                })
    return {
        "query": q.strip(),
        "source": "local_memory",
        "entity": {
            "local_transcript_hits": hits[:8],
            "copilot_card": {
                "label": q.strip(),
                "QuickPitch": f"在演示示例库中共检索到 {len(hits)} 条相关原话记录。",
            } if hits else None,
        },
    }


def search_demo_memory(q: str = "", speaker: str = "", limit: int = 20) -> Dict[str, Any]:
    tokens = [t.strip().lower() for t in re.split(r"[\s,，。？！、]+", q.strip()) if t.strip()]
    spk_kw = speaker.strip().lower()
    hits = []
    for sid in ["demo_sess_mech_03", "demo_sess_eda_02", "demo_sess_lab_01", "demo_sess_cet_01"]:
        detail = get_demo_session_detail(sid)
        for seg in detail.get("segments") or []:
            if spk_kw and spk_kw not in seg["speaker_name"].lower():
                continue
            hay = f"{detail['title']} {seg['speaker_name']} {seg['text']}".lower()
            if tokens and not any(tok in hay for tok in tokens):
                continue
            hits.append({
                "score": 8,
                "session_id": sid,
                "session_title": detail["title"],
                "record_date": detail["record_date"],
                "seg_id": seg["id"],
                "rel_time": _fmt_rel_hms(int(seg["start_ms"])),
                "wall_start": seg["wall_start"],
                "start_ms": seg["start_ms"],
                "end_ms": seg["end_ms"],
                "speaker_name": seg["speaker_name"],
                "text": seg["text"],
                "voice_tag": seg.get("voice_tag") or "",
                "context_prev": "",
                "context_next": "",
                "clip_url": f"/api/segments/{seg['id']}/audio?demo=1",
            })
    return {"query": q, "count": len(hits[:limit]), "hits": hits[:limit]}


def build_demo_daily_hub_payload(record_date: str, include_study: bool = False) -> Dict[str, Any]:
    from .daily_hub import _build_course_rollup

    today_iso = dt.date.today().strftime("%Y-%m-%d")
    lab = get_demo_session_detail("demo_sess_lab_01")
    cet = get_demo_session_detail("demo_sess_cet_01")
    mech = get_demo_session_detail("demo_sess_mech_03")
    eda = get_demo_session_detail("demo_sess_eda_02")

    eff_date = record_date or lab["record_date"]
    if eff_date == today_iso:
        sess_list = [mech, eda] if include_study else [mech, eda]
        course_rollup = _build_course_rollup(sess_list)
        return {
            "report": {
                "schema": "daytrace.day_report.v1",
                "record_date": eff_date,
                "include_study": True,
                "headline": "完成《高等工程力学》空间力螺旋推导与《嵌入式系统设计》射频净空复盘",
                "executive_summary": [
                    "上午《高等工程力学》第 3 讲明确空间力对点之矩位矢叉积顺序与力螺旋基点平移公式，周三前 20 分钟进行随堂小测。",
                    "下午《嵌入式系统设计》第 2 讲核定 Type-C 双 CC 脚 5.1kΩ 下拉与 PCB 天线正下方双层禁铺铜规范，周日晚提交 ERC 截图。",
                ],
                "metrics": {
                    "session_count": 2,
                    "segment_count": 527,
                    "total_duration_ms": 9800000,
                    "speech_duration_ms": 9280000,
                    "voice_trigger_count": 5,
                    "verified_ratio": 0.98,
                    "scene_breakdown": [
                        {"scene_key": "classroom", "label": "高等工程力学", "duration_ms": 4860000, "session_count": 1, "ratio": 0.5237},
                        {"scene_key": "classroom", "label": "嵌入式系统设计", "duration_ms": 4420000, "session_count": 1, "ratio": 0.4763},
                    ],
                    "speaker_breakdown": [
                        {"speaker_name": "Prof. Laurent", "color": "#0D9488", "is_wearer": 0, "duration_ms": 4860000, "segment_count": 286, "char_count": 6420, "ratio": 0.5237},
                        {"speaker_name": "林教授", "color": "#2563EB", "is_wearer": 0, "duration_ms": 4420000, "segment_count": 241, "char_count": 5890, "ratio": 0.4763},
                    ],
                },
                "course_rollup": course_rollup,
                "timeline_chapters": [
                    {
                        "id": mech["id"],
                        "session_id": mech["id"],
                        "start_time": "10:25:00",
                        "end_time": "11:50:20",
                        "duration_ms": 4860000,
                        "title": mech["title"],
                        "scene_key": "classroom",
                        "scene_label": "高等工程力学",
                        "analysis_track": "study",
                        "segment_count": 286,
                        "summary_bullets": [
                            "求力矩先认准正向标准正交基，用位矢叉积力矢量切勿颠倒顺序。",
                            "[必考] 力螺旋换点公式：主矢与基点无关，主矩按基点变换叠加叉积项。",
                        ],
                        "key_quotes": [
                            {
                                "segment_id": -102,
                                "session_id": mech["id"],
                                "wall_start": "10:43:10",
                                "speaker_name": "Prof. Laurent",
                                "text": "Remember: the moment of a force about O is OA cross F — position vector first, force vector second.",
                                "voice_tag": "highlight",
                            }
                        ],
                    },
                    {
                        "id": eda["id"],
                        "session_id": eda["id"],
                        "start_time": "14:30:00",
                        "end_time": "15:48:00",
                        "duration_ms": 4420000,
                        "title": eda["title"],
                        "scene_key": "classroom",
                        "scene_label": "嵌入式系统设计",
                        "analysis_track": "study",
                        "segment_count": 241,
                        "summary_bullets": [
                            "Type-C CC1/CC2 必须各接一颗独立 5.1kΩ 下拉电阻，严禁并联共用。",
                            "ESP32-S3 板载天线正下方所有层禁止铺铜，净空区外探板边至少 5mm。",
                        ],
                        "key_quotes": [
                            {
                                "segment_id": -302,
                                "session_id": eda["id"],
                                "wall_start": "15:38:40",
                                "speaker_name": "林教授",
                                "text": "这周日晚上十点前把原理图 ERC 检查零报错的截图上传到课程平台。",
                                "voice_tag": "",
                            }
                        ],
                    },
                ],
                "commitments": {
                    "mine": [
                        {
                            "id": "demo_hw_1",
                            "title": "[高等工程力学] 周三课堂前 20 分钟进行向量分量与叉积 MCQ 随堂小测（自备纸笔）",
                            "detail": "时间节点：周三 10:25",
                            "owner": "本人",
                            "session_id": mech["id"],
                            "session_title": mech["title"],
                            "wall_time": "00:46:15",
                            "evidence_quote": "",
                        },
                        {
                            "id": "demo_hw_2",
                            "title": "[嵌入式系统设计] 提交 ESP32-S3 最小系统原理图 ERC 零报错截图",
                            "detail": "时间节点：周日 22:00",
                            "owner": "本人",
                            "session_id": eda["id"],
                            "session_title": eda["title"],
                            "wall_time": "01:08:40",
                            "evidence_quote": "",
                        },
                    ],
                    "theirs": [],
                },
                "highlights_and_ideas": [
                    {
                        "id": "demo_hl_mech",
                        "category": "highlight",
                        "title": "叉积反交换律防错口诀",
                        "body": "位矢在前、力矢量在后；颠倒顺序整题正负号全反。",
                        "session_id": mech["id"],
                        "wall_time": "10:43:10",
                        "evidence_quote": "",
                    }
                ],
                "mindmap_tree": {
                    "label": f"{eff_date} 分段课程合辑",
                    "children": [
                        {"label": "10:25 高等工程力学", "children": [{"label": "右手正交基与位矢叉积"}, {"label": "力螺旋基点平移公式"}]},
                        {"label": "14:30 嵌入式系统设计", "children": [{"label": "Type-C 双 5.1kΩ 下拉"}, {"label": "射频天线净空禁铺铜"}]},
                    ],
                },
                "private_diagnostics": {"focus_audit": [], "speech_summary": ""},
                "updated_at": f"{eff_date}T16:00:00",
            },
            "sessions": [
                {
                    "id": mech["id"],
                    "title": mech["title"],
                    "record_date": eff_date,
                    "start_wall_time": mech["start_wall_time"],
                    "end_wall_time": mech["end_wall_time"],
                    "duration_ms": mech["duration_ms"],
                    "speech_duration_ms": mech["speech_duration_ms"],
                    "mode": "classroom",
                    "asr_engine": "qwen3_asr",
                    "scene_hint": "classroom",
                    "analysis_track": "study",
                    "subject_name": "高等工程力学",
                    "matched_course": mech["matched_course"],
                    "segment_count": 286,
                    "pending_review_count": 0,
                    "voice_tag_count": 3,
                },
                {
                    "id": eda["id"],
                    "title": eda["title"],
                    "record_date": eff_date,
                    "start_wall_time": eda["start_wall_time"],
                    "end_wall_time": eda["end_wall_time"],
                    "duration_ms": eda["duration_ms"],
                    "speech_duration_ms": eda["speech_duration_ms"],
                    "mode": "classroom",
                    "asr_engine": "qwen3_asr",
                    "scene_hint": "classroom",
                    "analysis_track": "study",
                    "subject_name": "嵌入式系统设计",
                    "matched_course": eda["matched_course"],
                    "segment_count": 241,
                    "pending_review_count": 0,
                    "voice_tag_count": 2,
                },
            ],
        }

    course_rollup_yday = _build_course_rollup([cet]) if include_study else None
    chapters = []
    if include_study:
        chapters.append(
            {
                "id": cet["id"],
                "session_id": cet["id"],
                "start_time": "10:25:00",
                "end_time": "11:18:00",
                "duration_ms": 2980000,
                "title": cet["title"],
                "scene_key": "classroom",
                "scene_label": "大学英语精听",
                "analysis_track": "study",
                "segment_count": 174,
                "summary_bullets": ["拆解 right at our fingertips 连读与转折连词后的同义替换规则。"],
                "key_quotes": [
                    {
                        "segment_id": -401,
                        "session_id": "demo_sess_cet_01",
                        "wall_start": "10:46:10",
                        "speaker_name": "外语讲师",
                        "text": "Lightweight on-device models put searchable memory right at our fingertips.",
                        "voice_tag": "",
                    }
                ],
            }
        )
    chapters.append(
        {
            "id": lab["id"],
            "session_id": "demo_sess_lab_01",
            "start_time": "19:30:00",
            "end_time": "20:01:00",
            "duration_ms": 1720000,
            "title": lab["title"],
            "scene_key": "team_sync",
            "scene_label": "硬件评审",
            "analysis_track": "general",
            "segment_count": 96,
            "summary_bullets": [
                "底壳热熔螺母孔径调整为 3.4mm，硅麦孔加 0.8mm 泡棉密封环。",
                "陈工周五中午前同步 2.13 寸墨水屏 FPC 1.8mm 弯折让位模型。",
            ],
            "key_quotes": [
                {
                    "segment_id": -202,
                    "session_id": "demo_sess_lab_01",
                    "wall_start": "19:42:18",
                    "speaker_name": "本人（佩戴者）",
                    "text": "记进待办，明天买一包 M2.5 乘 4 乘 3.5 的热熔铜螺母，我今晚把底壳孔径放大到 3.4 毫米。",
                    "voice_tag": "todo",
                }
            ],
        }
    )

    return {
        "report": {
            "schema": "daytrace.day_report.v1",
            "record_date": eff_date,
            "include_study": include_study,
            "headline": (
                "敲定 ESP32-S3 底座热熔螺母公差并完成英语精听词组拆解"
                if include_study
                else "敲定 ESP32-S3 底座热熔螺母公差与整机 54.6 元 BOM 成本"
            ),
            "executive_summary": (
                [
                    "上午完成《大学英语精听》科技新闻训练，梳理转折连词信号与端侧模型高频搭配。",
                    "晚间硬件小组周会确认将底壳 M2.5 热熔螺母预留孔径由 3.2mm 放大至 3.4mm，整机小批 BOM 核算为 54.6 元。",
                ]
                if include_study
                else [
                    "硬件小组周会确认将底壳 M2.5 热熔螺母预留孔径由 3.2mm 放大至 3.4mm，消除溢胶顶高 PCB 现象，整机小批 BOM 核算为 54.6 元。",
                ]
            ),
            "metrics": {
                "session_count": len(chapters),
                "segment_count": 270 if include_study else 96,
                "total_duration_ms": 5040000 if include_study else 1860000,
                "speech_duration_ms": 4700000 if include_study else 1720000,
                "voice_trigger_count": 3 if include_study else 2,
                "verified_ratio": 0.96,
                "scene_breakdown": (
                    [
                        {"scene_key": "classroom", "label": "大学英语精听", "duration_ms": 2980000, "session_count": 1, "ratio": 0.634},
                        {"scene_key": "team_sync", "label": "硬件评审", "duration_ms": 1720000, "session_count": 1, "ratio": 0.366},
                    ]
                    if include_study
                    else [
                        {"scene_key": "team_sync", "label": "硬件评审", "duration_ms": 1720000, "session_count": 1, "ratio": 1.0},
                    ]
                ),
                "speaker_breakdown": (
                    [
                        {"speaker_name": "外语讲师", "color": "#0D9488", "is_wearer": 0, "duration_ms": 2980000, "segment_count": 174, "char_count": 4120, "ratio": 0.634},
                        {"speaker_name": "陈工", "color": "#6366F1", "is_wearer": 0, "duration_ms": 1030000, "segment_count": 58, "char_count": 1540, "ratio": 0.219},
                        {"speaker_name": "本人（佩戴者）", "color": "#0071E3", "is_wearer": 1, "duration_ms": 690000, "segment_count": 38, "char_count": 980, "ratio": 0.147},
                    ]
                    if include_study
                    else [
                        {"speaker_name": "陈工", "color": "#6366F1", "is_wearer": 0, "duration_ms": 1030000, "segment_count": 58, "char_count": 1540, "ratio": 0.599},
                        {"speaker_name": "本人（佩戴者）", "color": "#0071E3", "is_wearer": 1, "duration_ms": 690000, "segment_count": 38, "char_count": 980, "ratio": 0.401},
                    ]
                ),
            },
            "course_rollup": course_rollup_yday,
            "timeline_chapters": chapters,
            "commitments": {
                "mine": [
                    {
                        "id": "demo_td_1",
                        "title": "采购 M2.5×4×3.5 热熔滚花铜螺母并重出 3.4mm 孔径底壳 STL",
                        "detail": "增加一圈导胶倒角，消除热压溢胶顶歪主板现象",
                        "owner": "本人",
                        "session_id": "demo_sess_lab_01",
                        "session_title": lab["title"],
                        "wall_time": "19:42:18",
                        "evidence_quote": "记进待办，明天买一包 M2.5 乘 4 乘 3.5 的热熔铜螺母。",
                    }
                ],
                "theirs": [
                    {
                        "id": "demo_cm_1",
                        "title": "周五前交付 2.13 寸墨水屏 FPC 弯折让位 STEP 模型",
                        "detail": "预留 1.8mm 安全净空，避免挤压背面锂电池仓",
                        "owner": "陈工",
                        "session_id": "demo_sess_lab_01",
                        "session_title": lab["title"],
                        "wall_time": "19:51:04",
                        "evidence_quote": "FPC 弯折槽我周五中午前把 STEP 模型发群里，留足 1.8 毫米净空。",
                    }
                ],
            },
            "highlights_and_ideas": [
                {
                    "id": "demo_hl_1",
                    "category": "highlight",
                    "title": "口令标记「记进待办」",
                    "body": "底壳热熔螺母孔径放大至 3.4mm 并增加 0.8mm 硅麦密封泡棉圈。",
                    "session_id": "demo_sess_lab_01",
                    "wall_time": "19:42:18",
                    "evidence_quote": "",
                }
            ],
            "mindmap_tree": {
                "label": f"{eff_date} 全天脉络",
                "children": (
                    [
                        {"label": "10:25 英语精听", "children": [{"label": "转折信号词"}, {"label": "at our fingertips"}]},
                        {"label": "19:30 硬件底座评审", "children": [{"label": "螺母孔径改 3.4mm"}, {"label": "整机 BOM 54.6 元"}]},
                    ]
                    if include_study
                    else [
                        {"label": "19:30 硬件底座评审", "children": [{"label": "螺母孔径改 3.4mm"}, {"label": "FPC 1.8mm 让位槽"}, {"label": "整机 BOM 54.6 元"}]},
                    ]
                ),
            },
            "private_diagnostics": {"focus_audit": [], "speech_summary": ""},
            "updated_at": f"{eff_date}T20:05:00",
        },
        "sessions": (
            [
                {
                    "id": cet["id"],
                    "title": cet["title"],
                    "record_date": eff_date,
                    "start_wall_time": cet["start_wall_time"],
                    "end_wall_time": cet["end_wall_time"],
                    "duration_ms": cet["duration_ms"],
                    "speech_duration_ms": cet["speech_duration_ms"],
                    "mode": "classroom",
                    "asr_engine": "qwen3_asr",
                    "scene_hint": "classroom",
                    "analysis_track": "study",
                    "subject_name": "大学英语精听",
                    "matched_course": cet["matched_course"],
                    "segment_count": 174,
                    "pending_review_count": 0,
                    "voice_tag_count": 1,
                }
            ]
            if include_study
            else []
        )
        + [
            {
                "id": lab["id"],
                "title": lab["title"],
                "record_date": eff_date,
                "start_wall_time": lab["start_wall_time"],
                "end_wall_time": lab["end_wall_time"],
                "duration_ms": lab["duration_ms"],
                "speech_duration_ms": lab["speech_duration_ms"],
                "mode": "standard",
                "asr_engine": "qwen3_asr",
                "scene_hint": "team_sync",
                "analysis_track": "general",
                "subject_name": "",
                "matched_course": "",
                "segment_count": 96,
                "pending_review_count": 0,
                "voice_tag_count": 2,
            }
        ],
    }
