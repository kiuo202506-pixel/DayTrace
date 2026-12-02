# -*- coding: utf-8 -*-
"""FastAPI application for DayTrace · 昼迹 standalone audio lifelog & voiceprint workbench."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent_api import create_agent_router, merge_secondary_session_into_primary
from .changelog_data import CURRENT_VERSION, build_changelog_payload
from .config import PROJECT_ROOT, load_config, mask_api_key, normalize_llm_base_url, save_llm_config
from .daily_hub import (
    build_day_packet,
    list_recorded_days,
    render_standalone_daily_html,
    synthesize_daily_report,
)
from .db import Database, now_iso
from .pdf_exporter import (
    export_lesson_plan_long_pdf,
    export_session_study_long_pdf,
    export_subject_compiled_long_pdf,
)
from .device_sync import AUDIO_EXTENSIONS, scan_removable_recorders, stage_and_verify_files
from .hotword_rag import apply_fuzzy_hotwords
from .postprocess import (
    apply_voice_triggers,
    ask_memory_rag,
    match_course_from_schedule,
    run_llm_asr_rescoring,
    run_session_postprocess,
    test_llm_connection,
    validate_llm_endpoint_safety,
)
from .study_hub import (
    attach_local_board_photos,
    build_study_hub_overview,
    export_lesson_plan_markdown,
    export_study_markdown,
    extract_courseware_terms,
    index_subject_resource_folders,
    ingest_session_board_media,
    init_pending_agent_general_notes,
    init_pending_agent_study_notes,
    rescan_subject_resources,
    run_session_study_postprocess,
    switch_session_study_version,
    synthesize_subject_cram_sheet,
)
from .personal_os import (
    append_decision_md_minimal,
    append_flow_log_minimal,
    build_fde_bench_payload,
    build_people_hub,
    build_today_hub_payload,
    patch_focus_md_minimal,
    preview_and_route_audio_files,
    query_domain_bench_entity,
    resolve_personal_paths,
    run_session_domain_factcheck,
    translate_message_for_person,
)
from .plugin_engine import (
    batch_dismiss_classroom_notices,
    build_demo_bootstrap_payload,
    build_demo_daily_hub_payload,
    build_demo_fde_bench_payload,
    build_public_mods_payload,
    get_demo_session_detail,
    get_effective_prompt_templates,
    query_demo_bench_entity,
    search_demo_memory,
    state_file_path,
    toggle_mod_enabled,
    triage_classroom_notice,
    update_layout_and_theme,
)
from .task_manager import TaskManager
from .undo_manager import UndoManager
from .voiceprint import (
    assign_session_speakers,
    enroll_lecturer_from_session,
    purify_all_speaker_voiceprints,
    reassign_speaker_and_learn,
    recompute_speaker_centroid,
)

import threading

CFG = load_config()
DATA_DIR = Path(CFG["data_dir"])
INBOX_WATCH_DIR = DATA_DIR / "inbox_watch"
INBOX_PROCESSED_DIR = DATA_DIR / "inbox_processed"
INBOX_WATCH_DIR.mkdir(parents=True, exist_ok=True)
INBOX_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

DB = Database(DATA_DIR / "daytrace.db")
UNDO = UndoManager(DB, DATA_DIR)
TASKS = TaskManager()
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

app = FastAPI(title="DayTrace API", version=CURRENT_VERSION.lstrip("v"))
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{3,80}$")
_DEMO_SAFE_POST_SUFFIXES = ("/export-markdown", "/export-html", "/people/translate", "/memory/ask")
_LOOPBACK_HOSTNAMES = {"127.0.0.1", "localhost", "::1", "[::1]", "testserver"}
_PUBLIC_ASSET_PATHS = {
    "/api/health",
    "/favicon.ico",
    "/favicon.svg",
    "/manifest.webmanifest",
    "/icon-192.png",
    "/icon-512.png",
    "/apple-touch-icon.png",
}


def _scrub_local_paths(msg: str) -> str:
    txt = re.sub(r"[A-Za-z]:[\\/][^\s\"'<>|]+", "<local_path>", msg or "")
    txt = re.sub(r"/(?:Users|home|mnt)/[^\s\"'<>|]+", "<local_path>", txt)
    return txt


def _safe_session_dir(session_id: str) -> Path:
    sid = (session_id or "").strip()
    if not _SAFE_ID_RE.fullmatch(sid):
        raise HTTPException(status_code=400, detail="非法的录音批次标识")
    sessions_root = (DATA_DIR / "sessions").resolve()
    sessions_root.mkdir(parents=True, exist_ok=True)
    cand = (sessions_root / sid).resolve()
    if not cand.is_relative_to(sessions_root) or cand == sessions_root:
        raise HTTPException(status_code=400, detail="非法的目录访问路径")
    return cand


def _silent_wav_response() -> Response:
    import struct

    sr = 8000
    pcm_bytes = b"\x00\x00" * sr
    wav_hdr = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + len(pcm_bytes), b"WAVE", b"fmt ", 16, 1, 1, sr, sr * 2, 2, 16, b"data", len(pcm_bytes)
    )
    return Response(content=wav_hdr + pcm_bytes, media_type="audio/wav")


@app.middleware("http")
async def _security_and_demo_airgap(request: Request, call_next: Any) -> Response:
    import hmac
    from urllib.parse import urlparse

    path_str = request.url.path
    active_token = (os.environ.get("DAYTRACE_API_TOKEN") or CFG.get("api_token") or "").strip()

    # 1. Host header DNS-Rebinding guard (when running unauthenticated on loopback)
    raw_host = (request.headers.get("host") or "").strip().lower()
    host_only = raw_host.split(":")[0] if not raw_host.startswith("[") else raw_host.split("]")[0] + "]"
    if not active_token and host_only and host_only not in _LOOPBACK_HOSTNAMES:
        return JSONResponse(status_code=403, content={"detail": "拒绝未知 Host 头访问（防止 DNS 重绑定攻击）"})

    # 2. Cross-Origin CSRF guard on state-mutating requests
    origin = (request.headers.get("origin") or "").strip()
    if origin and origin != "null" and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        o_parsed = urlparse(origin)
        o_netloc = (o_parsed.netloc or "").lower()
        is_local_vite_dev = o_parsed.hostname in ("127.0.0.1", "localhost") and host_only in _LOOPBACK_HOSTNAMES
        if o_netloc and raw_host and o_netloc != raw_host and not is_local_vite_dev:
            return JSONResponse(status_code=403, content={"detail": "拒绝跨源写请求（Origin 校验未通过）"})

    # 3. Optional LAN / Remote API Token authentication
    set_auth_cookie = False
    if active_token and path_str not in _PUBLIC_ASSET_PATHS and not path_str.startswith("/assets/"):
        auth_hdr = (request.headers.get("authorization") or "").strip()
        bearer_tok = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
        hdr_tok = (request.headers.get("x-daytrace-token") or "").strip()
        q_tok = (request.query_params.get("token") or "").strip()
        cookie_tok = (request.cookies.get("dt_token") or "").strip()
        provided = bearer_tok or hdr_tok or q_tok or cookie_tok
        if not provided or not hmac.compare_digest(provided, active_token):
            return JSONResponse(
                status_code=401,
                content={"detail": "需要有效的访问令牌（请通过 ?token=... 或 Authorization: Bearer 访问）"},
            )
        if q_tok and hmac.compare_digest(q_tok, active_token):
            set_auth_cookie = True

    # 4. Demo Mode normalization & full read/write airgap
    is_demo = request.headers.get("x-daytrace-demo") == "1" or request.query_params.get("demo") == "1"
    if is_demo:
        qs_bytes = request.scope.get("query_string") or b""
        if b"demo=1" not in qs_bytes:
            request.scope["query_string"] = (qs_bytes + b"&demo=1") if qs_bytes else b"demo=1"

    if is_demo and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if not any(path_str.endswith(sfx) for sfx in _DEMO_SAFE_POST_SUFFIXES):
            return JSONResponse(
                status_code=403,
                content={"detail": "当前处于交互演示模式，写操作仅在前端沙箱预览，不会改动本地真实数据。"},
            )
    if "/api/sessions/demo_sess_" in path_str and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if not any(path_str.endswith(sfx) for sfx in _DEMO_SAFE_POST_SUFFIXES):
            return JSONResponse(
                status_code=403,
                content={"detail": "演示示例会话为只读预览，不支持写入真实数据库。"},
            )

    # Sandbox `/api/agent/*` GET endpoints in Demo Mode so zero real DB/path metadata can ever leak
    if is_demo and request.method == "GET" and path_str.startswith("/api/agent/"):
        if path_str not in ("/api/agent/handoff-pack", "/api/agent/handoff-bundle.zip", "/api/agent/search"):
            demo_boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
            if path_str.endswith("/refine-context"):
                return JSONResponse({
                    "schema": "daytrace.refine_context.v2",
                    "demo_mode": True,
                    "asr_diagnostics": {"segment_count": 24, "mean_rms_db": -27.8, "quiet_segment_count": 2, "quality_grade": "good"},
                    "sibling_sessions": [],
                    "prior_lectures": [{"id": "demo_sess_mech_02", "title": "第2讲：正交规范基与向量投影"}],
                    "subject_resources": (demo_boot["study_hub"].get("subject_resources") or {}).get("高等工程力学"),
                })
            return JSONResponse({
                "demo_mode": True,
                "app_name": "DayTrace · 昼迹 (Demo)",
                "version": CURRENT_VERSION,
                "sessions": demo_boot["sessions"],
                "study_hub": demo_boot["study_hub"],
                "today_hub": demo_boot["today_hub"],
            })

    resp = await call_next(request)
    if set_auth_cookie:
        resp.set_cookie("dt_token", active_token, httponly=True, samesite="lax")
    return resp


# ---------- Request Schemas ----------
class ImportLocalRequest(BaseModel):
    paths: List[str]
    title: str = ""
    manual_start_time: str = ""
    mode: str = "standard"
    asr_engine: str = "funasr"
    scene_hint: str = "auto"
    analysis_track: str = "general"
    subject_name: str = ""
    subject_template: str = ""
    delete_device_originals: bool = False
    skip_llm: bool = True
    async_mode: bool = False


class SmartRoutePreviewRequest(BaseModel):
    paths: List[str]


class BatchIngestItem(BaseModel):
    path: str
    title: str = ""
    mode: str = "standard"
    asr_engine: str = "qwen3_asr"
    analysis_track: str = "general"
    subject_name: str = ""
    subject_template: str = ""


class BatchIngestRequest(BaseModel):
    items: List[BatchIngestItem]
    delete_device_originals: bool = False
    skip_llm: bool = True


class FocusPatchRequest(BaseModel):
    doing: Optional[str] = None
    next_step: Optional[str] = None
    deadlines: Optional[str] = None
    blocked: Optional[str] = None


class DecisionAppendRequest(BaseModel):
    title: str
    summary: str
    reason: str
    overturn_if: str


class FlexibleBlockToggleRequest(BaseModel):
    week_key: str
    record_date: str
    slot_label: str
    kind: str = "workout"
    title: str = "灵活健身 (2.5h)"
    action: str = "toggle_plan"


class InboxCreateRequest(BaseModel):
    title: str
    bucket: str = "personal_todo"
    note: str = ""
    priority: str = "normal"
    source_session_id: str = ""
    source_seg_id: int = 0
    source_start_ms: int = 0
    source_time_label: str = ""
    source_quote: str = ""
    source_title: str = ""


class InboxPatchRequest(BaseModel):
    status: Optional[str] = None
    bucket: Optional[str] = None
    title: Optional[str] = None
    note: Optional[str] = None
    priority: Optional[str] = None


class InboxArchiveRequest(BaseModel):
    write_flow_log: bool = True


class VoiceCardTriageRequest(BaseModel):
    action: str = "to_inbox"  # 'to_inbox' | 'dismiss'
    bucket: str = "personal_todo"
    selected_date: str = ""
    notice_key: str = ""
    title: str = ""
    source_session_id: str = ""
    source_seg_id: int = 0
    source_start_ms: int = 0
    source_time_label: str = ""
    source_quote: str = ""
    source_title: str = ""


class BatchDismissNoticesRequest(BaseModel):
    notice_keys: List[str] = []
    selected_date: str = ""


class ModToggleRequest(BaseModel):
    mod_id: str
    enabled: bool


class ModPreferencesUpdateRequest(BaseModel):
    today_widgets: Optional[List[Dict[str, Any]]] = None
    theme: Optional[Dict[str, Any]] = None


class WorkoutStepRequest(BaseModel):
    week_key: str
    record_date: str
    delta: int = 1


class PersonProfileUpsertRequest(BaseModel):
    name: str
    prev_name: str = ""
    group: str = ""
    role: str = ""
    org: str = ""
    comm_rule: str = ""
    notes: List[str] = []
    tags: List[str] = []
    color: str = ""
    speaker_id: Optional[str] = None
    is_wearer: Optional[bool] = None
    archived: Optional[bool] = None


class PersonArchiveRequest(BaseModel):
    name: str
    archived: bool
    group: str = ""
    role: str = ""
    comm_rule: str = ""
    notes: List[str] = []
    color: str = ""


class HardwareBookmarkRequest(BaseModel):
    label: str = "重点标记"
    note: str = ""
    wall_time: str = ""
    record_date: str = ""
    device_id: str = "esp32-node"


class HardwareTodoToggleRequest(BaseModel):
    item_id: int
    done: Optional[bool] = None


class PersonTranslateRequest(BaseModel):
    person_name: str
    comm_rule: str = ""
    role_desc: str = ""
    raw_tech_note: str


class MediaPatchRequest(BaseModel):
    offset_ms: Optional[int] = None
    time_label: Optional[str] = None
    caption: Optional[str] = None


class CramSheetRequest(BaseModel):
    subject_name: str


class ReassignRequest(BaseModel):
    target_speaker_id: Optional[str] = None
    new_speaker_name: Optional[str] = None
    new_speaker_role: str = ""
    is_wearer: bool = False
    segment_ids: Optional[List[int]] = None
    cluster_label: Optional[str] = None
    learn_voiceprint: bool = True


class PatchSegmentRequest(BaseModel):
    text: str
    save_term_wrong: str = ""
    save_term_right: str = ""


class SplitSegmentRequest(BaseModel):
    split_char_index: int
    updated_text: str = ""
    speaker_id_a: Optional[str] = None
    speaker_id_b: Optional[str] = None


class AnalyzeRequest(BaseModel):
    scene_override: str = "auto"
    upgrade_to_both: bool = False


class StudyAnalyzeRequest(BaseModel):
    subject_name: str = ""
    subject_template: str = ""
    target_track: Optional[str] = None
    dual_pass: bool = True


class SwitchStudyVersionRequest(BaseModel):
    version_no: int


class VocabUpsertRequest(BaseModel):
    term: str
    phonetic: str = ""
    lang_note: str = ""
    meaning: str = ""
    collocation: str = ""
    context_sentence: str = ""
    subject_name: str = ""
    session_id: str = ""
    record_date: str = ""
    time_label: str = ""
    start_ms: int = 0
    mastery: int = 0


class VocabBatchRequest(BaseModel):
    items: List[VocabUpsertRequest]


class VocabPatchRequest(BaseModel):
    mastery: Optional[int] = None
    meaning: Optional[str] = None
    collocation: Optional[str] = None


class PatchSubjectRequest(BaseModel):
    subject_name: str


class StudyExportRequest(BaseModel):
    subject_name: str = ""
    session_id: str = ""


class PatchSessionRequest(BaseModel):
    title: str


class PatchInsightRequest(BaseModel):
    approved: Optional[int] = None
    title: Optional[str] = None
    body: Optional[str] = None


class CreateInsightRequest(BaseModel):
    category: str = "todo"
    title: str
    body: str
    evidence_quote: str = ""
    wall_time: str = ""


class BatchSegmentsRequest(BaseModel):
    segment_ids: List[int]


class TriggerCreateRequest(BaseModel):
    phrase: str
    tag_type: str
    label: str
    description: str = ""


class HotwordRuleRequest(BaseModel):
    rule_line: str
    note: str = ""


class PromptTemplateRequest(BaseModel):
    key: str
    name: str
    description: str = ""
    instruction: str


class AskMemoryRequest(BaseModel):
    question: str
    scope_session_id: Optional[str] = None


class DailyHtmlExportRequest(BaseModel):
    preset: str = "personal"  # 'personal' | 'external'
    custom_title: str = ""
    included_session_ids: Optional[List[str]] = None
    include_transcript: bool = False
    include_mindmap: bool = True
    include_study: bool = False


class LlmSettingsUpdateRequest(BaseModel):
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-flash"
    protocol: str = "auto"
    api_key: Optional[str] = None
    clear_key: bool = False


class LlmTestRequest(BaseModel):
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-flash"
    protocol: str = "auto"
    api_key: Optional[str] = None


# ---------- Worker Bridge ----------
def _run_gpu_worker(job_payload: Dict[str, Any]) -> Dict[str, Any]:
    eng = CFG["engines"]
    raw_py = (eng.get("funasr_python") or "").strip()
    funasr_py = sys.executable if raw_py in ("", "python", "python3") else raw_py
    worker_script = str(PROJECT_ROOT / "backend" / "worker_asr.py")

    with tempfile.TemporaryDirectory(prefix="dt_job_") as tmp:
        manifest_p = Path(tmp) / "job.json"
        output_p = Path(tmp) / "out.json"
        manifest_p.write_text(json.dumps(job_payload, ensure_ascii=False), encoding="utf-8")

        env = dict(os.environ, PYTHONUTF8="1")
        try:
            proc = subprocess.run(
                [funasr_py, worker_script, "--manifest", str(manifest_p), "--output", str(output_p)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
        except (FileNotFoundError, OSError) as exc:
            raise RuntimeError(f"未找到本地语音 Python 解释器或依赖环境（{_scrub_local_paths(str(exc))}）")
        if proc.returncode != 0 or not output_p.is_file():
            err_tail = _scrub_local_paths((proc.stderr or proc.stdout or "Unknown worker error")[-600:])
            raise RuntimeError(f"本地语音引擎执行失败（请确认已安装 FFmpeg 与 FunASR/PyTorch）:\n{err_tail}")
        return json.loads(output_p.read_text(encoding="utf-8"))


def ingest_audio_files_pipeline(
    source_files: List[Path],
    title: str = "",
    manual_start_time: str = "",
    mode: str = "standard",
    asr_engine: str = "funasr",
    scene_hint: str = "auto",
    analysis_track: str = "general",
    subject_name: str = "",
    subject_template: str = "",
    delete_device_originals: bool = False,
    skip_llm: bool = True,
    gain_boost_db: float = 0.0,
    progress_cb: Optional[Any] = None,
) -> Dict[str, Any]:
    if not source_files:
        raise ValueError("没有可处理的音频文件")

    if progress_cb:
        progress_cb("1/3 正在校验音频时间戳与准备切片目录…", 14)

    session_id = f"sess_{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 1000) % 1000:03d}"
    sess_dir = DATA_DIR / "sessions" / session_id
    raw_dir = sess_dir / "raw"
    clips_dir = sess_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    eng = CFG["engines"]
    staged = stage_and_verify_files(
        source_files,
        raw_dir,
        ffprobe_bin=eng["ffprobe_bin"],
        delete_device_originals=delete_device_originals,
    )

    # Apply manual_start_time override to first file & cascade if specified
    if manual_start_time and re.match(r"^\d{1,2}:\d{2}(?::\d{2})?$", manual_start_time.strip()):
        parts = manual_start_time.strip().split(":")
        hms = f"{int(parts[0]):02d}:{int(parts[1]):02d}:{int(parts[2]) if len(parts) > 2 else 0:02d}"
        cur_dt = dt.datetime.fromisoformat(f"{staged[0]['record_date']}T{hms}")
        for m in staged:
            m["start_iso"] = cur_dt.strftime("%Y-%m-%dT%H:%M:%S")
            m["wall_start"] = cur_dt.strftime("%H:%M:%S")
            end_dt = cur_dt + dt.timedelta(milliseconds=m["duration_ms"])
            m["end_iso"] = end_dt.strftime("%Y-%m-%dT%H:%M:%S")
            m["wall_end"] = end_dt.strftime("%H:%M:%S")
            cur_dt = end_dt

    # Collect hotwords from speaker names + voice triggers + term fixes + CapsWriter phonetic rules
    spk_names = [s["name"] for s in DB.list_speakers()]
    trig_phrases = [t["phrase"] for t in DB.list_triggers()]
    term_rows = DB.list_term_fixes()
    term_map = {r["wrong_term"]: r["right_term"] for r in term_rows}
    hw_rules = [r["rule_line"] for r in DB.list_hotword_rules() if r.get("enabled")]
    combined_hw_rules = list(hw_rules)
    hotwords = " ".join(dict.fromkeys([*spk_names, *trig_phrases, *term_map.values()]))

    # Pre-match semester course schedule so Qwen3-ASR gets immediate subject context during acoustic decoding
    rec_date_pre = staged[0]["record_date"]
    wall_start_pre = staged[0]["wall_start"]
    wall_end_pre = staged[-1]["wall_end"]
    pre_matched_course = match_course_from_schedule(
        rec_date_pre, wall_start_pre, wall_end_pre, CFG.get("context_plugins") or {}
    )
    seed_hotwords = "" if mode == "classroom" else hotwords
    seed_parts = [p for p in [title.strip(), pre_matched_course, seed_hotwords] if p]

    worker_job = {
        "task": "transcribe_and_embed",
        "mode": mode,
        "asr_engine": asr_engine,
        "sv_model": (CFG.get("voiceprint") or {}).get("sv_model", "auto"),
        "funasr_cache_dir": eng["funasr_cache_dir"],
        "qwen3_asr_python": eng.get("qwen3_asr_python", ""),
        "qwen3_asr_model_dir": eng.get("qwen3_asr_model_dir", ""),
        "qwen3_aligner_model_dir": eng.get("qwen3_aligner_model_dir", ""),
        "glm_asr_model_dir": eng.get("glm_asr_model_dir", ""),
        "firered_python": eng.get("firered_python", ""),
        "firered_repo_dir": eng.get("firered_repo_dir", ""),
        "torchaudio_cache_dir": eng.get("torchaudio_cache_dir", ""),
        "ffmpeg_bin": eng["ffmpeg_bin"],
        "device": eng.get("device", "cuda:0"),
        "clips_dir": str(clips_dir),
        "hotwords": hotwords,
        "seed_context": " | ".join(seed_parts)[:260],
        "llm": CFG.get("llm") or {},
        "term_fixes": term_map,
        "hotword_rules": combined_hw_rules,
        "enrolled_profiles": DB.get_speaker_profiles_with_vectors(sv_model="eres2netv2"),
        "gain_boost_db": float(gain_boost_db or 0.0),
        "files": staged,
    }
    if progress_cb:
        progress_cb("2/3 正在运行本地 GPU 语音识别与 192 维声纹分轨…", 35)
    worker_out = _run_gpu_worker(worker_job)

    if progress_cb:
        progress_cb("正在匹配长期声纹库并写入句级索引…", 68)
    # Match embeddings against long-term voiceprint bank & cluster unknowns
    assigned_segs = assign_session_speakers(
        worker_out.get("segments") or [],
        DB,
        CFG.get("voiceprint") or {},
        classroom_mode=(mode == "classroom"),
    )

    rec_date = staged[0]["record_date"]
    wall_start = staged[0]["wall_start"]
    wall_end = staged[-1]["wall_end"]
    final_title = title.strip() or f"{rec_date} 随身录音 ({wall_start[:5]}–{wall_end[:5]})"
    ts = now_iso()
    discovered_domain_ctx = (worker_out.get("domain_context") or "").strip()
    norm_track = analysis_track if analysis_track in ("general", "study", "both") else "general"

    with DB.connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, record_date, start_wall_time, end_wall_time, duration_ms, "
            "speech_duration_ms, mode, asr_engine, scene_hint, analysis_track, subject_name, matched_course, domain_context, source_files_json, full_audio_rel_path, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?, ?)",
            (
                session_id,
                final_title,
                rec_date,
                wall_start,
                wall_end,
                int(worker_out.get("total_duration_ms") or 0),
                int(worker_out.get("speech_duration_ms") or 0),
                mode,
                asr_engine,
                scene_hint,
                norm_track,
                subject_name.strip(),
                pre_matched_course,
                discovered_domain_ctx,
                json.dumps(staged, ensure_ascii=False),
                worker_out.get("full_audio_rel_path") or "",
                ts,
                ts,
            ),
        )
        for seg in assigned_segs:
            conn.execute(
                "INSERT INTO segments (session_id, seq_idx, start_ms, end_ms, wall_start, wall_end, text, raw_asr_text, "
                "speaker_id, speaker_name, cluster_label, confidence, match_state, suggested_speaker_id, "
                "suggested_speaker_name, rms_db, clip_rel_path, embedding_json, sv_model, voice_tag, emotion_tag, is_overlap_separated, is_manual_verified) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, 0)",
                (
                    session_id,
                    seg["seq_idx"],
                    seg["start_ms"],
                    seg["end_ms"],
                    seg["wall_start"],
                    seg["wall_end"],
                    seg["text"],
                    seg["text"],
                    seg.get("speaker_id"),
                    seg.get("speaker_name") or "未分轨",
                    seg.get("cluster_label") or "",
                    float(seg.get("confidence") or 0.0),
                    seg.get("match_state") or "unknown",
                    seg.get("suggested_speaker_id") or "",
                    seg.get("suggested_speaker_name") or "",
                    float(seg.get("rms_db") or -30.0),
                    seg.get("clip_rel_path") or "",
                    json.dumps(seg.get("embedding") or []),
                    seg.get("sv_model") or worker_out.get("sv_model") or "eres2netv2",
                    seg.get("emotion_tag") or "",
                    int(seg.get("is_overlap_separated") or 0),
                ),
            )
        conn.execute("DELETE FROM daily_reports WHERE record_date = ?", (rec_date,))

    # Remove staged raw uncompressed copies to save disk space (compact Opus clips are already stored!)
    shutil.rmtree(raw_dir, ignore_errors=True)

    # Stage 3: Default External Agent Takeover (`skip_llm=True`) vs optional built-in LLM postprocessing
    apply_voice_triggers(DB, session_id)
    if skip_llm:
        if norm_track in ("study", "both"):
            init_pending_agent_study_notes(
                DB,
                session_id,
                CFG,
                subject_override=subject_name.strip(),
                template_override=subject_template.strip(),
            )
        if norm_track in ("general", "both"):
            init_pending_agent_general_notes(DB, session_id)
        if progress_cb:
            progress_cb("3/3 已完成本地 GPU 转写与声纹分轨（默认交由外部 Agent 精修双产出）", 96)
    else:
        if asr_engine in ("qwen3_asr", "glm_asr") or mode == "classroom" or norm_track in ("study", "both"):
            run_llm_asr_rescoring(DB, session_id, CFG, force=True)
            apply_voice_triggers(DB, session_id)
        if norm_track in ("general", "both"):
            if progress_cb:
                progress_cb("3/3 正在提炼通用智能纪要与待办卡片…", 80)
            run_session_postprocess(DB, session_id, CFG, scene_override=scene_hint)
        if norm_track in ("study", "both"):
            if progress_cb:
                progress_cb("3/3 正在双路并行提炼专门学习讲义…", 86)
            run_session_study_postprocess(
                DB,
                session_id,
                CFG,
                subject_override=subject_name.strip(),
                template_override=subject_template.strip(),
                target_track=norm_track,
            )
    detail = DB.get_session_detail(session_id)
    assert detail is not None
    return detail


import re  # noqa: E402


# ---------- HTTP Endpoints ----------
@app.get("/api/health")
def api_health() -> Dict[str, Any]:
    return {"ok": True, "app": "DayTrace", "version": CURRENT_VERSION}


@app.get("/", response_class=HTMLResponse)
def index_page() -> HTMLResponse:
    idx_file = FRONTEND_DIST / "index.html"
    if not idx_file.is_file():
        return HTMLResponse(
            "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>DayTrace · 前端待构建</title></head>"
            "<body style='font-family:system-ui,sans-serif;max-width:560px;margin:80px auto;padding:0 20px;line-height:1.6'>"
            "<h2>DayTrace 后端已就绪，尚未构建前端静态资源</h2>"
            "<p>请在项目根目录执行以下命令完成前端构建后刷新本页：</p>"
            "<pre style='background:#f4f4f5;padding:14px;border-radius:10px'>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</pre>"
            "</body></html>"
        )
    # Ensure /assets mount is active even if built after startup
    if not any(getattr(r, "name", "") == "assets" for r in app.routes) and (FRONTEND_DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")
    return HTMLResponse(idx_file.read_text(encoding="utf-8"))


@app.get("/api/bootstrap")
def api_bootstrap(demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        demo_boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
        demo_boot["mods_state"] = build_public_mods_payload(CFG, demo_mode=True)
        return demo_boot

    eng = CFG["engines"]
    ctx = CFG.get("context_plugins") or {}
    cache_root = Path(eng["funasr_cache_dir"])
    sense_dir = cache_root / "SenseVoiceSmall"
    eres_dir = cache_root / "speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common"
    has_qwen3 = bool(
        eng.get("qwen3_asr_python")
        and Path(eng["qwen3_asr_python"]).is_file()
        and eng.get("qwen3_asr_model_dir")
        and Path(eng["qwen3_asr_model_dir"]).is_dir()
    )
    has_glm_asr = bool(eng.get("glm_asr_model_dir") and Path(eng["glm_asr_model_dir"]).is_dir())
    return {
        "app_name": CFG.get("app_name", "DayTrace · 昼迹"),
        "app_version": CURRENT_VERSION,
        "demo_mode": False,
        "mods_state": build_public_mods_payload(CFG, demo_mode=False),
        "speakers": DB.list_speakers(),
        "triggers": DB.list_triggers(),
        "hotword_rules": DB.list_hotword_rules(),
        "prompt_templates": get_effective_prompt_templates(DB, CFG, demo_mode=False),
        "term_fixes": DB.list_term_fixes(),
        "sessions": DB.list_sessions(),
        "days": list_recorded_days(DB, include_study=False),
        "days_with_study": list_recorded_days(DB, include_study=True),
        "study_hub": build_study_hub_overview(DB),
        "vocab_items": DB.list_vocab_items(),
        "today_hub": build_today_hub_payload(DB, ctx, full_cfg=CFG),
        "active_tasks": TASKS.list_tasks(),
        "inbox_watch_dir": str(INBOX_WATCH_DIR),
        "has_qwen3_asr": has_qwen3,
        "has_qwen3_aligner": bool(
            eng.get("qwen3_aligner_model_dir") and Path(eng["qwen3_aligner_model_dir"]).is_dir()
        ),
        "has_glm_asr": has_glm_asr,
        "has_sensevoice": sense_dir.is_dir(),
        "has_eres2netv2": eres_dir.is_dir(),
        "active_sv_model": "eres2netv2" if eres_dir.is_dir() else "campplus",
        "has_firered": bool(eng.get("firered_python") and Path(eng["firered_python"]).is_file()),
        "has_llm_key": bool((CFG.get("llm") or {}).get("api_key")),
        "llm_model": (CFG.get("llm") or {}).get("model") or "deepseek-flash",
        "has_schedule": bool(ctx.get("schedule_json_path") and Path(ctx["schedule_json_path"]).is_file()),
        "has_warehouse": bool(ctx.get("warehouse_sqlite_path") and Path(ctx["warehouse_sqlite_path"]).is_file()),
    }


LLM_PRESETS = [
    {
        "id": "deepseek",
        "group": "domestic",
        "label": "DeepSeek 官方 (推荐)",
        "base_url": "https://api.deepseek.com",
        "protocol": "openai_chat",
        "models": [
            {"value": "deepseek-flash", "label": "deepseek-flash（V4.1 Flash · 1M 上下文极速主力）"},
            {"value": "deepseek-v4-pro", "label": "deepseek-v4-pro（V4 Pro · 深度推理与理工复杂推导）"},
        ],
    },
    {
        "id": "qwen",
        "group": "domestic",
        "label": "阿里云百炼 · 通义千问",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "protocol": "openai_chat",
        "models": [
            {"value": "qwen3.8-flash", "label": "qwen3.8-flash（高性价比极速交互）"},
            {"value": "qwen3.7-plus", "label": "qwen3.7-plus（均衡通用主力）"},
            {"value": "qwen4-max", "label": "qwen4-max（第四代旗舰复杂推理）"},
        ],
    },
    {
        "id": "doubao",
        "group": "domestic",
        "label": "火山方舟 · 豆包",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "protocol": "openai_chat",
        "models": [
            {"value": "Doubao-2.1-Pro", "label": "Doubao-2.1-Pro（百万上下文旗舰，或填 ep- 接入点）"},
            {"value": "Doubao-2.1-Lite", "label": "Doubao-2.1-Lite（低时延轻量版）"},
        ],
    },
    {
        "id": "glm",
        "group": "domestic",
        "label": "智谱开放平台 · GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "protocol": "openai_chat",
        "models": [
            {"value": "glm-5.4", "label": "glm-5.4（1M 上下文旗舰）"},
            {"value": "glm-5.3", "label": "glm-5.3（通用主力对话）"},
        ],
    },
    {
        "id": "kimi",
        "group": "domestic",
        "label": "月之暗面 · Kimi",
        "base_url": "https://api.moonshot.cn/v1",
        "protocol": "openai_chat",
        "models": [
            {"value": "kimi-k3.1-pro-highspeed", "label": "kimi-k3.1-pro-highspeed（1M 高速版）"},
            {"value": "kimi-k3.1-pro", "label": "kimi-k3.1-pro（旗舰全能版）"},
            {"value": "kimi-k3", "label": "kimi-k3（标准基座）"},
        ],
    },
    {
        "id": "minimax",
        "group": "domestic",
        "label": "MiniMax 开放平台",
        "base_url": "https://api.minimaxi.com/v1",
        "protocol": "openai_chat",
        "models": [
            {"value": "MiniMax-M3", "label": "MiniMax-M3（新一代文本主力）"},
            {"value": "MiniMax-M2.5", "label": "MiniMax-M2.5（高性价比快速版）"},
        ],
    },
    {
        "id": "hunyuan",
        "group": "domestic",
        "label": "腾讯混元",
        "base_url": "https://api.hunyuan.cloud.tencent.com/v1",
        "protocol": "openai_chat",
        "models": [
            {"value": "hunyuan-turbos-latest", "label": "hunyuan-turbos-latest（快思考主力）"},
            {"value": "hunyuan-t1-latest", "label": "hunyuan-t1-latest（深度推理）"},
        ],
    },
    {
        "id": "siliconflow",
        "group": "domestic",
        "label": "硅基流动 SiliconFlow",
        "base_url": "https://api.siliconflow.cn/v1",
        "protocol": "openai_chat",
        "models": [
            {"value": "deepseek-ai/DeepSeek-V4.1-Flash", "label": "deepseek-ai/DeepSeek-V4.1-Flash"},
            {"value": "Qwen/Qwen3.8-Flash", "label": "Qwen/Qwen3.8-Flash"},
        ],
    },
    {
        "id": "claude",
        "group": "global",
        "label": "Anthropic Claude",
        "base_url": "https://api.anthropic.com",
        "protocol": "anthropic_messages",
        "models": [
            {"value": "claude-sonnet-5-5", "label": "claude-sonnet-5-5（均衡主力 · 原生 Messages 协议）"},
            {"value": "claude-haiku-5-5", "label": "claude-haiku-5-5（低时延极速提炼）"},
            {"value": "claude-opus-5-5", "label": "claude-opus-5-5（重度长程分析）"},
            {"value": "claude-fable-5-2", "label": "claude-fable-5-2（1M 深度推理）"},
        ],
    },
    {
        "id": "openai",
        "group": "global",
        "label": "OpenAI GPT",
        "base_url": "https://api.openai.com/v1",
        "protocol": "openai_responses",
        "models": [
            {"value": "gpt-6.2-sol", "label": "gpt-6.2-sol（均衡主力 · 原生 Responses 协议）"},
            {"value": "gpt-6-luna", "label": "gpt-6-luna（高速低成本版）"},
            {"value": "gpt-6.2-astra", "label": "gpt-6.2-astra（深度推理旗舰）"},
        ],
    },
    {
        "id": "custom",
        "group": "global",
        "label": "自定义 / 聚合中转接口",
        "base_url": "",
        "protocol": "auto",
        "models": [],
    },
]


def _detect_provider_id(base_url: str) -> str:
    b = (base_url or "").lower()
    if "api.deepseek.com" in b:
        return "deepseek"
    if "dashscope.aliyuncs.com" in b:
        return "qwen"
    if "volces.com" in b:
        return "doubao"
    if "bigmodel.cn" in b:
        return "glm"
    if "moonshot.cn" in b:
        return "kimi"
    if "minimaxi.com" in b or "minimax.io" in b:
        return "minimax"
    if "hunyuan.cloud.tencent.com" in b:
        return "hunyuan"
    if "siliconflow" in b:
        return "siliconflow"
    if "api.anthropic.com" in b or b.endswith("/anthropic"):
        return "claude"
    if "api.openai.com" in b:
        return "openai"
    return "custom"


def _build_llm_settings_payload() -> Dict[str, Any]:
    llm = CFG.get("llm") or {}
    key = (llm.get("api_key") or "").strip()
    base_url = normalize_llm_base_url(llm.get("base_url") or "https://api.deepseek.com")
    model = (llm.get("model") or "deepseek-flash").strip()
    protocol = (llm.get("protocol") or "auto").strip()
    return {
        "has_key": bool(key),
        "key_masked": mask_api_key(key),
        "key_source": llm.get("key_source") or ("local_config" if key else "none"),
        "base_url": base_url,
        "model": model,
        "protocol": protocol,
        "provider_id": _detect_provider_id(base_url),
        "presets": LLM_PRESETS,
    }


@app.get("/api/settings/llm")
def api_get_llm_settings(demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        return {
            "has_key": True,
            "key_masked": "sk-demo••••••••8899",
            "key_source": "demo_mode",
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-chat",
            "protocol": "auto",
            "provider_id": "deepseek",
            "presets": LLM_PRESETS,
        }
    return _build_llm_settings_payload()


@app.put("/api/settings/llm")
def api_update_llm_settings(req: LlmSettingsUpdateRequest) -> Dict[str, Any]:
    try:
        validate_llm_endpoint_safety(req.base_url, allow_loopback=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    new_cfg = save_llm_config(
        base_url=req.base_url,
        model=req.model,
        protocol=req.protocol,
        api_key=req.api_key,
        clear_key=req.clear_key,
    )
    CFG.setdefault("llm", {}).clear()
    CFG["llm"].update(new_cfg.get("llm") or {})
    return _build_llm_settings_payload()


@app.post("/api/settings/llm/test")
def api_test_llm_settings(req: LlmTestRequest) -> Dict[str, Any]:
    from urllib.parse import urlparse

    saved_llm = CFG.get("llm") or {}
    saved_base = normalize_llm_base_url(saved_llm.get("base_url") or "https://api.deepseek.com")
    req_base = normalize_llm_base_url(req.base_url or "https://api.deepseek.com")
    saved_host = (urlparse(saved_base).hostname or "").lower()
    req_host = (urlparse(req_base).hostname or "").lower()

    explicit_key = (req.api_key or "").strip()
    if explicit_key:
        active_key = explicit_key
    elif req_host and req_host == saved_host:
        active_key = (saved_llm.get("api_key") or "").strip()
    else:
        raise HTTPException(status_code=400, detail="更换接口域名时请重新输入对应的 API Key（防止已保存密钥跨域名发送）")

    try:
        return test_llm_connection({
            "api_key": active_key,
            "base_url": req_base,
            "model": req.model,
            "protocol": req.protocol,
            "allow_loopback": bool(req_host == saved_host and saved_host in ("127.0.0.1", "localhost")),
        })
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"连通性测试异常：{_scrub_local_paths(str(exc))}")


@app.post("/api/undo/{token}")
def api_execute_undo(token: str) -> Dict[str, Any]:
    try:
        res = UNDO.restore(token, _resequence_and_invalidate_session, apply_voice_triggers)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    sid = res.get("touched_session_id")
    return {
        "ok": True,
        "kind": res["kind"],
        "touched_session_id": sid,
        "session": DB.get_session_detail(sid) if sid else None,
        "speakers": DB.list_speakers(),
        "hotword_rules": DB.list_hotword_rules(),
        "triggers": DB.list_triggers(),
        "vocab_items": DB.list_vocab_items(),
        "sessions": DB.list_sessions(),
        "days": list_recorded_days(DB, include_study=False),
        "days_with_study": list_recorded_days(DB, include_study=True),
        "study_hub": build_study_hub_overview(DB),
        "today_hub": build_today_hub_payload(DB, CFG.get("context_plugins") or {}, full_cfg=CFG),
    }


@app.get("/api/tasks")
def api_list_tasks(demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        return {"tasks": []}
    return {"tasks": TASKS.list_tasks()}


@app.delete("/api/tasks/{task_id}")
def api_dismiss_task(task_id: str) -> Dict[str, Any]:
    return {"tasks": TASKS.dismiss_task(task_id)}


@app.get("/api/devices/scan")
def api_scan_devices(demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        return {"devices": []}
    ffprobe_bin = CFG["engines"]["ffprobe_bin"]
    devices = scan_removable_recorders(ffprobe_bin)
    for dev in devices:
        sample_paths = [f["path"] for f in (dev.get("files") or [])[:25] if f.get("path")]
        if sample_paths:
            dev["routed_files"] = preview_and_route_audio_files(
                sample_paths, ffprobe_bin, DB, CFG.get("context_plugins") or {}
            )
    return {"devices": devices}


@app.post("/api/devices/preview-route")
def api_preview_route_audio(req: SmartRoutePreviewRequest) -> Dict[str, Any]:
    routed = preview_and_route_audio_files(
        req.paths,
        CFG["engines"]["ffprobe_bin"],
        DB,
        CFG.get("context_plugins") or {},
    )
    return {"items": routed}


@app.post("/api/tasks/ingest-batch")
def api_enqueue_batch_ingest(req: BatchIngestRequest) -> Dict[str, Any]:
    if not req.items:
        raise HTTPException(status_code=400, detail="没有待入队的音频文件")
    created_jobs: List[Dict[str, Any]] = []
    for it in req.items:
        p = Path(it.path.strip().strip('"'))
        if not p.is_file():
            continue
        job_title = it.title.strip() or p.stem

        def _make_runner(fp: Path, item: BatchIngestItem):
            def _run(report_cb):
                sess = ingest_audio_files_pipeline(
                    [fp],
                    title=item.title,
                    mode=item.mode,
                    asr_engine=item.asr_engine,
                    analysis_track=item.analysis_track,
                    subject_name=item.subject_name,
                    subject_template=item.subject_template,
                    delete_device_originals=req.delete_device_originals,
                    skip_llm=req.skip_llm,
                    progress_cb=report_cb,
                )
                return {"session_id": sess["id"], "title": sess["title"]}

            return _run

        job = TASKS.submit(
            kind="ingest_audio",
            title=job_title,
            runner=_make_runner(p, it),
            meta={"analysis_track": it.analysis_track, "subject_name": it.subject_name},
        )
        created_jobs.append(job)
    return {"queued_count": len(created_jobs), "tasks": TASKS.list_tasks()}


@app.post("/api/sessions/upload")
async def api_upload_session(
    files: List[UploadFile] = File(...),
    title: str = Form(""),
    manual_start_time: str = Form(""),
    mode: str = Form("standard"),
    asr_engine: str = Form("funasr"),
    scene_hint: str = Form("auto"),
    analysis_track: str = Form("general"),
    subject_name: str = Form(""),
    subject_template: str = Form(""),
    skip_llm: bool = Form(True),
    async_mode: bool = Form(False),
) -> Dict[str, Any]:
    if async_mode:
        stage_tmp = Path(tempfile.mkdtemp(prefix="dt_async_up_"))
        saved_paths: List[Path] = []
        for uf in files:
            safe_name = Path(uf.filename or "audio.wav").name
            dst = stage_tmp / safe_name
            dst.write_bytes(await uf.read())
            saved_paths.append(dst)
        job_label = title.strip() or (saved_paths[0].stem if saved_paths else "上传音频")

        def _runner(report_cb):
            try:
                sess = ingest_audio_files_pipeline(
                    saved_paths,
                    title=title,
                    manual_start_time=manual_start_time,
                    mode=mode,
                    asr_engine=asr_engine,
                    scene_hint=scene_hint,
                    analysis_track=analysis_track,
                    subject_name=subject_name,
                    subject_template=subject_template,
                    delete_device_originals=False,
                    skip_llm=skip_llm,
                    progress_cb=report_cb,
                )
                return {"session_id": sess["id"], "title": sess["title"]}
            finally:
                shutil.rmtree(stage_tmp, ignore_errors=True)

        job = TASKS.submit(
            kind="ingest_audio",
            title=job_label,
            runner=_runner,
            meta={"analysis_track": analysis_track, "subject_name": subject_name},
        )
        return {"queued": True, "job": job, "tasks": TASKS.list_tasks()}

    with tempfile.TemporaryDirectory(prefix="dt_upload_") as tmp:
        saved_paths = []
        for uf in files:
            safe_name = Path(uf.filename or "audio.wav").name
            dst = Path(tmp) / safe_name
            dst.write_bytes(await uf.read())
            saved_paths.append(dst)
        try:
            session = ingest_audio_files_pipeline(
                saved_paths,
                title=title,
                manual_start_time=manual_start_time,
                mode=mode,
                asr_engine=asr_engine,
                scene_hint=scene_hint,
                analysis_track=analysis_track,
                subject_name=subject_name,
                subject_template=subject_template,
                delete_device_originals=False,
                skip_llm=skip_llm,
            )
            return {"session": session}
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/sessions/import-local")
def api_import_local(req: ImportLocalRequest) -> Dict[str, Any]:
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

    if req.async_mode:
        job_label = req.title.strip() or collected[0].stem

        def _runner(report_cb):
            sess = ingest_audio_files_pipeline(
                collected,
                title=req.title,
                manual_start_time=req.manual_start_time,
                mode=req.mode,
                asr_engine=req.asr_engine,
                scene_hint=req.scene_hint,
                analysis_track=req.analysis_track,
                subject_name=req.subject_name,
                subject_template=req.subject_template,
                delete_device_originals=req.delete_device_originals,
                skip_llm=req.skip_llm,
                progress_cb=report_cb,
            )
            return {"session_id": sess["id"], "title": sess["title"]}

        job = TASKS.submit(
            kind="ingest_audio",
            title=job_label,
            runner=_runner,
            meta={"analysis_track": req.analysis_track, "subject_name": req.subject_name},
        )
        return {"queued": True, "job": job, "tasks": TASKS.list_tasks()}

    try:
        session = ingest_audio_files_pipeline(
            collected,
            title=req.title,
            manual_start_time=req.manual_start_time,
            mode=req.mode,
            asr_engine=req.asr_engine,
            scene_hint=req.scene_hint,
            analysis_track=req.analysis_track,
            subject_name=req.subject_name,
            subject_template=req.subject_template,
            delete_device_originals=req.delete_device_originals,
            skip_llm=req.skip_llm,
        )
        return {"session": session}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/sessions/{session_id}")
def api_get_session(session_id: str, demo: int = 0) -> Dict[str, Any]:
    if demo == 1 or session_id.startswith("demo_sess_"):
        return {"session": get_demo_session_detail(session_id)}
    detail = DB.get_session_detail(session_id)
    if not detail:
        raise HTTPException(status_code=404, detail="找不到该录音批次")
    return {"session": detail}


@app.delete("/api/sessions/{session_id}")
def api_delete_session(session_id: str) -> Dict[str, Any]:
    sess_dir = _safe_session_dir(session_id)
    with DB.connect() as conn:
        row = conn.execute("SELECT record_date FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="找不到该录音批次")
    undo_token = UNDO.snapshot_and_move_session(session_id)
    with DB.connect() as conn:
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        conn.execute("DELETE FROM daily_reports WHERE record_date IN (?, ?)", (row["record_date"], f"{row['record_date']}::study"))
    shutil.rmtree(sess_dir, ignore_errors=True)
    return {"ok": True, "undo_token": undo_token}


@app.patch("/api/sessions/{session_id}")
def api_patch_session(session_id: str, req: PatchSessionRequest) -> Dict[str, Any]:
    new_title = req.title.strip()
    if not new_title:
        raise HTTPException(status_code=400, detail="标题不能为空")
    with DB.connect() as conn:
        row = conn.execute("SELECT record_date FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该批次")
        conn.execute("UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?", (new_title, now_iso(), session_id))
        conn.execute("DELETE FROM daily_reports WHERE record_date IN (?, ?)", (row["record_date"], f"{row['record_date']}::study"))
    return {"session": DB.get_session_detail(session_id), "sessions": DB.list_sessions()}


@app.get("/api/sessions/{session_id}/audio")
def api_get_session_full_audio(session_id: str) -> Response:
    """Serve continuous full-session Opus audio (supports HTTP Range seeking across 80+ min lectures)."""
    if session_id.startswith("demo_sess_"):
        return _silent_wav_response()
    sess_dir = _safe_session_dir(session_id)
    full_ogg = sess_dir / "audio_full.ogg"
    if not full_ogg.is_file():
        # Lazily stitch legacy clip-only demo sessions once
        clips_dir = sess_dir / "clips"
        clips = sorted(clips_dir.glob("seg_*.ogg")) if clips_dir.is_dir() else []
        if not clips:
            raise HTTPException(status_code=404, detail="找不到完整音轨文件")
        concat_txt = sess_dir / "_concat_tmp.txt"
        try:
            concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in clips), encoding="utf-8")
            subprocess.run(
                [CFG["engines"]["ffmpeg_bin"], "-hide_banner", "-loglevel", "error", "-y",
                 "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(full_ogg)],
                capture_output=True,
            )
        except (FileNotFoundError, OSError):
            pass
        finally:
            concat_txt.unlink(missing_ok=True)
    if not full_ogg.is_file():
        raise HTTPException(status_code=404, detail="找不到完整音轨文件")
    return FileResponse(str(full_ogg), media_type="audio/ogg")


@app.get("/api/segments/{segment_id}/audio")
def api_get_segment_audio(segment_id: int, demo: int = 0) -> Response:
    """Serve exact single-utterance audio by primary-key `segment_id` (slices on-demand from audio_full.ogg if needed)."""
    if demo == 1 or segment_id < 0:
        return _silent_wav_response()
    with DB.connect() as conn:
        row = conn.execute(
            "SELECT id, session_id, start_ms, end_ms, clip_rel_path FROM segments WHERE id = ?",
            (segment_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="找不到该语句音频")

    sess_dir = _safe_session_dir(row["session_id"])
    if row["clip_rel_path"]:
        existing = (sess_dir / row["clip_rel_path"]).resolve()
        if existing.is_relative_to(sess_dir) and existing.is_file():
            return FileResponse(str(existing), media_type="audio/ogg")

    cached_slice = sess_dir / "clips" / f"seg_id_{segment_id}.ogg"
    if cached_slice.is_file():
        return FileResponse(str(cached_slice), media_type="audio/ogg")

    full_ogg = sess_dir / "audio_full.ogg"
    if full_ogg.is_file():
        cached_slice.parent.mkdir(parents=True, exist_ok=True)
        st_s = max(int(row["start_ms"]) / 1000.0, 0.0)
        dur_s = max((int(row["end_ms"]) - int(row["start_ms"])) / 1000.0, 0.35)
        try:
            subprocess.run(
                [
                    CFG["engines"]["ffmpeg_bin"], "-hide_banner", "-loglevel", "error", "-y",
                    "-ss", f"{st_s:.3f}", "-t", f"{dur_s:.3f}", "-i", str(full_ogg),
                    "-c:a", "libopus", "-b:a", "24k", str(cached_slice),
                ],
                capture_output=True,
            )
        except (FileNotFoundError, OSError):
            pass
        if cached_slice.is_file():
            return FileResponse(str(cached_slice), media_type="audio/ogg")

    raise HTTPException(status_code=404, detail="找不到原声切片")


def _resequence_and_invalidate_session(conn: Any, session_id: str) -> None:
    """Keep `seq_idx` strictly monotonic (1..N) after split/merge/delete and clear cached waveform JSON."""
    ids = [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM segments WHERE session_id = ? ORDER BY start_ms ASC, id ASC",
            (session_id,),
        ).fetchall()
    ]
    if ids:
        conn.executemany(
            "UPDATE segments SET seq_idx = ? WHERE id = ?",
            [(idx + 1, seg_id) for idx, seg_id in enumerate(ids)],
        )
    sess_dir = DATA_DIR / "sessions" / session_id
    for wf_cache in sess_dir.glob("waveform_*.json"):
        wf_cache.unlink(missing_ok=True)


@app.get("/api/clips/{session_id}/{filename}")
def api_get_clip(session_id: str, filename: str) -> Response:
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="非法的切片文件名")
    if session_id.startswith("demo_sess_"):
        return _silent_wav_response()
    safe_name = Path(filename).name
    sess_dir = _safe_session_dir(session_id)
    clip_path = sess_dir / "clips" / safe_name
    if clip_path.is_file():
        return FileResponse(str(clip_path), media_type="audio/ogg")
    # On-demand slice from `audio_full.ogg` for long lectures if a single clip URL is requested
    m = re.match(r"^seg_(\d+)\.ogg$", safe_name)
    full_ogg = sess_dir / "audio_full.ogg"
    if m and full_ogg.is_file():
        seq_idx = int(m.group(1))
        with DB.connect() as conn:
            row = conn.execute(
                "SELECT start_ms, end_ms FROM segments WHERE session_id=? AND seq_idx=?",
                (session_id, seq_idx),
            ).fetchone()
        if row:
            clip_path.parent.mkdir(parents=True, exist_ok=True)
            st_s = max(int(row["start_ms"]) / 1000.0, 0.0)
            dur_s = max((int(row["end_ms"]) - int(row["start_ms"])) / 1000.0, 0.35)
            try:
                subprocess.run(
                    [CFG["engines"]["ffmpeg_bin"], "-hide_banner", "-loglevel", "error", "-y",
                     "-ss", f"{st_s:.3f}", "-t", f"{dur_s:.3f}", "-i", str(full_ogg),
                     "-c:a", "libopus", "-b:a", "24k", str(clip_path)],
                    capture_output=True,
                )
            except (FileNotFoundError, OSError):
                pass
            if clip_path.is_file():
                return FileResponse(str(clip_path), media_type="audio/ogg")
    raise HTTPException(status_code=404, detail="找不到原声切片")


@app.get("/api/sessions/{session_id}/waveform")
def api_get_session_waveform(session_id: str, bins: int = Query(default=200, ge=16, le=2000), demo: int = 0) -> Dict[str, Any]:
    """Extract real PCM amplitude waveform envelope mapped across the session timeline."""
    if demo == 1 or session_id.startswith("demo_sess_"):
        detail = get_demo_session_detail(session_id)
        segs = detail.get("segments") or []
        first_seg = segs[0] if segs else {"id": -101, "speaker_id": "spk_demo_2", "speaker_name": "授课讲师", "wall_start": "10:25:00"}
        dur_ms = int(detail.get("duration_ms") or 5120000)
        return {
            "total_ms": dur_ms,
            "bars": [{"idx": i, "ms": int((i / bins) * dur_ms), "peak": round(0.25 + 0.55 * ((i * 7) % 11) / 10.0, 3), "seg_id": first_seg["id"], "speaker_id": first_seg["speaker_id"], "speaker_name": first_seg["speaker_name"], "wall_start": first_seg["wall_start"], "voice_tag": ""} for i in range(bins)],
        }
    import numpy as np

    sess = DB.get_session_detail(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="找不到该批次")

    sess_dir = _safe_session_dir(session_id)
    cache_file = sess_dir / f"waveform_{bins}.json"
    if cache_file.is_file():
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    segments = sess.get("segments") or []

    total_ms = max(
        int(sess.get("duration_ms") or 0),
        max((int(s["end_ms"]) for s in segments), default=1000),
        1000,
    )
    ffmpeg_bin = CFG["engines"]["ffmpeg_bin"]

    # Fast path for sessions with `audio_full.ogg`: decode entire waveform in ONE single ffmpeg call (<0.2s)!
    full_ogg = sess_dir / "audio_full.ogg"
    peaks = np.full(bins, 0.04, dtype=np.float32)
    seg_owners: List[Optional[Dict[str, Any]]] = [None] * bins

    if full_ogg.is_file():
        decoded_ok = False
        try:
            proc = subprocess.run(
                [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-i", str(full_ogg),
                 "-f", "s16le", "-ac", "1", "-ar", "1000", "pipe:1"],
                capture_output=True,
            )
            if proc.returncode == 0 and len(proc.stdout) >= 4:
                pcm = np.abs(np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32)) / 32768.0
                chunks = np.array_split(pcm, bins)
                peaks = np.array([float(np.percentile(c, 92)) if c.size else 0.04 for c in chunks], dtype=np.float32)
                decoded_ok = True
        except (FileNotFoundError, OSError):
            decoded_ok = False
        for seg in segments:
            st_ms = int(seg["start_ms"])
            en_ms = max(int(seg["end_ms"]), st_ms + 200)
            b_start = max(0, min(int((st_ms / total_ms) * bins), bins - 1))
            b_end = max(b_start + 1, min(int(round((en_ms / total_ms) * bins)), bins))
            owner_info = {
                "seg_id": seg["id"],
                "speaker_id": seg.get("speaker_id"),
                "speaker_name": seg.get("speaker_name") or "未分轨",
                "wall_start": seg.get("wall_start") or "",
                "voice_tag": seg.get("voice_tag") or "",
            }
            amp_fb = min(max((float(seg.get("rms_db") or -26.0) + 45.0) / 35.0, 0.12), 0.95)
            for b_idx in range(b_start, b_end):
                seg_owners[b_idx] = owner_info
                if not decoded_ok:
                    peaks[b_idx] = max(float(peaks[b_idx]), amp_fb)
    else:
        for seg in segments:
            st_ms = int(seg["start_ms"])
            en_ms = max(int(seg["end_ms"]), st_ms + 200)
            b_start = max(0, min(int((st_ms / total_ms) * bins), bins - 1))
            b_end = max(b_start + 1, min(int(round((en_ms / total_ms) * bins)), bins))
            n_seg_bins = b_end - b_start

            clip_p = sess_dir / (seg.get("clip_rel_path") or "")
            seg_env: Optional[np.ndarray] = None
            if clip_p.is_file():
                try:
                    proc = subprocess.run(
                        [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-i", str(clip_p),
                         "-f", "s16le", "-ac", "1", "-ar", "4000", "pipe:1"],
                        capture_output=True,
                    )
                    if proc.returncode == 0 and len(proc.stdout) >= 4:
                        pcm = np.abs(np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32)) / 32768.0
                        chunks = np.array_split(pcm, n_seg_bins)
                        seg_env = np.array([float(np.percentile(c, 92)) if c.size else 0.12 for c in chunks], dtype=np.float32)
                except (FileNotFoundError, OSError):
                    seg_env = None

            if seg_env is None:
                amp = min(max((float(seg.get("rms_db") or -26.0) + 45.0) / 35.0, 0.12), 0.95)
                seg_env = np.full(n_seg_bins, amp, dtype=np.float32)

            for offset, b_idx in enumerate(range(b_start, b_end)):
                val = float(seg_env[offset])
                if val >= peaks[b_idx]:
                    peaks[b_idx] = val
                    seg_owners[b_idx] = {
                        "seg_id": seg["id"],
                        "speaker_id": seg.get("speaker_id"),
                        "speaker_name": seg.get("speaker_name") or "未分轨",
                        "wall_start": seg.get("wall_start") or "",
                        "voice_tag": seg.get("voice_tag") or "",
                    }

    # Normalize peak contrast cleanly to [0.06 .. 1.0] so visual rhythm is crisp
    max_pk = float(np.max(peaks))
    if max_pk > 0.08:
        peaks = np.clip((peaks / max_pk) ** 0.78, 0.05, 1.0)

    bars = []
    for i in range(bins):
        owner = seg_owners[i]
        bars.append({
            "idx": i,
            "ms": int((i / bins) * total_ms),
            "peak": round(float(peaks[i]), 3),
            "seg_id": owner["seg_id"] if owner else None,
            "speaker_id": owner["speaker_id"] if owner else None,
            "speaker_name": owner["speaker_name"] if owner else "",
            "wall_start": owner["wall_start"] if owner else "",
            "voice_tag": owner["voice_tag"] if owner else "",
        })

    out = {"total_ms": total_ms, "bars": bars}
    try:
        cache_file.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return out


@app.post("/api/sessions/{session_id}/reassign")
def api_reassign_speaker(session_id: str, req: ReassignRequest) -> Dict[str, Any]:
    undo_token = UNDO.snapshot_reassign(session_id, req.segment_ids, req.cluster_label)
    target_id = req.target_speaker_id
    if not target_id and req.new_speaker_name:
        spk = DB.create_or_update_speaker(
            name=req.new_speaker_name,
            role=req.new_speaker_role,
            is_wearer=req.is_wearer,
        )
        target_id = spk["id"]
    if not target_id:
        raise HTTPException(status_code=400, detail="未指定目标说话人")

    res = reassign_speaker_and_learn(
        DB,
        session_id=session_id,
        target_speaker_id=target_id,
        segment_ids=req.segment_ids,
        cluster_label=req.cluster_label,
        learn_voiceprint=req.learn_voiceprint,
        vp_cfg=CFG.get("voiceprint") or {},
    )
    for wf_cache in (DATA_DIR / "sessions" / session_id).glob("waveform_*.json"):
        wf_cache.unlink(missing_ok=True)
    return {
        "result": res,
        "speakers": DB.list_speakers(),
        "session": DB.get_session_detail(session_id),
        "undo_token": undo_token,
    }


class EnrollLecturerRequest(BaseModel):
    lecturer_name: str = ""
    subject_name: str = ""
    role_note: str = ""
    comm_note: str = ""


class AttachLocalMediaRequest(BaseModel):
    items: List[Dict[str, Any]] = []


@app.post("/api/sessions/{session_id}/enroll-lecturer")
def api_enroll_lecturer_voiceprint(session_id: str, req: EnrollLecturerRequest) -> Dict[str, Any]:
    def _embed_clips(worker_items: List[Dict[str, str]], clips_dir: str) -> Dict[str, Any]:
        return _run_gpu_worker({
            "task": "embed_only",
            "sv_model": (CFG.get("voiceprint") or {}).get("sv_model", "auto"),
            "funasr_cache_dir": CFG["engines"]["funasr_cache_dir"],
            "ffmpeg_bin": CFG["engines"]["ffmpeg_bin"],
            "device": CFG["engines"].get("device", "cuda:0"),
            "clips_dir": clips_dir,
            "items": worker_items,
        })

    try:
        res = enroll_lecturer_from_session(
            DB,
            data_dir=DATA_DIR,
            session_id=session_id,
            lecturer_name=req.lecturer_name,
            subject_name=req.subject_name,
            role_note=req.role_note,
            comm_note=req.comm_note,
            ffmpeg_bin=CFG["engines"]["ffmpeg_bin"],
            embed_worker_fn=_embed_clips,
            vp_cfg=CFG.get("voiceprint") or {},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    for wf_cache in (DATA_DIR / "sessions").glob("*/waveform_*.json"):
        wf_cache.unlink(missing_ok=True)

    return {
        "result": res,
        "speakers": DB.list_speakers(),
        "session": DB.get_session_detail(session_id),
        "sessions": DB.list_sessions(),
    }


@app.post("/api/sessions/{session_id}/attach-local-media")
def api_attach_local_board_photos(session_id: str, req: AttachLocalMediaRequest) -> Dict[str, Any]:
    try:
        attached = attach_local_board_photos(DB, DATA_DIR, session_id=session_id, items=req.items)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "ok": True,
        "attached_count": len(attached),
        "session": DB.get_session_detail(session_id),
    }


@app.patch("/api/segments/{segment_id}")
def api_patch_segment(segment_id: int, req: PatchSegmentRequest) -> Dict[str, Any]:
    with DB.connect() as conn:
        row = conn.execute("SELECT session_id FROM segments WHERE id = ?", (segment_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该语句")
        session_id = row["session_id"]
        conn.execute("UPDATE segments SET text = ? WHERE id = ?", (req.text, segment_id))

    if req.save_term_wrong and req.save_term_right:
        DB.upsert_term_fix(req.save_term_wrong, req.save_term_right)

    apply_voice_triggers(DB, session_id)
    return {"session": DB.get_session_detail(session_id)}


@app.post("/api/segments/{segment_id}/split")
def api_split_segment(segment_id: int, req: SplitSegmentRequest) -> Dict[str, Any]:
    with DB.connect() as conn:
        seg = conn.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
        if not seg:
            raise HTTPException(status_code=404, detail="找不到该语句")

    full_text = (req.updated_text or seg["text"]).strip()
    idx = max(1, min(req.split_char_index, len(full_text) - 1))
    part1_txt = full_text[:idx].strip()
    part2_txt = full_text[idx:].strip()
    if not part1_txt or not part2_txt:
        raise HTTPException(status_code=400, detail="切分位置两侧都必须包含文字")

    session_id = seg["session_id"]
    dur_ms = max(int(seg["end_ms"] - seg["start_ms"]), 600)
    ratio = len(part1_txt) / max(len(full_text), 1)
    ratio = min(max(ratio, 0.2), 0.8)
    mid_offset_ms = int(dur_ms * ratio)
    mid_abs_ms = int(seg["start_ms"]) + mid_offset_ms

    sess_dir = DATA_DIR / "sessions" / session_id
    orig_clip = (sess_dir / seg["clip_rel_path"]) if seg["clip_rel_path"] else Path("")
    full_ogg = sess_dir / "audio_full.ogg"
    ffmpeg_bin = CFG["engines"]["ffmpeg_bin"]

    clip1_rel = f"clips/seg_{segment_id}_a.ogg"
    clip2_rel = f"clips/seg_{segment_id}_b.ogg"
    emb1: List[float] = []
    emb2: List[float] = []
    rms1 = float(seg["rms_db"] or -28.0)
    rms2 = rms1

    c1_path = sess_dir / clip1_rel
    c2_path = sess_dir / clip2_rel
    c1_path.parent.mkdir(parents=True, exist_ok=True)

    if orig_clip.is_file():
        subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-i", str(orig_clip),
             "-t", f"{mid_offset_ms / 1000.0:.3f}", "-c:a", "libopus", "-b:a", "24k", str(c1_path)],
            capture_output=True,
        )
        subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-i", str(orig_clip),
             "-ss", f"{mid_offset_ms / 1000.0:.3f}", "-c:a", "libopus", "-b:a", "24k", str(c2_path)],
            capture_output=True,
        )
    elif full_ogg.is_file():
        st_s = max(int(seg["start_ms"]) / 1000.0, 0.0)
        mid_s = max(mid_abs_ms / 1000.0, st_s + 0.25)
        end_s = max(int(seg["end_ms"]) / 1000.0, mid_s + 0.25)
        subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
             "-ss", f"{st_s:.3f}", "-t", f"{mid_s - st_s:.3f}", "-i", str(full_ogg),
             "-c:a", "libopus", "-b:a", "24k", str(c1_path)],
            capture_output=True,
        )
        subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
             "-ss", f"{mid_s:.3f}", "-t", f"{end_s - mid_s:.3f}", "-i", str(full_ogg),
             "-c:a", "libopus", "-b:a", "24k", str(c2_path)],
            capture_output=True,
        )

    if c1_path.is_file() and c2_path.is_file():
        w_out = _run_gpu_worker({
            "task": "embed_only",
            "sv_model": (CFG.get("voiceprint") or {}).get("sv_model", "auto"),
            "funasr_cache_dir": CFG["engines"]["funasr_cache_dir"],
            "ffmpeg_bin": ffmpeg_bin,
            "device": CFG["engines"].get("device", "cuda:0"),
            "clips_dir": str(sess_dir / "clips"),
            "items": [
                {"id": "a", "path": str(c1_path)},
                {"id": "b", "path": str(c2_path)},
            ],
        })
        sv_tag = w_out.get("sv_model") or "eres2netv2"
        items = {it["id"]: it for it in w_out.get("items", [])}
        emb1 = items.get("a", {}).get("embedding") or []
        emb2 = items.get("b", {}).get("embedding") or []
        rms1 = float(items.get("a", {}).get("rms_db") or rms1)
        rms2 = float(items.get("b", {}).get("rms_db") or rms2)

    split_sv = locals().get("sv_tag", seg["sv_model"] if "sv_model" in seg.keys() else "eres2netv2")
    two_segs = assign_session_speakers(
        [
            {"seq_idx": seg["seq_idx"], "start_ms": seg["start_ms"], "end_ms": mid_abs_ms,
             "wall_start": seg["wall_start"], "wall_end": seg["wall_start"], "text": part1_txt,
             "rms_db": rms1, "clip_rel_path": clip1_rel, "embedding": emb1, "sv_model": split_sv},
            {"seq_idx": seg["seq_idx"] + 1, "start_ms": mid_abs_ms, "end_ms": seg["end_ms"],
             "wall_start": seg["wall_end"], "wall_end": seg["wall_end"], "text": part2_txt,
             "rms_db": rms2, "clip_rel_path": clip2_rel, "embedding": emb2, "sv_model": split_sv},
        ],
        DB,
        CFG.get("voiceprint") or {},
    )

    with DB.connect() as conn:
        s0, s1 = two_segs[0], two_segs[1]
        conn.execute(
            "UPDATE segments SET end_ms=?, text=?, speaker_id=?, speaker_name=?, cluster_label=?, "
            "confidence=?, match_state=?, suggested_speaker_id=?, suggested_speaker_name=?, "
            "rms_db=?, clip_rel_path=?, embedding_json=?, sv_model=?, is_manual_verified=0 WHERE id=?",
            (
                s0["end_ms"], s0["text"], s0.get("speaker_id"), s0["speaker_name"], s0["cluster_label"],
                s0["confidence"], s0["match_state"], s0.get("suggested_speaker_id") or "",
                s0.get("suggested_speaker_name") or "", s0["rms_db"], s0["clip_rel_path"],
                json.dumps(s0["embedding"]), split_sv, segment_id,
            ),
        )
        conn.execute(
            "INSERT INTO segments (session_id, seq_idx, start_ms, end_ms, wall_start, wall_end, text, "
            "speaker_id, speaker_name, cluster_label, confidence, match_state, suggested_speaker_id, "
            "suggested_speaker_name, rms_db, clip_rel_path, embedding_json, sv_model, voice_tag, is_overlap_separated, is_manual_verified) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 0, 0)",
            (
                session_id, s1["seq_idx"], s1["start_ms"], s1["end_ms"], s1["wall_start"], s1["wall_end"],
                s1["text"], s1.get("speaker_id"), s1["speaker_name"], s1["cluster_label"],
                s1["confidence"], s1["match_state"], s1.get("suggested_speaker_id") or "",
                s1.get("suggested_speaker_name") or "", s1["rms_db"], s1["clip_rel_path"],
                json.dumps(s1["embedding"]), split_sv,
            ),
        )
        new_seg_b_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        _resequence_and_invalidate_session(conn, session_id)
    (sess_dir / "clips" / f"seg_id_{segment_id}.ogg").unlink(missing_ok=True)

    # Optional immediate speaker assignment + voiceprint learning on split halves
    if req.speaker_id_a:
        reassign_speaker_and_learn(DB, session_id, req.speaker_id_a, segment_ids=[segment_id], learn_voiceprint=True, vp_cfg=CFG.get("voiceprint"))
    if req.speaker_id_b:
        reassign_speaker_and_learn(DB, session_id, req.speaker_id_b, segment_ids=[new_seg_b_id], learn_voiceprint=True, vp_cfg=CFG.get("voiceprint"))
    for wf_cache in sess_dir.glob("waveform_*.json"):
        wf_cache.unlink(missing_ok=True)

    apply_voice_triggers(DB, session_id)
    return {"session": DB.get_session_detail(session_id)}


@app.post("/api/segments/merge")
def api_merge_segments(req: BatchSegmentsRequest) -> Dict[str, Any]:
    if len(req.segment_ids) < 2:
        raise HTTPException(status_code=400, detail="至少选择两句才能合并")
    placeholders = ",".join("?" for _ in req.segment_ids)
    with DB.connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM segments WHERE id IN ({placeholders}) ORDER BY start_ms ASC, seq_idx ASC",
            req.segment_ids,
        ).fetchall()
    if len(rows) < 2:
        raise HTTPException(status_code=404, detail="未找到待合并的语句")
    session_id = rows[0]["session_id"]
    if any(r["session_id"] != session_id for r in rows):
        raise HTTPException(status_code=400, detail="只能合并同一批次内的语句")

    merged_text = "".join(r["text"].strip() for r in rows)
    first, last = rows[0], rows[-1]
    sess_dir = DATA_DIR / "sessions" / session_id
    ffmpeg_bin = CFG["engines"]["ffmpeg_bin"]

    # Concatenate Opus audio clips if available
    merged_clip_rel = f"clips/seg_{first['id']}_merged_{int(time.time())%10000}.ogg"
    merged_clip_path = sess_dir / merged_clip_rel
    existing_clips = [sess_dir / r["clip_rel_path"] for r in rows if r["clip_rel_path"] and (sess_dir / r["clip_rel_path"]).is_file()]
    if existing_clips:
        with tempfile.TemporaryDirectory(prefix="dt_mrg_") as tmp:
            list_file = Path(tmp) / "concat.txt"
            list_file.write_text("\n".join(f"file '{p.as_posix()}'" for p in existing_clips), encoding="utf-8")
            subprocess.run(
                [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                 "-i", str(list_file), "-c:a", "libopus", "-b:a", "24k", str(merged_clip_path)],
                capture_output=True,
            )

    # Duration-weighted average of 192-dim embeddings
    import numpy as np
    vecs = []
    weights = []
    for r in rows:
        el_vec = json.loads(r["embedding_json"] or "[]")
        if len(el_vec) >= 64:
            vecs.append(np.asarray(el_vec, dtype=np.float32))
            weights.append(max(float(r["end_ms"] - r["start_ms"]), 400.0))
    merged_emb: List[float] = []
    if vecs:
        w_arr = np.asarray(weights, dtype=np.float32)[:, None]
        avg_v = np.sum(np.stack(vecs) * w_arr, axis=0) / np.sum(w_arr)
        norm = float(np.linalg.norm(avg_v))
        if norm > 1e-8:
            avg_v = avg_v / norm
        merged_emb = [round(float(x), 6) for x in avg_v.tolist()]

    other_ids = [r["id"] for r in rows[1:]]
    del_ph = ",".join("?" for _ in other_ids)
    undo_token = UNDO.snapshot_segments_mutation(session_id, [r["id"] for r in rows], f"已合并 {len(rows)} 句")
    with DB.connect() as conn:
        conn.execute(
            "UPDATE segments SET end_ms=?, wall_end=?, text=?, clip_rel_path=?, embedding_json=? WHERE id=?",
            (
                last["end_ms"],
                last["wall_end"],
                merged_text,
                merged_clip_rel if merged_clip_path.is_file() else first["clip_rel_path"],
                json.dumps(merged_emb) if merged_emb else first["embedding_json"],
                first["id"],
            ),
        )
        conn.execute(f"DELETE FROM segments WHERE id IN ({del_ph})", other_ids)
        _resequence_and_invalidate_session(conn, session_id)
    (sess_dir / "clips" / f"seg_id_{first['id']}.ogg").unlink(missing_ok=True)

    apply_voice_triggers(DB, session_id)
    return {"session": DB.get_session_detail(session_id), "undo_token": undo_token}


@app.post("/api/segments/batch-delete")
def api_batch_delete_segments(req: BatchSegmentsRequest) -> Dict[str, Any]:
    if not req.segment_ids:
        raise HTTPException(status_code=400, detail="未选择任何语句")
    placeholders = ",".join("?" for _ in req.segment_ids)
    with DB.connect() as conn:
        row = conn.execute(f"SELECT session_id FROM segments WHERE id IN ({placeholders}) LIMIT 1", req.segment_ids).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="语句不存在")
        session_id = row["session_id"]
    undo_token = UNDO.snapshot_segments_mutation(session_id, req.segment_ids, f"已移除 {len(req.segment_ids)} 句")
    with DB.connect() as conn:
        conn.execute(f"DELETE FROM segments WHERE id IN ({placeholders})", req.segment_ids)
        _resequence_and_invalidate_session(conn, session_id)
    return {"session": DB.get_session_detail(session_id), "undo_token": undo_token}


@app.post("/api/sessions/{session_id}/insights")
def api_create_manual_insight(session_id: str, req: CreateInsightRequest) -> Dict[str, Any]:
    with DB.connect() as conn:
        conn.execute(
            "INSERT INTO insight_cards (session_id, category, title, body, evidence_quote, wall_time, meta_json, approved, exported, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, '{}', 1, 0, ?)",
            (session_id, req.category, req.title.strip(), req.body.strip(), req.evidence_quote.strip(), req.wall_time.strip(), now_iso()),
        )
    return {"session": DB.get_session_detail(session_id)}


@app.delete("/api/insights/{card_id}")
def api_delete_insight(card_id: int) -> Dict[str, Any]:
    undo_token = UNDO.snapshot_delete_insight(card_id)
    with DB.connect() as conn:
        conn.execute("DELETE FROM insight_cards WHERE id = ?", (card_id,))
    return {"ok": True, "undo_token": undo_token}


@app.post("/api/sessions/{session_id}/analyze")
def api_reanalyze_session(session_id: str, req: AnalyzeRequest) -> Dict[str, Any]:
    if not DB.get_session_detail(session_id):
        raise HTTPException(status_code=404, detail="找不到该批次")
    if req.upgrade_to_both:
        with DB.connect() as conn:
            row = conn.execute("SELECT analysis_track, record_date FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if row and row["analysis_track"] == "study":
                conn.execute("UPDATE sessions SET analysis_track = 'both' WHERE id = ?", (session_id,))
                conn.execute("DELETE FROM daily_reports WHERE record_date = ?", (row["record_date"],))
    try:
        run_session_postprocess(DB, session_id, CFG, scene_override=req.scene_override)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "session": DB.get_session_detail(session_id),
        "sessions": DB.list_sessions(),
        "days": list_recorded_days(DB, include_study=False),
        "days_with_study": list_recorded_days(DB, include_study=True),
        "study_hub": build_study_hub_overview(DB),
    }


@app.post("/api/sessions/{session_id}/study-analyze")
def api_study_analyze_session(session_id: str, req: StudyAnalyzeRequest) -> Dict[str, Any]:
    if not DB.get_session_detail(session_id):
        raise HTTPException(status_code=404, detail="找不到该批次")
    try:
        run_session_study_postprocess(
            DB,
            session_id,
            CFG,
            subject_override=req.subject_name,
            template_override=req.subject_template,
            target_track=req.target_track,
            dual_pass=req.dual_pass,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "session": DB.get_session_detail(session_id),
        "sessions": DB.list_sessions(),
        "days": list_recorded_days(DB, include_study=False),
        "days_with_study": list_recorded_days(DB, include_study=True),
        "study_hub": build_study_hub_overview(DB),
    }


@app.patch("/api/sessions/{session_id}/study-version")
def api_switch_study_version(session_id: str, req: SwitchStudyVersionRequest) -> Dict[str, Any]:
    try:
        updated = switch_session_study_version(DB, session_id, req.version_no)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {
        "session": updated,
        "sessions": DB.list_sessions(),
        "study_hub": build_study_hub_overview(DB),
    }


@app.get("/api/vocab")
def api_list_vocab(subject: str = "", demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
        items = boot.get("vocab_items") or []
        if subject.strip():
            items = [v for v in items if v.get("subject_name") == subject.strip()]
        return {"vocab_items": items}
    return {"vocab_items": DB.list_vocab_items(subject_filter=subject)}


@app.post("/api/vocab")
def api_upsert_vocab(req: VocabUpsertRequest) -> Dict[str, Any]:
    try:
        return DB.upsert_vocab_item(req.model_dump() if hasattr(req, "model_dump") else req.dict())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/vocab/batch")
def api_batch_upsert_vocab(req: VocabBatchRequest) -> Dict[str, Any]:
    for it in req.items:
        d = it.model_dump() if hasattr(it, "model_dump") else it.dict()
        if (d.get("term") or "").strip():
            DB.upsert_vocab_item(d)
    return {"vocab_items": DB.list_vocab_items()}


@app.patch("/api/vocab/{vocab_id}")
def api_patch_vocab(vocab_id: int, req: VocabPatchRequest) -> Dict[str, Any]:
    items = DB.update_vocab_item(vocab_id, mastery=req.mastery, meaning=req.meaning, collocation=req.collocation)
    return {"vocab_items": items}


@app.delete("/api/vocab/{vocab_id}")
def api_delete_vocab(vocab_id: int) -> Dict[str, Any]:
    undo_token = UNDO.snapshot_delete_vocab(vocab_id)
    items = DB.delete_vocab_item(vocab_id)
    return {"vocab_items": items, "undo_token": undo_token}


@app.patch("/api/sessions/{session_id}/subject")
def api_patch_session_subject(session_id: str, req: PatchSubjectRequest) -> Dict[str, Any]:
    new_subj = req.subject_name.strip()
    if not new_subj:
        raise HTTPException(status_code=400, detail="科目名称不能为空")
    with DB.connect() as conn:
        row = conn.execute("SELECT study_notes_json FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到该批次")
        notes = json.loads(row["study_notes_json"] or "{}")
        if notes:
            notes["subject_name"] = new_subj
        conn.execute(
            "UPDATE sessions SET subject_name = ?, study_notes_json = ?, updated_at = ? WHERE id = ?",
            (new_subj, json.dumps(notes, ensure_ascii=False) if notes else "{}", now_iso(), session_id),
        )
    return {
        "session": DB.get_session_detail(session_id),
        "sessions": DB.list_sessions(),
        "study_hub": build_study_hub_overview(DB),
    }


@app.get("/api/study/overview")
def api_get_study_overview(subject: str = "", demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
        return {"study_hub": boot.get("study_hub") or {}}
    return {"study_hub": build_study_hub_overview(DB, subject_filter=subject.strip())}


@app.post("/api/study/export-markdown")
def api_export_study_md(req: StudyExportRequest, demo: int = 0) -> Dict[str, Any]:
    sid = req.session_id.strip()
    subj = req.subject_name.strip()
    if demo == 1 or sid.startswith("demo_sess_"):
        if subj == "__vocab__":
            boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
            md_lines = ["# 个人单词本（演示样例导出）", ""]
            for v in boot["vocab_items"]:
                md_lines.append(f"- **{v['term']}** ({v['phonetic']})：{v['meaning']} —— _{v['context_sentence']}_")
            return {"path": "demo_exports/vocab_demo.md", "markdown": "\n".join(md_lines) + "\n"}
        target_sid = sid or ("demo_sess_eda_02" if "嵌入式" in subj else "demo_sess_cet_01" if "英语" in subj else "demo_sess_mech_03")
        d_sess = get_demo_session_detail(target_sid)
        sn = d_sess.get("study_notes") or {}
        md_lines = [
            f"# {d_sess['title']}",
            "",
            f"> 一句话通关：{sn.get('one_line_takeaway') or ''}",
            "",
            "## 核心考点与防坑",
            *[f"- **{e['importance']}**：{e['point']}（防坑：{e['pitfall']}）" for e in (sn.get("exam_signals") or [])],
            "",
            "## 核心公式",
            *[f"- **{f['name']}**：$${f['latex']}$$（前提：{f['condition']}）" for f in (sn.get("formulas_and_theorems") or [])],
        ]
        return {"path": f"demo_exports/{target_sid}.md", "markdown": "\n".join(md_lines) + "\n"}
    try:
        return export_study_markdown(
            DB,
            DATA_DIR,
            subject_name=subj,
            session_id=sid,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/sessions/{session_id}/rescore-asr")
def api_rescore_session_asr(session_id: str) -> Dict[str, Any]:
    """Run concurrent 2nd-pass LLM phonetic & domain terminology rescoring over a session's transcript."""
    if not DB.get_session_detail(session_id):
        raise HTTPException(status_code=404, detail="找不到该批次")
    try:
        stats = run_llm_asr_rescoring(DB, session_id, CFG, force=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    sess = DB.get_session_detail(session_id)
    track = (sess.get("analysis_track") if sess else "general") or "general"
    if track in ("general", "both"):
        run_session_postprocess(DB, session_id, CFG, scene_override="auto")
    if track in ("study", "both"):
        run_session_study_postprocess(DB, session_id, CFG, target_track=track)
    return {
        "stats": stats,
        "session": DB.get_session_detail(session_id),
        "sessions": DB.list_sessions(),
        "study_hub": build_study_hub_overview(DB),
    }


@app.post("/api/sessions/{session_id}/insights/approve-all")
def api_batch_approve_insights(session_id: str, req: PatchInsightRequest) -> Dict[str, Any]:
    val = 1 if (req.approved is None or req.approved) else 0
    with DB.connect() as conn:
        conn.execute("UPDATE insight_cards SET approved = ? WHERE session_id = ?", (val, session_id))
    return {"ok": True, "approved": val}


@app.patch("/api/insights/{card_id}")
def api_patch_insight(card_id: int, req: PatchInsightRequest) -> Dict[str, Any]:
    with DB.connect() as conn:
        if req.approved is not None:
            conn.execute("UPDATE insight_cards SET approved = ? WHERE id = ?", (int(req.approved), card_id))
        if req.title is not None:
            conn.execute("UPDATE insight_cards SET title = ? WHERE id = ?", (req.title, card_id))
        if req.body is not None:
            conn.execute("UPDATE insight_cards SET body = ? WHERE id = ?", (req.body, card_id))
    return {"ok": True}


@app.post("/api/sessions/{session_id}/export-markdown")
def api_export_markdown(session_id: str, demo: int = 0) -> Dict[str, Any]:
    is_demo_sess = demo == 1 or session_id.startswith("demo_sess_")
    sess = get_demo_session_detail(session_id) if is_demo_sess else DB.get_session_detail(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="找不到该批次")

    approved_cards = [c for c in sess.get("insights", []) if c.get("approved")]
    cards_to_write = approved_cards or sess.get("insights", [])
    uniq_speakers = list(dict.fromkeys(s["speaker_name"] for s in sess.get("segments", []) if s.get("speaker_name")))

    # Obsidian-compatible YAML Frontmatter (inspired by Hyprnote)
    spk_yaml = ", ".join(f'"{sp}"' for sp in uniq_speakers)
    md_lines = [
        "---",
        f'title: "{sess["title"]}"',
        f"date: {sess['record_date']}",
        f'start_time: "{sess["start_wall_time"]}"',
        f'end_time: "{sess["end_wall_time"]}"',
        f"mode: {sess['mode']}",
        f"engine: {sess['asr_engine']}",
        f"speakers: [{spk_yaml}]",
        "tags: [daytrace, lifelog]",
        "---",
        "",
        f"# {sess['title']}",
        "",
        f"- **录制日期**：{sess['record_date']}（{sess['start_wall_time']} – {sess['end_wall_time']}）",
        f"- **模式与引擎**：{sess['mode']} / {sess['asr_engine']}",
    ]
    if sess.get("matched_course"):
        md_lines.append(f"- **匹配课程**：{sess['matched_course']}")
    md_lines.extend(["", "---", "", "## 一、复盘与提取卡片", ""])

    for c in cards_to_write:
        md_lines.append(f"### [{c['category']}] {c['title']}")
        md_lines.append(c["body"])
        if c.get("evidence_quote"):
            md_lines.append(f"> 原话摘录（{c.get('wall_time') or ''}）：{c['evidence_quote']}")
        md_lines.append("")

    md_lines.extend(["---", "", "## 二、分轨对话全记录", ""])
    for s in sess.get("segments", []):
        tag_badge = f" `[{s['voice_tag']}]`" if s.get("voice_tag") else ""
        md_lines.append(f"- **`{s['wall_start']}` {s['speaker_name']}**{tag_badge}：{s['text']}")

    md_content = "\n".join(md_lines) + "\n"
    safe_slug = re.sub(r'[\\/:*?"<>|\s]+', "_", sess["title"])[:50]
    if is_demo_sess:
        return {"path": f"demo_exports/{sess['record_date']}_{safe_slug}.md", "markdown": md_content}
    out_path = DATA_DIR / "exports" / f"{sess['record_date']}_{safe_slug}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md_content, encoding="utf-8")

    return {"path": str(out_path), "markdown": md_content}


@app.post("/api/speakers/purify")
def api_purify_speaker_voiceprints() -> Dict[str, Any]:
    res = purify_all_speaker_voiceprints(DB, vp_cfg=CFG.get("voiceprint") or {})
    return res


@app.post("/api/speakers")
async def api_upsert_speaker(
    name: str = Form(...),
    role: str = Form(""),
    comm_note: str = Form(""),
    is_wearer: str = Form("0"),
    sample_file: Optional[UploadFile] = File(None),
) -> Dict[str, Any]:
    if not name.strip():
        raise HTTPException(status_code=400, detail="说话人姓名不能为空")
    try:
        spk = DB.create_or_update_speaker(
            name=name.strip(),
            role=role,
            comm_note=comm_note,
            is_wearer=(is_wearer in {"1", "true", "True"}),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if sample_file and sample_file.filename:
        enroll_dir = DATA_DIR / "voice_enroll"
        enroll_dir.mkdir(parents=True, exist_ok=True)
        safe_fname = re.sub(r"[^A-Za-z0-9_.\-]", "_", Path(sample_file.filename).name) or "enroll.wav"
        dst = enroll_dir / f"{spk['id']}_{safe_fname}"
        dst.write_bytes(await sample_file.read())
        try:
            w_out = _run_gpu_worker({
                "task": "embed_only",
                "sv_model": (CFG.get("voiceprint") or {}).get("sv_model", "auto"),
                "funasr_cache_dir": CFG["engines"]["funasr_cache_dir"],
                "ffmpeg_bin": CFG["engines"]["ffmpeg_bin"],
                "device": CFG["engines"].get("device", "cuda:0"),
                "clips_dir": str(enroll_dir),
                "items": [{"id": spk["id"], "path": str(dst)}],
            })
        except RuntimeError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"人物信息已创建，但声纹提取未执行（请确认已安装 FFmpeg 与 FunASR/PyTorch）：{_scrub_local_paths(str(exc))[:240]}",
            )
        items = w_out.get("items") or []
        if items and items[0].get("embedding"):
            it = items[0]
            sv_tag = it.get("sv_model") or w_out.get("sv_model") or "eres2netv2"
            with DB.connect() as conn:
                conn.execute(
                    "INSERT INTO voice_samples (speaker_id, source_segment_id, duration_ms, rms_db, embedding_json, sv_model, source_label, created_at) "
                    "VALUES (?, NULL, ?, ?, ?, ?, 'enroll_upload', ?)",
                    (spk["id"], it["duration_ms"], it["rms_db"], json.dumps(it["embedding"]), sv_tag, now_iso()),
                )
            recompute_speaker_centroid(DB, spk["id"])

    return {"speaker": spk, "speakers": DB.list_speakers()}


@app.delete("/api/speakers/{speaker_id}")
def api_delete_speaker(speaker_id: str) -> Dict[str, Any]:
    undo_token = UNDO.snapshot_delete_speaker(speaker_id)
    DB.delete_speaker(speaker_id)
    return {"speakers": DB.list_speakers(), "undo_token": undo_token}


@app.post("/api/triggers")
def api_upsert_trigger(req: TriggerCreateRequest) -> Dict[str, Any]:
    DB.upsert_trigger(req.phrase, req.tag_type, req.label, req.description)
    return {"triggers": DB.list_triggers()}


@app.delete("/api/triggers/{trigger_id}")
def api_delete_trigger(trigger_id: int) -> Dict[str, Any]:
    undo_token = UNDO.snapshot_delete_trigger(trigger_id)
    DB.delete_trigger(trigger_id)
    return {"triggers": DB.list_triggers(), "undo_token": undo_token}


# ---------- Open-Source Inspired Extensions: Fuzzy Hotwords, Prompt Templates, Memory RAG, Inbox Watcher ----------
@app.post("/api/hotwords")
def api_upsert_hotword(req: HotwordRuleRequest) -> Dict[str, Any]:
    rules = DB.upsert_hotword_rule(req.rule_line, req.note)
    return {"hotword_rules": rules}


@app.delete("/api/hotwords/{rule_id}")
def api_delete_hotword(rule_id: int) -> Dict[str, Any]:
    undo_token = UNDO.snapshot_delete_hotword(rule_id)
    rules = DB.delete_hotword_rule(rule_id)
    return {"hotword_rules": rules, "undo_token": undo_token}


@app.post("/api/sessions/{session_id}/apply-hotwords")
def api_apply_hotwords_retroactively(session_id: str) -> Dict[str, Any]:
    """Run CapsWriter phonetic hotword rules immediately over an already-transcribed session (<50ms CPU)."""
    hw_lines = [r["rule_line"] for r in DB.list_hotword_rules() if r.get("enabled")]
    term_map = {r["wrong_term"]: r["right_term"] for r in DB.list_term_fixes()}

    changed = 0
    with DB.connect() as conn:
        rows = conn.execute("SELECT id, text FROM segments WHERE session_id = ?", (session_id,)).fetchall()
        for r in rows:
            orig = r["text"]
            fixed = apply_fuzzy_hotwords(orig, hw_lines)
            for wt, rt in term_map.items():
                if wt in fixed:
                    fixed = fixed.replace(wt, rt)
            if fixed != orig:
                conn.execute("UPDATE segments SET text = ? WHERE id = ?", (fixed, r["id"]))
                changed += 1
    apply_voice_triggers(DB, session_id)
    return {"changed_segments": changed, "session": DB.get_session_detail(session_id)}


@app.post("/api/templates")
def api_upsert_template(req: PromptTemplateRequest) -> Dict[str, Any]:
    tpls = DB.upsert_prompt_template(req.key, req.name, req.description, req.instruction)
    return {"prompt_templates": tpls}


@app.post("/api/memory/ask")
def api_ask_memory(req: AskMemoryRequest, demo: int = 0) -> Dict[str, Any]:
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="问题不能为空")
    if demo == 1:
        res = search_demo_memory(q=req.question.strip(), limit=8)
        return {
            "answer": "根据演示示例录音检索：硬件评审确认底壳热熔螺母孔径放大至 3.4mm，工程力学课明确周三进行向量叉积随堂测验。",
            "citations": [
                {
                    "segment_id": h["seg_id"],
                    "session_id": h["session_id"],
                    "record_date": h["record_date"],
                    "session_title": h["session_title"],
                    "wall_start": h["wall_start"],
                    "speaker_name": h["speaker_name"],
                    "text": h["text"],
                }
                for h in res["hits"]
            ],
        }
    return ask_memory_rag(DB, req.question.strip(), CFG, scope_session_id=req.scope_session_id or None)


# ---------- Daily Overview Hub & Standalone Single-File HTML Report ----------
@app.get("/api/days")
def api_list_days(demo: int = 0, include_study: int = 0) -> Dict[str, Any]:
    inc = include_study == 1
    if demo == 1:
        boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
        return {
            "days": boot["days_with_study"] if inc else boot["days"],
            "days_with_study": boot["days_with_study"],
        }
    return {
        "days": list_recorded_days(DB, include_study=inc),
        "days_with_study": list_recorded_days(DB, include_study=True),
    }


def _light_day_sessions(record_date: str, include_study: bool = False) -> List[Dict[str, Any]]:
    """Return lightweight per-session metadata for Daily Hub."""
    return [
        s
        for s in DB.list_sessions()
        if s["record_date"] == record_date and (include_study or (s.get("analysis_track") or "general") != "study")
    ]


@app.get("/api/days/{record_date}")
def api_get_day_hub(record_date: str, demo: int = 0, include_study: int = 0) -> Dict[str, Any]:
    inc = include_study == 1
    if demo == 1:
        return build_demo_daily_hub_payload(record_date, include_study=inc)
    # Default to local deterministic synthesis + External Agent Takeover (do not auto-invoke DeepSeek in background)
    report = synthesize_daily_report(DB, record_date, CFG, force_llm=False, allow_live_llm=False, include_study=inc)
    return {"report": report, "sessions": _light_day_sessions(record_date, include_study=inc)}


@app.post("/api/days/{record_date}/synthesize")
def api_resynthesize_day_hub(record_date: str, include_study: int = 0) -> Dict[str, Any]:
    inc = include_study == 1
    report = synthesize_daily_report(DB, record_date, CFG, force_llm=True, allow_live_llm=True, include_study=inc)
    return {
        "report": report,
        "sessions": _light_day_sessions(record_date, include_study=inc),
        "days": list_recorded_days(DB, include_study=False),
        "days_with_study": list_recorded_days(DB, include_study=True),
    }


@app.put("/api/days/{record_date}")
def api_put_external_day_report(record_date: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Allow external collaborating Agents (Antigravity / WorkBuddy / MCP) to write back DayReport JSON."""
    payload["record_date"] = record_date
    payload["updated_at"] = now_iso()
    headline = str(payload.get("headline") or f"{record_date} 全天复盘")
    exec_lines = payload.get("executive_summary") or []
    with DB.connect() as conn:
        conn.execute(
            "INSERT INTO daily_reports (record_date, headline, executive_summary, report_json, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(record_date) DO UPDATE SET headline=excluded.headline, "
            "executive_summary=excluded.executive_summary, report_json=excluded.report_json, updated_at=excluded.updated_at",
            (record_date, headline, "\n".join(exec_lines), json.dumps(payload, ensure_ascii=False), payload["updated_at"]),
        )
    return {
        "report": synthesize_daily_report(DB, record_date, CFG, force_llm=False),
        "days": list_recorded_days(DB, include_study=False),
        "days_with_study": list_recorded_days(DB, include_study=True),
    }


@app.post("/api/days/{record_date}/export-html")
def api_export_day_html(record_date: str, req: DailyHtmlExportRequest, demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        dp = build_demo_daily_hub_payload(record_date, include_study=req.include_study)
        title_txt = req.custom_title.strip() or f"{record_date} 演示复盘日报"
        fname = f"DayTrace_{record_date}_演示看板.html"
        html_doc = f"<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>{title_txt}</title></head><body style='font-family:sans-serif;max-width:780px;margin:2rem auto;padding:1rem'><h1>{title_txt}</h1><p>{dp['report']['headline']}</p></body></html>"
        return {"path": f"demo_exports/{fname}", "filename": fname, "preset": req.preset, "html": html_doc}
    return render_standalone_daily_html(
        DB,
        record_date=record_date,
        cfg=CFG,
        preset=req.preset,
        custom_title=req.custom_title,
        included_session_ids=req.included_session_ids,
        include_transcript=req.include_transcript,
        include_mindmap=req.include_mindmap,
        include_study=req.include_study,
    )


@app.post("/api/sessions/{session_id}/reembed-sv")
def api_reembed_session_voiceprints(session_id: str) -> Dict[str, Any]:
    """Upgrade an existing session's Opus clips to ERes2NetV2-Large 192-dim embeddings and re-cluster/match."""
    sess = DB.get_session_detail(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="找不到该批次")
    sess_dir = DATA_DIR / "sessions" / session_id
    full_ogg = sess_dir / "audio_full.ogg"
    items = []
    for seg in sess.get("segments") or []:
        cp = (sess_dir / seg["clip_rel_path"]) if seg.get("clip_rel_path") else Path("")
        if cp.is_file():
            items.append({"id": seg["id"], "path": str(cp)})
        elif full_ogg.is_file():
            items.append({
                "id": seg["id"],
                "path": str(full_ogg),
                "start_ms": int(seg["start_ms"]),
                "end_ms": int(seg["end_ms"]),
            })
    if not items:
        raise HTTPException(status_code=400, detail="该批次无可用音频切片或完整音轨")

    w_out = _run_gpu_worker({
        "task": "embed_only",
        "sv_model": "auto",
        "funasr_cache_dir": CFG["engines"]["funasr_cache_dir"],
        "ffmpeg_bin": CFG["engines"]["ffmpeg_bin"],
        "device": CFG["engines"].get("device", "cuda:0"),
        "clips_dir": str(sess_dir / "clips"),
        "items": items,
    })
    sv_tag = w_out.get("sv_model") or "eres2netv2"
    emb_map = {int(it["id"]): it for it in (w_out.get("items") or []) if it.get("embedding")}

    raw_segs = []
    for seg in sess.get("segments") or []:
        it = emb_map.get(int(seg["id"]))
        raw_segs.append({
            **seg,
            "embedding": it["embedding"] if it else [],
            "rms_db": float(it["rms_db"]) if it else float(seg.get("rms_db") or -28.0),
            "sv_model": sv_tag,
        })

    # Refresh manual-verified samples into ERes2NetV2 bank first so registered speakers stay aligned
    touched_speakers = set()
    with DB.connect() as conn:
        for rs in raw_segs:
            if rs.get("is_manual_verified") and rs.get("speaker_id") and rs.get("embedding"):
                conn.execute("DELETE FROM voice_samples WHERE source_segment_id = ?", (rs["id"],))
                conn.execute(
                    "INSERT INTO voice_samples (speaker_id, source_segment_id, duration_ms, rms_db, embedding_json, sv_model, source_label, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'reembed', ?)",
                    (
                        rs["speaker_id"],
                        rs["id"],
                        max(int(rs["end_ms"] - rs["start_ms"]), 500),
                        rs["rms_db"],
                        json.dumps(rs["embedding"]),
                        sv_tag,
                        now_iso(),
                    ),
                )
                touched_speakers.add(rs["speaker_id"])

    # Also upgrade any legacy `enroll_upload` samples in data/voice_enroll/ that are still on campplus
    enroll_dir = DATA_DIR / "voice_enroll"
    if enroll_dir.is_dir():
        enroll_files = [p for p in enroll_dir.iterdir() if p.is_file()]
        if enroll_files:
            e_items = [{"id": p.name.split("_", 1)[0] + "_" + p.name.split("_", 2)[1], "path": str(p)} for p in enroll_files if "_" in p.name]
            if e_items:
                e_out = _run_gpu_worker({
                    "task": "embed_only",
                    "sv_model": "auto",
                    "funasr_cache_dir": CFG["engines"]["funasr_cache_dir"],
                    "ffmpeg_bin": CFG["engines"]["ffmpeg_bin"],
                    "device": CFG["engines"].get("device", "cuda:0"),
                    "clips_dir": str(enroll_dir),
                    "items": e_items,
                })
                with DB.connect() as conn:
                    for eit in (e_out.get("items") or []):
                        spk_id = eit["id"]
                        spk_exists = conn.execute("SELECT 1 FROM speakers WHERE id=?", (spk_id,)).fetchone()
                        if spk_exists and eit.get("embedding"):
                            conn.execute("DELETE FROM voice_samples WHERE speaker_id=? AND source_label='enroll_upload'", (spk_id,))
                            conn.execute(
                                "INSERT INTO voice_samples (speaker_id, source_segment_id, duration_ms, rms_db, embedding_json, sv_model, source_label, created_at) "
                                "VALUES (?, NULL, ?, ?, ?, ?, 'enroll_upload', ?)",
                                (spk_id, eit["duration_ms"], eit["rms_db"], json.dumps(eit["embedding"]), sv_tag, now_iso()),
                            )
                            touched_speakers.add(spk_id)

    for spk_id in touched_speakers:
        recompute_speaker_centroid(DB, spk_id)

    assigned = assign_session_speakers(
        raw_segs,
        DB,
        CFG.get("voiceprint") or {},
        classroom_mode=(sess.get("mode") == "classroom"),
    )
    with DB.connect() as conn:
        for s_orig, s_new in zip(sess.get("segments") or [], assigned):
            if s_orig.get("is_manual_verified"):
                conn.execute(
                    "UPDATE segments SET embedding_json=?, sv_model=?, rms_db=? WHERE id=?",
                    (json.dumps(s_new.get("embedding") or []), sv_tag, s_new["rms_db"], s_orig["id"]),
                )
            else:
                conn.execute(
                    "UPDATE segments SET speaker_id=?, speaker_name=?, cluster_label=?, confidence=?, "
                    "match_state=?, suggested_speaker_id=?, suggested_speaker_name=?, rms_db=?, "
                    "embedding_json=?, sv_model=? WHERE id=?",
                    (
                        s_new.get("speaker_id"),
                        s_new["speaker_name"],
                        s_new["cluster_label"],
                        s_new["confidence"],
                        s_new["match_state"],
                        s_new.get("suggested_speaker_id") or "",
                        s_new.get("suggested_speaker_name") or "",
                        s_new["rms_db"],
                        json.dumps(s_new.get("embedding") or []),
                        sv_tag,
                        s_orig["id"],
                    ),
                )

    return {"sv_model": sv_tag, "speakers": DB.list_speakers(), "session": DB.get_session_detail(session_id)}


def _inbox_watcher_loop() -> None:
    """Scriberr-style Drop-Folder Daemon: monitors data/inbox_watch/ for newly dropped audio files."""
    size_snapshot: Dict[Path, int] = {}
    while True:
        time.sleep(4.0)
        try:
            candidates = [
                p for p in sorted(INBOX_WATCH_DIR.iterdir())
                if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS and not p.name.startswith(".")
            ]
            ready_files: List[Path] = []
            current_seen: Dict[Path, int] = {}
            for p in candidates:
                sz = p.stat().st_size
                if sz <= 0:
                    continue
                current_seen[p] = sz
                # File size stable across two consecutive 4-second ticks -> copy complete
                if size_snapshot.get(p) == sz:
                    ready_files.append(p)
            size_snapshot = current_seen

            if ready_files:
                eng = CFG["engines"]
                default_eng = (
                    "qwen3_asr"
                    if (eng.get("qwen3_asr_python") and Path(eng["qwen3_asr_python"]).is_file())
                    else "funasr"
                )
                ingest_audio_files_pipeline(
                    ready_files,
                    title=f"自动收件箱导入 ({ready_files[0].stem})",
                    mode="standard",
                    asr_engine=default_eng,
                    scene_hint="auto",
                    delete_device_originals=False,
                    skip_llm=True,
                )
                for p in ready_files:
                    dst = INBOX_PROCESSED_DIR / f"{int(time.time())}_{p.name}"
                    shutil.move(str(p), str(dst))
                    size_snapshot.pop(p, None)
        except Exception:
            pass


@app.on_event("startup")
def _start_background_watcher() -> None:
    if os.environ.get("DAYTRACE_INPROC_AGENT") == "1":
        return
    t = threading.Thread(target=_inbox_watcher_loop, name="daytrace-inbox-watcher", daemon=True)
    t.start()


# ---------- Personal SaaS OS Endpoints (Today Hub, Inbox, People CRM, FDE Bench, Board Media & Cram Sheets) ----------
@app.get("/api/personal/today")
def api_get_personal_today(date: str = "", demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
        th = boot["today_hub"]
        if date.strip():
            hit = next((x for x in th["horizon_days"] if x["record_date"] == date.strip()), None)
            if hit:
                th["selected_date"] = hit["record_date"]
                th["selected_day"] = hit
                wk_done = [
                    x["record_date"]
                    for x in th["horizon_days"]
                    if x["iso_week_key"] == hit["iso_week_key"] and x.get("workout_done")
                ]
                th["workout_summary"] = {
                    **th["workout_summary"],
                    "week_key": hit["iso_week_key"],
                    "done_count": len(wk_done),
                    "selected_date": hit["record_date"],
                    "selected_day_done": bool(hit.get("workout_done")),
                    "done_dates": wk_done,
                }
        return {"today_hub": th}
    return {"today_hub": build_today_hub_payload(DB, CFG.get("context_plugins") or {}, target_date_str=date.strip(), full_cfg=CFG)}


@app.patch("/api/personal/focus")
def api_patch_personal_focus(req: FocusPatchRequest) -> Dict[str, Any]:
    try:
        res = patch_focus_md_minimal(
            DB,
            UNDO,
            CFG.get("context_plugins") or {},
            doing=req.doing,
            next_step=req.next_step,
            deadlines=req.deadlines,
            blocked=req.blocked,
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "ok": True,
        "undo_token": res["undo_token"],
        "today_hub": build_today_hub_payload(DB, CFG.get("context_plugins") or {}, full_cfg=CFG),
    }


@app.post("/api/personal/decisions")
def api_append_personal_decision(req: DecisionAppendRequest) -> Dict[str, Any]:
    try:
        res = append_decision_md_minimal(
            DB,
            UNDO,
            CFG.get("context_plugins") or {},
            title=req.title,
            summary=req.summary,
            reason=req.reason,
            overturn_if=req.overturn_if,
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "ok": True,
        "undo_token": res["undo_token"],
        "today_hub": build_today_hub_payload(DB, CFG.get("context_plugins") or {}, full_cfg=CFG),
    }


@app.post("/api/personal/flexible-block")
def api_toggle_flexible_block(req: FlexibleBlockToggleRequest) -> Dict[str, Any]:
    DB.toggle_flexible_block(
        week_key=req.week_key,
        record_date=req.record_date,
        slot_label=req.slot_label,
        kind=req.kind,
        title=req.title,
        action=req.action,
    )
    return {"today_hub": build_today_hub_payload(DB, CFG.get("context_plugins") or {}, target_date_str=req.record_date, full_cfg=CFG)}


@app.get("/api/personal/inbox")
def api_list_inbox(bucket: str = "", include_archived: int = 0, demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
        th = boot.get("today_hub") or {}
        return {
            "inbox_items": th.get("inbox_items") or [],
            "archived_inbox_items": th.get("archived_inbox_items") or [],
        }
    return {
        "inbox_items": DB.list_inbox_items(bucket=bucket, include_archived=bool(include_archived)),
        "archived_inbox_items": DB.list_archived_inbox_items(),
    }


@app.post("/api/personal/inbox")
def api_create_inbox(req: InboxCreateRequest) -> Dict[str, Any]:
    try:
        items = DB.add_inbox_item(
            title=req.title,
            bucket=req.bucket,
            note=req.note,
            priority=req.priority,
            source_session_id=req.source_session_id,
            source_seg_id=req.source_seg_id,
            source_start_ms=req.source_start_ms,
            source_time_label=req.source_time_label,
            source_quote=req.source_quote,
            source_title=req.source_title,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"inbox_items": items, "archived_inbox_items": DB.list_archived_inbox_items()}


@app.patch("/api/personal/inbox/{item_id}")
def api_patch_inbox(item_id: int, req: InboxPatchRequest) -> Dict[str, Any]:
    items = DB.update_inbox_item(
        item_id,
        status=req.status,
        bucket=req.bucket,
        title=req.title,
        note=req.note,
        priority=req.priority,
    )
    return {"inbox_items": items, "archived_inbox_items": DB.list_archived_inbox_items()}


@app.delete("/api/personal/inbox/{item_id}")
def api_delete_inbox(item_id: int) -> Dict[str, Any]:
    undo_token = UNDO.snapshot_delete_inbox(item_id)
    items = DB.delete_inbox_item(item_id)
    return {
        "inbox_items": items,
        "archived_inbox_items": DB.list_archived_inbox_items(),
        "undo_token": undo_token,
    }


@app.post("/api/personal/inbox/archive-done")
def api_archive_done_inbox(req: InboxArchiveRequest) -> Dict[str, Any]:
    with DB.connect() as conn:
        done_rows = [dict(r) for r in conn.execute("SELECT * FROM personal_inbox WHERE status = 'done'").fetchall()]
    if not done_rows:
        return {
            "archived_count": 0,
            "inbox_items": DB.list_inbox_items(),
            "archived_inbox_items": DB.list_archived_inbox_items(),
            "undo_token": None,
        }

    ctx_cfg = CFG.get("context_plugins") or {}
    focus_p: Optional[Path] = None
    if req.write_flow_log:
        try:
            cand_p = resolve_personal_paths(ctx_cfg).get("focus_md")
            if cand_p and cand_p.is_file():
                focus_p = cand_p
        except Exception:
            focus_p = None

    undo_token = UNDO.snapshot_archive_inbox(done_rows, file_path=focus_p)
    for r in done_rows:
        DB.update_inbox_item(int(r["id"]), status="archived")

    if req.write_flow_log:
        summary_txt = "清掉暂存事项：" + "；".join(str(r["title"]) for r in done_rows[:6])
        try:
            append_flow_log_minimal(DB, None, ctx_cfg, summary_txt)
        except Exception:
            pass

    return {
        "archived_count": len(done_rows),
        "inbox_items": DB.list_inbox_items(),
        "archived_inbox_items": DB.list_archived_inbox_items(),
        "today_hub": build_today_hub_payload(DB, ctx_cfg, full_cfg=CFG),
        "undo_token": undo_token,
    }


@app.post("/api/personal/voice-card/{card_id}/triage")
def api_triage_voice_card(card_id: int, req: VoiceCardTriageRequest) -> Dict[str, Any]:
    if req.notice_key.strip() or card_id < 0:
        nkey = req.notice_key.strip()
        sf = state_file_path(CFG)
        undo_token = UNDO.snapshot_file_patch(sf, f"已处理课堂通知「{req.title.strip()[:16]}」") if sf.is_file() else None
        created_id = triage_classroom_notice(
            DB,
            CFG,
            notice_key=nkey,
            title=req.title.strip(),
            action=req.action,
            source_session_id=req.source_session_id,
            source_seg_id=req.source_seg_id,
            source_start_ms=req.source_start_ms,
            source_time_label=req.source_time_label,
            source_quote=req.source_quote,
            source_title=req.source_title,
        )
        if nkey:
            undo_token = UNDO.snapshot_class_notice_triage(sf, nkey, req.title.strip(), created_inbox_id=created_id)
        return {
            "ok": True,
            "undo_token": undo_token,
            "today_hub": build_today_hub_payload(
                DB, CFG.get("context_plugins") or {}, target_date_str=req.selected_date.strip(), full_cfg=CFG
            ),
        }

    with DB.connect() as conn:
        row = conn.execute("SELECT * FROM insight_cards WHERE id = ?", (card_id,)).fetchone()
        sess_row = (
            conn.execute("SELECT title FROM sessions WHERE id = ?", (row["session_id"],)).fetchone()
            if row
            else None
        )
    if not row:
        raise HTTPException(status_code=404, detail="找不到该语音待办卡片")

    created_inbox_id: Optional[int] = None
    if req.action == "to_inbox":
        bucket = req.bucket.strip() or ("agent_task" if row["category"] == "agent_task" else "personal_todo")
        items = DB.add_inbox_item(
            title=row["title"],
            bucket=bucket,
            note=row["body"] or "",
            source_session_id=row["session_id"],
            source_time_label=row["wall_time"] or "",
            source_quote=row["evidence_quote"] or row["body"] or "",
            source_title=(sess_row["title"] if sess_row else ""),
        )
        if items:
            created_inbox_id = max(int(x["id"]) for x in items)

    undo_token = UNDO.snapshot_voice_card_triage(card_id, created_inbox_id=created_inbox_id)
    with DB.connect() as conn:
        conn.execute("UPDATE insight_cards SET exported = 1 WHERE id = ?", (card_id,))

    return {
        "ok": True,
        "undo_token": undo_token,
        "today_hub": build_today_hub_payload(
            DB, CFG.get("context_plugins") or {}, target_date_str=req.selected_date.strip(), full_cfg=CFG
        ),
    }


@app.post("/api/personal/voice-card/batch-dismiss")
def api_batch_dismiss_notices(req: BatchDismissNoticesRequest) -> Dict[str, Any]:
    sf = state_file_path(CFG)
    if not sf.is_file():
        sf.write_text("{}", encoding="utf-8")
    undo_token = UNDO.snapshot_file_patch(sf, f"已批量忽略 {len(req.notice_keys)} 条课堂通知")
    batch_dismiss_classroom_notices(CFG, req.notice_keys)
    return {
        "ok": True,
        "undo_token": undo_token,
        "today_hub": build_today_hub_payload(
            DB, CFG.get("context_plugins") or {}, target_date_str=req.selected_date.strip(), full_cfg=CFG
        ),
    }


@app.get("/api/changelog")
def api_get_changelog(demo: int = 0) -> Dict[str, Any]:
    return build_changelog_payload(DB, demo_mode=(demo == 1))


@app.get("/api/mods")
def api_get_mods(demo: int = 0) -> Dict[str, Any]:
    return build_public_mods_payload(CFG, demo_mode=(demo == 1))


@app.post("/api/mods/toggle")
def api_toggle_mod(req: ModToggleRequest) -> Dict[str, Any]:
    try:
        res = toggle_mod_enabled(CFG, req.mod_id.strip(), req.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    res["prompt_templates"] = get_effective_prompt_templates(DB, CFG, demo_mode=False)
    return res


@app.patch("/api/mods/preferences")
def api_patch_mod_preferences(req: ModPreferencesUpdateRequest) -> Dict[str, Any]:
    return update_layout_and_theme(CFG, today_widgets=req.today_widgets, theme=req.theme)


@app.post("/api/personal/workout-step")
def api_step_workout_counter(req: WorkoutStepRequest) -> Dict[str, Any]:
    wk = req.week_key.strip()
    rdate = req.record_date.strip() or dt.date.today().strftime("%Y-%m-%d")
    try:
        d_obj = dt.date.fromisoformat(rdate)
        eff_wk = f"{d_obj.isocalendar()[0]}-W{d_obj.isocalendar()[1]:02d}"
    except ValueError:
        eff_wk = wk

    with DB.connect() as conn:
        day_rows = conn.execute(
            "SELECT id, done FROM flexible_blocks WHERE record_date = ? AND kind = 'workout' ORDER BY id DESC",
            (rdate,),
        ).fetchall()
        if req.delta > 0:
            if day_rows:
                conn.execute(
                    "UPDATE flexible_blocks SET done = 1, week_key = ? WHERE record_date = ? AND kind = 'workout'",
                    (eff_wk, rdate),
                )
            else:
                conn.execute(
                    "INSERT INTO flexible_blocks (week_key, record_date, slot_label, kind, title, done, created_at) "
                    "VALUES (?, ?, ?, 'workout', '单日健身打卡', 1, ?)",
                    (eff_wk, rdate, f"checkin_{rdate}", now_iso()),
                )
        elif req.delta < 0:
            if day_rows:
                conn.execute("DELETE FROM flexible_blocks WHERE record_date = ? AND kind = 'workout'", (rdate,))
            else:
                wk_rows = conn.execute(
                    "SELECT id FROM flexible_blocks WHERE week_key = ? AND kind = 'workout' ORDER BY id DESC LIMIT 1",
                    (eff_wk,),
                ).fetchall()
                if wk_rows:
                    conn.execute("DELETE FROM flexible_blocks WHERE id = ?", (wk_rows[0]["id"],))

    return {"today_hub": build_today_hub_payload(DB, CFG.get("context_plugins") or {}, target_date_str=rdate, full_cfg=CFG)}


@app.get("/api/widget/summary")
def api_get_widget_summary(demo: int = 0) -> Dict[str, Any]:
    """Ultra-lightweight (<2KB) endpoint for Desktop Frosted Widget, iOS WidgetKit & ESP32 Desk Dock."""
    th = (
        build_demo_bootstrap_payload(CFG, CURRENT_VERSION)["today_hub"]
        if demo == 1
        else build_today_hub_payload(DB, CFG.get("context_plugins") or {}, full_cfg=CFG)
    )
    sel = th["selected_day"]
    core_classes = [
        {
            "subject_name": c["subject_name"],
            "start_hm": c["start_hm"],
            "end_hm": c["end_hm"],
            "room": c["room"],
            "imported_count": c.get("imported_count", 0),
        }
        for c in (sel.get("classes") or [])
        if c.get("is_core_course", True)
    ]
    todos = [
        {"id": it["id"], "title": it["title"], "done": it["status"] == "done"}
        for it in (th.get("inbox_items") or [])[:8]
    ]
    running_jobs = [] if demo == 1 else [t for t in TASKS.list_tasks() if t["status"] in ("queued", "running")]
    return {
        "version": CURRENT_VERSION,
        "today_iso": th["today_iso"],
        "weekday_zh": sel["weekday_zh"],
        "week_no": sel["week_no"],
        "iso_week_key": sel["iso_week_key"],
        "workout_done": th["workout_summary"]["done_count"],
        "workout_target": th["workout_summary"]["target_count"],
        "core_classes": core_classes,
        "todos": todos,
        "focus_doing": th["focus_card"]["focus"].get("doing", ""),
        "focus_deadlines": th["focus_card"]["focus"].get("deadlines", ""),
        "running_task_count": len(running_jobs),
    }


@app.post("/api/hardware/todo-toggle")
def api_hardware_toggle_todo(req: HardwareTodoToggleRequest) -> Dict[str, Any]:
    items = DB.list_inbox_items()
    hit = next((x for x in items if int(x["id"]) == int(req.item_id)), None)
    if not hit:
        raise HTTPException(status_code=404, detail="找不到该待办项")
    next_done = req.done if req.done is not None else (hit["status"] != "done")
    DB.update_inbox_item(int(req.item_id), status="done" if next_done else "pending")
    return api_get_widget_summary()


@app.post("/api/hardware/bookmark")
def api_hardware_drop_bookmark(req: HardwareBookmarkRequest) -> Dict[str, Any]:
    """Receive a physical silent key-press timestamp bookmark from an ESP32 classroom/interview node."""
    now_dt = dt.datetime.now()
    rdate = req.record_date.strip() or now_dt.strftime("%Y-%m-%d")
    wtime = req.wall_time.strip() or now_dt.strftime("%H:%M:%S")
    title = f"[{wtime}] {req.label.strip() or '实体键打标'}"
    if req.note.strip():
        title += f"：{req.note.strip()}"
    DB.add_inbox_item(title=title, bucket="personal_todo", note=f"来源：{req.device_id} ({rdate})")
    return {"ok": True, "recorded_at": f"{rdate} {wtime}", "title": title}


@app.get("/favicon.ico", include_in_schema=False)
@app.get("/favicon.svg", include_in_schema=False)
def serve_favicon() -> Response:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36" fill="none">'
        '<defs>'
        '<linearGradient id="g" x1="4" y1="2" x2="32" y2="34" gradientUnits="userSpaceOnUse">'
        '<stop offset="0%" stop-color="#2A2E39"/><stop offset="55%" stop-color="#171A22"/><stop offset="100%" stop-color="#0E1016"/>'
        '</linearGradient>'
        '</defs>'
        '<rect x="1" y="1" width="34" height="34" rx="9.5" fill="url(#g)"/>'
        '<path d="M7.8 20.6A10.6 10.6 0 0 1 28.2 20.6" stroke="rgba(255,255,255,0.28)" stroke-width="1.35" stroke-linecap="round"/>'
        '<g stroke="#ffffff" stroke-width="2.2" stroke-linecap="round">'
        '<line x1="10.2" y1="18.2" x2="10.2" y2="23.4" stroke-opacity="0.68"/>'
        '<line x1="14.1" y1="14.0" x2="14.1" y2="25.2" stroke-opacity="0.92"/>'
        '<line x1="18.0" y1="11.2" x2="18.0" y2="26.5" stroke-width="2.4"/>'
        '<line x1="21.9" y1="15.2" x2="21.9" y2="24.6" stroke-opacity="0.88"/>'
        '<line x1="25.8" y1="17.6" x2="25.8" y2="22.8" stroke-opacity="0.64"/>'
        '</g>'
        '<circle cx="18" cy="7.2" r="2.2" fill="#0071E3"/>'
        '<circle cx="18" cy="7.2" r="0.95" fill="#ffffff" fill-opacity="0.9"/>'
        '</svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/manifest.webmanifest", include_in_schema=False)
def serve_manifest() -> Response:
    mf = FRONTEND_DIST / "manifest.webmanifest"
    if not mf.is_file():
        mf = PROJECT_ROOT / "frontend" / "public" / "manifest.webmanifest"
    if mf.is_file():
        return FileResponse(str(mf), media_type="application/manifest+json")
    return JSONResponse({"name": "DayTrace · 昼迹", "short_name": "DayTrace", "display": "standalone", "start_url": "/"})


@app.get("/{icon_name:regex(^(icon-192|icon-512|apple-touch-icon)\\.png$)}", include_in_schema=False)
def serve_pwa_png_icon(icon_name: str) -> Response:
    for base_d in (FRONTEND_DIST, PROJECT_ROOT / "frontend" / "public"):
        cand = base_d / icon_name
        if cand.is_file():
            return FileResponse(str(cand), media_type="image/png")
    raise HTTPException(status_code=404, detail="Icon not found")


@app.get("/api/personal/preview-md")
def api_preview_personal_md(key: str, demo: int = 0) -> Dict[str, Any]:
    paths = resolve_personal_paths({} if demo == 1 else (CFG.get("context_plugins") or {}))
    allowed = {"people_md", "focus_md", "decisions_md", "projects_md", "stack_md"}
    if key not in allowed or key not in paths:
        raise HTTPException(status_code=403, detail="不允许读取该文件键名")
    target = paths[key]
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"文件不存在: {target.name}")
    return {
        "key": key,
        "name": target.name,
        "path": target.name,
        "content": target.read_text(encoding="utf-8", errors="replace"),
    }


@app.get("/api/personal/people")
def api_get_people_hub(demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        return build_people_hub(DB, {}, demo_mode=True)
    return build_people_hub(DB, CFG.get("context_plugins") or {})


@app.post("/api/personal/people")
def api_upsert_person_profile(req: PersonProfileUpsertRequest) -> Dict[str, Any]:
    from .personal_os import assert_no_forbidden_jargon

    try:
        assert_no_forbidden_jargon(req.name, req.group, req.role, req.org, req.comm_rule, *req.notes, *req.tags)
        DB.upsert_person_profile(
            name=req.name,
            prev_name=req.prev_name,
            group_name=req.group,
            role=req.role,
            org=req.org,
            comm_rule=req.comm_rule,
            notes=req.notes,
            tags=req.tags,
            color=req.color,
            speaker_id=req.speaker_id,
            is_wearer=req.is_wearer,
            archived=req.archived,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "people_hub": build_people_hub(DB, CFG.get("context_plugins") or {}),
        "speakers": DB.list_speakers(),
    }


@app.post("/api/personal/people/archive")
def api_archive_person_profile(req: PersonArchiveRequest) -> Dict[str, Any]:
    try:
        DB.set_person_archived(
            name=req.name,
            archived=req.archived,
            fallback_group=req.group,
            fallback_role=req.role,
            fallback_comm_rule=req.comm_rule,
            fallback_notes=req.notes,
            fallback_color=req.color,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "people_hub": build_people_hub(DB, CFG.get("context_plugins") or {}),
        "speakers": DB.list_speakers(),
    }


@app.post("/api/personal/people/translate")
def api_translate_person_msg(req: PersonTranslateRequest, demo: int = 0) -> Dict[str, Any]:
    try:
        return translate_message_for_person(
            person_name=req.person_name,
            comm_rule=req.comm_rule,
            role_desc=req.role_desc,
            raw_tech_note=req.raw_tech_note,
            llm_cfg={} if demo == 1 else (CFG.get("llm") or {}),
            demo_mode=(demo == 1),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/personal/fde")
def api_get_fde_bench(mod_id: str = "", demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        return build_demo_fde_bench_payload()
    return build_fde_bench_payload(DB, CFG, mod_id=mod_id.strip())


@app.get("/api/personal/fde/entity")
def api_query_domain_entity(q: str, mod_id: str = "", demo: int = 0) -> Dict[str, Any]:
    if not q.strip():
        raise HTTPException(status_code=400, detail="检索词不能为空")
    if demo == 1:
        return query_demo_bench_entity(q.strip())
    return query_domain_bench_entity(DB, CFG, q.strip(), mod_id=mod_id.strip())


@app.post("/api/personal/fde/check/{session_id}")
def api_run_fde_session_check(session_id: str, mod_id: str = "") -> Dict[str, Any]:
    try:
        res = run_session_domain_factcheck(DB, CFG, session_id, CFG.get("llm") or {}, mod_id=mod_id.strip())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {
        **res,
        "fde_bench": build_fde_bench_payload(DB, CFG, mod_id=mod_id.strip()),
        "session": DB.get_session_detail(session_id),
    }


@app.post("/api/sessions/{session_id}/media")
async def api_upload_session_media(
    session_id: str,
    files: List[UploadFile] = File(...),
    offset_ms: Optional[int] = Form(None),
    caption: str = Form(""),
    last_modified_list: str = Form("[]"),
) -> Dict[str, Any]:
    try:
        lm_arr = json.loads(last_modified_list or "[]")
    except Exception:
        lm_arr = []

    uploaded_tuples = []
    for idx, uf in enumerate(files):
        raw_b = await uf.read()
        lm = int(lm_arr[idx]) if idx < len(lm_arr) and lm_arr[idx] else None
        uploaded_tuples.append((uf.filename or f"board_{idx + 1}.jpg", raw_b, lm))

    try:
        created = ingest_session_board_media(
            DB,
            DATA_DIR,
            session_id,
            uploaded_tuples,
            manual_offset_ms=offset_ms,
            caption_hint=caption,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"created": created, "session": DB.get_session_detail(session_id)}


@app.get("/api/sessions/{session_id}/media/{media_id}/file")
def api_get_session_media_file(session_id: str, media_id: int) -> FileResponse:
    with DB.connect() as conn:
        row = conn.execute(
            "SELECT * FROM session_media WHERE id = ? AND session_id = ?",
            (media_id, session_id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="找不到配图记录")
    sess_dir = _safe_session_dir(session_id)
    fp = (sess_dir / row["file_rel_path"]).resolve()
    if not fp.is_relative_to(sess_dir) or not fp.is_file():
        raise HTTPException(status_code=404, detail="配图原文件不存在")
    return FileResponse(str(fp))


@app.patch("/api/media/{media_id}")
def api_patch_session_media(media_id: int, req: MediaPatchRequest) -> Dict[str, Any]:
    sid = DB.update_session_media(media_id, offset_ms=req.offset_ms, time_label=req.time_label, caption=req.caption)
    if not sid:
        raise HTTPException(status_code=404, detail="找不到配图记录")
    return {"session": DB.get_session_detail(sid)}


@app.delete("/api/media/{media_id}")
def api_delete_session_media(media_id: int) -> Dict[str, Any]:
    undo_token = UNDO.snapshot_delete_media(media_id)
    with DB.connect() as conn:
        row = conn.execute("SELECT session_id, file_rel_path FROM session_media WHERE id = ?", (media_id,)).fetchone()
    sid = DB.delete_session_media(media_id)
    if not sid or not row:
        raise HTTPException(status_code=404, detail="找不到配图记录")
    sess_dir = _safe_session_dir(sid)
    fp = (sess_dir / row["file_rel_path"]).resolve()
    if fp.is_relative_to(sess_dir):
        fp.unlink(missing_ok=True)
    return {"session": DB.get_session_detail(sid), "undo_token": undo_token}


@app.post("/api/study/courseware-terms")
async def api_extract_courseware_terms(
    file: UploadFile = File(...),
    subject_name: str = Form("专业课程"),
) -> Dict[str, Any]:
    raw_b = await file.read()
    try:
        return extract_courseware_terms(
            raw_b,
            file.filename or "courseware.pdf",
            subject_name.strip(),
            DB,
            CFG.get("llm") or {},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/study/cram-sheet")
def api_synthesize_cram_sheet(req: CramSheetRequest) -> Dict[str, Any]:
    try:
        sheet = synthesize_subject_cram_sheet(DB, req.subject_name, CFG.get("llm") or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"cram_sheet": sheet, "study_hub": build_study_hub_overview(DB)}


class MergeSecondaryWebRequest(BaseModel):
    secondary_session_id: str
    note: str = ""


class SubjectResourceSaveRequest(BaseModel):
    subject_name: str
    folder_paths: List[str]
    notes: str = ""


class LessonPlanExportRequest(BaseModel):
    plan_id: str


@app.post("/api/sessions/{primary_id}/merge-secondary")
def api_merge_secondary_session(primary_id: str, req: MergeSecondaryWebRequest) -> Dict[str, Any]:
    try:
        merged = merge_secondary_session_into_primary(
            DB,
            data_dir=DATA_DIR,
            primary_id=primary_id,
            secondary_id=req.secondary_session_id,
            note=req.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        **merged,
        "session": DB.get_session_detail(primary_id),
        "sessions": DB.list_sessions(),
        "days": list_recorded_days(DB, include_study=False),
        "days_with_study": list_recorded_days(DB, include_study=True),
        "study_hub": build_study_hub_overview(DB),
    }


@app.get("/api/study/resources")
def api_list_subject_resources(subject: str = "", demo: int = 0) -> Dict[str, Any]:
    if demo == 1:
        boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
        res_map = (boot.get("study_hub") or {}).get("subject_resources") or {}
        if subject.strip():
            return {"resource": res_map.get(subject.strip())}
        return {"resources": list(res_map.values())}
    if subject.strip():
        return {"resource": DB.get_subject_resource(subject.strip())}
    return {"resources": DB.list_subject_resources()}


class SubjectResourceRescanRequest(BaseModel):
    subject_name: str


@app.post("/api/study/resources")
def api_save_subject_resources(req: SubjectResourceSaveRequest) -> Dict[str, Any]:
    try:
        res = index_subject_resource_folders(
            DB,
            subject_name=req.subject_name,
            folder_paths=req.folder_paths,
            notes=req.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"resource": res, "study_hub": build_study_hub_overview(DB)}


@app.post("/api/study/resources/rescan")
def api_rescan_subject_resources(req: SubjectResourceRescanRequest) -> Dict[str, Any]:
    try:
        out = rescan_subject_resources(DB, req.subject_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        **out,
        "study_hub": build_study_hub_overview(DB),
    }


@app.get("/api/study/resources/file")
def api_preview_subject_resource_file(
    subject: str = Query(...),
    index: int = Query(..., ge=0),
    demo: int = 0,
) -> Response:
    if demo == 1:
        raise HTTPException(status_code=403, detail="演示模式下不提供宿主机本地文档预览")
    res = DB.get_subject_resource(subject.strip())
    if not res:
        raise HTTPException(status_code=404, detail="该科目尚未绑定外部资料库")
    files = res.get("indexed_files") or []
    if index >= len(files):
        raise HTTPException(status_code=404, detail="资料索引越界")
    entry = files[index]
    fp = Path(entry.get("path") or "").resolve()
    # Strict allowlist verification: only serve exact files indexed under bound subject folders
    allowed_roots = [Path(r).resolve() for r in (res.get("folder_paths") or []) if r]
    if not fp.is_file() or not any(fp == root or fp.is_relative_to(root) for root in allowed_roots):
        raise HTTPException(status_code=403, detail="资料路径不在已绑定的科目资料目录内")
    return FileResponse(str(fp), filename=fp.name, content_disposition_type="inline")


@app.post("/api/study/lesson-plans/export-markdown")
def api_export_lesson_plan_md(req: LessonPlanExportRequest, demo: int = 0) -> Dict[str, Any]:
    pid = req.plan_id.strip()
    if demo == 1 or pid.startswith("demo_plan_"):
        boot = build_demo_bootstrap_payload(CFG, CURRENT_VERSION)
        plans = (boot.get("study_hub") or {}).get("lesson_plans") or []
        picked = next((p for p in plans if p.get("id") == pid), plans[0] if plans else None)
        if not picked:
            raise HTTPException(status_code=404, detail="找不到演示教案")
        md_lines = [
            f"# [{picked['subject_name']}] {picked['title']}",
            "",
            f"> {picked.get('summary') or ''}",
            "",
            *[f"## {s['title']}\n\n{s.get('summary') or ''}\n" for s in (picked.get("sections") or [])],
        ]
        return {"path": f"demo_exports/{pid}.md", "markdown": "\n".join(md_lines) + "\n"}
    try:
        return export_lesson_plan_markdown(DB, DATA_DIR, pid)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.delete("/api/study/lesson-plans/{plan_id}")
def api_delete_lesson_plan(plan_id: str) -> Dict[str, Any]:
    ok = DB.delete_lesson_plan(plan_id)
    if not ok:
        raise HTTPException(status_code=404, detail="找不到该教案")
    return {"ok": True, "study_hub": build_study_hub_overview(DB)}


@app.get("/api/sessions/{session_id}/export-study-pdf")
def api_export_session_study_long_pdf(
    session_id: str,
    include_boards: int = 1,
    demo: int = 0,
) -> Response:
    if demo == 1 or session_id.startswith("demo_sess_"):
        raise HTTPException(status_code=403, detail="演示模式下不执行宿主机本地 PDF 写入，请切回本地工作台导出")
    try:
        meta = export_session_study_long_pdf(
            DB,
            DATA_DIR,
            session_id=session_id.strip(),
            include_boards=bool(include_boards),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return FileResponse(
        meta["path"],
        media_type="application/pdf",
        filename=meta["filename"],
        content_disposition_type="attachment",
    )


@app.get("/api/study/lesson-plans/{plan_id}/export-pdf")
def api_export_lesson_plan_long_pdf(
    plan_id: str,
    include_answers: int = 1,
    demo: int = 0,
) -> Response:
    if demo == 1 or plan_id.startswith("demo_plan_"):
        raise HTTPException(status_code=403, detail="演示模式下不执行宿主机本地 PDF 写入，请切回本地工作台导出")
    try:
        meta = export_lesson_plan_long_pdf(
            DB,
            DATA_DIR,
            plan_id=plan_id.strip(),
            include_answers=bool(include_answers),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return FileResponse(
        meta["path"],
        media_type="application/pdf",
        filename=meta["filename"],
        content_disposition_type="attachment",
    )


@app.get("/api/study/export-pdf")
def api_export_subject_compiled_long_pdf(
    subject: str = Query(default=""),
    include_boards: int = 1,
    demo: int = 0,
) -> Response:
    if demo == 1:
        raise HTTPException(status_code=403, detail="演示模式下不执行宿主机本地 PDF 写入，请切回本地工作台导出")
    try:
        meta = export_subject_compiled_long_pdf(
            DB,
            DATA_DIR,
            subject_name=subject.strip(),
            include_boards=bool(include_boards),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return FileResponse(
        meta["path"],
        media_type="application/pdf",
        filename=meta["filename"],
        content_disposition_type="attachment",
    )


app.include_router(create_agent_router(DB, CFG, ingest_audio_files_pipeline))
