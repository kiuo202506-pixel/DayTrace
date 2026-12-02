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
                    "doing": "DayTrace v1.1 连续超长页矢量讲义与抗串音声纹引擎升级 + ESP32-S3 桌面墨水屏底座 KiCad 原理图复核",
                    "next_step": "导出第 3 讲单页全矢量超长讲义 PDF；提交首版四层板 Gerber 打样",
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
                    "id": -105,
                    "title": "结合《高等工程力学》Ch.2 课件生成第 1–3 讲靶向刷题集与空白自测长 PDF",
                    "bucket": "agent_task",
                    "status": "pending",
                    "priority": "high",
                    "note": "语音口令「交给AI」自动入池 · 待外部高阶 Agent 调用 read_courseware 生成",
                    "source_session_id": "demo_sess_mech_03",
                    "source_seg_id": -104,
                    "source_start_ms": 4910000,
                    "source_time_label": "01:21:50",
                    "source_title": "第3讲：刚体空间力矩、叉积运算与力螺旋简化",
                    "source_subject": "高等工程力学",
                    "source_date": today_iso,
                    "source_quote": "交给AI，晚上结合工程力学第二章官方讲义和习题册，帮我整理一份带空白手算卷的考前刷题长 PDF。",
                    "source_context_lines": [
                        {
                            "seg_id": -104,
                            "speaker_name": "本人（佩戴者）",
                            "time_label": "01:21:50",
                            "wall_start": "11:46:50",
                            "start_ms": 4910000,
                            "clip_rel_path": "",
                            "text": "交给AI，晚上结合工程力学第二章官方讲义和习题册，帮我整理一份带空白手算卷的考前刷题长 PDF。",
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

    # Default: demo_sess_mech_03 (Flagship v3 Bilingual Mechanics Handout with Inline SVGs & Aligned KaTeX)
    demo_svg_central_axis = (
        '<svg viewBox="0 0 560 190" role="img" aria-label="中心轴垂足 Q0 与正交关系示意图" xmlns="http://www.w3.org/2000/svg">'
        '<defs>'
        '<marker id="arrB" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#1D4ED8"/></marker>'
        '<marker id="arrG" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#059669"/></marker>'
        '</defs>'
        '<line x1="75" y1="119" x2="485" y2="37" stroke="#059669" stroke-width="2" stroke-dasharray="6 4"/>'
        '<text x="454" y="27" text-anchor="middle" font-size="14" font-weight="700" fill="#059669">中心轴 (Δ)</text>'
        '<circle cx="203" cy="161" r="4.5" fill="currentColor"/>'
        '<text x="216" y="168" font-size="14" font-weight="600" fill="currentColor">原点 O</text>'
        '<line x1="203" y1="161" x2="191.5" y2="103.5" stroke="#1D4ED8" stroke-width="2.5" marker-end="url(#arrB)"/>'
        '<text x="142" y="140" font-size="13.5" font-weight="600" fill="#1D4ED8">OQ₀ ⊥ R</text>'
        '<path d="M 192.4 108 L 204.4 105.6 L 202 93.6" fill="none" stroke="currentColor" stroke-width="1.5"/>'
        '<circle cx="190" cy="96" r="4.8" fill="#1D4ED8"/>'
        '<text x="176" y="80" text-anchor="middle" font-size="14" font-weight="700" fill="#1D4ED8">垂足 Q₀</text>'
        '<circle cx="320" cy="70" r="4.8" fill="#059669"/>'
        '<text x="316" y="53" text-anchor="middle" font-size="14" font-weight="700" fill="#059669">Q(λ)</text>'
        '<line x1="320" y1="70" x2="420" y2="50" stroke="#059669" stroke-width="2.8" marker-end="url(#arrG)"/>'
        '<text x="378" y="84" text-anchor="middle" font-size="14" font-weight="600" fill="#059669">主矢方向 R</text>'
        '</svg>'
    )

    demo_svg_couple_bar = (
        '<svg viewBox="0 0 550 194" role="img" aria-label="对称三力杆与纯力偶受力对比示意图" xmlns="http://www.w3.org/2000/svg">'
        '<defs>'
        '<marker id="arrB2" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#1D4ED8"/></marker>'
        '<marker id="arrG2" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#059669"/></marker>'
        '<marker id="arrI2" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="currentColor"/></marker>'
        '</defs>'
        '<line x1="272" y1="14" x2="272" y2="180" stroke="currentColor" stroke-opacity="0.32" stroke-dasharray="4 4"/>'
        '<text x="136" y="26" text-anchor="middle" font-size="13.5" font-weight="700" fill="currentColor">情形甲｜对称三力杆</text>'
        '<line x1="26" y1="104" x2="246" y2="104" stroke="currentColor" stroke-width="1.2" marker-end="url(#arrI2)"/>'
        '<line x1="136" y1="166" x2="136" y2="40" stroke="currentColor" stroke-width="1.2" marker-end="url(#arrI2)"/>'
        '<rect x="52" y="99" width="168" height="10" rx="3" fill="currentColor" fill-opacity="0.14" stroke="currentColor" stroke-width="1.3"/>'
        '<text x="38" y="124" font-size="12.5" font-weight="600" fill="currentColor">A(-L)</text>'
        '<text x="122" y="124" font-size="12.5" font-weight="600" fill="currentColor">O</text>'
        '<text x="204" y="124" font-size="12.5" font-weight="600" fill="currentColor">B(+L)</text>'
        '<line x1="52" y1="104" x2="52" y2="52" stroke="#1D4ED8" stroke-width="2.4" marker-end="url(#arrB2)"/>'
        '<text x="52" y="45" text-anchor="middle" font-size="12.5" font-weight="600" fill="#1D4ED8">+F y</text>'
        '<line x1="220" y1="104" x2="220" y2="52" stroke="#1D4ED8" stroke-width="2.4" marker-end="url(#arrB2)"/>'
        '<text x="220" y="45" text-anchor="middle" font-size="12.5" font-weight="600" fill="#1D4ED8">+F y</text>'
        '<line x1="136" y1="104" x2="136" y2="162" stroke="#059669" stroke-width="2.6" marker-end="url(#arrG2)"/>'
        '<text x="166" y="160" font-size="12.5" font-weight="600" fill="#059669">-2F y</text>'
        '<text x="136" y="182" text-anchor="middle" font-size="12.5" font-weight="600" fill="#059669">R = 0, M_O = 0 (静平衡)</text>'
        '<text x="412" y="26" text-anchor="middle" font-size="13.5" font-weight="700" fill="currentColor">情形乙｜双手反向施力与换点 Q</text>'
        '<line x1="298" y1="104" x2="520" y2="104" stroke="currentColor" stroke-width="1.2" marker-end="url(#arrI2)"/>'
        '<line x1="410" y1="166" x2="410" y2="40" stroke="currentColor" stroke-width="1.2" marker-end="url(#arrI2)"/>'
        '<rect x="326" y="99" width="168" height="10" rx="3" fill="currentColor" fill-opacity="0.14" stroke="currentColor" stroke-width="1.3"/>'
        '<text x="310" y="92" font-size="12.5" font-weight="600" fill="currentColor">A(-L)</text>'
        '<text x="396" y="124" font-size="12.5" font-weight="600" fill="currentColor">O</text>'
        '<text x="476" y="124" font-size="12.5" font-weight="600" fill="currentColor">B(+L)</text>'
        '<line x1="326" y1="104" x2="326" y2="154" stroke="#1D4ED8" stroke-width="2.4" marker-end="url(#arrB2)"/>'
        '<text x="326" y="170" text-anchor="middle" font-size="12.5" font-weight="600" fill="#1D4ED8">-F y</text>'
        '<line x1="494" y1="104" x2="494" y2="52" stroke="#1D4ED8" stroke-width="2.4" marker-end="url(#arrB2)"/>'
        '<text x="494" y="45" text-anchor="middle" font-size="12.5" font-weight="600" fill="#1D4ED8">+F y</text>'
        '<path d="M 428 88 A 22 22 0 1 0 392 88" fill="none" stroke="#059669" stroke-width="2.1" marker-end="url(#arrG2)"/>'
        '<text x="410" y="74" text-anchor="middle" font-size="12" font-weight="600" fill="#059669">+2LF z</text>'
        '<circle cx="456" cy="54" r="3.8" fill="#059669"/>'
        '<text x="466" y="58" font-size="12.5" font-weight="600" fill="#059669">Q</text>'
        '<line x1="456" y1="54" x2="414" y2="100" stroke="#059669" stroke-width="1.4" stroke-dasharray="3 3" marker-end="url(#arrG2)"/>'
        '<text x="412" y="182" text-anchor="middle" font-size="12.5" font-weight="600" fill="#1D4ED8">R = 0, M_O = M_Q = +2LF z</text>'
        '</svg>'
    )

    v2_mech_notes: Dict[str, Any] = {
        "schema": "daytrace.study_notes.v3",
        "version_no": 2,
        "version_label": "V2 · 双源交叉精修",
        "created_at": today_iso,
        "updated_at": today_iso,
        "synthesis_mode": "Agent 精修（双机位交叉核验 · 结合绑定教材 Ch.2）",
        "subject_name": "高等工程力学",
        "subject_template": "bilingual_stem",
        "lecture_title": "第 2 章 力螺旋（torsor）：空间约化、主矩换点、中心轴与四类判别",
        "one_line_takeaway": (
            "作用在刚体上的任意空间力系，选定参考点 $P$ 后均可归结为主矢 $\\vec{R}$（平动合力）与对点主矩 $\\vec{M}_P$（绕点转动效应）两个向量。"
            "配合换点公式 $\\vec{M}_B = \\vec{M}_A + \\overrightarrow{BA}\\wedge\\vec{R}$ 与标量不变量 $I_{\\mathcal{T}} = \\vec{R}\\cdot\\vec{M}_P$，"
            "即可完备判别零力螺旋、纯力偶、滑移矢与一般力螺旋，并定位主矩模长最小的中心轴。"
        ),
        "learning_roadmap": [
            "点 $P$ 约化元素 $(\\vec{R}, \\vec{M}_P)$",
            "主矩换点与特殊平行方向",
            "标量不变量与等投影性",
            "四类力螺旋判别",
            "中心轴垂足与参数方程",
        ],
        "quality_audit": {
            "refined_by": "agent:external",
            "refined_at": today_iso,
            "asr_quality_note": "采用领夹麦 32-bit Float 主轨与平板副机位双源互补校订，结合绑定《Engineering_Mechanics_Course_Material.pdf》Ch.2 pp.18–27 逐项核验公式与数值。",
            "cross_verified_session_id": "demo_sess_mech_03_backup",
            "corrected_segment_count": 9,
            "uncertain_ranges": [],
        },
        "formulas_and_theorems": [
            {
                "name": "离散力系约化元素",
                "latex": "\\{\\mathcal{T}\\}_P = \\begin{Bmatrix} \\vec{R} = \\sum_{i=1}^{n} \\vec{F}_i \\\\[4pt] \\vec{M}_P = \\sum_{i=1}^{n} \\overrightarrow{PM_i} \\wedge \\vec{F}_i \\end{Bmatrix}_P",
                "condition": "右手正交规范基，长度统一为 $\\text{m}$；$\\vec{R}$ 与参考点无关。",
                "usage": "位矢 $\\overrightarrow{PM_i}$ 由矩心 $P$ 指向施力点 $M_i$；过点 $P$ 的力矩为零。",
                "source_ref": "Course Material Ch.2.2 p.18",
                "time_label": "00:14:22",
                "start_ms": 862000,
            },
            {
                "name": "主矩换点公式",
                "latex": "\\vec{M}_B = \\vec{M}_A + \\overrightarrow{BA}\\wedge\\vec{R} = \\vec{M}_A - \\overrightarrow{AB}\\wedge\\vec{R}",
                "condition": "题干若给 $\\overrightarrow{AB}$，须先整体取反写 $\\overrightarrow{BA} = -\\overrightarrow{AB}$。",
                "usage": "若 $\\overrightarrow{AB}\\parallel\\vec{R}$，则附加矩为零，$\\vec{M}_B = \\vec{M}_A$。",
                "source_ref": "Course Material Ch.2.4 p.22",
                "time_label": "00:36:45",
                "start_ms": 2205000,
            },
            {
                "name": "标量不变量与等投影性",
                "latex": "I_{\\mathcal{T}} = \\vec{R}\\cdot\\vec{M}_A = \\vec{R}\\cdot\\vec{M}_B, \\qquad \\vec{M}_A\\cdot\\overrightarrow{AB} = \\vec{M}_B\\cdot\\overrightarrow{AB}",
                "condition": "空间任意两点恒成立；$I_{\\mathcal{T}}$ 单位为 $\\text{N}^2\\cdot\\text{m}$。",
                "usage": "由 $I_{\\mathcal{T}}=0$（$\\vec{R}\\neq\\vec{0}$）判别滑移矢；用点积十秒自检换点结果。",
                "source_ref": "Course Material Ch.2.4 p.23",
                "time_label": "00:41:10",
                "start_ms": 2470000,
            },
            {
                "name": "中心轴垂足与轴上主矩",
                "latex": "\\overrightarrow{OQ_0} = \\frac{\\vec{R}\\wedge\\vec{M}_O}{\\|\\vec{R}\\|^2}, \\qquad \\forall Q\\in(\\Delta),\\ \\vec{M}_Q = \\frac{I_{\\mathcal{T}}}{\\|\\vec{R}\\|^2}\\vec{R}",
                "condition": "仅当 $\\vec{R}\\neq\\vec{0}$ 时存在唯一中心轴 $(\\Delta)$。",
                "usage": "分子固定为 $\\vec{R}$ 在左叉乘 $\\vec{M}_O$；参数方程 $\\overrightarrow{OQ}(\\lambda)=\\overrightarrow{OQ_0}+\\lambda\\vec{R}$。",
                "source_ref": "Course Material Ch.2.6 pp.26–27",
                "time_label": "01:02:15",
                "start_ms": 3735000,
            },
        ],
        "concept_tutorials": [
            {
                "title": "中心轴垂足公式的双重向量积严格证明",
                "source_badge": "优化讲解",
                "core_question": "当 $\\vec{R}\\neq\\vec{0}$ 时，如何由共线条件与正交条件唯一导出垂足 $\\overrightarrow{OQ_0} = \\frac{\\vec{R}\\wedge\\vec{M}_O}{\\|\\vec{R}\\|^2}$？",
                "intuition": "中心轴 $(\\Delta)$ 是空间中主矩 $\\vec{M}_Q$ 与主矢 $\\vec{R}$ 共线的点集（满足 $\\vec{R}\\wedge\\vec{M}_Q = \\vec{0}$）。附加垂足正交约束 $\\vec{R}\\cdot\\overrightarrow{OQ_0} = 0$，即可唯一锁定离原点最近的垂足点 $Q_0$。",
                "svg_diagram": demo_svg_central_axis,
                "svg_caption": "中心轴几何关系：垂足 Q₀ 满足 OQ₀ ⊥ R，轴上任一点 Q(λ) 沿主矢方向 R 延伸",
                "formula_latex": "\\overrightarrow{OQ_0} = \\frac{\\vec{R}\\wedge\\vec{M}_O}{\\|\\vec{R}\\|^2}, \\qquad \\overrightarrow{OQ}(\\lambda) = \\overrightarrow{OQ_0} + \\lambda\\vec{R}\\ (\\lambda\\in\\mathbb{R})",
                "symbols": [
                    "$Q_0$：原点 $O$ 在中心轴 $(\\Delta)$ 上的唯一正交垂足（$\\vec{R}\\cdot\\overrightarrow{OQ_0}=0$）",
                    "$\\vec{M}_Q = \\frac{I_{\\mathcal{T}}}{\\|\\vec{R}\\|^2}\\vec{R}$：轴上各点主矩，与 $\\vec{R}$ 共线且模长全场最小"
                ],
                "structured_steps": [
                    {
                        "title": "代入换点公式并展开双重向量积",
                        "prose": "将 $\\vec{M}_{Q_0} = \\vec{M}_O + \\overrightarrow{Q_0 O}\\wedge\\vec{R}$ 代入 $\\vec{R}\\wedge\\vec{M}_{Q_0}=\\vec{0}$：",
                        "latex_block": "\\begin{aligned}\n\\vec{0} &= \\vec{R}\\wedge\\vec{M}_O + \\vec{R}\\wedge\\big(\\overrightarrow{Q_0 O}\\wedge\\vec{R}\\big) \\\\\n&= \\vec{R}\\wedge\\vec{M}_O + (\\vec{R}\\cdot\\vec{R})\\overrightarrow{Q_0 O} - \\big(\\vec{R}\\cdot\\overrightarrow{Q_0 O}\\big)\\vec{R} .\n\\end{aligned}",
                        "explanation": ""
                    },
                    {
                        "title": "利用正交条件消元解出 $\\overrightarrow{OQ_0}$",
                        "prose": "因 $\\vec{R}\\cdot\\overrightarrow{Q_0 O}=0$，移项并将 $\\overrightarrow{Q_0 O}=-\\overrightarrow{OQ_0}$ 反号即得：",
                        "latex_block": "\\|\\vec{R}\\|^2\\overrightarrow{OQ_0} = \\vec{R}\\wedge\\vec{M}_O \\implies \\overrightarrow{OQ_0} = \\frac{\\vec{R}\\wedge\\vec{M}_O}{\\|\\vec{R}\\|^2} .",
                        "explanation": ""
                    }
                ],
                "common_confusion": "分子次序固定为 $\\vec{R}\\wedge\\vec{M}_O$（$\\vec{R}$ 在左），颠倒顺序会使垂足落到原点对称的反侧。",
                "source_ref": "Course Material Ch.2.6 pp.26–27",
                "time_label": "01:02:15",
                "start_ms": 3735000,
            }
        ],
        "worked_examples": [
            {
                "problem": "对称三力杆与纯力偶对比",
                "source_badge": "优化讲解",
                "complexity": "conceptual",
                "core_question": "当两组力系的主矢均为 $\\vec{R}=\\vec{0}$ 时，为何一组保持静止、另一组却发生纯转动？",
                "given": [
                    "直杆长 $2L$，中点在原点 $O(0,0,0)$，左端 $A(-L,0,0)$，右端 $B(L,0,0)$",
                    "情形甲：$A, B$ 各受 $+F\\vec{y}$，中点 $O$ 受 $-2F\\vec{y}$；情形乙：$A$ 受 $-F\\vec{y}$，$B$ 受 $+F\\vec{y}$"
                ],
                "find": [
                    "分别计算两组力系在点 $O$ 的主矢、主矩并判别力螺旋类别",
                    "对情形乙将参考点移至任意点 $Q$，验证力偶矩不随参考点改变"
                ],
                "svg_diagram": demo_svg_couple_bar,
                "svg_caption": "杆件 AB 与两组受力对比：情形甲三力对称平衡，情形乙等大反向平行力构成纯力偶",
                "comparison_cases": [
                    {
                        "title": "情形甲｜对称三力杆",
                        "subtitle": "两端同向支承、中点反向加载",
                        "steps": [
                            {
                                "label": "主矢与对点 $O$ 主矩：",
                                "prose": "",
                                "latex_block": "\\begin{aligned}\n\\vec{R}_{\\text{甲}} &= F\\vec{y} + F\\vec{y} - 2F\\vec{y} = \\vec{0} \\\\\n\\vec{M}_{O,\\text{甲}} &= (-L\\vec{x})\\wedge(F\\vec{y}) + (L\\vec{x})\\wedge(F\\vec{y}) = \\vec{0} .\n\\end{aligned}"
                            }
                        ],
                        "conclusion": "属于零力螺旋，杆件保持静力平衡。"
                    },
                    {
                        "title": "情形乙｜双手反向施力",
                        "subtitle": "两端等大、反向、平行施力",
                        "steps": [
                            {
                                "label": "主矢与对点 $O$ 主矩：",
                                "prose": "",
                                "latex_block": "\\begin{aligned}\n\\vec{R}_{\\text{乙}} &= -F\\vec{y} + F\\vec{y} = \\vec{0} \\\\\n\\vec{M}_{O,\\text{乙}} &= (-L\\vec{x})\\wedge(-F\\vec{y}) + (L\\vec{x})\\wedge(F\\vec{y}) = 2LF\\vec{z} .\n\\end{aligned}"
                            }
                        ],
                        "conclusion": "属于纯力偶，杆件绕中心逆时针转动而不平移。"
                    }
                ],
                "structured_steps": [
                    {
                        "step_label": "换点验证",
                        "title": "将情形乙参考点移至任意点 $Q$",
                        "prose": "",
                        "latex_block": "\\vec{M}_{Q,\\text{乙}} = \\vec{M}_{O,\\text{乙}} + \\overrightarrow{QO}\\wedge\\vec{0} = 2LF\\vec{z} .",
                        "explanation": "纯力偶在全空间任意点处的主矩完全相同。"
                    }
                ],
                "conclusion": "$\\vec{R}=\\vec{0}$ 仅是刚体静力平衡的必要非充分条件，必须继续核验某一点主矩是否为零。",
                "key_trap": "左端位矢必须从矩心 $O$ 指向 $A$ 写作 $\\overrightarrow{OA}=-L\\vec{x}$，误写为 $+L\\vec{x}$ 会将纯力偶错算为零。",
                "source_ref": "Course Material Ch.2.6.2 p.25",
                "time_label": "00:28:12",
                "start_ms": 1692000,
            },
            {
                "problem": "主矩换点双算例与标量不变量验算",
                "source_badge": "课堂原题",
                "complexity": "comprehensive",
                "core_question": "已知点 $A$ 的约化元素与向量 $\\overrightarrow{AB}$，如何准确求得点 $B$ 主矩并用点积当场排查算错？",
                "given": [
                    "算例甲：$\\vec{R}=(2,-1,3)$，$\\vec{M}_A=(1,4,-2)$，$\\overrightarrow{AB}=(1,2,-1)$",
                    "算例乙：$\\vec{R}=(2,1,2)$，$\\vec{M}_A=(3,-1,4)$，$\\overrightarrow{AB}=(1,2,1)$"
                ],
                "find": [
                    "分别求出两道算例在点 $B$ 处的主矩 $\\vec{M}_B$",
                    "在 $A, B$ 两点计算标量不变量 $I_{\\mathcal{T}}$ 与等投影性核验结果"
                ],
                "comparison_cases": [
                    {
                        "title": "算例甲｜先取 BA = (-1, -2, 1)",
                        "subtitle": "",
                        "steps": [
                            {
                                "label": "",
                                "prose": "",
                                "latex_block": "\\begin{aligned}\n\\overrightarrow{BA}\\wedge\\vec{R} &= (-1,-2,1)\\wedge(2,-1,3) \\\\\n&= (-5,\\ 5,\\ 5) \\\\[3pt]\n\\vec{M}_B &= (1,4,-2)+(-5,5,5) = (-4,\\ 9,\\ 3) .\n\\end{aligned}"
                            }
                        ],
                        "conclusion": "$\\vec{M}_B = (-4, 9, 3)$，主矢仍为 $(2,-1,3)$。"
                    },
                    {
                        "title": "算例乙｜先取 BA = (-1, -2, -1)",
                        "subtitle": "",
                        "steps": [
                            {
                                "label": "",
                                "prose": "",
                                "latex_block": "\\begin{aligned}\n\\overrightarrow{BA}\\wedge\\vec{R} &= (-1,-2,-1)\\wedge(2,1,2) \\\\\n&= (-3,\\ 0,\\ 3) \\\\[3pt]\n\\vec{M}_B &= (3,-1,4)+(-3,0,3) = (0,\\ -1,\\ 7) .\n\\end{aligned}"
                            }
                        ],
                        "conclusion": "$\\vec{M}_B = (0, -1, 7)$，主矢仍为 $(2,1,2)$。"
                    }
                ],
                "structured_steps": [
                    {
                        "step_label": "不变量验算",
                        "title": "核对 $A, B$ 两点标量不变量与等投影性",
                        "prose": "",
                        "latex_block": "\\begin{aligned}\n\\text{算例甲：}\\vec{R}\\cdot\\vec{M}_A &= 2-4-6 = -8, \\qquad \\vec{R}\\cdot\\vec{M}_B = -8-9+9 = -8 \\\\\n\\text{算例乙：}\\vec{R}\\cdot\\vec{M}_A &= 6-1+8 = 13, \\qquad \\vec{R}\\cdot\\vec{M}_B = 0-1+14 = 13 \\\\\n\\text{等投影：}\\vec{M}_A\\cdot\\overrightarrow{AB} &= 3-2+4 = 5, \\qquad \\vec{M}_B\\cdot\\overrightarrow{AB} = 0-2+7 = 5\n\\end{aligned}",
                        "explanation": ""
                    }
                ],
                "conclusion": "换点前先将 $\\overrightarrow{AB}$ 反号为 $\\overrightarrow{BA}$：算例甲守恒量为 $I_{\\mathcal{T}}=-8$，算例乙守恒量为 $I_{\\mathcal{T}}=13$ 且连线投影为 $5$。",
                "key_trap": "切忌直接把题干给定的 $\\overrightarrow{AB}$ 代入叉积，否则附加力矩三项分量符号全部写反。",
                "variant_drill": {
                    "title": "沿主矢平行方向移动参考点",
                    "source_badge": "补充变式",
                    "prompt": "若算例甲中另取点 $C$ 使 $\\overrightarrow{AC}=(-4,2,-6)=-2\\vec{R}$，求 $\\vec{M}_C$。",
                    "latex_block": "\\overrightarrow{CA}\\wedge\\vec{R} = (2\\vec{R})\\wedge\\vec{R} = \\vec{0} \\implies \\vec{M}_C = \\vec{M}_A = (1, 4, -2) .",
                    "conclusion": "沿平行于主矢 $\\vec{R}$ 的直线移动参考点时，主矩保持不变。"
                },
                "correction_note": "板书校对说明：课堂巡视发现多名同学漏做位矢取反，讲师现场补充点积不变量十秒自检步骤。",
                "source_ref": "Tutorial Problems Ex.2–Ex.3 pp.1–2",
                "time_label": "00:36:45",
                "start_ms": 2205000,
            },
        ],
        "practice_exercises": [
            {
                "id": "DM_P1",
                "category": "理解题",
                "source_badge": "补充变式",
                "topic": "四类力螺旋判别与共面力系退化规律",
                "question": "给定原点约化元素：(a) $\\vec{R}=(0,0,0),\\ \\vec{M}_O=(0,-5,0)$；(b) $\\vec{R}=(1,2,-2),\\ \\vec{M}_O=(2,1,2)$；(c) $\\vec{R}=(2,0,1),\\ \\vec{M}_O=(1,3,2)$（力 $\\text{N}$，矩 $\\text{N}\\cdot\\text{m}$）。判别各自类别，并说明为何 $xy$ 平面共面非零力系必为滑移矢或纯力偶。",
                "given": ["三组原点约化元素 $(\\vec{R}, \\vec{M}_O)$"],
                "find": ["计算 $I_{\\mathcal{T}}$ 判别类别，解释平面共面力系退化原因"],
                "hint": "当 $\\vec{R}\\neq\\vec{0}$ 时必须算出代数点积 $I_{\\mathcal{T}}=\\vec{R}\\cdot\\vec{M}_O$ 是否为零。",
                "structured_steps": [
                    {
                        "title": "逐组计算标量不变量",
                        "prose": "",
                        "latex_block": "\\begin{aligned}\n(a)\\ &\\vec{R}=\\vec{0},\\ \\vec{M}_O\\neq\\vec{0} \\implies \\text{纯力偶} \\\\\n(b)\\ &I_{\\mathcal{T}} = 1(2)+2(1)+(-2)(2) = 0 \\implies \\text{滑移矢} \\\\\n(c)\\ &I_{\\mathcal{T}} = 2(1)+0(3)+1(2) = 4\\neq 0 \\implies \\text{一般力螺旋}\n\\end{aligned}",
                        "explanation": ""
                    }
                ],
                "answer_text": "(a) 纯力偶；(b) 滑移矢；(c) 一般力螺旋。平面力系 $\\vec{R}$ 在 $xy$ 面内而 $\\vec{M}_O$ 沿 $z$ 轴，恒有 $I_{\\mathcal{T}}=0$。",
                "verification_note": "量纲核验：$I_{\\mathcal{T}}$ 单位为 $\\text{N}^2\\cdot\\text{m}$，第 (b) 组验证了非零三维主矩点积仍可能为零。"
            },
            {
                "id": "DM_P2",
                "category": "变式题",
                "source_badge": "补充变式",
                "topic": "换点公式逆向反求旧点主矩与双不变量核验",
                "question": "已知主矢 $\\vec{R}=(1,2,-2)\\,(\\text{N})$，点 $B(2,-1,3)\\,(\\text{m})$ 处主矩 $\\vec{M}_B=(-5,4,3)\\,(\\text{N}\\cdot\\text{m})$。逆向求点 $A(1,1,1)\\,(\\text{m})$ 处的主矩 $\\vec{M}_A$ 并完成双不变量验算。",
                "given": ["$\\vec{R}=(1,2,-2)\\,\\text{N}$，$A(1,1,1)\\,\\text{m}$，$B(2,-1,3)\\,\\text{m}$，$\\vec{M}_B=(-5,4,3)\\,\\text{N}\\cdot\\text{m}$"],
                "find": ["求 $\\vec{M}_A$ 并核验标量不变量与等投影性"],
                "hint": "待求点为 $A$、已知点为 $B$，按 $\\vec{M}_A = \\vec{M}_B + \\overrightarrow{AB}\\wedge\\vec{R}$ 列式。",
                "structured_steps": [
                    {
                        "title": "由 $\\overrightarrow{AB}=(1,-2,2)$ 计算 $\\vec{M}_A$",
                        "prose": "",
                        "latex_block": "\\vec{M}_A = (-5,4,3) + (1,-2,2)\\wedge(1,2,-2) = (-5,4,3)+(0,4,4) = (-5,8,7)\\,(\\text{N}\\cdot\\text{m}) .",
                        "explanation": ""
                    }
                ],
                "answer_text": "$\\vec{M}_A = (-5, 8, 7)\\,(\\text{N}\\cdot\\text{m})$。",
                "verification_note": "$\\vec{R}\\cdot\\vec{M}_B = \\vec{R}\\cdot\\vec{M}_A = -3\\,\\text{N}^2\\cdot\\text{m}$；$\\vec{M}_B\\cdot\\overrightarrow{AB} = \\vec{M}_A\\cdot\\overrightarrow{AB} = -7\\,\\text{N}\\cdot\\text{m}^2$。"
            },
            {
                "id": "DM_P3",
                "category": "综合题",
                "source_badge": "补充变式",
                "topic": "三维中心轴定位与换参考点不变性验证",
                "question": "设原点处 $\\vec{R}=(2,-1,2)\\,(\\text{N}),\\ \\vec{M}_O=(1,5,3)\\,(\\text{N}\\cdot\\text{m})$。(1) 求中心轴垂足 $\\overrightarrow{OQ_0}$ 与参数方程；(2) 改选点 $A(1,0,1)\\,(\\text{m})$ 重算垂足 $H_A$，证明 $H_A$ 落在同一条中心轴上。",
                "given": ["$\\vec{R}=(2,-1,2)\\,\\text{N}$，$\\vec{M}_O=(1,5,3)\\,\\text{N}\\cdot\\text{m}$，$A(1,0,1)\\,\\text{m}$"],
                "find": ["求 $\\overrightarrow{OQ_0}$、参数方程与 $\\overrightarrow{OH_A}$，验证共线对应的 $\\lambda$"],
                "hint": "由 $\\overrightarrow{AH_A}=\\frac{\\vec{R}\\wedge\\vec{M}_A}{\\|\\vec{R}\\|^2}$ 算出新垂足后加上 $\\overrightarrow{OA}$。",
                "structured_steps": [
                    {
                        "title": "计算原点垂足与点 $A$ 垂足比对",
                        "prose": "",
                        "latex_block": "\\begin{aligned}\n\\overrightarrow{OQ_0} &= \\frac{(2,-1,2)\\wedge(1,5,3)}{9} = \\frac{1}{9}(-13,-4,11)\\,(\\text{m}) \\\\\n\\vec{M}_A &= (1,5,3)+(-1,0,-1)\\wedge(2,-1,2) = (0,5,4)\\,(\\text{N}\\cdot\\text{m}) \\\\\n\\overrightarrow{OH_A} &= (1,0,1) + \\frac{(2,-1,2)\\wedge(0,5,4)}{9} = \\frac{1}{9}(-5,-8,19) = \\overrightarrow{OQ_0} + \\frac{4}{9}\\vec{R} .\n\\end{aligned}",
                        "explanation": ""
                    }
                ],
                "answer_text": "垂足 $Q_0 = \\frac{1}{9}(-13,-4,11)\\,\\text{m}$，新垂足 $H_A = \\frac{1}{9}(-5,-8,19)\\,\\text{m}$ 恰对应参数 $\\lambda = \\frac{4}{9}$ 处的轴上点。",
                "verification_note": "正交核验：$\\vec{R}\\cdot\\overrightarrow{OQ_0} = 0$，$\\vec{R}\\cdot\\overrightarrow{AH_A} = 0$，单位均为 $\\text{m}$。"
            },
        ],
        "self_check_questions": [
            {
                "question": "题干给出 $\\overrightarrow{AB}$ 求 $\\vec{M}_B$ 时，动笔列竖式叉积前的第一步标准动作是什么？",
                "answer_cue": "先在草稿首行显式取反写出 $\\overrightarrow{BA} = -\\overrightarrow{AB}$，再代入 $\\vec{M}_B = \\vec{M}_A + \\overrightarrow{BA}\\wedge\\vec{R}$。"
            },
            {
                "question": "看到空间力系满足 $\\vec{R}\\neq\\vec{0}$ 且 $\\vec{M}_O\\neq\\vec{0}$，能否直接断定它是一般力螺旋？",
                "answer_cue": "不能，必须核算点积 $I_{\\mathcal{T}}=\\vec{R}\\cdot\\vec{M}_O$；若点积为零则是滑移矢。"
            },
        ],
        "pitfall_table": [
            {
                "scene": "换点公式位矢",
                "common_error": "将题干给定的 $\\overrightarrow{AB}$ 直接代入求 $\\vec{M}_B$",
                "correct_handling": "先写 $\\overrightarrow{BA}=-\\overrightarrow{AB}$，核对下标次序 $\\vec{M}_B = \\vec{M}_A + \\overrightarrow{BA}\\wedge\\vec{R}$"
            },
            {
                "scene": "静力平衡判别",
                "common_error": "看到主矢 $\\vec{R}=\\vec{0}$ 即判定刚体平衡",
                "correct_handling": "继续核算某一点主矩 $\\vec{M}_P$，排除纯力偶（$\\vec{R}=\\vec{0},\\ \\vec{M}_P\\neq\\vec{0}$）"
            },
            {
                "scene": "中心轴垂足公式",
                "common_error": "分子颠倒写成 $\\vec{M}_O\\wedge\\vec{R}$ 或分母漏平方",
                "correct_handling": "固定分子 $\\vec{R}\\wedge\\vec{M}_O$（$\\vec{R}$ 在左），分母为 $\\|\\vec{R}\\|^2$"
            },
            {
                "scene": "双力螺旋合成",
                "common_error": "将不同参考点下的 $\\{\\mathcal{T}_1\\}_O$ 与 $\\{\\mathcal{T}_2\\}_A$ 直接相加",
                "correct_handling": "先用换点公式统一搬运到同一参考点，再做主矩线性运算"
            },
        ],
        "exam_signals": [],
        "language_passages": [],
        "bilingual_glossary": [
            {
                "term": "torsor / torseur",
                "phonetic": "/ˈtɔːrsər/",
                "lang_note": "核心对象",
                "meaning": "力螺旋（成对记录主矢 $\\vec{R}$ 与对点主矩 $\\vec{M}_P$ 的数学对象）",
                "collocation": "static torsor / reduction elements",
                "time_label": "00:14:22",
                "start_ms": 862000,
            },
            {
                "term": "scalar invariant / invariant scalaire",
                "phonetic": "/ˈskeɪlər ɪnˈvɛəriənt/",
                "lang_note": "分类判据",
                "meaning": "标量不变量 $I_{\\mathcal{T}} = \\vec{R}\\cdot\\vec{M}_P$",
                "collocation": "verify the scalar invariant",
                "time_label": "00:41:10",
                "start_ms": 2470000,
            },
            {
                "term": "sliding torsor / glisseur",
                "phonetic": "/ˈslaɪdɪŋ ˈtɔːrsər/",
                "lang_note": "高频类别",
                "meaning": "滑移矢（$\\vec{R}\\neq\\vec{0}$ 且 $I_{\\mathcal{T}}=0$，轴上主矩为零）",
                "collocation": "central axis of a sliding torsor",
                "time_label": "01:02:15",
                "start_ms": 3735000,
            },
        ],
        "assignments_and_deadlines": [
            {
                "task": "周三课堂前 20 分钟进行向量分量、换点公式与中心轴 MCQ 随堂小测（闭卷禁计算器，结果须画框标出）",
                "deadline": "周三 10:25",
                "time_label": "00:46:15",
                "start_ms": 2775000,
            }
        ],
        "study_chapters": [
            {"time_label": "00:00:00", "start_ms": 0, "title": "右手正交规范基与离散力系约化元素", "summary": "定义主矢 $\\vec{R}$ 与绑定参考点的主矩 $\\vec{M}_P$"},
            {"time_label": "00:28:12", "start_ms": 1692000, "title": "对称三力杆与纯力偶对比及主矩换点演练", "summary": "区分零力螺旋与纯力偶，演练位矢取反与不变量验算"},
            {"time_label": "01:02:15", "start_ms": 3735000, "title": "中心轴垂足公式双重叉积证明与随堂测验说明", "summary": "导出 $\\overrightarrow{OQ_0}$ 与三维参数方程"},
        ],
    }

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
            "overview": "系统推导空间力系向指定参考点约化为力螺旋的标准流程、主矩换点公式与标量不变量验算，并由双重向量积严格证明中心轴垂足公式。",
            "chapters": [
                {"start_ms": 0, "time_label": "00:00:00", "title": "正向标准正交基与离散力系约化"},
                {"start_ms": 1692000, "time_label": "00:28:12", "title": "对称三力杆、纯力偶与主矩换点演练"},
                {"start_ms": 3735000, "time_label": "01:02:15", "title": "中心轴垂足公式证明与周三随堂测验说明"},
            ],
            "outline_sections": [],
            "todos": [],
        },
        "study_notes": v2_mech_notes,
        "study_versions": [
            {
                "version_no": 1,
                "version_label": "V1 · 声学初稿",
                "created_at": today_iso,
                "synthesis_mode": "single_pass",
                "subject_name": "高等工程力学",
                "subject_template": "bilingual_stem",
                "lecture_title": "空间力矩与叉积基础初稿",
                "one_line_takeaway": "记录课堂讲述的叉积右手定则与力矩基本定义（未经外部课件交叉核对前的初稿）。",
                "exam_signals": [
                    {
                        "point": "力对点 $O$ 之矩等于位矢与力的叉积",
                        "importance": "高频",
                        "pitfall": "注意叉积方向符合右手螺旋",
                        "time_label": "00:14:22",
                        "start_ms": 862000,
                    }
                ],
                "formulas_and_theorems": [
                    {
                        "name": "力对点之矩",
                        "latex": "\\vec{M}_O(\\vec{F}) = \\overrightarrow{OA} \\wedge \\vec{F}",
                        "condition": "三维正交规范基",
                        "usage": "按行列式展开计算",
                        "time_label": "00:14:22",
                        "start_ms": 862000,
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
            v2_mech_notes,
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
                "confidence": 0.96,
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
                "start_ms": 2205000,
                "end_ms": 2224000,
                "wall_start": "11:01:45",
                "wall_end": "11:02:04",
                "text": "In the moment shift formula M_B equals M_A plus BA wedge R, always flip AB into BA on the very first line, then check R dot M_B.",
                "raw_asr_text": "",
                "confidence": 0.97,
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
                "start_ms": 3735000,
                "end_ms": 3754000,
                "wall_start": "11:27:15",
                "wall_end": "11:27:34",
                "text": "Along the central axis Delta, the moment is collinear with the resultant R, and its foot Q0 satisfies R dot OQ0 equals zero.",
                "raw_asr_text": "",
                "confidence": 0.95,
                "match_state": "auto",
                "is_manual_verified": 1,
                "voice_tag": "",
            },
            {
                "id": -104,
                "session_id": "demo_sess_mech_03",
                "seq_idx": 4,
                "speaker_id": "spk_demo_1",
                "speaker_name": "本人（佩戴者）",
                "cluster_label": "SPK_1",
                "start_ms": 4910000,
                "end_ms": 4923000,
                "wall_start": "11:46:50",
                "wall_end": "11:47:03",
                "text": "交给AI，晚上结合工程力学第二章官方讲义和习题册，帮我整理一份带空白手算卷的考前刷题长 PDF。",
                "raw_asr_text": "",
                "confidence": 0.98,
                "match_state": "auto",
                "is_manual_verified": 1,
                "voice_tag": "agent_task",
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
