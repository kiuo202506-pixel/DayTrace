# -*- coding: utf-8 -*-
"""SQLite storage layer for DayTrace sessions, segments, long-term voiceprints, and insights."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS speakers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL DEFAULT '',
    comm_note TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#1D4ED8',
    is_wearer INTEGER NOT NULL DEFAULT 0,
    sample_count INTEGER NOT NULL DEFAULT 0,
    centroid_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS voice_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    speaker_id TEXT NOT NULL REFERENCES speakers(id) ON DELETE CASCADE,
    source_segment_id INTEGER,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    rms_db REAL NOT NULL DEFAULT -30.0,
    embedding_json TEXT NOT NULL,
    source_label TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS negative_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    speaker_id TEXT NOT NULL REFERENCES speakers(id) ON DELETE CASCADE,
    source_segment_id INTEGER,
    embedding_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    record_date TEXT NOT NULL,
    start_wall_time TEXT NOT NULL,
    end_wall_time TEXT NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    speech_duration_ms INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'standard',
    asr_engine TEXT NOT NULL DEFAULT 'funasr',
    scene_hint TEXT NOT NULL DEFAULT 'auto',
    matched_course TEXT NOT NULL DEFAULT '',
    source_files_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'ready',
    error_msg TEXT NOT NULL DEFAULT '',
    summary_markdown TEXT NOT NULL DEFAULT '',
    structured_notes_json TEXT NOT NULL DEFAULT '{}',
    study_notes_json TEXT NOT NULL DEFAULT '{}',
    study_versions_json TEXT NOT NULL DEFAULT '[]',
    active_study_version INTEGER NOT NULL DEFAULT 1,
    subject_template TEXT NOT NULL DEFAULT '',
    analysis_track TEXT NOT NULL DEFAULT 'general',
    subject_name TEXT NOT NULL DEFAULT '',
    domain_context TEXT NOT NULL DEFAULT '',
    full_audio_rel_path TEXT NOT NULL DEFAULT '',
    merged_sources_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    seq_idx INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    wall_start TEXT NOT NULL DEFAULT '',
    wall_end TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    raw_asr_text TEXT NOT NULL DEFAULT '',
    speaker_id TEXT,
    speaker_name TEXT NOT NULL DEFAULT '未识别',
    cluster_label TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.0,
    match_state TEXT NOT NULL DEFAULT 'unknown',
    suggested_speaker_id TEXT NOT NULL DEFAULT '',
    suggested_speaker_name TEXT NOT NULL DEFAULT '',
    rms_db REAL NOT NULL DEFAULT -30.0,
    clip_rel_path TEXT NOT NULL DEFAULT '',
    embedding_json TEXT NOT NULL DEFAULT '[]',
    voice_tag TEXT NOT NULL DEFAULT '',
    emotion_tag TEXT NOT NULL DEFAULT '',
    is_overlap_separated INTEGER NOT NULL DEFAULT 0,
    is_manual_verified INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_segments_session ON segments(session_id, start_ms);
CREATE INDEX IF NOT EXISTS idx_sessions_date ON sessions(record_date DESC, start_wall_time DESC);
CREATE INDEX IF NOT EXISTS idx_voice_samples_spk ON voice_samples(speaker_id);
CREATE INDEX IF NOT EXISTS idx_neg_samples_spk ON negative_samples(speaker_id);

CREATE TABLE IF NOT EXISTS hotword_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_line TEXT NOT NULL UNIQUE,
    note TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS prompt_templates (
    key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    instruction TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS voice_triggers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phrase TEXT NOT NULL UNIQUE,
    tag_type TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS term_fixes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    wrong_term TEXT NOT NULL UNIQUE,
    right_term TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS insight_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    evidence_quote TEXT NOT NULL DEFAULT '',
    wall_time TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}',
    approved INTEGER NOT NULL DEFAULT 0,
    exported INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_insights_session_cat ON insight_cards(session_id, category);

CREATE TABLE IF NOT EXISTS daily_reports (
    record_date TEXT PRIMARY KEY,
    headline TEXT NOT NULL DEFAULT '',
    executive_summary TEXT NOT NULL DEFAULT '',
    report_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vocab_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    term TEXT NOT NULL UNIQUE,
    phonetic TEXT NOT NULL DEFAULT '',
    lang_note TEXT NOT NULL DEFAULT '',
    meaning TEXT NOT NULL DEFAULT '',
    collocation TEXT NOT NULL DEFAULT '',
    context_sentence TEXT NOT NULL DEFAULT '',
    subject_name TEXT NOT NULL DEFAULT '',
    session_id TEXT NOT NULL DEFAULT '',
    record_date TEXT NOT NULL DEFAULT '',
    time_label TEXT NOT NULL DEFAULT '',
    start_ms INTEGER NOT NULL DEFAULT 0,
    mastery INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS personal_inbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bucket TEXT NOT NULL DEFAULT 'personal_todo',
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    priority TEXT NOT NULL DEFAULT 'normal',
    source_session_id TEXT NOT NULL DEFAULT '',
    source_seg_id INTEGER NOT NULL DEFAULT 0,
    source_start_ms INTEGER NOT NULL DEFAULT 0,
    source_time_label TEXT NOT NULL DEFAULT '',
    source_quote TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    archived_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flexible_blocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_key TEXT NOT NULL,
    record_date TEXT NOT NULL,
    slot_label TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'workout',
    title TEXT NOT NULL DEFAULT '灵活健身 (2.5h)',
    done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session_media (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'board_photo',
    file_rel_path TEXT NOT NULL,
    caption TEXT NOT NULL DEFAULT '',
    ocr_text TEXT NOT NULL DEFAULT '',
    offset_ms INTEGER NOT NULL DEFAULT 0,
    time_label TEXT NOT NULL DEFAULT '00:00:00',
    page_no INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subject_cram_sheets (
    subject_name TEXT PRIMARY KEY,
    sheet_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS md_file_index (
    file_key TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    mtime_ns INTEGER NOT NULL DEFAULT 0,
    sha256 TEXT NOT NULL DEFAULT '',
    parsed_json TEXT NOT NULL DEFAULT '{}',
    indexed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS people_profiles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    group_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT '',
    org TEXT NOT NULL DEFAULT '',
    comm_rule TEXT NOT NULL DEFAULT '',
    notes_json TEXT NOT NULL DEFAULT '[]',
    tags_json TEXT NOT NULL DEFAULT '[]',
    color TEXT NOT NULL DEFAULT '#2563EB',
    speaker_id TEXT,
    archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subject_resources (
    subject_name TEXT PRIMARY KEY,
    folder_paths_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    indexed_files_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_lesson_plans (
    id TEXT PRIMARY KEY,
    subject_name TEXT NOT NULL,
    plan_type TEXT NOT NULL DEFAULT 'review',
    version_no INTEGER NOT NULL DEFAULT 1,
    title TEXT NOT NULL,
    scope_label TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    sections_json TEXT NOT NULL DEFAULT '[]',
    practice_items_json TEXT NOT NULL DEFAULT '[]',
    checklist_json TEXT NOT NULL DEFAULT '[]',
    author TEXT NOT NULL DEFAULT 'agent:external',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lesson_plans_subj ON study_lesson_plans(subject_name, plan_type, version_no DESC);
"""

DEFAULT_TRIGGERS = [
    ("记一笔", "highlight", "重点标记", "将前后上下文标为今日高优重点"),
    ("重点记一下", "highlight", "重点标记", "将前后上下文标为今日高优重点"),
    ("待办事项", "todo", "待办提取", "直接提取为行动待办草稿"),
    ("提醒我", "todo", "待办提取", "直接提取为行动待办草稿"),
    ("交给AI", "agent_task", "Agent工单", "加入夜间待执行的AI调研或代码任务"),
    ("晚上跑一下", "agent_task", "Agent工单", "加入夜间待执行的AI调研或代码任务"),
    ("开始上课", "scene_classroom", "课堂模式标记", "将该时段标记为课程考点与作业提取"),
    ("业务访谈", "scene_fde", "现场调研标记", "开启业务流程梳理与数仓自动核对"),
    ("数据核对", "scene_fde", "现场调研标记", "提取口述数字并与本地数仓交叉核验"),
    ("灵感记录", "idea", "产品与硬件闪念", "归入机械结构/电路/产品设计灵感箱"),
]

DEFAULT_HOTWORDS = [
    ("存图导航 | 纯图导航 | 村图导航", "机器人建图与导航常用词"),
    ("配合约束", "三维机械装配常用词"),
    ("对地阻值 ~~~ 架构 | 学生 | 团委", "硬件量测术语（防误伤普通词汇）"),
    ("退耦电容 | 阻抗匹配", "电子电路与 PCB 设计常用词"),
]

DEFAULT_PROMPT_TEMPLATES = [
    (
        "daily_review",
        "每日综合复盘 + 主线偏航审计",
        "提炼今日事实结论、对照主线挑刺偏航行为、提取待办与夜间 AI 工单",
        "当前为全天综合复盘模式。请重点提炼：\n"
        "1) 今日核心事实摘要：只写干成了什么、定下了什么结论（category='daily_review'）\n"
        "2) 偏航审计：对照【当前焦点】与【当前有效决定】，直接挑刺今天是否有偏离主线、乱立新坑或可砍掉的杂事（category='focus_audit'）\n"
        "3) 双向承诺与行动待办（category='commitment' 或 'todo'）\n"
        "4) 可直接交给 AI 在后台代跑的调研或代码工单（category='agent_task'）",
    ),
    (
        "classroom",
        "课堂考点与作业截止保底",
        "提取老师点名的考试重点、公式条件、作业截止日与当场卡点",
        "当前为课堂学习模式。请重点提炼：\n"
        "1) 老师强调的考试重点、定理适用前提或易错点（category='course_card'）\n"
        "2) 明确提到的作业、实验或考试截止时间（category='todo'）\n"
        "3) 佩戴者小声嘀咕没听懂的卡点或课后需补漏处（category='daily_review'）",
    ),
    (
        "fde_research",
        "企业现场访谈 + 数仓核验",
        "梳理实际业务流程痛点、提取口述经验数字并与本地数仓交叉核对",
        "当前为企业业务现场访谈模式。请重点提炼：\n"
        "1) 受访者描述的实际业务流转步骤、手工表格与痛点（category='daily_review'）\n"
        "2) 对方口述的关键经验数字、故障现象或价格信息（category='fde_factcheck'）\n"
        "3) 下一步需找谁核实或可切入改造的具体小工具建议（category='todo'）",
    ),
    (
        "team_sync",
        "项目协作 + 双向承诺账单",
        "区分我方承诺与对方上游交付条件，按人物沟通习惯拟定跟进消息",
        "当前为项目与实验室协作模式。请重点提炼：\n"
        "1) 双向承诺账单：明确区分「我答应给对方的交付物」与「对方承诺给我的上游条件」（category='commitment'）\n"
        "2) 若上下文中有沟通对象备忘（例如对不懂技术的负责人只报现象不报术语），直接附上拟好的跟进消息草稿（category='todo'）",
    ),
    (
        "creator_topic",
        "自媒体视频选题与金句提炼",
        "从日常实操与吐槽中挖掘有共鸣的开源分享话题、黄金前3秒钩子与演示分镜",
        "当前为自媒体内容与开源分享提炼模式。请重点提炼：\n"
        "1) 最具观众共鸣的真实痛点与反常识结论，拟定 2 个不党同伐异但吸引点开的标题与前3秒开场钩子（category='idea'）\n"
        "2) 视频演示结构：痛点现场 -> 工程解法 -> 实际跑通效果对比（category='daily_review'）\n"
        "3) 需要补录的画面或开源仓库待脱敏整理的清单（category='todo'）",
    ),
]

SPEAKER_PALETTE = [
    "#1D4ED8", "#0F766E", "#B45309", "#7C3AED",
    "#BE123C", "#0369A1", "#4D7C0F", "#6D28D9",
]


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


class Database:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._init_db()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        return conn

    def _init_db(self) -> None:
        ts = now_iso()
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)
            # Seamless column migration for existing databases
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(segments)").fetchall()}
            if "emotion_tag" not in cols:
                conn.execute("ALTER TABLE segments ADD COLUMN emotion_tag TEXT NOT NULL DEFAULT ''")
            if "sv_model" not in cols:
                conn.execute("ALTER TABLE segments ADD COLUMN sv_model TEXT NOT NULL DEFAULT 'campplus'")
            if "raw_asr_text" not in cols:
                conn.execute("ALTER TABLE segments ADD COLUMN raw_asr_text TEXT NOT NULL DEFAULT ''")

            spk_cols = {r["name"] for r in conn.execute("PRAGMA table_info(speakers)").fetchall()}
            if "prototypes_json" not in spk_cols:
                conn.execute("ALTER TABLE speakers ADD COLUMN prototypes_json TEXT NOT NULL DEFAULT '[]'")
            if "sv_model" not in spk_cols:
                conn.execute("ALTER TABLE speakers ADD COLUMN sv_model TEXT NOT NULL DEFAULT 'campplus'")

            vs_cols = {r["name"] for r in conn.execute("PRAGMA table_info(voice_samples)").fetchall()}
            if "sv_model" not in vs_cols:
                conn.execute("ALTER TABLE voice_samples ADD COLUMN sv_model TEXT NOT NULL DEFAULT 'campplus'")

            sess_cols = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
            if "structured_notes_json" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN structured_notes_json TEXT NOT NULL DEFAULT '{}'")
            if "study_notes_json" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN study_notes_json TEXT NOT NULL DEFAULT '{}'")
            if "study_versions_json" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN study_versions_json TEXT NOT NULL DEFAULT '[]'")
            if "active_study_version" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN active_study_version INTEGER NOT NULL DEFAULT 1")
            if "subject_template" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN subject_template TEXT NOT NULL DEFAULT ''")
            if "analysis_track" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN analysis_track TEXT NOT NULL DEFAULT 'general'")
            if "subject_name" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN subject_name TEXT NOT NULL DEFAULT ''")
            if "domain_context" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN domain_context TEXT NOT NULL DEFAULT ''")
            if "full_audio_rel_path" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN full_audio_rel_path TEXT NOT NULL DEFAULT ''")
            if "merged_sources_json" not in sess_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN merged_sources_json TEXT NOT NULL DEFAULT '[]'")

            neg_cols = {r["name"] for r in conn.execute("PRAGMA table_info(negative_samples)").fetchall()}
            if "sv_model" not in neg_cols:
                conn.execute("ALTER TABLE negative_samples ADD COLUMN sv_model TEXT NOT NULL DEFAULT 'campplus'")

            inb_cols = {r["name"] for r in conn.execute("PRAGMA table_info(personal_inbox)").fetchall()}
            if "source_start_ms" not in inb_cols:
                conn.execute("ALTER TABLE personal_inbox ADD COLUMN source_start_ms INTEGER NOT NULL DEFAULT 0")
            if "source_time_label" not in inb_cols:
                conn.execute("ALTER TABLE personal_inbox ADD COLUMN source_time_label TEXT NOT NULL DEFAULT ''")
            if "source_quote" not in inb_cols:
                conn.execute("ALTER TABLE personal_inbox ADD COLUMN source_quote TEXT NOT NULL DEFAULT ''")
            if "source_title" not in inb_cols:
                conn.execute("ALTER TABLE personal_inbox ADD COLUMN source_title TEXT NOT NULL DEFAULT ''")
            if "archived_at" not in inb_cols:
                conn.execute("ALTER TABLE personal_inbox ADD COLUMN archived_at TEXT NOT NULL DEFAULT ''")

            cnt = conn.execute("SELECT COUNT(*) FROM voice_triggers").fetchone()[0]
            if cnt == 0:
                conn.executemany(
                    "INSERT OR IGNORE INTO voice_triggers (phrase, tag_type, label, description, enabled) VALUES (?, ?, ?, ?, 1)",
                    DEFAULT_TRIGGERS,
                )
            hw_cnt = conn.execute("SELECT COUNT(*) FROM hotword_rules").fetchone()[0]
            if hw_cnt == 0:
                conn.executemany(
                    "INSERT OR IGNORE INTO hotword_rules (rule_line, note, enabled) VALUES (?, ?, 1)",
                    DEFAULT_HOTWORDS,
                )
            tpl_cnt = conn.execute("SELECT COUNT(*) FROM prompt_templates").fetchone()[0]
            if tpl_cnt == 0:
                conn.executemany(
                    "INSERT OR IGNORE INTO prompt_templates (key, name, description, instruction, updated_at) VALUES (?, ?, ?, ?, ?)",
                    [(k, n, d, ins, ts) for (k, n, d, ins) in DEFAULT_PROMPT_TEMPLATES],
                )

    def next_speaker_color(self) -> str:
        with self.connect() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM speakers").fetchone()[0]
        return SPEAKER_PALETTE[cnt % len(SPEAKER_PALETTE)]

    def list_speakers(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT s.id, s.name, s.role, s.comm_note, s.color, s.is_wearer, s.sample_count, "
                "s.centroid_json, s.prototypes_json, s.sv_model, s.created_at, s.updated_at, "
                "COALESCE(n.neg_cnt, 0) AS negative_count "
                "FROM speakers s "
                "LEFT JOIN (SELECT speaker_id, COUNT(*) AS neg_cnt FROM negative_samples GROUP BY speaker_id) n "
                "ON n.speaker_id = s.id "
                "ORDER BY s.is_wearer DESC, s.sample_count DESC, s.created_at ASC"
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                centroid = json.loads(d.pop("centroid_json") or "[]")
                protos = json.loads(d.pop("prototypes_json") or "[]")
                d["has_voiceprint"] = bool(centroid or protos)
                d["prototype_count"] = len(protos) if protos else (1 if centroid else 0)
                out.append(d)
            return out

    def get_speaker_profiles_with_vectors(self, sv_model: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM speakers").fetchall()
            profiles = []
            for r in rows:
                d = dict(r)
                row_sv = d.get("sv_model") or "campplus"
                if sv_model and d.get("sample_count", 0) > 0 and row_sv != sv_model:
                    # Do not mix incompatible embedding spaces across SV backbones
                    d["centroid"] = []
                    d["prototypes"] = []
                    d["negatives"] = []
                else:
                    d["centroid"] = json.loads(d.get("centroid_json") or "[]")
                    d["prototypes"] = json.loads(d.get("prototypes_json") or "[]")
                    if sv_model:
                        negs = conn.execute(
                            "SELECT embedding_json FROM negative_samples WHERE speaker_id = ? AND sv_model = ? ORDER BY id DESC LIMIT 40",
                            (d["id"], sv_model),
                        ).fetchall()
                    else:
                        negs = conn.execute(
                            "SELECT embedding_json FROM negative_samples WHERE speaker_id = ? ORDER BY id DESC LIMIT 40",
                            (d["id"],),
                        ).fetchall()
                    d["negatives"] = [json.loads(n["embedding_json"]) for n in negs]
                profiles.append(d)
            return profiles

    def create_or_update_speaker(
        self,
        name: str,
        role: str = "",
        comm_note: str = "",
        is_wearer: bool = False,
        color: Optional[str] = None,
        speaker_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        name = name.strip()
        if not name:
            raise ValueError("说话人姓名不能为空")
        ts = now_iso()
        with self.connect() as conn:
            if is_wearer:
                conn.execute("UPDATE speakers SET is_wearer = 0 WHERE is_wearer = 1")
            existing = None
            if speaker_id:
                existing = conn.execute("SELECT * FROM speakers WHERE id = ?", (speaker_id,)).fetchone()
            if not existing:
                existing = conn.execute("SELECT * FROM speakers WHERE name = ?", (name,)).fetchone()

            if existing:
                sid = existing["id"]
                conn.execute(
                    "UPDATE speakers SET name=?, role=?, comm_note=?, is_wearer=?, color=?, updated_at=? WHERE id=?",
                    (
                        name,
                        role if role != "" else existing["role"],
                        comm_note if comm_note != "" else existing["comm_note"],
                        1 if is_wearer else existing["is_wearer"],
                        color or existing["color"],
                        ts,
                        sid,
                    ),
                )
            else:
                sid = speaker_id or f"spk_{int(time.time() * 1000)}"
                chosen_color = color or self.next_speaker_color()
                conn.execute(
                    "INSERT INTO speakers (id, name, role, comm_note, color, is_wearer, sample_count, centroid_json, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, 0, '[]', ?, ?)",
                    (sid, name, role, comm_note, chosen_color, 1 if is_wearer else 0, ts, ts),
                )
            row = conn.execute("SELECT * FROM speakers WHERE id = ?", (sid,)).fetchone()
            return dict(row)

    def delete_speaker(self, speaker_id: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE segments SET speaker_id=NULL, match_state='unknown', is_manual_verified=0 WHERE speaker_id=?",
                (speaker_id,),
            )
            conn.execute("DELETE FROM speakers WHERE id=?", (speaker_id,))

    def list_triggers(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM voice_triggers ORDER BY id ASC").fetchall()]

    def upsert_trigger(self, phrase: str, tag_type: str, label: str, description: str = "") -> Dict[str, Any]:
        phrase = phrase.strip()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO voice_triggers (phrase, tag_type, label, description, enabled) VALUES (?, ?, ?, ?, 1) "
                "ON CONFLICT(phrase) DO UPDATE SET tag_type=excluded.tag_type, label=excluded.label, description=excluded.description, enabled=1",
                (phrase, tag_type, label, description),
            )
            row = conn.execute("SELECT * FROM voice_triggers WHERE phrase=?", (phrase,)).fetchone()
            return dict(row)

    def delete_trigger(self, trigger_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM voice_triggers WHERE id=?", (trigger_id,))

    def list_term_fixes(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM term_fixes ORDER BY id DESC").fetchall()]

    def upsert_term_fix(self, wrong_term: str, right_term: str, note: str = "") -> Dict[str, Any]:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO term_fixes (wrong_term, right_term, note) VALUES (?, ?, ?) "
                "ON CONFLICT(wrong_term) DO UPDATE SET right_term=excluded.right_term, note=excluded.note",
                (wrong_term.strip(), right_term.strip(), note.strip()),
            )
            row = conn.execute("SELECT * FROM term_fixes WHERE wrong_term=?", (wrong_term.strip(),)).fetchone()
            return dict(row)

    def list_sessions(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT s.id, s.title, s.record_date, s.start_wall_time, s.end_wall_time, s.duration_ms, s.speech_duration_ms, "
                "s.mode, s.asr_engine, s.scene_hint, s.analysis_track, s.subject_name, s.subject_template, s.active_study_version, "
                "s.matched_course, s.full_audio_rel_path, s.merged_sources_json, "
                "CASE WHEN s.study_notes_json != '{}' AND s.study_notes_json != '' THEN 1 ELSE 0 END AS has_study_notes, "
                "CASE WHEN s.structured_notes_json != '{}' AND s.structured_notes_json != '' THEN 1 ELSE 0 END AS has_general_notes, "
                "s.status, s.error_msg, s.created_at, s.updated_at, "
                "COALESCE(agg.total, 0) AS segment_count, "
                "COALESCE(agg.pending_review, 0) AS pending_review_count, "
                "COALESCE(agg.tagged, 0) AS voice_tag_count "
                "FROM sessions s "
                "LEFT JOIN ("
                "  SELECT session_id, COUNT(*) AS total, "
                "  SUM(CASE WHEN match_state = 'suggest' THEN 1 ELSE 0 END) AS pending_review, "
                "  SUM(CASE WHEN voice_tag != '' THEN 1 ELSE 0 END) AS tagged "
                "  FROM segments GROUP BY session_id"
                ") agg ON agg.session_id = s.id "
                "ORDER BY s.record_date DESC, s.start_wall_time DESC, s.created_at DESC"
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["merged_sources"] = json.loads(d.pop("merged_sources_json", "[]") or "[]")
                out.append(d)
            return out

    def get_session_detail(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            s = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not s:
                return None
            session = dict(s)
            session["source_files"] = json.loads(session.pop("source_files_json") or "[]")
            session["merged_sources"] = json.loads(session.pop("merged_sources_json", "[]") or "[]")
            session["structured_notes"] = json.loads(session.pop("structured_notes_json", "{}") or "{}")
            study_notes = json.loads(session.pop("study_notes_json", "{}") or "{}")
            raw_versions = json.loads(session.pop("study_versions_json", "[]") or "[]")
            if not raw_versions and study_notes.get("schema"):
                v1 = dict(study_notes)
                v1.setdefault("version_no", 1)
                v1.setdefault("version_label", "V1 · 初版讲义")
                raw_versions = [v1]
            active_ver = int(session.get("active_study_version") or (raw_versions[-1]["version_no"] if raw_versions else 1))
            chosen = next((v for v in raw_versions if int(v.get("version_no") or 0) == active_ver), None)
            if chosen:
                study_notes = chosen
            elif raw_versions:
                study_notes = raw_versions[-1]
                active_ver = int(study_notes.get("version_no") or 1)
            session["study_notes"] = study_notes
            session["study_versions"] = raw_versions
            session["active_study_version"] = active_ver
            segs = conn.execute(
                "SELECT id, session_id, seq_idx, start_ms, end_ms, wall_start, wall_end, text, raw_asr_text, "
                "speaker_id, speaker_name, cluster_label, confidence, match_state, "
                "suggested_speaker_id, suggested_speaker_name, rms_db, clip_rel_path, "
                "voice_tag, emotion_tag, sv_model, is_overlap_separated, is_manual_verified "
                "FROM segments WHERE session_id = ? ORDER BY start_ms ASC, seq_idx ASC",
                (session_id,),
            ).fetchall()
            session["segments"] = [dict(r) for r in segs]
            cards = conn.execute(
                "SELECT * FROM insight_cards WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            parsed_cards = []
            for c in cards:
                cd = dict(c)
                cd["meta"] = json.loads(cd.pop("meta_json") or "{}")
                parsed_cards.append(cd)
            session["insights"] = parsed_cards
            media_rows = conn.execute(
                "SELECT * FROM session_media WHERE session_id = ? ORDER BY offset_ms ASC, page_no ASC, id ASC",
                (session_id,),
            ).fetchall()
            session["media"] = [dict(m) for m in media_rows]
            return session

    def list_hotword_rules(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM hotword_rules ORDER BY id ASC").fetchall()]

    def upsert_hotword_rule(self, rule_line: str, note: str = "") -> List[Dict[str, Any]]:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO hotword_rules (rule_line, note, enabled) VALUES (?, ?, 1) "
                "ON CONFLICT(rule_line) DO UPDATE SET note=excluded.note, enabled=1",
                (rule_line.strip(), note.strip()),
            )
        return self.list_hotword_rules()

    def delete_hotword_rule(self, rule_id: int) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            conn.execute("DELETE FROM hotword_rules WHERE id=?", (rule_id,))
        return self.list_hotword_rules()

    def list_prompt_templates(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM prompt_templates ORDER BY rowid ASC").fetchall()]

    def upsert_prompt_template(self, key: str, name: str, description: str, instruction: str) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO prompt_templates (key, name, description, instruction, updated_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET name=excluded.name, description=excluded.description, "
                "instruction=excluded.instruction, updated_at=excluded.updated_at",
                (key.strip(), name.strip(), description.strip(), instruction.strip(), now_iso()),
            )
        return self.list_prompt_templates()

    def search_across_sessions(self, query: str, session_id: Optional[str] = None, limit: int = 24) -> List[Dict[str, Any]]:
        """Retrieve relevant utterances across all historical sessions (Omi / Scriberr memory retrieval)."""
        tokens = [t.strip() for t in re.split(r"[\s,，。？！、]+", query) if len(t.strip()) >= 2]
        with self.connect() as conn:
            if session_id:
                rows = conn.execute(
                    "SELECT g.id AS segment_id, g.session_id, s.record_date, s.title AS session_title, "
                    "g.wall_start, g.speaker_name, g.text, g.voice_tag, g.emotion_tag "
                    "FROM segments g JOIN sessions s ON s.id = g.session_id "
                    "WHERE g.session_id = ? ORDER BY g.start_ms ASC LIMIT 120",
                    (session_id,),
                ).fetchall()
                return [dict(r) for r in rows]

            if not tokens:
                rows = conn.execute(
                    "SELECT g.id AS segment_id, g.session_id, s.record_date, s.title AS session_title, "
                    "g.wall_start, g.speaker_name, g.text, g.voice_tag, g.emotion_tag "
                    "FROM segments g JOIN sessions s ON s.id = g.session_id "
                    "ORDER BY s.record_date DESC, g.start_ms ASC LIMIT ?",
                    (limit,),
                ).fetchall()
                return [dict(r) for r in rows]

            # Score utterances by token overlap across all days
            all_rows = conn.execute(
                "SELECT g.id AS segment_id, g.session_id, s.record_date, s.title AS session_title, "
                "g.wall_start, g.speaker_name, g.text, g.voice_tag, g.emotion_tag "
                "FROM segments g JOIN sessions s ON s.id = g.session_id "
                "ORDER BY s.record_date DESC, g.start_ms ASC LIMIT 1500"
            ).fetchall()
            scored = []
            for r in all_rows:
                hay = f"{r['session_title']} {r['speaker_name']} {r['text']} {r['voice_tag']}"
                hits = sum(2 if tok in hay else 0 for tok in tokens)
                # Also reward 2-char bigrams for natural Chinese questions
                for tok in tokens:
                    for k in range(len(tok) - 1):
                        bg = tok[k: k + 2]
                        if bg in hay:
                            hits += 1
                if hits > 0:
                    scored.append((hits, dict(r)))
            scored.sort(key=lambda x: x[0], reverse=True)
            if scored:
                return [x[1] for x in scored[:limit]]
            # Fallback to latest utterances if query is broad (e.g. '总结最近记录')
            return [dict(r) for r in all_rows[:limit]]

    # ---------- Vocabulary Book (单词本) ----------
    def list_vocab_items(self, subject_filter: str = "") -> List[Dict[str, Any]]:
        with self.connect() as conn:
            if subject_filter.strip():
                rows = conn.execute(
                    "SELECT * FROM vocab_items WHERE subject_name = ? ORDER BY mastery ASC, id DESC",
                    (subject_filter.strip(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM vocab_items ORDER BY mastery ASC, id DESC").fetchall()
            return [dict(r) for r in rows]

    def upsert_vocab_item(self, item: Dict[str, Any]) -> Dict[str, Any]:
        term = str(item.get("term") or "").strip()
        if not term:
            raise ValueError("单词或短语不能为空")
        ts = now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM vocab_items WHERE lower(term) = lower(?)",
                (term,),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE vocab_items SET term=?, phonetic=?, lang_note=?, meaning=?, collocation=?, "
                    "context_sentence=?, subject_name=?, session_id=?, record_date=?, time_label=?, start_ms=?, updated_at=? "
                    "WHERE id=?",
                    (
                        term,
                        str(item.get("phonetic") or existing["phonetic"]),
                        str(item.get("lang_note") or existing["lang_note"]),
                        str(item.get("meaning") or existing["meaning"]),
                        str(item.get("collocation") or existing["collocation"]),
                        str(item.get("context_sentence") or existing["context_sentence"]),
                        str(item.get("subject_name") or existing["subject_name"]),
                        str(item.get("session_id") or existing["session_id"]),
                        str(item.get("record_date") or existing["record_date"]),
                        str(item.get("time_label") or existing["time_label"]),
                        int(item.get("start_ms") if item.get("start_ms") is not None else existing["start_ms"]),
                        ts,
                        existing["id"],
                    ),
                )
                row_id = existing["id"]
            else:
                conn.execute(
                    "INSERT INTO vocab_items (term, phonetic, lang_note, meaning, collocation, context_sentence, "
                    "subject_name, session_id, record_date, time_label, start_ms, mastery, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        term,
                        str(item.get("phonetic") or "").strip(),
                        str(item.get("lang_note") or "").strip(),
                        str(item.get("meaning") or "").strip(),
                        str(item.get("collocation") or "").strip(),
                        str(item.get("context_sentence") or "").strip(),
                        str(item.get("subject_name") or "").strip(),
                        str(item.get("session_id") or "").strip(),
                        str(item.get("record_date") or "").strip(),
                        str(item.get("time_label") or "").strip(),
                        int(item.get("start_ms") or 0),
                        int(item.get("mastery") or 0),
                        ts,
                        ts,
                    ),
                )
                row_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
            saved = dict(conn.execute("SELECT * FROM vocab_items WHERE id = ?", (row_id,)).fetchone())
        return {"item": saved, "vocab_items": self.list_vocab_items()}

    def update_vocab_item(
        self,
        vocab_id: int,
        mastery: Optional[int] = None,
        meaning: Optional[str] = None,
        collocation: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        ts = now_iso()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM vocab_items WHERE id = ?", (vocab_id,)).fetchone()
            if not row:
                return self.list_vocab_items()
            conn.execute(
                "UPDATE vocab_items SET mastery=?, meaning=?, collocation=?, updated_at=? WHERE id=?",
                (
                    int(mastery) if mastery is not None else row["mastery"],
                    meaning.strip() if meaning is not None else row["meaning"],
                    collocation.strip() if collocation is not None else row["collocation"],
                    ts,
                    vocab_id,
                ),
            )
        return self.list_vocab_items()

    def delete_vocab_item(self, vocab_id: int) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            conn.execute("DELETE FROM vocab_items WHERE id = ?", (vocab_id,))
        return self.list_vocab_items()

    # ---------- Personal SaaS: Inbox, Flexible Blocks, Session Media & Cram Sheets ----------
    @staticmethod
    def _fmt_ms_hms(ms: int) -> str:
        sec = max(0, int(round(ms / 1000.0)))
        h, rem = divmod(sec, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def _enrich_inbox_rows(self, conn: sqlite3.Connection, rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
        if not rows:
            return []
        items = [dict(r) for r in rows]
        sids = sorted({str(it.get("source_session_id") or "").strip() for it in items if (it.get("source_session_id") or "").strip()})
        sess_map: Dict[str, Dict[str, Any]] = {}
        segs_by_sid: Dict[str, List[Dict[str, Any]]] = {}
        if sids:
            ph = ",".join("?" for _ in sids)
            for sr in conn.execute(
                f"SELECT id, title, record_date, subject_name, analysis_track FROM sessions WHERE id IN ({ph})",
                sids,
            ).fetchall():
                sess_map[sr["id"]] = dict(sr)
            for gr in conn.execute(
                f"SELECT id, session_id, seq_idx, start_ms, end_ms, wall_start, speaker_name, text, clip_rel_path "
                f"FROM segments WHERE session_id IN ({ph}) ORDER BY session_id ASC, start_ms ASC, seq_idx ASC",
                sids,
            ).fetchall():
                segs_by_sid.setdefault(gr["session_id"], []).append(dict(gr))

        for it in items:
            sid = str(it.get("source_session_id") or "").strip()
            s_info = sess_map.get(sid) or {}
            it["source_title"] = (it.get("source_title") or "").strip() or (s_info.get("title") or "")
            it["source_subject"] = s_info.get("subject_name") or ""
            it["source_date"] = s_info.get("record_date") or ""
            it["source_track"] = s_info.get("analysis_track") or "general"

            seg_list = segs_by_sid.get(sid) or []
            context_lines: List[Dict[str, Any]] = []
            anchor_idx = -1
            target_seg_id = int(it.get("source_seg_id") or 0)
            target_ms = int(it.get("source_start_ms") or 0)

            if seg_list:
                if target_seg_id > 0:
                    for idx_g, g in enumerate(seg_list):
                        if int(g["id"]) == target_seg_id:
                            anchor_idx = idx_g
                            break
                if anchor_idx < 0 and target_ms > 0:
                    best_idx = min(range(len(seg_list)), key=lambda k: abs(int(seg_list[k]["start_ms"]) - target_ms))
                    if abs(int(seg_list[best_idx]["start_ms"]) - target_ms) <= 45000:
                        anchor_idx = best_idx
                if anchor_idx < 0 and (it.get("source_time_label") or "").strip():
                    tl_str = str(it.get("source_time_label") or "").strip()
                    for idx_g, g in enumerate(seg_list):
                        if g.get("wall_start") == tl_str or self._fmt_ms_hms(int(g["start_ms"])) == tl_str:
                            anchor_idx = idx_g
                            break

                if anchor_idx >= 0:
                    anchor_seg = seg_list[anchor_idx]
                    if not target_seg_id:
                        it["source_seg_id"] = int(anchor_seg["id"])
                    if not target_ms:
                        it["source_start_ms"] = int(anchor_seg["start_ms"])
                    if not (it.get("source_time_label") or "").strip():
                        it["source_time_label"] = self._fmt_ms_hms(int(anchor_seg["start_ms"]))
                    lo = max(0, anchor_idx - 1)
                    hi = min(len(seg_list), anchor_idx + 3)
                    for k in range(lo, hi):
                        sg = seg_list[k]
                        context_lines.append({
                            "seg_id": int(sg["id"]),
                            "speaker_name": sg.get("speaker_name") or "发言人",
                            "time_label": self._fmt_ms_hms(int(sg["start_ms"])),
                            "wall_start": sg.get("wall_start") or "",
                            "start_ms": int(sg["start_ms"]),
                            "clip_rel_path": sg.get("clip_rel_path") or "",
                            "text": sg.get("text") or "",
                            "is_anchor": k == anchor_idx,
                        })
                    if not (it.get("source_quote") or "").strip():
                        it["source_quote"] = (anchor_seg.get("text") or "").strip()

            it["source_context_lines"] = context_lines
        return items

    def list_inbox_items(self, bucket: str = "", include_archived: bool = False) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            sql = "SELECT * FROM personal_inbox WHERE 1=1"
            params: List[Any] = []
            if not include_archived:
                sql += " AND status != 'archived'"
            if bucket.strip():
                sql += " AND bucket = ?"
                params.append(bucket.strip())
            sql += " ORDER BY CASE WHEN status='pending' THEN 0 WHEN status='done' THEN 1 ELSE 2 END ASC, id DESC"
            rows = conn.execute(sql, params).fetchall()
            return self._enrich_inbox_rows(conn, rows)

    def list_archived_inbox_items(self, limit: int = 120) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM personal_inbox WHERE status = 'archived' ORDER BY updated_at DESC, id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return self._enrich_inbox_rows(conn, rows)

    def add_inbox_item(
        self,
        title: str,
        bucket: str = "personal_todo",
        note: str = "",
        priority: str = "normal",
        source_session_id: str = "",
        source_seg_id: int = 0,
        source_start_ms: int = 0,
        source_time_label: str = "",
        source_quote: str = "",
        source_title: str = "",
    ) -> List[Dict[str, Any]]:
        clean_t = title.strip()
        if not clean_t:
            raise ValueError("内容不能为空")
        ts = now_iso()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO personal_inbox ("
                "bucket, title, note, status, priority, source_session_id, source_seg_id, "
                "source_start_ms, source_time_label, source_quote, source_title, archived_at, created_at, updated_at"
                ") VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, '', ?, ?)",
                (
                    bucket.strip() or "personal_todo",
                    clean_t,
                    note.strip(),
                    priority.strip() or "normal",
                    source_session_id.strip(),
                    int(source_seg_id or 0),
                    int(source_start_ms or 0),
                    source_time_label.strip(),
                    source_quote.strip(),
                    source_title.strip(),
                    ts,
                    ts,
                ),
            )
        return self.list_inbox_items()

    def update_inbox_item(
        self,
        item_id: int,
        status: Optional[str] = None,
        bucket: Optional[str] = None,
        title: Optional[str] = None,
        note: Optional[str] = None,
        priority: Optional[str] = None,
        source_session_id: Optional[str] = None,
        source_seg_id: Optional[int] = None,
        source_start_ms: Optional[int] = None,
        source_time_label: Optional[str] = None,
        source_quote: Optional[str] = None,
        source_title: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        ts = now_iso()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM personal_inbox WHERE id = ?", (item_id,)).fetchone()
            if row:
                next_status = status.strip() if status is not None else row["status"]
                if next_status == "archived":
                    next_arch_at = row["archived_at"] or ts
                else:
                    next_arch_at = ""
                conn.execute(
                    "UPDATE personal_inbox SET status=?, bucket=?, title=?, note=?, priority=?, "
                    "source_session_id=?, source_seg_id=?, source_start_ms=?, source_time_label=?, "
                    "source_quote=?, source_title=?, archived_at=?, updated_at=? WHERE id=?",
                    (
                        next_status,
                        bucket.strip() if bucket is not None else row["bucket"],
                        title.strip() if title is not None else row["title"],
                        note.strip() if note is not None else row["note"],
                        priority.strip() if priority is not None else row["priority"],
                        source_session_id.strip() if source_session_id is not None else row["source_session_id"],
                        int(source_seg_id) if source_seg_id is not None else int(row["source_seg_id"] or 0),
                        int(source_start_ms) if source_start_ms is not None else int(row["source_start_ms"] or 0),
                        source_time_label.strip() if source_time_label is not None else row["source_time_label"],
                        source_quote.strip() if source_quote is not None else row["source_quote"],
                        source_title.strip() if source_title is not None else row["source_title"],
                        next_arch_at,
                        ts,
                        item_id,
                    ),
                )
        return self.list_inbox_items()

    def delete_inbox_item(self, item_id: int) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            conn.execute("DELETE FROM personal_inbox WHERE id = ?", (item_id,))
        return self.list_inbox_items()

    def list_flexible_blocks(self, week_key: str = "") -> List[Dict[str, Any]]:
        with self.connect() as conn:
            if week_key.strip():
                rows = conn.execute(
                    "SELECT * FROM flexible_blocks WHERE week_key = ? ORDER BY record_date ASC, slot_label ASC",
                    (week_key.strip(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM flexible_blocks ORDER BY record_date DESC, id DESC LIMIT 60").fetchall()
            return [dict(r) for r in rows]

    def toggle_flexible_block(
        self,
        week_key: str,
        record_date: str,
        slot_label: str,
        kind: str = "workout",
        title: str = "灵活健身 (2.5h)",
        action: str = "toggle_plan",
    ) -> List[Dict[str, Any]]:
        ts = now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM flexible_blocks WHERE record_date = ? AND slot_label = ? AND kind = ?",
                (record_date, slot_label, kind),
            ).fetchone()
            if existing:
                if action == "toggle_done":
                    conn.execute(
                        "UPDATE flexible_blocks SET done = ? WHERE id = ?",
                        (0 if existing["done"] else 1, existing["id"]),
                    )
                elif action == "remove":
                    conn.execute("DELETE FROM flexible_blocks WHERE id = ?", (existing["id"],))
                else:
                    # Cycle: planned(done=0) -> done(done=1) -> remove
                    if existing["done"] == 0:
                        conn.execute("UPDATE flexible_blocks SET done = 1 WHERE id = ?", (existing["id"],))
                    else:
                        conn.execute("DELETE FROM flexible_blocks WHERE id = ?", (existing["id"],))
            else:
                conn.execute(
                    "INSERT INTO flexible_blocks (week_key, record_date, slot_label, kind, title, done, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (week_key, record_date, slot_label, kind, title, 1 if action == "toggle_done" else 0, ts),
                )
        return self.list_flexible_blocks(week_key)

    def add_session_media(
        self,
        session_id: str,
        kind: str,
        file_rel_path: str,
        caption: str = "",
        ocr_text: str = "",
        offset_ms: int = 0,
        time_label: str = "00:00:00",
        page_no: int = 0,
    ) -> Dict[str, Any]:
        ts = now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO session_media (session_id, kind, file_rel_path, caption, ocr_text, offset_ms, time_label, page_no, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (session_id, kind, file_rel_path, caption, ocr_text, int(offset_ms), time_label, int(page_no), ts),
            )
            mid = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM session_media WHERE id = ?", (mid,)).fetchone()
            return dict(row)

    def update_session_media(self, media_id: int, offset_ms: Optional[int] = None, time_label: Optional[str] = None, caption: Optional[str] = None) -> Optional[str]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM session_media WHERE id = ?", (media_id,)).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE session_media SET offset_ms=?, time_label=?, caption=? WHERE id=?",
                (
                    int(offset_ms) if offset_ms is not None else row["offset_ms"],
                    time_label.strip() if time_label is not None else row["time_label"],
                    caption.strip() if caption is not None else row["caption"],
                    media_id,
                ),
            )
            return str(row["session_id"])

    def delete_session_media(self, media_id: int) -> Optional[str]:
        with self.connect() as conn:
            row = conn.execute("SELECT session_id FROM session_media WHERE id = ?", (media_id,)).fetchone()
            if not row:
                return None
            sid = str(row["session_id"])
            conn.execute("DELETE FROM session_media WHERE id = ?", (media_id,))
            return sid

    def get_cram_sheet(self, subject_name: str) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM subject_cram_sheets WHERE subject_name = ?", (subject_name.strip(),)).fetchone()
            if not row:
                return None
            data = json.loads(row["sheet_json"] or "{}")
            data["updated_at"] = row["updated_at"]
            return data

    def save_cram_sheet(self, subject_name: str, sheet_obj: Dict[str, Any]) -> Dict[str, Any]:
        ts = now_iso()
        sheet_obj["updated_at"] = ts
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO subject_cram_sheets (subject_name, sheet_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(subject_name) DO UPDATE SET sheet_json=excluded.sheet_json, updated_at=excluded.updated_at",
                (subject_name.strip(), json.dumps(sheet_obj, ensure_ascii=False), ts),
            )
        return sheet_obj

    # ---------- Unified People & Voiceprint Dossier CRUD + Archive ----------
    def list_people_profiles(self, include_archived: bool = True) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            sql = "SELECT * FROM people_profiles"
            if not include_archived:
                sql += " WHERE archived = 0"
            sql += " ORDER BY archived ASC, updated_at DESC"
            out = []
            for r in conn.execute(sql).fetchall():
                d = dict(r)
                d["notes"] = json.loads(d.pop("notes_json", "[]") or "[]")
                d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
                d["archived"] = bool(d.get("archived", 0))
                out.append(d)
            return out

    def upsert_person_profile(
        self,
        name: str,
        group_name: str = "",
        role: str = "",
        org: str = "",
        comm_rule: str = "",
        notes: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        color: str = "",
        speaker_id: Optional[str] = None,
        is_wearer: Optional[bool] = None,
        archived: Optional[bool] = None,
        prev_name: str = "",
    ) -> Dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("人物姓名不能为空")
        clean_prev = prev_name.strip()
        ts = now_iso()

        with self.connect() as conn:
            existing = None
            if clean_prev:
                existing = conn.execute("SELECT * FROM people_profiles WHERE name = ?", (clean_prev,)).fetchone()
            if not existing:
                existing = conn.execute("SELECT * FROM people_profiles WHERE name = ?", (clean_name,)).fetchone()

            # Locate linked speaker by explicit speaker_id, previous name, or current name
            spk_row = None
            cand_sid = speaker_id or (existing["speaker_id"] if existing else None)
            if cand_sid:
                spk_row = conn.execute("SELECT * FROM speakers WHERE id = ?", (cand_sid,)).fetchone()
            if not spk_row and clean_prev:
                spk_row = conn.execute("SELECT * FROM speakers WHERE name = ?", (clean_prev,)).fetchone()
            if not spk_row:
                spk_row = conn.execute("SELECT * FROM speakers WHERE name = ?", (clean_name,)).fetchone()

            eff_color = color.strip() or (existing["color"] if existing else (spk_row["color"] if spk_row else self.next_speaker_color()))
            eff_notes = [str(x).strip() for x in (notes if notes is not None else (json.loads(existing["notes_json"] or "[]") if existing else [])) if str(x).strip()]
            eff_tags = [str(x).strip() for x in (tags if tags is not None else (json.loads(existing["tags_json"] or "[]") if existing else [])) if str(x).strip()]
            eff_arch = int(bool(archived)) if archived is not None else (int(existing["archived"]) if existing else 0)
            eff_sid = spk_row["id"] if spk_row else cand_sid

            if existing:
                pid = existing["id"]
                conn.execute(
                    "UPDATE people_profiles SET name=?, group_name=?, role=?, org=?, comm_rule=?, notes_json=?, tags_json=?, color=?, speaker_id=?, archived=?, updated_at=? WHERE id=?",
                    (
                        clean_name,
                        group_name.strip(),
                        role.strip(),
                        org.strip(),
                        comm_rule.strip(),
                        json.dumps(eff_notes, ensure_ascii=False),
                        json.dumps(eff_tags, ensure_ascii=False),
                        eff_color,
                        eff_sid,
                        eff_arch,
                        ts,
                        pid,
                    ),
                )
            else:
                pid = f"person_{int(time.time() * 1000)}"
                conn.execute(
                    "INSERT INTO people_profiles (id, name, group_name, role, org, comm_rule, notes_json, tags_json, color, speaker_id, archived, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        pid,
                        clean_name,
                        group_name.strip(),
                        role.strip(),
                        org.strip(),
                        comm_rule.strip(),
                        json.dumps(eff_notes, ensure_ascii=False),
                        json.dumps(eff_tags, ensure_ascii=False),
                        eff_color,
                        eff_sid,
                        eff_arch,
                        ts,
                        ts,
                    ),
                )

            # Synchronize linked voiceprint speaker metadata & historical utterance labels if renamed
            if spk_row:
                if is_wearer is True:
                    conn.execute("UPDATE speakers SET is_wearer = 0 WHERE is_wearer = 1")
                next_wearer = (1 if is_wearer else 0) if is_wearer is not None else int(spk_row["is_wearer"] or 0)
                old_spk_name = spk_row["name"]
                conn.execute(
                    "UPDATE speakers SET name=?, role=?, comm_note=?, color=?, is_wearer=?, updated_at=? WHERE id=?",
                    (
                        clean_name,
                        role.strip() or spk_row["role"],
                        comm_rule.strip() or spk_row["comm_note"],
                        eff_color,
                        next_wearer,
                        ts,
                        spk_row["id"],
                    ),
                )
                if old_spk_name != clean_name:
                    conn.execute(
                        "UPDATE segments SET speaker_name = ? WHERE speaker_id = ? OR speaker_name = ?",
                        (clean_name, spk_row["id"], old_spk_name),
                    )
            elif is_wearer is True:
                # Create speaker stub if explicitly marked as wearer
                conn.execute("UPDATE speakers SET is_wearer = 0 WHERE is_wearer = 1")
                new_sid = f"spk_{int(time.time() * 1000)}"
                conn.execute(
                    "INSERT INTO speakers (id, name, role, comm_note, color, is_wearer, sample_count, centroid_json, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, 1, 0, '[]', ?, ?)",
                    (new_sid, clean_name, role.strip(), comm_rule.strip(), eff_color, ts, ts),
                )
                conn.execute("UPDATE people_profiles SET speaker_id = ? WHERE id = ?", (new_sid, pid))

            row = conn.execute("SELECT * FROM people_profiles WHERE id = ?", (pid,)).fetchone()
            return dict(row)

    def set_person_archived(
        self,
        name: str,
        archived: bool,
        fallback_group: str = "",
        fallback_role: str = "",
        fallback_comm_rule: str = "",
        fallback_notes: Optional[List[str]] = None,
        fallback_color: str = "",
    ) -> Dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("人物姓名不能为空")
        with self.connect() as conn:
            existing = conn.execute("SELECT * FROM people_profiles WHERE name = ?", (clean_name,)).fetchone()
        if existing:
            return self.upsert_person_profile(
                name=clean_name,
                group_name=existing["group_name"],
                role=existing["role"],
                org=existing["org"],
                comm_rule=existing["comm_rule"],
                notes=json.loads(existing["notes_json"] or "[]"),
                tags=json.loads(existing["tags_json"] or "[]"),
                color=existing["color"],
                speaker_id=existing["speaker_id"],
                archived=archived,
            )
        return self.upsert_person_profile(
            name=clean_name,
            group_name=fallback_group,
            role=fallback_role,
            comm_rule=fallback_comm_rule,
            notes=fallback_notes or [],
            color=fallback_color,
            archived=archived,
        )

    # ---------- Subject Reference Courseware & Review/Preview Lesson Plans ----------
    def get_subject_resource(self, subject_name: str) -> Optional[Dict[str, Any]]:
        subj = subject_name.strip()
        if not subj:
            return None
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM subject_resources WHERE subject_name = ?", (subj,)).fetchone()
            if not row:
                return None
            return {
                "subject_name": row["subject_name"],
                "folder_paths": json.loads(row["folder_paths_json"] or "[]"),
                "notes": row["notes"] or "",
                "indexed_files": json.loads(row["indexed_files_json"] or "[]"),
                "updated_at": row["updated_at"],
            }

    def list_subject_resources(self) -> Dict[str, Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM subject_resources ORDER BY updated_at DESC").fetchall()
            out: Dict[str, Dict[str, Any]] = {}
            for r in rows:
                out[r["subject_name"]] = {
                    "subject_name": r["subject_name"],
                    "folder_paths": json.loads(r["folder_paths_json"] or "[]"),
                    "notes": r["notes"] or "",
                    "indexed_files": json.loads(r["indexed_files_json"] or "[]"),
                    "updated_at": r["updated_at"],
                }
            return out

    def save_subject_resource(
        self,
        subject_name: str,
        folder_paths: List[str],
        notes: str = "",
        indexed_files: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        subj = subject_name.strip()
        if not subj:
            raise ValueError("科目名称不能为空")
        ts = now_iso()
        clean_paths = [str(p).strip() for p in folder_paths if str(p).strip()]
        files_arr = indexed_files if indexed_files is not None else []
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO subject_resources (subject_name, folder_paths_json, notes, indexed_files_json, updated_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(subject_name) DO UPDATE SET folder_paths_json=excluded.folder_paths_json, "
                "notes=excluded.notes, indexed_files_json=excluded.indexed_files_json, updated_at=excluded.updated_at",
                (
                    subj,
                    json.dumps(clean_paths, ensure_ascii=False),
                    notes.strip(),
                    json.dumps(files_arr, ensure_ascii=False),
                    ts,
                ),
            )
        return {
            "subject_name": subj,
            "folder_paths": clean_paths,
            "notes": notes.strip(),
            "indexed_files": files_arr,
            "updated_at": ts,
        }

    def _row_to_lesson_plan(self, row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        d["source_refs"] = json.loads(d.pop("source_refs_json", "[]") or "[]")
        d["sections"] = json.loads(d.pop("sections_json", "[]") or "[]")
        d["practice_items"] = json.loads(d.pop("practice_items_json", "[]") or "[]")
        d["checklist"] = json.loads(d.pop("checklist_json", "[]") or "[]")
        return d

    def list_lesson_plans(self, subject_filter: str = "", plan_type: str = "") -> List[Dict[str, Any]]:
        sql = "SELECT * FROM study_lesson_plans WHERE 1=1"
        params: List[Any] = []
        if subject_filter.strip():
            sql += " AND subject_name = ?"
            params.append(subject_filter.strip())
        if plan_type.strip():
            sql += " AND plan_type = ?"
            params.append(plan_type.strip())
        sql += " ORDER BY updated_at DESC, version_no DESC"
        with self.connect() as conn:
            return [self._row_to_lesson_plan(r) for r in conn.execute(sql, params).fetchall()]

    def get_lesson_plan(self, plan_id: str) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM study_lesson_plans WHERE id = ?", (plan_id.strip(),)).fetchone()
            return self._row_to_lesson_plan(row) if row else None

    def save_lesson_plan(self, plan: Dict[str, Any]) -> Dict[str, Any]:
        subj = str(plan.get("subject_name") or "").strip()
        if not subj:
            raise ValueError("科目名称不能为空")
        ptype = str(plan.get("plan_type") or "review").strip().lower()
        if ptype not in ("review", "preview"):
            ptype = "review"
        title = str(plan.get("title") or "").strip()
        if not title:
            raise ValueError("教案标题不能为空")

        ts = now_iso()
        with self.connect() as conn:
            pid = str(plan.get("id") or "").strip()
            existing = conn.execute("SELECT * FROM study_lesson_plans WHERE id = ?", (pid,)).fetchone() if pid else None
            if existing:
                ver_no = int(existing["version_no"] or 1)
                created_at = existing["created_at"]
            else:
                max_ver = conn.execute(
                    "SELECT COALESCE(MAX(version_no), 0) FROM study_lesson_plans WHERE subject_name = ? AND plan_type = ?",
                    (subj, ptype),
                ).fetchone()[0]
                ver_no = int(max_ver or 0) + 1
                pid = pid or f"plan_{ptype}_{int(time.time() * 1000)}"
                created_at = ts

            conn.execute(
                "INSERT INTO study_lesson_plans (id, subject_name, plan_type, version_no, title, scope_label, summary, "
                "source_refs_json, sections_json, practice_items_json, checklist_json, author, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET title=excluded.title, scope_label=excluded.scope_label, "
                "summary=excluded.summary, source_refs_json=excluded.source_refs_json, sections_json=excluded.sections_json, "
                "practice_items_json=excluded.practice_items_json, checklist_json=excluded.checklist_json, "
                "author=excluded.author, updated_at=excluded.updated_at",
                (
                    pid,
                    subj,
                    ptype,
                    ver_no,
                    title,
                    str(plan.get("scope_label") or "").strip(),
                    str(plan.get("summary") or "").strip(),
                    json.dumps(plan.get("source_refs") or [], ensure_ascii=False),
                    json.dumps(plan.get("sections") or [], ensure_ascii=False),
                    json.dumps(plan.get("practice_items") or [], ensure_ascii=False),
                    json.dumps(plan.get("checklist") or [], ensure_ascii=False),
                    str(plan.get("author") or "agent:antigravity").strip(),
                    created_at,
                    ts,
                ),
            )
            saved = conn.execute("SELECT * FROM study_lesson_plans WHERE id = ?", (pid,)).fetchone()
            return self._row_to_lesson_plan(saved)

    def delete_lesson_plan(self, plan_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM study_lesson_plans WHERE id = ?", (plan_id.strip(),))
            return int(cur.rowcount or 0) > 0
