# -*- coding: utf-8 -*-
"""
personal_os.py —— Incremental Personal File Indexer, Flexible Timetable & Schedule Engine,
Todo Inbox, People Communication Hub & Pluggable Domain Fact-Check Bridge.

Design Principles:
  1. Zero Dual-Source-of-Truth: Local Markdown files configured in `context_plugins` (or `examples/demo_workspace/`
     out of the box) are incrementally indexed by `mtime_ns` into SQLite (`md_file_index`) without modifying files on read.
  2. Minimal Surgical Writes: When user edits Focus lines or appends a Decision / Flow log, only the exact
     target lines are updated/appended (UTF-8 no BOM), backed by byte-exact 5-second Undo snapshots.
  3. Flexible Lifestyle Rules: Morning `08:30–10:00` is excluded from task windows unless a class is scheduled;
     weekly workouts (`每周 3 次 · 每次约 2.5h`) are completely flexible.
  4. Pluggable Domain Benches: Interview verification benches read their connector config from `plugins/<mod>/manifest.json`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .db import Database, now_iso
from .device_sync import AUDIO_EXTENSIONS, probe_audio_metadata
from .postprocess import _call_llm_json, _fmt_rel_hms
from .undo_manager import UndoManager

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

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_WORKSPACE_DIR = REPO_ROOT / "examples" / "demo_workspace"

DEFAULT_COURSE_SUBJECT_MAP = {
    "高等工程力学（双语）": ("高等工程力学", "bilingual_stem"),
    "Engineering Mechanics": ("高等工程力学", "bilingual_stem"),
    "Linear Algebra": ("线性代数", "bilingual_stem"),
    "线性代数": ("线性代数", "math_physics"),
    "高等数学": ("高等数学", "math_physics"),
    "大学物理": ("大学物理", "math_physics"),
    "英语3": ("大学英语四级", "language"),
    "English-3": ("大学英语四级", "language"),
    "大学英语精听与听说": ("大学英语精听", "language"),
    "法语III": ("法语", "language"),
    "French III": ("法语", "language"),
    "机械制图": ("机械制图", "engineering"),
    "Mechanical Drawing": ("机械制图", "engineering"),
    "嵌入式系统与 EDA 设计": ("嵌入式系统设计", "engineering"),
    "电路分析": ("电子电路基础", "engineering"),
    "Electrical Circuit Analysis": ("电子电路基础", "engineering"),
    "马克思主义基本原理": ("马原", "theory_general"),
    "形势与政策3": ("形势与政策", "theory_general"),
    "形势与政策": ("形势与政策", "theory_general"),
    "社会实践": ("社会实践", "theory_general"),
    "体育3": ("体育", "theory_general"),
    "体育专项": ("体育", "theory_general"),
}

NON_CORE_COURSE_IDS = {"DEMO04", "DEMO05"}
NON_CORE_KEYWORDS = (
    "形势与政策",
    "马克思",
    "马原",
    "毛概",
    "思政",
    "近代史",
    "社会实践",
    "体育",
    "pe ",
    "微专业",
    "工业设计",
    "通识",
    "军事",
    "劳动教育",
    "心理健康",
)


def get_effective_course_map(ctx_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Tuple[str, str]]:
    merged = dict(DEFAULT_COURSE_SUBJECT_MAP)
    custom = (ctx_cfg or {}).get("course_subject_map") or {}
    if isinstance(custom, dict):
        for k, v in custom.items():
            if isinstance(v, (list, tuple)) and len(v) >= 2:
                merged[str(k)] = (str(v[0]), str(v[1]))
    return merged


def is_core_recordable_course(course_id: str, raw_name: str, mapped_tpl: str = "") -> bool:
    if (course_id or "").strip() in NON_CORE_COURSE_IDS:
        return False
    low = (raw_name or "").lower()
    if any(k in low for k in NON_CORE_KEYWORDS):
        return False
    if mapped_tpl == "theory_general":
        return False
    return True

WEEKDAY_ZH = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
WEEKDAY_CODE = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def assert_no_forbidden_jargon(*texts: str) -> None:
    joined = "\n".join(t for t in texts if t)
    hits = [w for w in _FORBIDDEN_WORDS if w in joined]
    if hits:
        raise ValueError(f"包含禁用词汇 {hits}，请使用直白表达")


def resolve_personal_paths(ctx_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Path]:
    c = ctx_cfg or {}

    def _pick(cfg_val: str, fallback: Path) -> Path:
        if cfg_val:
            cand = Path(cfg_val)
            if not cand.is_absolute():
                cand = (REPO_ROOT / cand).resolve()
            if cand.exists():
                return cand
        return fallback

    focus_p = _pick(c.get("focus_md_path", ""), DEMO_WORKSPACE_DIR / "focus_demo.md")
    base_dir = focus_p.parent if focus_p.is_file() else DEMO_WORKSPACE_DIR

    return {
        "index_md": _pick(c.get("index_md_path", ""), DEMO_WORKSPACE_DIR / "index_demo.md"),
        "me_md": _pick(c.get("me_md_path", ""), DEMO_WORKSPACE_DIR / "me_demo.md"),
        "people_md": _pick(c.get("people_md_path", ""), DEMO_WORKSPACE_DIR / "people_demo.md"),
        "focus_md": focus_p,
        "decisions_md": _pick(c.get("decisions_md_path", ""), DEMO_WORKSPACE_DIR / "decisions_demo.md"),
        "projects_md": _pick(c.get("projects_md_path", ""), DEMO_WORKSPACE_DIR / "projects_demo.md"),
        "stack_md": _pick(c.get("stack_md_path", ""), DEMO_WORKSPACE_DIR / "stack_demo.md"),
        "schedule_json": _pick(c.get("schedule_json_path", ""), DEMO_WORKSPACE_DIR / "schedule_demo.json"),
    }


# ---------- Incremental File Indexer (mtime_ns cache in SQLite) ----------
def get_incremental_index(
    db: Database,
    file_key: str,
    file_path: Path,
    parser_fn: Callable[[str], Dict[str, Any]],
) -> Dict[str, Any]:
    if not file_path.is_file():
        return {"exists": False, "file_path": str(file_path)}
    st = file_path.stat()
    mtime_ns = int(st.st_mtime_ns)

    with db.connect() as conn:
        row = conn.execute(
            "SELECT mtime_ns, parsed_json FROM md_file_index WHERE file_key = ? AND file_path = ?",
            (file_key, str(file_path)),
        ).fetchone()
        if row and int(row["mtime_ns"]) == mtime_ns:
            try:
                cached = json.loads(row["parsed_json"] or "{}")
                cached["_from_cache"] = True
                return cached
            except Exception:
                pass

    raw_text = file_path.read_text(encoding="utf-8", errors="replace")
    digest = hashlib.sha256(raw_text.encode("utf-8", errors="replace")).hexdigest()[:16]
    parsed = parser_fn(raw_text)
    parsed["exists"] = True
    parsed["file_path"] = str(file_path)
    parsed["sha256"] = digest
    parsed["mtime_iso"] = dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")

    with db.connect() as conn:
        conn.execute(
            "INSERT INTO md_file_index (file_key, file_path, mtime_ns, sha256, parsed_json, indexed_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(file_key) DO UPDATE SET file_path=excluded.file_path, mtime_ns=excluded.mtime_ns, "
            "sha256=excluded.sha256, parsed_json=excluded.parsed_json, indexed_at=excluded.indexed_at",
            (file_key, str(file_path), mtime_ns, digest, json.dumps(parsed, ensure_ascii=False), now_iso()),
        )
    return parsed


# ---------- Markdown Parsers ----------
def _parse_md_table(lines: List[str]) -> List[List[str]]:
    rows: List[List[str]] = []
    for ln in lines:
        s = ln.strip()
        if not s.startswith("|") or not s.endswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.match(r"^:?-+:?$", c) for c in cells if c != ""):
            continue
        rows.append(cells)
    return rows


def _parse_focus_md(text: str) -> Dict[str, Any]:
    lines = text.splitlines()
    section = ""
    focus_map = {"doing": "", "next_step": "", "deadlines": "", "blocked": "", "updated_at": ""}
    todo_lines: List[str] = []
    wait_lines: List[str] = []
    cal_bullets: List[str] = []
    flow_entries: List[str] = []

    for ln in lines:
        s = ln.strip()
        if s.startswith("## "):
            hdr = s[3:].strip()
            if hdr.startswith("焦点"):
                section = "focus"
            elif hdr.startswith("校历"):
                section = "calendar"
            elif hdr.startswith("待办"):
                section = "todos"
            elif hdr.startswith("等外部条件"):
                section = "waiting"
            elif hdr.startswith("流水"):
                section = "flow"
            else:
                section = "other"
            continue

        if section == "focus" and s.startswith("- "):
            if "**在做**" in s:
                focus_map["doing"] = re.sub(r"^-\s*\*\*在做\*\*[：:]\s*", "", s).strip()
            elif "**下一步**" in s:
                focus_map["next_step"] = re.sub(r"^-\s*\*\*下一步\*\*[：:]\s*", "", s).strip()
            elif "**硬截止**" in s or "**截止**" in s:
                focus_map["deadlines"] = re.sub(r"^-\s*\*\*(?:硬)?截止\*\*[：:]\s*", "", s).strip()
            elif "**卡在**" in s:
                focus_map["blocked"] = re.sub(r"^-\s*\*\*卡在\*\*[：:]\s*", "", s).strip()
            elif "更新于" in s:
                focus_map["updated_at"] = re.sub(r"^-\s*更新于[：:]\s*", "", s).strip()
        elif section == "calendar" and s.startswith("- "):
            cal_bullets.append(s[2:].strip())
        elif section == "todos" and s.startswith("|"):
            todo_lines.append(s)
        elif section == "waiting" and s.startswith("|"):
            wait_lines.append(s)
        elif section == "flow" and (s.startswith("- ") or s.startswith("### ")):
            if len(flow_entries) < 12:
                flow_entries.append(s.lstrip("#- ").strip())

    todo_tbl = _parse_md_table(todo_lines)
    deadlines_table = []
    for r in todo_tbl[1:]:
        if len(r) >= 2 and r[0]:
            deadlines_table.append({"item": r[0], "due": r[1], "note": r[2] if len(r) > 2 else ""})

    wait_tbl = _parse_md_table(wait_lines)
    waiting_table = []
    for r in wait_tbl[1:]:
        if len(r) >= 2 and r[0]:
            waiting_table.append({"item": r[0], "missing": r[1]})

    return {
        "focus": focus_map,
        "calendar_notes": cal_bullets,
        "hard_todos": deadlines_table,
        "waiting_external": waiting_table,
        "recent_flow": flow_entries,
    }


def _parse_decisions_md(text: str) -> Dict[str, Any]:
    lines = text.splitlines()
    in_active = False
    tbl_lines: List[str] = []
    for ln in lines:
        s = ln.strip()
        if s.startswith("## "):
            if "当前有效" in s:
                in_active = True
                continue
            elif in_active:
                break
        if in_active and s.startswith("|"):
            tbl_lines.append(s)

    parsed_rows = _parse_md_table(tbl_lines)
    decisions = []
    for r in parsed_rows[1:]:
        if len(r) >= 4:
            decisions.append({
                "no": r[0],
                "decision": re.sub(r"\*\*", "", r[1]),
                "raw_decision": r[1],
                "date": r[2],
                "overturn_if": r[3],
            })
    return {"active_decisions": decisions}


def _parse_people_md(text: str) -> Dict[str, Any]:
    lines = text.splitlines()
    group_name = ""
    cur_person: Optional[Dict[str, Any]] = None
    people: List[Dict[str, Any]] = []

    for ln in lines:
        s = ln.strip()
        if s.startswith("## ") and "一句话判据" not in s:
            group_name = s[3:].strip()
            if cur_person:
                people.append(cur_person)
                cur_person = None
            continue
        if s.startswith("### "):
            if cur_person:
                people.append(cur_person)
            raw_nm = s[4:].strip()
            clean_nm = re.sub(r"\s*[（(].*?[)）]", "", raw_nm).strip()
            if clean_nm == "我":
                cur_person = None
                continue
            cur_person = {
                "name": clean_nm,
                "display_header": raw_nm,
                "group": group_name,
                "role": "",
                "comm_rule": "",
                "notes": [],
            }
            continue
        if cur_person and s.startswith("- "):
            bullet = s[2:].strip()
            if "**角色**" in bullet:
                cur_person["role"] = re.sub(r"^\*\*角色\*\*[：:]\s*", "", bullet)
            elif "怎么打交道" in bullet or "分工" in bullet:
                cur_person["comm_rule"] = re.sub(r"^\*\*.*?\*\*[：:]\s*", "", bullet)
            else:
                cur_person["notes"].append(re.sub(r"\*\*", "", bullet))

    if cur_person:
        people.append(cur_person)
    return {"people": people}


def _parse_projects_md(text: str) -> Dict[str, Any]:
    lines = text.splitlines()
    projects: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for ln in lines:
        s = ln.strip()
        if s.startswith("## "):
            if cur:
                projects.append(cur)
            cur = {"title": s[3:].strip(), "what": "", "owner_scope": "", "stop_if": ""}
            continue
        if cur and s.startswith("**是什么**"):
            cur["what"] = re.sub(r"^\*\*是什么\*\*[：:]\s*", "", s)
        elif cur and s.startswith("**我负责什么**"):
            cur["owner_scope"] = re.sub(r"^\*\*我负责什么\*\*[：:]\s*", "", s)
        elif cur and s.startswith("**终止条件**"):
            cur["stop_if"] = re.sub(r"^\*\*终止条件\*\*[：:]\s*", "", s)
    if cur:
        projects.append(cur)
    return {"projects": projects}


# ---------- Minimal Surgical Markdown Sync (with 5s Undo) ----------
def patch_focus_md_minimal(
    db: Database,
    undo_mgr: UndoManager,
    ctx_cfg: Optional[Dict[str, Any]],
    doing: Optional[str] = None,
    next_step: Optional[str] = None,
    deadlines: Optional[str] = None,
    blocked: Optional[str] = None,
) -> Dict[str, Any]:
    assert_no_forbidden_jargon(doing or "", next_step or "", deadlines or "", blocked or "")
    paths = resolve_personal_paths(ctx_cfg)
    f_path = paths["focus_md"]
    if not f_path.is_file():
        raise FileNotFoundError(f"未找到文件: {f_path}")

    undo_token = undo_mgr.snapshot_file_patch(f_path, f"已修改 {f_path.name} 焦点区")
    raw = f_path.read_bytes().decode("utf-8")
    lines = raw.splitlines(keepends=True)
    today_str = dt.date.today().strftime("%Y-%m-%d")

    in_focus = False
    out_lines: List[str] = []
    for ln in lines:
        s = ln.strip()
        if s.startswith("## "):
            in_focus = s[3:].strip().startswith("焦点")
            out_lines.append(ln)
            continue
        if in_focus and s.startswith("- "):
            eol = "\r\n" if ln.endswith("\r\n") else ("\n" if ln.endswith("\n") else "")
            if "**在做**" in s and doing is not None:
                out_lines.append(f"- **在做**：{doing.strip()}{eol}")
                continue
            if "**下一步**" in s and next_step is not None:
                out_lines.append(f"- **下一步**：{next_step.strip()}{eol}")
                continue
            if ("**硬截止**" in s or "**截止**" in s) and deadlines is not None:
                lbl = "硬截止" if "**硬截止**" in s else "截止"
                out_lines.append(f"- **{lbl}**：{deadlines.strip()}{eol}")
                continue
            if "**卡在**" in s and blocked is not None:
                out_lines.append(f"- **卡在**：{blocked.strip()}{eol}")
                continue
            if "更新于" in s:
                out_lines.append(f"- 更新于：{today_str}{eol}")
                continue
        out_lines.append(ln)

    f_path.write_bytes("".join(out_lines).encode("utf-8"))
    with db.connect() as conn:
        conn.execute("DELETE FROM md_file_index WHERE file_path = ?", (str(f_path),))
    return {"ok": True, "undo_token": undo_token, "focus_data": get_incremental_index(db, "focus_md", f_path, _parse_focus_md)}


def append_decision_md_minimal(
    db: Database,
    undo_mgr: UndoManager,
    ctx_cfg: Optional[Dict[str, Any]],
    title: str,
    summary: str,
    reason: str,
    overturn_if: str,
) -> Dict[str, Any]:
    assert_no_forbidden_jargon(title, summary, reason, overturn_if)
    paths = resolve_personal_paths(ctx_cfg)
    d_path = paths["decisions_md"]
    if not d_path.is_file():
        raise FileNotFoundError(f"未找到文件: {d_path}")

    undo_token = undo_mgr.snapshot_file_patch(d_path, f"已追加决定「{title.strip()[:16]}」")
    raw = d_path.read_text(encoding="utf-8")
    eol = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.splitlines()
    today_full = dt.date.today().strftime("%Y-%m-%d")
    today_mmdd = dt.date.today().strftime("%m-%d")

    # 1. Insert row right below the header separator of `## 当前有效` without touching old rows' wording
    in_active = False
    inserted_row = False
    max_no = 0
    for ln in lines:
        m = re.match(r"^\|\s*(\d+)\s*\|", ln.strip())
        if m:
            max_no = max(max_no, int(m.group(1)))

    new_no = max_no + 1
    row_str = f"| {new_no} | **{title.strip()}**：{summary.strip()} | {today_mmdd} | {overturn_if.strip()} |"
    new_lines: List[str] = []
    for ln in lines:
        new_lines.append(ln)
        s = ln.strip()
        if s.startswith("## ") and "当前有效" in s:
            in_active = True
            continue
        if in_active and not inserted_row and re.match(r"^\|[\s:\-\|]+\|$", s) and "-" in s:
            new_lines.append(row_str)
            inserted_row = True
            in_active = False

    # 2. Insert full entry right below `# 正文` header (or append section if missing)
    final_lines: List[str] = []
    inserted_body = False
    body_block = [
        "",
        f"## {today_full} · {title.strip()}",
        "",
        f"**决定**：{summary.strip()}",
        "",
        "**理由**",
        f"- {reason.strip()}",
        "",
        f"**推翻条件**：{overturn_if.strip()}",
        "",
        "---",
    ]
    for ln in new_lines:
        final_lines.append(ln)
        if not inserted_body and ln.strip().startswith("# 正文"):
            final_lines.extend(body_block)
            inserted_body = True
    if not inserted_body:
        final_lines.extend(["", "---", "", "# 正文", *body_block])

    d_path.write_bytes((eol.join(final_lines) + eol).encode("utf-8"))
    with db.connect() as conn:
        conn.execute("DELETE FROM md_file_index WHERE file_path = ?", (str(d_path),))
    return {
        "ok": True,
        "undo_token": undo_token,
        "decisions_data": get_incremental_index(db, "decisions_md", d_path, _parse_decisions_md),
    }


def append_flow_log_minimal(
    db: Database,
    undo_mgr: Optional[UndoManager],
    ctx_cfg: Optional[Dict[str, Any]],
    entry_text: str,
) -> Optional[str]:
    assert_no_forbidden_jargon(entry_text)
    paths = resolve_personal_paths(ctx_cfg)
    f_path = paths["focus_md"]
    if not f_path.is_file():
        return None
    undo_token = (
        undo_mgr.snapshot_file_patch(f_path, f"已归档进展至 {f_path.name} 流水")
        if undo_mgr is not None
        else None
    )
    raw = f_path.read_text(encoding="utf-8")
    eol = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.splitlines()
    today_str = dt.date.today().strftime("%Y-%m-%d")
    bullet = f"- **{today_str}**：{entry_text.strip()}"

    out: List[str] = []
    inserted = False
    for ln in lines:
        out.append(ln)
        if not inserted and ln.strip().startswith("## 流水"):
            out.append("")
            out.append(bullet)
            inserted = True
    if not inserted:
        out.extend(["", "---", "", "## 流水", "", bullet])

    f_path.write_bytes((eol.join(out) + eol).encode("utf-8"))
    with db.connect() as conn:
        conn.execute("DELETE FROM md_file_index WHERE file_path = ?", (str(f_path),))
    return undo_token


# ---------- True Available Time Window & Flexible Schedule Engine ----------
def _hm_to_min(hm: str) -> int:
    parts = (hm or "00:00").split(":")
    return int(parts[0]) * 60 + int(parts[1])


def _min_to_hm(m: int) -> str:
    h, rem = divmod(max(0, m), 60)
    return f"{h:02d}:{rem:02d}"


def _compute_day_schedule(
    d: dt.date,
    sched_obj: Dict[str, Any],
    sem_monday: dt.date,
    day_flex_blocks: List[Dict[str, Any]],
    ctx_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    week_no = ((d - sem_monday).days // 7) + 1
    day_code = WEEKDAY_CODE[d.weekday()]
    day_zh = WEEKDAY_ZH[d.weekday()]
    date_iso = d.strftime("%Y-%m-%d")

    period_map = {
        int(p["period"]): (_hm_to_min(p["start"]), _hm_to_min(p["end"]), p["start"], p["end"])
        for p in (sched_obj.get("periods") or [])
    }

    course_map = get_effective_course_map(ctx_cfg)
    bilingual_kws = [str(k).lower() for k in ((ctx_cfg or {}).get("bilingual_teacher_keywords") or ["prof.", "dr."])]

    classes: List[Dict[str, Any]] = []
    occupied: List[Tuple[int, int, str]] = []

    for c in sched_obj.get("courses") or []:
        raw_name = c.get("name_zh") or c.get("name_en") or "课程"
        mapped_subj, mapped_tpl = course_map.get(raw_name, (raw_name, "math_physics"))
        for sess in c.get("sessions") or []:
            if sess.get("day") != day_code:
                continue
            in_wk = any(int(w["start"]) <= week_no <= int(w["end"]) for w in (sess.get("weeks") or []))
            if not in_wk:
                continue
            p_nums = sorted(int(x) for x in (sess.get("periods") or []) if int(x) in period_map)
            if not p_nums:
                continue
            teacher = sess.get("teacher") or c.get("teacher") or ""
            eff_tpl = mapped_tpl
            if any(k in teacher.lower() for k in bilingual_kws) and eff_tpl == "math_physics":
                eff_tpl = "bilingual_stem"
            room = sess.get("room") or ""

            # Split across lunch (p4->p5: 12:00->14:30) or dinner (p8->p9: 18:05->19:30) when gap > 30m!
            sub_groups: List[List[int]] = [[p_nums[0]]]
            for p in p_nums[1:]:
                prev_end = period_map[sub_groups[-1][-1]][1]
                cur_start = period_map[p][0]
                if cur_start - prev_end > 30:
                    sub_groups.append([p])
                else:
                    sub_groups[-1].append(p)

            for grp in sub_groups:
                st_min = min(period_map[p][0] for p in grp)
                en_min = max(period_map[p][1] for p in grp)
                cid_str = c.get("id") or ""
                classes.append({
                    "course_id": cid_str,
                    "raw_name": raw_name,
                    "subject_name": mapped_subj,
                    "recommended_template": eff_tpl,
                    "is_core_course": is_core_recordable_course(cid_str, raw_name, eff_tpl),
                    "teacher": teacher,
                    "room": room,
                    "periods": grp,
                    "start_hm": _min_to_hm(st_min),
                    "end_hm": _min_to_hm(en_min),
                    "start_min": st_min,
                    "end_min": en_min,
                })
                occupied.append((st_min, en_min, "class"))

    classes.sort(key=lambda x: x["start_min"])

    # Also subtract user-picked flexible blocks (e.g. flexible gym) when computing remaining free windows
    flex_by_slot: Dict[str, Dict[str, Any]] = {}
    for fb in day_flex_blocks:
        sl = fb["slot_label"]
        flex_by_slot[sl] = fb
        m = re.findall(r"(\d{1,2}:\d{2})", sl)
        if len(m) >= 2:
            occupied.append((_hm_to_min(m[0]), _hm_to_min(m[1]), fb["kind"]))

    # Active personal task day runs 10:00 (600) -> 23:30 (1410) (`08:30–10:00` is non-available morning buffer)
    # Insert natural 50m lunch & dinner breaks when not overlapped by a class or user workout block
    def _overlaps_existing(b_st: int, b_en: int) -> bool:
        return any(st < b_en and en > b_st for st, en, _ in occupied)

    morning_class_ends_1200 = any(abs(en - 720) <= 10 for _, en, kind in occupied if kind == "class")
    lunch_slot = (720, 770) if morning_class_ends_1200 else (750, 800)  # 12:00-12:50 after class, or 12:30-13:20 on free morning
    if not _overlaps_existing(lunch_slot[0], lunch_slot[1]):
        occupied.append((lunch_slot[0], lunch_slot[1], "meal"))
    dinner_slot = (1085, 1135)  # 18:05-18:55 (right after period 8)
    if not _overlaps_existing(dinner_slot[0], dinner_slot[1]):
        occupied.append((dinner_slot[0], dinner_slot[1], "meal"))

    day_start = 10 * 60
    day_end = 23 * 60 + 30
    merged_occ: List[Tuple[int, int]] = []
    for st, en, _ in sorted(occupied, key=lambda x: x[0]):
        st_c = max(day_start, st)
        en_c = min(day_end, en)
        if en_c <= st_c:
            continue
        if merged_occ and st_c <= merged_occ[-1][1] + 10:
            merged_occ[-1] = (merged_occ[-1][0], max(merged_occ[-1][1], en_c))
        else:
            merged_occ.append((st_c, en_c))

    raw_gaps: List[Tuple[int, int]] = []
    cursor = day_start
    for st, en in merged_occ:
        if st - cursor >= 30:
            raw_gaps.append((cursor, st))
        cursor = max(cursor, en)
    if day_end - cursor >= 30:
        raw_gaps.append((cursor, day_end))

    windows: List[Dict[str, Any]] = []
    deep_total_min = 0
    frag_total_min = 0
    for gst, gen in raw_gaps:
        dur = gen - gst
        slot_lbl = f"{_min_to_hm(gst)}–{_min_to_hm(gen)}"
        is_deep = dur >= 120
        if is_deep:
            deep_total_min += dur
        else:
            frag_total_min += dur

        workout_options: List[str] = []
        workout_slot = ""
        if dur >= 150:
            if gst >= 18 * 60:
                cand_starts = [max(gst, 19 * 60), 19 * 60 + 30, 20 * 60 + 30]
                pref_start = 19 * 60 + 30
            elif gst >= 12 * 60 + 30:
                cand_starts = [max(gst, 13 * 60 + 30), 14 * 60 + 30, 15 * 60 + 30]
                pref_start = 14 * 60 + 30
            else:
                cand_starts = [gst]
                pref_start = gst

            seen_s: List[int] = []
            for cs in cand_starts:
                if cs >= gst and cs + 150 <= gen and cs not in seen_s:
                    seen_s.append(cs)
            if not seen_s:
                seen_s = [gst]
            workout_options = [f"{_min_to_hm(cs)}–{_min_to_hm(cs + 150)}" for cs in seen_s]
            best_cs = pref_start if (pref_start in seen_s) else seen_s[0]
            workout_slot = f"{_min_to_hm(best_cs)}–{_min_to_hm(best_cs + 150)}"

        period_tag = "晚间" if gst >= 18 * 60 else ("下午" if gst >= 12 * 60 + 30 else "上午")
        windows.append({
            "slot_label": slot_lbl,
            "start_hm": _min_to_hm(gst),
            "end_hm": _min_to_hm(gen),
            "duration_min": dur,
            "kind": "deep_work" if is_deep else "fragment",
            "suggestion": (
                f"{period_tag}整块专注时间：适合排项目研发、深度复盘或灵活健身"
                if is_deep
                else f"{period_tag}碎片窗口：适合刷单词本、看单讲考点或处理日常杂事"
            ),
            "can_fit_workout": dur >= 150,
            "workout_slot_label": workout_slot,
            "workout_slot_options": workout_options,
        })

    return {
        "record_date": date_iso,
        "mmdd": d.strftime("%m/%d"),
        "weekday_zh": day_zh,
        "is_weekend": d.weekday() >= 5,
        "week_no": week_no,
        "iso_week_key": f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}",
        "classes": classes,
        "class_periods_count": sum(len(c["periods"]) for c in classes),
        "free_windows": windows,
        "flexible_blocks": day_flex_blocks,
        "workout_done": any(fb.get("kind") == "workout" and int(fb.get("done") or 0) == 1 for fb in day_flex_blocks),
        "deep_work_hours": round(deep_total_min / 60.0, 1),
        "fragment_hours": round(frag_total_min / 60.0, 1),
    }


def build_today_hub_payload(
    db: Database,
    ctx_cfg: Optional[Dict[str, Any]] = None,
    target_date_str: str = "",
    full_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    from .plugin_engine import collect_pending_classroom_notices

    paths = resolve_personal_paths(ctx_cfg)
    today_d = dt.date.today()
    try:
        selected_d = dt.date.fromisoformat(target_date_str) if target_date_str else today_d
    except ValueError:
        selected_d = today_d

    sem_monday = dt.date.fromisoformat((ctx_cfg or {}).get("semester_start_monday") or "2026-08-31")
    sched_obj = get_incremental_index(
        db,
        "schedule_json",
        paths["schedule_json"],
        lambda raw: json.loads(raw),
    )

    start_strip = today_d - dt.timedelta(days=1)
    horizon_dates = [start_strip + dt.timedelta(days=i) for i in range(10)]
    if selected_d not in horizon_dates:
        horizon_dates.append(selected_d)
        horizon_dates.sort()

    all_flex = db.list_flexible_blocks()
    flex_by_date: Dict[str, List[Dict[str, Any]]] = {}
    for fb in all_flex:
        flex_by_date.setdefault(fb["record_date"], []).append(fb)

    horizon_days = [
        _compute_day_schedule(d, sched_obj, sem_monday, flex_by_date.get(d.strftime("%Y-%m-%d"), []), ctx_cfg)
        for d in horizon_dates
    ]
    selected_day = next((x for x in horizon_days if x["record_date"] == selected_d.strftime("%Y-%m-%d")), horizon_days[1])

    sel_wk_key = selected_day["iso_week_key"]
    wk_workouts = [fb for fb in all_flex if fb["week_key"] == sel_wk_key and fb["kind"] == "workout"]
    done_dates = sorted({x["record_date"] for x in wk_workouts if int(x.get("done") or 0) == 1})
    workout_summary = {
        "week_key": sel_wk_key,
        "target_count": 3,
        "planned_count": len(wk_workouts),
        "done_count": len(done_dates),
        "selected_date": selected_day["record_date"],
        "selected_day_done": bool(selected_day.get("workout_done")),
        "done_dates": done_dates,
        "items": wk_workouts,
    }

    focus_data = get_incremental_index(db, "focus_md", paths["focus_md"], _parse_focus_md)
    decisions_data = get_incremental_index(db, "decisions_md", paths["decisions_md"], _parse_decisions_md)
    projects_data = get_incremental_index(db, "projects_md", paths["projects_md"], _parse_projects_md)
    inbox_items = db.list_inbox_items()
    archived_inbox_items = db.list_archived_inbox_items()

    with db.connect() as conn:
        subj_counts = {
            r["subject_name"]: int(r["cnt"])
            for r in conn.execute(
                "SELECT subject_name, COUNT(*) AS cnt FROM sessions "
                "WHERE record_date = ? AND analysis_track IN ('study', 'both') AND subject_name != '' "
                "GROUP BY subject_name",
                (selected_day["record_date"],),
            ).fetchall()
        }
    for cls in selected_day.get("classes") or []:
        cls["imported_count"] = subj_counts.get(cls["subject_name"], 0)

    # Combine: (1) Classroom teacher-announced deadlines/quizzes/rules + (2) Voice-triggered personal action cards!
    class_notices = collect_pending_classroom_notices(db, full_cfg or {})
    with db.connect() as conn:
        voice_cards = [
            {**dict(r), "source_kind": "voice"}
            for r in conn.execute(
                "SELECT c.id, c.session_id, c.category, c.title, c.body, c.evidence_quote, c.wall_time, s.record_date, s.title AS session_title "
                "FROM insight_cards c JOIN sessions s ON s.id = c.session_id "
                "WHERE c.category IN ('agent_task', 'todo', 'idea') AND c.exported = 0 "
                "AND COALESCE(s.analysis_track, 'general') != 'study' "
                "AND COALESCE(s.mode, 'standard') != 'classroom' "
                "AND COALESCE(s.subject_name, '') = '' "
                "ORDER BY s.record_date DESC, c.id DESC LIMIT 20"
            ).fetchall()
        ]

    indexed_files = []
    for k, fallback_lbl in [
        ("focus_md", "焦点状态文档"),
        ("decisions_md", "长期决定文档"),
        ("people_md", "人物沟通档案"),
        ("projects_md", "项目清单文档"),
        ("stack_md", "技术栈文档"),
    ]:
        fp = paths.get(k)
        if fp and fp.is_file():
            indexed_files.append({"key": k, "label": fp.name, "path": fp.name, "exists": True})

    return {
        "today_iso": today_d.strftime("%Y-%m-%d"),
        "selected_date": selected_day["record_date"],
        "selected_day": selected_day,
        "horizon_days": horizon_days,
        "workout_summary": workout_summary,
        "focus_card": focus_data,
        "active_decisions": decisions_data.get("active_decisions") or [],
        "projects": projects_data.get("projects") or [],
        "inbox_items": inbox_items,
        "archived_inbox_items": archived_inbox_items,
        "voice_captured_cards": class_notices + voice_cards,
        "indexed_files": indexed_files,
    }


# ---------- Smart Audio Timetable Router (Mic Pro & Folder Pre-Triage) ----------
def preview_and_route_audio_files(
    raw_paths: List[str],
    ffprobe_bin: str,
    db: Database,
    ctx_cfg: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    paths = resolve_personal_paths(ctx_cfg)
    sched_obj = get_incremental_index(db, "schedule_json", paths["schedule_json"], lambda r: json.loads(r))
    sem_monday = dt.date.fromisoformat((ctx_cfg or {}).get("semester_start_monday") or "2026-08-31")

    collected: List[Path] = []
    for rp in raw_paths:
        p = Path(rp.strip().strip('"'))
        if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS:
            collected.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in AUDIO_EXTENSIONS and not child.name.startswith("._"):
                    collected.append(child)

    routed: List[Dict[str, Any]] = []
    for fp in collected[:30]:
        meta = probe_audio_metadata(fp, ffprobe_bin)
        rec_d = dt.date.fromisoformat(meta["record_date"])
        day_sched = _compute_day_schedule(rec_d, sched_obj, sem_monday, [], ctx_cfg)
        s_min = _hm_to_min(meta["wall_start"])
        e_min = max(_hm_to_min(meta["wall_end"]), s_min + 5)

        hit_cls = None
        for cls in day_sched["classes"]:
            if s_min <= (cls["end_min"] + 15) and e_min >= (cls["start_min"] - 15):
                hit_cls = cls
                break

        if hit_cls and hit_cls.get("is_core_course", True):
            routed.append({
                **meta,
                "recommended_track": "both",
                "recommended_mode": "classroom",
                "subject_name": hit_cls["subject_name"],
                "subject_template": hit_cls["recommended_template"],
                "matched_course": f"{hit_cls['raw_name']} ({hit_cls['teacher']}) @{hit_cls['room']}",
                "suggested_title": f"{hit_cls['subject_name']} 课堂实录 ({meta['record_date']})",
                "route_reason": f"命中第 {day_sched['week_no']} 周专业课：{hit_cls['start_hm']}–{hit_cls['end_hm']} {hit_cls['subject_name']}（默认纪要+讲义双产出）",
            })
        else:
            non_core_hint = (
                f"通识课（{hit_cls['subject_name']}）不自动转学习讲义 · 归入通用记录"
                if hit_cls
                else "非排课时段 · 默认归入日常对话/业务访谈复盘"
            )
            routed.append({
                **meta,
                "recommended_track": "general",
                "recommended_mode": "standard",
                "subject_name": "",
                "subject_template": "",
                "matched_course": "",
                "suggested_title": f"{meta['record_date']} 随身录音 ({meta['wall_start'][:5]}–{meta['wall_end'][:5]})",
                "route_reason": non_core_hint,
            })
    return routed


# ---------- People Hub (人物沟通档案 × Voiceprint Bank × Plain Translator) ----------
def build_people_hub(db: Database, ctx_cfg: Optional[Dict[str, Any]] = None, demo_mode: bool = False) -> Dict[str, Any]:
    if demo_mode:
        paths = resolve_personal_paths({})
        raw_md = paths["people_md"].read_text(encoding="utf-8", errors="replace") if paths["people_md"].is_file() else ""
        md_people = _parse_people_md(raw_md).get("people") or []
        demo_people = []
        demo_colors = ["#2563EB", "#0D9488", "#D97706", "#7C3AED"]
        for idx, mp in enumerate(md_people):
            demo_people.append({
                "id": f"demo_person_{idx + 1}",
                "name": mp["name"],
                "group": mp["group"] or "项目协作",
                "role": mp["role"],
                "org": "高校工程实验室" if idx == 0 else "协作研发组",
                "comm_rule": mp["comm_rule"],
                "notes": mp["notes"],
                "tags": ["高频沟通", "声纹已录"],
                "archived": False,
                "is_wearer": False,
                "speaker_id": f"spk_demo_{idx + 1}",
                "has_voiceprint": True,
                "prototype_count": 3 if idx == 0 else 2,
                "sv_model": "eres2netv2",
                "color": demo_colors[idx % len(demo_colors)],
                "sample_count": 12 + idx * 5,
                "negative_count": idx,
                "utterance_count": 38 + idx * 19,
                "last_record_date": "2026-11-30",
                "related_cards": [],
            })
        return {"source_path": "people_demo.md", "people": demo_people, "all_commitments": []}

    paths = resolve_personal_paths(ctx_cfg)
    md_people = (get_incremental_index(db, "people_md", paths["people_md"], _parse_people_md).get("people") or [])
    speakers = db.list_speakers()
    db_profiles = db.list_people_profiles(include_archived=True)
    spk_by_id = {s["id"]: s for s in speakers}
    spk_by_name = {s["name"]: s for s in speakers}

    with db.connect() as conn:
        cards = [
            dict(r)
            for r in conn.execute(
                "SELECT c.*, s.record_date, s.title AS session_title FROM insight_cards c "
                "JOIN sessions s ON s.id = c.session_id "
                "WHERE c.category IN ('commitment', 'todo', 'fde_factcheck') "
                "ORDER BY s.record_date DESC, c.id DESC LIMIT 80"
            ).fetchall()
        ]
        utterance_stats = {
            r["speaker_name"]: {"seg_count": r["cnt"], "last_date": r["last_d"]}
            for r in conn.execute(
                "SELECT g.speaker_name, COUNT(*) AS cnt, MAX(s.record_date) AS last_d "
                "FROM segments g JOIN sessions s ON s.id = g.session_id "
                "GROUP BY g.speaker_name"
            ).fetchall()
        }

    merged: Dict[str, Dict[str, Any]] = {}
    bound_speaker_ids: set[str] = set()

    # 1. Seed from voiceprint speakers
    for sp in speakers:
        nm = sp["name"]
        st = utterance_stats.get(nm) or {"seg_count": 0, "last_date": ""}
        bound_speaker_ids.add(sp["id"])
        merged[nm] = {
            "id": f"spk_{sp['id']}",
            "name": nm,
            "group": "本人档案" if int(sp.get("is_wearer") or 0) == 1 else "声纹已建档",
            "role": sp.get("role") or ("随身麦佩戴者本人" if int(sp.get("is_wearer") or 0) == 1 else "常驻对话人"),
            "org": "",
            "comm_rule": sp.get("comm_note") or "",
            "notes": [],
            "tags": ["佩戴者本人"] if int(sp.get("is_wearer") or 0) == 1 else [],
            "archived": False,
            "is_wearer": int(sp.get("is_wearer") or 0) == 1,
            "speaker_id": sp["id"],
            "has_voiceprint": bool(sp.get("has_voiceprint")),
            "prototype_count": int(sp.get("prototype_count") or 0),
            "sv_model": sp.get("sv_model") or "eres2netv2",
            "color": sp["color"],
            "sample_count": int(sp.get("sample_count") or 0),
            "negative_count": int(sp.get("negative_count") or 0),
            "utterance_count": st["seg_count"],
            "last_record_date": st["last_date"],
            "related_cards": [],
        }

    # 2. Enrich with local people_md seed entries
    palette_fallback = ["#2563EB", "#0D9488", "#D97706", "#7C3AED", "#E11D48", "#0284C7", "#4F46E5"]
    for idx, mp in enumerate(md_people):
        nm = mp["name"]
        if nm in merged:
            merged[nm]["group"] = mp["group"] or merged[nm]["group"]
            merged[nm]["role"] = mp["role"] or merged[nm]["role"]
            merged[nm]["comm_rule"] = mp["comm_rule"] or merged[nm]["comm_rule"]
            if mp["notes"]:
                merged[nm]["notes"] = mp["notes"]
        else:
            st = utterance_stats.get(nm) or {"seg_count": 0, "last_date": ""}
            merged[nm] = {
                "id": f"md_{idx}_{nm}",
                "name": nm,
                "group": mp["group"] or "协作关系网",
                "role": mp["role"],
                "org": "",
                "comm_rule": mp["comm_rule"],
                "notes": mp["notes"],
                "tags": [],
                "archived": False,
                "is_wearer": False,
                "speaker_id": None,
                "has_voiceprint": False,
                "prototype_count": 0,
                "sv_model": "",
                "color": palette_fallback[idx % len(palette_fallback)],
                "sample_count": 0,
                "negative_count": 0,
                "utterance_count": st["seg_count"],
                "last_record_date": st["last_date"],
                "related_cards": [],
            }

    # 3. Apply editable SQLite people_profiles overrides, custom entries & archive flags
    for dp in db_profiles:
        nm = dp["name"]
        linked_sp = spk_by_id.get(dp.get("speaker_id") or "") or spk_by_name.get(nm)
        st = utterance_stats.get(nm) or {"seg_count": 0, "last_date": ""}
        base = merged.get(nm, {
            "id": dp["id"],
            "name": nm,
            "group": "协作关系网",
            "role": "",
            "org": "",
            "comm_rule": "",
            "notes": [],
            "tags": [],
            "archived": False,
            "is_wearer": False,
            "speaker_id": None,
            "has_voiceprint": False,
            "prototype_count": 0,
            "sv_model": "",
            "color": dp.get("color") or "#2563EB",
            "sample_count": 0,
            "negative_count": 0,
            "utterance_count": st["seg_count"],
            "last_record_date": st["last_date"],
            "related_cards": [],
        })
        base["id"] = dp["id"]
        if dp.get("group_name"):
            base["group"] = dp["group_name"]
        if dp.get("role"):
            base["role"] = dp["role"]
        if dp.get("org") is not None:
            base["org"] = dp["org"]
        if dp.get("comm_rule"):
            base["comm_rule"] = dp["comm_rule"]
        if dp.get("notes") is not None:
            base["notes"] = dp["notes"]
        if dp.get("tags") is not None:
            base["tags"] = dp["tags"]
        if dp.get("color"):
            base["color"] = dp["color"]
        base["archived"] = bool(dp.get("archived"))
        if linked_sp:
            base["speaker_id"] = linked_sp["id"]
            base["is_wearer"] = int(linked_sp.get("is_wearer") or 0) == 1
            base["has_voiceprint"] = bool(linked_sp.get("has_voiceprint"))
            base["prototype_count"] = int(linked_sp.get("prototype_count") or 0)
            base["sv_model"] = linked_sp.get("sv_model") or "eres2netv2"
            base["sample_count"] = int(linked_sp.get("sample_count") or 0)
            base["negative_count"] = int(linked_sp.get("negative_count") or 0)
        merged[nm] = base

    wearer_names = {s["name"] for s in speakers if int(s.get("is_wearer") or 0) == 1}
    for cd in cards:
        blob = f"{cd['title']} {cd['body']} {cd['evidence_quote']}"
        for nm, prof in merged.items():
            if nm not in wearer_names and nm in blob and len(prof["related_cards"]) < 8:
                prof["related_cards"].append({
                    "id": cd["id"],
                    "session_id": cd["session_id"],
                    "record_date": cd["record_date"],
                    "category": cd["category"],
                    "title": cd["title"],
                    "body": cd["body"],
                    "wall_time": cd["wall_time"],
                })

    sorted_people = sorted(
        merged.values(),
        key=lambda p: (
            1 if p.get("archived") else 0,
            0 if p.get("is_wearer") else 1,
            0 if p.get("has_voiceprint") else 1,
            -int(p.get("utterance_count") or 0),
        ),
    )
    return {"people": sorted_people, "all_commitments": cards[:25]}


def translate_message_for_person(
    person_name: str,
    comm_rule: str,
    role_desc: str,
    raw_tech_note: str,
    llm_cfg: Dict[str, Any],
    demo_mode: bool = False,
) -> Dict[str, str]:
    raw_clean = raw_tech_note.strip()
    if not raw_clean:
        raise ValueError("请输入需要转换的原始进展或技术说明")

    if not demo_mode and llm_cfg.get("api_key"):
        prompt = (
            f"请把下面这段个人工程/工作草稿，改写成直接发给「{person_name}」的即时沟通消息。\n"
            f"对方角色：{role_desc or '协作方'}\n"
            f"沟通铁律：{comm_rule or '只说直白结果与现象，不堆术语，不客套'}\n\n"
            "硬性要求：\n"
            "1. 如果对方是非本专业负责人，避免罗列底层框架参数与代码文件名，一律改成肉眼能看见的现象、当前卡在哪一步、下一步什么时候验证。\n"
            "2. 如果对方是管理层或客户，用直白业务数字和事实说话，绝不写互联网黑话。\n"
            "3. 语气自然干练，2~4 句话以内，可直接复制发送。\n"
            '严格输出 JSON: {"message": "改写后的发送文本", "key_adjustment": "一句话说明删掉了哪些术语或调整点"}\n\n'
            f"【原始草稿】\n{raw_clean}"
        )
        res = _call_llm_json(prompt, llm_cfg, timeout_s=45.0, temperature_override=0.2)
        if res and res.get("message"):
            return {
                "message": str(res["message"]).strip(),
                "key_adjustment": str(res.get("key_adjustment") or "已按对方背景去术语化改写").strip(),
            }

    simplified = re.sub(
        r"\b(gRPC|Docker|Kubernetes|SLAM|ROS2|TF|SPI|I2S|DMA|launch|\.py|\.yaml|\.json)\b",
        "底层运行配置",
        raw_clean,
        flags=re.IGNORECASE,
    )
    return {
        "message": f"给{person_name}同步一下目前实测进展：{simplified}。这边跑完复核后第一时间把现象与结果截图发您。",
        "key_adjustment": (
            "演示模式沙箱改写（零外部 API 调用，已自动剥离底层工程术语）"
            if demo_mode
            else "离线基础替换（接入大模型后可深度转译为纯现象描述）"
        ),
    }


# ---------- Pluggable Domain Bench Bridge (Driven by Mod `manifest.json`) ----------
def _resolve_bench_mod_cfg(full_cfg: Optional[Dict[str, Any]], mod_id: str = "") -> Dict[str, Any]:
    from .plugin_engine import discover_all_mods

    mods = discover_all_mods(full_cfg or {}, demo_mode=False)
    benches = [m for m in mods if m.get("kind") == "bench" and m.get("enabled")]
    if mod_id:
        hit = next((m for m in mods if m["id"] == mod_id), None)
        if hit:
            return hit
    # Prefer private bench mod if installed locally, else first enabled bench mod
    priv = next((m for m in benches if m.get("scope") == "private"), None)
    return priv or (benches[0] if benches else {})


def _call_mod_wb_agent(bench_cfg: Dict[str, Any], args: List[str], timeout_s: float = 15.0) -> Optional[Dict[str, Any]]:
    script_str = str(bench_cfg.get("wb_agent_script") or "").strip()
    if not script_str or not Path(script_str).is_file():
        return None
    py_bin = str(bench_cfg.get("python_bin") or "").strip() or sys.executable
    env = dict(os.environ, PYTHONUTF8="1")
    try:
        proc = subprocess.run(
            [py_bin, script_str, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            env=env,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout)
    except Exception:
        pass
    return None


def query_domain_bench_entity(db: Database, full_cfg: Dict[str, Any], q: str, mod_id: str = "") -> Dict[str, Any]:
    mod = _resolve_bench_mod_cfg(full_cfg, mod_id)
    bench_cfg = mod.get("_raw_bench_config") or {}
    ext = _call_mod_wb_agent(bench_cfg, ["entity", q.strip()], timeout_s=15.0)
    if ext is not None:
        return {"query": q.strip(), "source": "external_connector", "entity": ext}

    # Built-in fallback: cross-session local transcript & insight search!
    kw = f"%{q.strip()}%"
    with db.connect() as conn:
        segs = [
            dict(r)
            for r in conn.execute(
                "SELECT g.id, g.session_id, g.speaker_name, g.wall_start, g.text, s.record_date, s.title AS session_title "
                "FROM segments g JOIN sessions s ON s.id = g.session_id "
                "WHERE g.text LIKE ? ORDER BY s.record_date DESC, g.start_ms ASC LIMIT 10",
                (kw,),
            ).fetchall()
        ]
    return {
        "query": q.strip(),
        "source": "local_memory",
        "entity": {
            "local_transcript_hits": segs,
            "copilot_card": {
                "label": q.strip(),
                "QuickPitch": f"在本地历史录音中共检索到 {len(segs)} 处相关原话提及。"
            } if segs else None,
        },
    }


def build_fde_bench_payload(
    db: Database,
    full_cfg: Optional[Dict[str, Any]] = None,
    mod_id: str = "",
) -> Dict[str, Any]:
    mod = _resolve_bench_mod_cfg(full_cfg, mod_id)
    raw_cfg = mod.get("_raw_bench_config") or {}
    pub_cfg = mod.get("bench_config") or {}

    with db.connect() as conn:
        fde_cards = [
            dict(r)
            for r in conn.execute(
                "SELECT c.*, s.record_date, s.title AS session_title "
                "FROM insight_cards c JOIN sessions s ON s.id = c.session_id "
                "WHERE c.category = 'fde_factcheck' ORDER BY s.record_date DESC, c.id DESC LIMIT 40"
            ).fetchall()
        ]
        candidate_sessions = [
            dict(r)
            for r in conn.execute(
                "SELECT id, title, record_date, duration_ms, speech_duration_ms "
                "FROM sessions "
                "WHERE COALESCE(analysis_track, 'general') != 'study' "
                "AND COALESCE(mode, 'standard') != 'classroom' "
                "AND COALESCE(subject_name, '') = '' "
                "ORDER BY record_date DESC, start_wall_time DESC LIMIT 20"
            ).fetchall()
        ]

    for c in fde_cards:
        c["meta"] = json.loads(c.pop("meta_json", "{}") or "{}")

    script_p = str(raw_cfg.get("wb_agent_script") or "").strip()
    has_ext = bool(script_p and Path(script_p).is_file())
    briefing = _call_mod_wb_agent(raw_cfg, ["briefing"], timeout_s=10.0) if has_ext else None
    return {
        "mod_id": mod.get("id") or "bench-interview-research",
        "mod_name": mod.get("name") or "用户访谈与需求核查台",
        "bench_config": pub_cfg,
        "wb_available": has_ext,
        "wb_briefing": briefing,
        "fde_cards": fde_cards,
        "candidate_sessions": candidate_sessions,
    }


def run_session_domain_factcheck(
    db: Database,
    full_cfg: Dict[str, Any],
    session_id: str,
    llm_cfg: Dict[str, Any],
    mod_id: str = "",
) -> Dict[str, Any]:
    sess = db.get_session_detail(session_id)
    if not sess:
        raise ValueError("找不到该录音批次")

    mod = _resolve_bench_mod_cfg(full_cfg, mod_id)
    raw_cfg = mod.get("_raw_bench_config") or {}
    domain_ctx = str(raw_cfg.get("domain_context") or "业务或用户访谈录音转写")
    known_entities = list(raw_cfg.get("known_entities") or ["需求", "痛点", "成本", "交付", "质检", "售后"])

    segs = sess.get("segments") or []
    full_txt = "\n".join(f"[{_fmt_rel_hms(int(s['start_ms']))}] {s['speaker_name']}: {s['text']}" for s in segs[:240])

    queries: List[Dict[str, str]] = []
    if llm_cfg.get("api_key") and full_txt.strip():
        prompt = (
            f"下面是一段{domain_ctx}。\n"
            "请提取对话中提到的具体产品/模块、关键业务数字、流程痛点或待核实判断（最多 3 条），"
            "并给出适合去数据源检索的短关键词 `entity_q`。\n"
            '严格输出 JSON: {"claims": [{"quote": "原话摘录", "time_label": "00:01:15", "speaker": "说话人", "claim_summary": "口述事实或问题", "entity_q": "检索短词"}]}\n\n'
            f"【转写记录】\n{full_txt[:9000]}"
        )
        parsed = _call_llm_json(prompt, llm_cfg, timeout_s=45.0, temperature_override=0.15)
        if parsed and isinstance(parsed.get("claims"), list):
            queries = [x for x in parsed["claims"] if isinstance(x, dict) and x.get("claim_summary")][:3]

    if not queries:
        for kw in known_entities:
            hit_seg = next((s for s in segs if str(kw).lower() in (s.get("text") or "").lower()), None)
            if hit_seg:
                queries.append({
                    "quote": hit_seg["text"],
                    "time_label": _fmt_rel_hms(int(hit_seg["start_ms"])),
                    "speaker": hit_seg["speaker_name"],
                    "claim_summary": f"对话提及「{kw}」相关情况",
                    "entity_q": str(kw),
                })
                if len(queries) >= 3:
                    break

    briefing = _call_mod_wb_agent(raw_cfg, ["briefing"], timeout_s=10.0) or {}
    created_cards: List[Dict[str, Any]] = []
    ts = now_iso()

    with db.connect() as conn:
        for item in queries:
            eq = str(item.get("entity_q") or "").strip()
            ent_data = _call_mod_wb_agent(raw_cfg, ["entity", eq], timeout_s=12.0) if eq else None
            wb_summary_lines: List[str] = []
            if ent_data and isinstance(ent_data, dict):
                cp_card = ent_data.get("copilot_card")
                if isinstance(cp_card, dict) and cp_card.get("QuickPitch"):
                    wb_summary_lines.append(
                        f"• 单项速览：{cp_card.get('label', eq)} —— {cp_card.get('QuickPitch')}"
                    )
                prods = ent_data.get("products") or []
                if isinstance(prods, list) and prods:
                    p0 = prods[0]
                    price_bits = [
                        f"{k.replace('_yuan', '')} ¥{v:g}"
                        for k, v in p0.items()
                        if k.endswith("_yuan") and isinstance(v, (int, float)) and v
                    ][:3]
                    price_str = " / ".join(price_bits) or "未标公开价"
                    wb_summary_lines.append(
                        f"• 主数据报价：{p0.get('display_name') or p0.get('model_code') or eq}（{price_str}）"
                    )
                issues = ent_data.get("fde_issues") or []
                if isinstance(issues, list) and issues:
                    iss0 = issues[0]
                    wb_summary_lines.append(
                        f"• 现场流程记录：[{iss0.get('issue_id', '')}] {iss0.get('title', '')}（{iss0.get('status', '待核')}）"
                    )
                aft = ent_data.get("aftersales_matches") or []
                if isinstance(aft, list) and aft:
                    a0 = aft[0]
                    wb_summary_lines.append(
                        f"• 售后记录：共命中 {len(aft)} 家往来方，首家「{str(a0.get('party', ''))[:16]}」累计 {a0.get('rows', 0)} 单 / {a0.get('total_qty', 0):g} 件"
                    )
                ar_list = ent_data.get("counterparties_erp_and_ar") or []
                if isinstance(ar_list, list) and ar_list and len(wb_summary_lines) < 4:
                    wb_summary_lines.append(f"• 往来对账：数据源命中 {len(ar_list)} 条财务往来记录")
                docs = ent_data.get("archive_docs") or []
                if isinstance(docs, list) and docs and len(wb_summary_lines) < 4:
                    wb_summary_lines.append(
                        f"• 关联技术档案：《{docs[0].get('doc_name', '')}》等 {len(docs)} 份资料"
                    )
            if not wb_summary_lines:
                if briefing:
                    wb_summary_lines.append("• 外部数据源暂未收录该独立词条明细，建议结合后续访谈补充核实。")
                else:
                    wb_summary_lines.append("• 已记录为待核查判断卡片，可在接入外部数据源脚本或下一次跟进时交叉核实。")

            title_str = f"访谈核查：{item.get('claim_summary', eq)[:42]}"
            body_str = f"【数据交叉比对（检索词：{eq or '全局'}）】\n" + "\n".join(wb_summary_lines)
            quote_str = f"[{item.get('speaker', '')}] {item.get('quote', '')}".strip()
            wt = str(item.get("time_label") or "")
            meta_json = json.dumps({"entity_q": eq, "mod_id": mod.get("id") or ""}, ensure_ascii=False)

            cur = conn.execute(
                "INSERT INTO insight_cards (session_id, category, title, body, evidence_quote, wall_time, meta_json, approved, exported, created_at) "
                "VALUES (?, 'fde_factcheck', ?, ?, ?, ?, ?, 0, 0, ?)",
                (session_id, title_str, body_str, quote_str, wt, meta_json, ts),
            )
            created_cards.append({"id": int(cur.lastrowid), "title": title_str, "body": body_str})

    return {"created_count": len(created_cards), "cards": created_cards}
