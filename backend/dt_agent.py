#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
dt_agent.py —— DayTrace · 昼迹 Agent 双模客户端与 Stdio MCP 服务端

核心特性：
- 在线 / 离线自适应双通道（HTTP :8320 优先 -> 离线进程内直调兜底）：
  遵守「不做开机自启」规矩：当 :8320 Web 服务在线时走 HTTP（~4ms）；
  当 :8320 未启动时自动在进程内挂载 FastAPI 路由读写 daytrace.db，无需先手工起服务！
- 两种调用形态合一：
  1) Antigravity / Claude Code Stdio MCP Server：
     python backend/dt_agent.py --mcp
  2) 命令行 CLI（适合脚本批处理、定时自动化或无 MCP 环境）：
     python backend/dt_agent.py manifest
     python backend/dt_agent.py briefing
     python backend/dt_agent.py search "矩阵对角化"
     python backend/dt_agent.py session sess_20261128_194301_124
     python backend/dt_agent.py day 2026-11-28
     python backend/dt_agent.py queue
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

from backend.config import load_config  # noqa: E402

_CFG = load_config()
_HOST = _CFG.get("host", "127.0.0.1")
_PORT = int(_CFG.get("port", 8320))
HTTP_BASE = f"http://{_HOST}:{_PORT}"
_inproc_client = None


def _port_alive(host: str = _HOST, port: int = _PORT) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.35)
        return s.connect_ex((host, port)) == 0


def _get_inproc_client():
    global _inproc_client
    if _inproc_client is None:
        os.environ["DAYTRACE_INPROC_AGENT"] = "1"
        from fastapi.testclient import TestClient
        import backend.app as dt_app

        _inproc_client = TestClient(dt_app.app)
    return _inproc_client


def call_daytrace(
    method: str,
    path: str,
    params: Optional[Dict[str, Any]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    timeout_s: float = 180.0,
) -> Dict[str, Any]:
    """统一请求入口：:8320 在线走 HTTP，离线自动回退进程内直调。"""
    method = method.upper()
    clean_params = {
        k: ("true" if v is True else ("false" if v is False else v))
        for k, v in (params or {}).items()
        if v is not None and v != ""
    }

    if _port_alive():
        url = f"{HTTP_BASE}{path}"
        if clean_params:
            url += "?" + urllib.parse.urlencode(clean_params)
        data = None
        headers = {"Accept": "application/json"}
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                if isinstance(payload, dict):
                    payload["_transport"] = f"http:{_PORT}"
                return payload
        except urllib.error.HTTPError as e:
            err_txt = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {e.code} {path}: {err_txt}") from e
        except urllib.error.URLError:
            pass  # 回退至进程内直调

    client = _get_inproc_client()
    resp = client.request(method, path, params=clean_params, json=json_body)
    if resp.status_code >= 400:
        raise RuntimeError(f"InProc {resp.status_code} {path}: {resp.text}")
    payload = resp.json()
    if isinstance(payload, dict):
        payload["_transport"] = "direct-inproc"
    return payload


# ---------------------------------------------------------------------------
# MCP 工具定义与动作分发
# ---------------------------------------------------------------------------
TOOL_DEF = {
    "name": "daytrace",
    "description": (
        "DayTrace · 昼迹个人随身录音、长期声纹库与每日复盘工作台官方 Agent 接口（自动兼容 :8320 在线与离线进程内直调）。"
        "支持动作："
        "manifest=查看声学引擎状态（Qwen3-ASR/ForcedAligner/ERes2NetV2）、已建档声纹人物与协议边界；"
        "briefing=一跳获取近期录音列表、语音口令重点与待办/Agent工单总览（<6KB）；"
        "search=跨日期检索全部课堂/访谈/日常录音原话，返回精确毫秒时间戳、说话人与上下句；"
        "list_sessions=按日期/场景/关键词筛选录音批次；"
        "get_session=读取单场智能纪要与合并段落转写包（默认 compact=true 节省 70% 上下文）；"
        "get_day=读取指定日期全天跨场次 DayPacket 与单日汇总看板；"
        "action_queue=拉取『交给AI / 晚上跑一下』语音工单、承诺待办与 FDE 核查项；"
        "refine_context=拉取单场外部 Agent 精炼上下文包（含声学质量诊断、同日双机位对照批次、前序课程摘要与个人主线）；"
        "writeback_study=校验并写回外部 Agent 精修版学习讲义（含公式语法校验、按句转写纠错与存疑时段标注）；"
        "writeback_general=校验并写回外部 Agent 精修版通用复盘纪要、卡片与按句转写纠错；"
        "writeback_card=向指定批次写回 Agent 核查卡片、回执完成工单或沉淀固定错词修正；"
        "writeback_day_report=向指定日期写回外部 Agent 生成的单日复盘报告 JSON；"
        "upsert_lexicon=新增拼音模糊热词或固定错词映射；"
        "ingest_audio=触发本地音频或文件夹的 GPU 转写与逐字声纹分轨。"
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "manifest",
                    "briefing",
                    "search",
                    "list_sessions",
                    "get_session",
                    "get_day",
                    "action_queue",
                    "refine_context",
                    "writeback_study",
                    "writeback_general",
                    "merge_sessions",
                    "bind_subject_resources",
                    "rescan_resources",
                    "read_courseware",
                    "lesson_context",
                    "writeback_lesson_plan",
                    "writeback_card",
                    "writeback_day_report",
                    "upsert_lexicon",
                    "ingest_audio",
                    "today_hub",
                    "study_hub",
                    "vocab_book",
                    "inbox_add",
                ],
                "description": "要执行的 DayTrace 协议动作",
            },
            "q": {
                "type": "string",
                "description": "search / list_sessions 检索关键词（如 '结构公差'、'矩阵对角化'）",
            },
            "session_id": {
                "type": "string",
                "description": "目标录音批次 ID（如 sess_20261128_194301_124）",
            },
            "date": {
                "type": "string",
                "description": "目标日期 YYYY-MM-DD（用于 briefing / get_day / list_sessions）",
            },
            "speaker": {
                "type": "string",
                "description": "按说话人姓名过滤（如 '本人'、'林教授'）",
            },
            "category": {
                "type": "string",
                "description": "action=action_queue 时过滤类别（agent_task | todo | commitment | fde_factcheck | idea）",
            },
            "compact": {
                "type": "boolean",
                "description": "get_session / get_day 是否合并同说话人段落（默认 true，节省约 70% 上下文；需逐句明细时传 false）",
            },
            "limit": {
                "type": "integer",
                "description": "返回最大条数（默认 20）",
            },
            "payload": {
                "type": "object",
                "description": "writeback_card / writeback_day_report / upsert_lexicon / ingest_audio 的请求体字典",
            },
        },
        "required": ["action"],
    },
}


def dispatch_tool_action(args: Dict[str, Any]) -> Dict[str, Any]:
    action = (args.get("action") or "").strip()
    compact = bool(args.get("compact", True))

    if action == "manifest":
        return call_daytrace("GET", "/api/agent/manifest")
    if action == "briefing":
        return call_daytrace("GET", "/api/agent/briefing", {"date": args.get("date") or ""})
    if action == "list_sessions":
        return call_daytrace(
            "GET",
            "/api/agent/sessions",
            {"date": args.get("date") or "", "q": args.get("q") or "", "limit": args.get("limit") or 25},
        )
    if action == "get_session":
        sid = (args.get("session_id") or "").strip()
        if not sid:
            raise ValueError("action=get_session 需要提供 session_id")
        return call_daytrace(
            "GET",
            f"/api/agent/session/{urllib.parse.quote(sid)}",
            {"compact": compact, "speaker": args.get("speaker") or ""},
        )
    if action == "get_day":
        d = (args.get("date") or "").strip()
        if not d:
            raise ValueError("action=get_day 需要提供 date (YYYY-MM-DD)")
        return call_daytrace("GET", f"/api/agent/day/{urllib.parse.quote(d)}/packet", {"compact": compact})
    if action == "search":
        return call_daytrace(
            "GET",
            "/api/agent/search",
            {
                "q": args.get("q") or "",
                "speaker": args.get("speaker") or "",
                "session_id": args.get("session_id") or "",
                "date_from": args.get("date") or "",
                "limit": args.get("limit") or 20,
            },
        )
    if action == "action_queue":
        return call_daytrace(
            "GET",
            "/api/agent/action-queue",
            {"category": args.get("category") or "", "limit": args.get("limit") or 40},
        )
    if action == "refine_context":
        sid = (args.get("session_id") or "").strip()
        if not sid:
            raise ValueError("action=refine_context 需要提供 session_id")
        return call_daytrace(
            "GET",
            f"/api/agent/session/{urllib.parse.quote(sid)}/refine-context",
            {"include_paragraphs": compact},
        )
    if action == "writeback_study":
        sid = (args.get("session_id") or (args.get("payload") or {}).get("session_id") or "").strip()
        if not sid:
            raise ValueError("action=writeback_study 需要提供 session_id")
        body = dict(args.get("payload") or {})
        body.pop("session_id", None)
        return call_daytrace("POST", f"/api/agent/sessions/{urllib.parse.quote(sid)}/writeback-study", json_body=body)
    if action == "writeback_general":
        sid = (args.get("session_id") or (args.get("payload") or {}).get("session_id") or "").strip()
        if not sid:
            raise ValueError("action=writeback_general 需要提供 session_id")
        body = dict(args.get("payload") or {})
        body.pop("session_id", None)
        return call_daytrace("POST", f"/api/agent/sessions/{urllib.parse.quote(sid)}/writeback-general", json_body=body)
    if action == "merge_sessions":
        sid = (args.get("session_id") or (args.get("payload") or {}).get("primary_session_id") or "").strip()
        body = dict(args.get("payload") or {})
        if not sid:
            raise ValueError("action=merge_sessions 需要提供主批次 session_id")
        return call_daytrace("POST", f"/api/agent/sessions/{urllib.parse.quote(sid)}/merge-secondary", json_body=body)
    if action == "bind_subject_resources":
        body = dict(args.get("payload") or {})
        return call_daytrace("POST", "/api/agent/study/resources", json_body=body)
    if action == "rescan_resources":
        subj = (args.get("q") or (args.get("payload") or {}).get("subject_name") or "").strip()
        if not subj:
            raise ValueError("action=rescan_resources 需要提供 q (科目名称)")
        return call_daytrace("POST", "/api/agent/study/resources/rescan", json_body={"subject_name": subj})
    if action == "read_courseware":
        pl = dict(args.get("payload") or {})
        subj = (pl.get("subject_name") or args.get("q") or "").strip()
        if not subj:
            raise ValueError("action=read_courseware 需要提供 payload.subject_name 或 q")
        return call_daytrace(
            "GET",
            "/api/agent/study/resource-content",
            {
                "subject": subj,
                "file_index": pl.get("file_index", 0),
                "start_page": pl.get("start_page", 1),
                "end_page": pl.get("end_page", 15),
                "q": pl.get("query") or "",
            },
        )
    if action == "lesson_context":
        subj = (args.get("q") or (args.get("payload") or {}).get("subject_name") or "").strip()
        if not subj:
            raise ValueError("action=lesson_context 需要提供 q (科目名称)")
        return call_daytrace("GET", "/api/agent/study/lesson-context", {"subject": subj})
    if action == "writeback_lesson_plan":
        body = dict(args.get("payload") or {})
        return call_daytrace("POST", "/api/agent/study/lesson-plan", json_body=body)
    if action == "writeback_card":
        sid = (args.get("session_id") or (args.get("payload") or {}).get("session_id") or "").strip()
        if not sid:
            raise ValueError("action=writeback_card 需要提供 session_id")
        body = dict(args.get("payload") or {})
        body.pop("session_id", None)
        return call_daytrace("POST", f"/api/agent/sessions/{urllib.parse.quote(sid)}/writeback", json_body=body)
    if action == "writeback_day_report":
        d = (args.get("date") or (args.get("payload") or {}).get("record_date") or "").strip()
        if not d:
            raise ValueError("action=writeback_day_report 需要提供 date (YYYY-MM-DD)")
        body = dict(args.get("payload") or {})
        return call_daytrace("PUT", f"/api/agent/day/{urllib.parse.quote(d)}/report", json_body=body)
    if action == "upsert_lexicon":
        body = dict(args.get("payload") or {})
        return call_daytrace("POST", "/api/agent/lexicon", json_body=body)
    if action == "ingest_audio":
        body = dict(args.get("payload") or {})
        return call_daytrace("POST", "/api/agent/ingest", json_body=body, timeout_s=900.0)
    if action == "today_hub":
        return call_daytrace("GET", "/api/agent/today", {"date": args.get("date") or ""})
    if action == "study_hub":
        return call_daytrace("GET", "/api/agent/study", {"subject": args.get("q") or ""})
    if action == "vocab_book":
        return call_daytrace("GET", "/api/agent/vocab", {"subject": args.get("q") or ""})
    if action == "inbox_add":
        body = dict(args.get("payload") or {})
        if not body.get("title") and args.get("q"):
            body["title"] = args["q"]
        return call_daytrace("POST", "/api/agent/inbox", json_body=body)

    raise ValueError(f"未知 action: {action}")


# ---------------------------------------------------------------------------
# Stdio JSON-RPC 2.0 MCP Server
# ---------------------------------------------------------------------------
def _mcp_send(msg: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def run_mcp_server() -> None:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        req = None
        try:
            req = json.loads(line)
            method = req.get("method", "")
            req_id = req.get("id")
            params = req.get("params") or {}

            if method == "initialize":
                proto = params.get("protocolVersion") or "2024-11-05"
                _mcp_send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": proto,
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "daytrace-mcp", "version": "1.0.0"},
                    },
                })
            elif method.startswith("notifications/"):
                continue
            elif method == "ping":
                _mcp_send({"jsonrpc": "2.0", "id": req_id, "result": {}})
            elif method == "tools/list":
                _mcp_send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": [TOOL_DEF]}})
            elif method == "tools/call":
                name = params.get("name")
                if name != "daytrace":
                    _mcp_send({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": f"未知工具: {name}"}],
                            "isError": True,
                        },
                    })
                    continue
                res = dispatch_tool_action(params.get("arguments") or {})
                _mcp_send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}],
                        "isError": False,
                    },
                })
            elif req_id is not None:
                _mcp_send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                })
        except Exception as exc:
            if req is not None and req.get("id") is not None:
                _mcp_send({
                    "jsonrpc": "2.0",
                    "id": req["id"],
                    "result": {
                        "content": [{"type": "text", "text": f"调用失败: {exc}"}],
                        "isError": True,
                    },
                })


# ---------------------------------------------------------------------------
# CLI 命令行入口
# ---------------------------------------------------------------------------
def main() -> int:
    if "--mcp" in sys.argv:
        run_mcp_server()
        return 0

    parser = argparse.ArgumentParser(description="DayTrace · 昼迹 Agent CLI（在线 :8320 / 离线进程内自适应）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("manifest", help="查看声学引擎状态、声纹人物与 Agent 接口目录")
    p_br = sub.add_parser("briefing", help="获取近期录音、待办承诺与语音工单总览")
    p_br.add_argument("--date", default="", help="可选日期 YYYY-MM-DD")

    p_ls = sub.add_parser("sessions", help="筛选录音批次列表")
    p_ls.add_argument("--date", default="")
    p_ls.add_argument("--q", default="")
    p_ls.add_argument("--limit", type=int, default=25)

    p_ss = sub.add_parser("session", help="读取单场录音智能纪要与转写段落包")
    p_ss.add_argument("session_id", help="录音批次 ID")
    p_ss.add_argument("--full", action="store_true", help="输出逐句完整明细而非段落合并版")
    p_ss.add_argument("--speaker", default="", help="按说话人过滤")

    p_dy = sub.add_parser("day", help="读取指定日期全天 DayPacket 与复盘报告")
    p_dy.add_argument("date", help="日期 YYYY-MM-DD")
    p_dy.add_argument("--full", action="store_true")

    p_sr = sub.add_parser("search", help="跨场次检索录音原话与时间戳证据")
    p_sr.add_argument("q", nargs="?", default="", help="检索关键词")
    p_sr.add_argument("--speaker", default="")
    p_sr.add_argument("--date", default="")
    p_sr.add_argument("--session-id", default="")
    p_sr.add_argument("--limit", type=int, default=20)

    p_qu = sub.add_parser("queue", help="查看语音触发的交给AI工单与待办队列")
    p_qu.add_argument("--category", default="")

    p_rc = sub.add_parser("refine-context", help="拉取单场外部 Agent 接管精炼上下文与声学诊断包")
    p_rc.add_argument("session_id", help="目标批次 ID")

    p_ws = sub.add_parser("writeback-study", help="从 JSON 文件写回外部 Agent 精修版学习讲义")
    p_ws.add_argument("session_id", help="目标批次 ID")
    p_ws.add_argument("--json-file", required=True, help="JSON 文件路径")

    p_wg = sub.add_parser("writeback-general", help="从 JSON 文件写回外部 Agent 精修版通用纪要")
    p_wg.add_argument("session_id", help="目标批次 ID")
    p_wg.add_argument("--json-file", required=True, help="JSON 文件路径")

    p_mg = sub.add_parser("merge-sessions", help="合并划一同堂双机位录音（副录音自动备份归档）")
    p_mg.add_argument("primary_id", help="保留的主录音批次 ID")
    p_mg.add_argument("secondary_id", help="待并入归档的副录音批次 ID")
    p_mg.add_argument("--note", default="", help="合并备注")

    p_brs = sub.add_parser("bind-resources", help="为学习科目绑定外部教材与资料文件夹")
    p_brs.add_argument("subject_name", help="科目名称")
    p_brs.add_argument("folders", nargs="+", help="本地资料文件夹路径")
    p_brs.add_argument("--notes", default="", help="资料说明")

    p_lc = sub.add_parser("lesson-context", help="拉取指定科目的跨讲次与外部资料教案上下文包")
    p_lc.add_argument("subject_name", help="科目名称")

    p_wp = sub.add_parser("writeback-plan", help="从 JSON 文件写回外部 Agent 生成的复习刷题教案或预习教案")
    p_wp.add_argument("--json-file", required=True, help="教案 JSON 文件路径")

    p_wb = sub.add_parser("writeback", help="向指定批次写回 Agent 核查卡片或完成回执")
    p_wb.add_argument("session_id", help="目标批次 ID")
    p_wb.add_argument("--json", required=True, help="Writeback JSON 字符串")

    p_in = sub.add_parser("ingest", help="触发本地音频 GPU 转写与逐字分轨")
    p_in.add_argument("paths", nargs="+", help="音频文件或目录路径")
    p_in.add_argument("--title", default="")
    p_in.add_argument("--mode", default="standard", choices=["standard", "classroom", "intense_overlap"])
    p_in.add_argument("--engine", default="qwen3_asr")
    p_in.add_argument("--scene", default="auto")

    args = parser.parse_args()
    if args.cmd == "manifest":
        out = dispatch_tool_action({"action": "manifest"})
    elif args.cmd == "briefing":
        out = dispatch_tool_action({"action": "briefing", "date": args.date})
    elif args.cmd == "sessions":
        out = dispatch_tool_action({"action": "list_sessions", "date": args.date, "q": args.q, "limit": args.limit})
    elif args.cmd == "session":
        out = dispatch_tool_action({
            "action": "get_session",
            "session_id": args.session_id,
            "compact": not args.full,
            "speaker": args.speaker,
        })
    elif args.cmd == "day":
        out = dispatch_tool_action({"action": "get_day", "date": args.date, "compact": not args.full})
    elif args.cmd == "search":
        out = dispatch_tool_action({
            "action": "search",
            "q": args.q,
            "speaker": args.speaker,
            "date": args.date,
            "session_id": args.session_id,
            "limit": args.limit,
        })
    elif args.cmd == "queue":
        out = dispatch_tool_action({"action": "action_queue", "category": args.category})
    elif args.cmd == "refine-context":
        out = dispatch_tool_action({"action": "refine_context", "session_id": args.session_id})
    elif args.cmd == "writeback-study":
        payload = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
        out = dispatch_tool_action({"action": "writeback_study", "session_id": args.session_id, "payload": payload})
    elif args.cmd == "writeback-general":
        payload = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
        out = dispatch_tool_action({"action": "writeback_general", "session_id": args.session_id, "payload": payload})
    elif args.cmd == "merge-sessions":
        out = dispatch_tool_action({
            "action": "merge_sessions",
            "session_id": args.primary_id,
            "payload": {"secondary_session_id": args.secondary_id, "note": args.note},
        })
    elif args.cmd == "bind-resources":
        out = dispatch_tool_action({
            "action": "bind_subject_resources",
            "payload": {"subject_name": args.subject_name, "folder_paths": args.folders, "notes": args.notes},
        })
    elif args.cmd == "lesson-context":
        out = dispatch_tool_action({"action": "lesson_context", "q": args.subject_name})
    elif args.cmd == "writeback-plan":
        payload = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
        out = dispatch_tool_action({"action": "writeback_lesson_plan", "payload": payload})
    elif args.cmd == "writeback":
        out = dispatch_tool_action({
            "action": "writeback_card",
            "session_id": args.session_id,
            "payload": json.loads(args.json),
        })
    elif args.cmd == "ingest":
        out = dispatch_tool_action({
            "action": "ingest_audio",
            "payload": {
                "paths": args.paths,
                "title": args.title,
                "mode": args.mode,
                "asr_engine": args.engine,
                "scene_hint": args.scene,
            },
        })
    else:
        parser.error("未知子命令")
        return 2

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
