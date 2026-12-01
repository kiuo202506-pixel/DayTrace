# -*- coding: utf-8 -*-
"""
postprocess.py —— Voice Trigger Tagging, Schedule Matching, Warehouse Fact-Check & LLM Review Cards
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .db import Database, now_iso
from .hotword_rag import apply_fuzzy_hotwords

FILLER_WORDS = ("就是说", "那个", "然后呢", "呃", "啊", "嗯", "其实吧", "怎么说呢")


def apply_voice_triggers(db: Database, session_id: str) -> List[Dict[str, Any]]:
    """Scan session utterances against active voice command triggers (in classroom mode, only wearer near-field speech triggers commands)."""
    triggers = [t for t in db.list_triggers() if t.get("enabled")]
    matched_events: List[Dict[str, Any]] = []

    with db.connect() as conn:
        sess_row = conn.execute("SELECT mode FROM sessions WHERE id = ?", (session_id,)).fetchone()
        is_classroom = bool(sess_row and sess_row["mode"] == "classroom")
        wearer_row = conn.execute("SELECT name FROM speakers WHERE is_wearer = 1 LIMIT 1").fetchone()
        wearer_name = wearer_row["name"] if wearer_row else ""

        segs = conn.execute(
            "SELECT id, seq_idx, wall_start, speaker_name, rms_db, text FROM segments WHERE session_id = ? ORDER BY start_ms ASC",
            (session_id,),
        ).fetchall()

        for idx, s in enumerate(segs):
            txt = s["text"] or ""
            # In classroom lectures, distant lecturer speech shouldn't accidentally fire personal voice triggers
            if is_classroom and wearer_name and s["speaker_name"] != wearer_name and float(s["rms_db"] or -35.0) < -20.0:
                conn.execute("UPDATE segments SET voice_tag = '' WHERE id = ?", (s["id"],))
                continue
            hit_labels: List[str] = []
            for trig in triggers:
                phrase = trig["phrase"]
                if phrase and phrase in txt:
                    hit_labels.append(trig["label"])
                    # Capture surrounding context window (-1 to +2 utterances)
                    lo = max(0, idx - 1)
                    hi = min(len(segs), idx + 3)
                    ctx_window = " / ".join(
                        f"{segs[k]['speaker_name']}: {segs[k]['text']}" for k in range(lo, hi)
                    )
                    matched_events.append({
                        "segment_id": s["id"],
                        "wall_time": s["wall_start"],
                        "phrase": phrase,
                        "tag_type": trig["tag_type"],
                        "label": trig["label"],
                        "text": txt,
                        "context": ctx_window,
                    })
            tag_str = " / ".join(dict.fromkeys(hit_labels))
            conn.execute("UPDATE segments SET voice_tag = ? WHERE id = ?", (tag_str, s["id"]))

    return matched_events


def _resolve_repo_rel_path(raw_path: str) -> Optional[Path]:
    if not raw_path:
        return None
    p = Path(raw_path).expanduser()
    if not p.is_absolute():
        p = (Path(__file__).resolve().parent.parent / p).resolve()
    return p if p.is_file() else None


def match_course_from_schedule(
    record_date: str,
    start_wall_time: str,
    end_wall_time: str,
    ctx_cfg: Dict[str, Any],
) -> str:
    """Match recording timestamp against optional semester schedule JSON."""
    sched_p = _resolve_repo_rel_path(ctx_cfg.get("schedule_json_path") or "")
    if not sched_p:
        return ""
    try:
        sched = json.loads(sched_p.read_text(encoding="utf-8"))
        rec_d = dt.date.fromisoformat(record_date)
        sem_monday = dt.date.fromisoformat(ctx_cfg.get("semester_start_monday") or "2026-08-31")
        week_no = ((rec_d - sem_monday).days // 7) + 1
        weekday_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        day_code = weekday_names[rec_d.weekday()]

        def to_min(hm: str) -> int:
            parts = (hm or "00:00").split(":")
            return int(parts[0]) * 60 + int(parts[1])

        s_min = to_min(start_wall_time)
        e_min = max(to_min(end_wall_time), s_min + 5)

        period_map = {
            p["period"]: (to_min(p["start"]), to_min(p["end"]))
            for p in sched.get("periods", [])
        }

        hits: List[str] = []
        for c in sched.get("courses", []):
            cname = c.get("name_zh") or c.get("name_en") or ""
            for sess in c.get("sessions", []):
                if sess.get("day") != day_code:
                    continue
                in_week = any(w["start"] <= week_no <= w["end"] for w in sess.get("weeks", []))
                if not in_week:
                    continue
                p_nums = sess.get("periods") or []
                if not p_nums:
                    continue
                c_start = min(period_map[p][0] for p in p_nums if p in period_map)
                c_end = max(period_map[p][1] for p in p_nums if p in period_map)
                # Overlap with 15-minute tolerance before/after class
                if s_min <= (c_end + 15) and e_min >= (c_start - 15):
                    teacher = sess.get("teacher") or c.get("teacher") or ""
                    room = sess.get("room") or ""
                    label = f"{cname}" + (f" ({teacher})" if teacher else "") + (f" @{room}" if room else "")
                    if label not in hits:
                        hits.append(label)
        return " + ".join(hits)
    except Exception:
        return ""


def _read_focus_snippet(ctx_cfg: Dict[str, Any]) -> str:
    snippets: List[str] = []
    f_p = _resolve_repo_rel_path(ctx_cfg.get("focus_md_path") or "")
    if f_p:
        lines = f_p.read_text(encoding="utf-8", errors="replace").splitlines()
        in_focus = False
        focus_lines: List[str] = []
        for ln in lines:
            if ln.strip().startswith("## 焦点"):
                in_focus = True
                continue
            if in_focus:
                if ln.strip().startswith("---") or ln.strip().startswith("## "):
                    break
                if ln.strip():
                    focus_lines.append(ln.strip())
        if focus_lines:
            snippets.append("【当前焦点】\n" + "\n".join(focus_lines[:6]))

    d_p = _resolve_repo_rel_path(ctx_cfg.get("decisions_md_path") or "")
    if d_p:
        lines = d_p.read_text(encoding="utf-8", errors="replace").splitlines()
        in_table = False
        t_lines: List[str] = []
        for ln in lines:
            if "当前有效" in ln:
                in_table = True
                continue
            if in_table:
                if ln.strip().startswith("## "):
                    break
                if ln.strip().startswith("|"):
                    t_lines.append(ln.strip())
        if t_lines:
            snippets.append("【当前有效决定】\n" + "\n".join(t_lines[:11]))

    p_p = _resolve_repo_rel_path(ctx_cfg.get("people_md_path") or "")
    if p_p:
        txt = p_p.read_text(encoding="utf-8", errors="replace")
        snippets.append("【常交涉人物沟通备忘】\n" + txt[:900])

    return "\n\n".join(snippets)


def _find_sqlite_cli() -> Optional[str]:
    env_bin = os.environ.get("SQLITE_CLI_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    exe = shutil.which("sqlite")
    if exe:
        return exe
    return None


def run_warehouse_factcheck(transcript_text: str, ctx_cfg: Dict[str, Any], llm_cfg: Dict[str, Any]) -> List[Dict[str, str]]:
    """
    When FDE business interview mode is active and a local SQLite warehouse + `sqlite` CLI are present,
    use read-only `sqlite` CLI (never custom sqlite3.connect!) to cross-check mentioned products/metrics.
    """
    wh_path = ctx_cfg.get("warehouse_sqlite_path") or ""
    sqlite_cli = _find_sqlite_cli()
    if not wh_path or not Path(wh_path).is_file() or not sqlite_cli or not llm_cfg.get("api_key"):
        return []

    try:
        tables_proc = subprocess.run(
            [sqlite_cli, "tables", "--db", wh_path],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
        )
        if tables_proc.returncode != 0 or not tables_proc.stdout.strip():
            return []
        tables_md = tables_proc.stdout[:2500]

        prompt = (
            "下面是一段业务访谈转写记录与本地只读数仓的表清单。\n"
            "如果对话中提到了具体的产品型号、SKU 编码、销量、退货/售后、单价等可查证信息，"
            "请生成最多 1 条安全的只读 SELECT SQL 来核实（注意核对金额字段单位换算），若无需查库则返回空数组。\n"
            "严格输出 JSON: {\"queries\": [{\"claim\": \"口述观点\", \"sql\": \"SELECT ...\"}]}\n\n"
            f"【表清单】\n{tables_md}\n\n【对话摘录】\n{transcript_text[:3000]}"
        )
        resp = _call_llm_json(prompt, llm_cfg)
        queries = (resp or {}).get("queries") or []
        results: List[Dict[str, str]] = []
        for q in queries[:2]:
            sql = (q.get("sql") or "").strip().rstrip(";").strip()
            low_sql = sql.lower()
            if not low_sql.startswith("select") or ";" in sql or re.search(r"\b(attach|detach|pragma|insert|update|delete|drop|alter|create)\b", low_sql):
                continue
            q_proc = subprocess.run(
                [sqlite_cli, "query", sql, "--db", wh_path, "--limit", "8"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=12,
            )
            if q_proc.returncode == 0 and q_proc.stdout.strip():
                results.append({
                    "claim": q.get("claim") or "业务口述核实",
                    "sql": sql,
                    "output": q_proc.stdout.strip()[:900],
                })
        return results
    except Exception:
        return []


def build_wearer_speech_diagnostics(segments: List[Dict[str, Any]], wearer_name: str) -> Optional[Dict[str, Any]]:
    wearer_segs = [s for s in segments if s.get("speaker_name") == wearer_name]
    if len(wearer_segs) < 2:
        return None

    total_chars = sum(len(s["text"]) for s in wearer_segs)
    total_s = sum(max(s["end_ms"] - s["start_ms"], 0) for s in wearer_segs) / 1000.0
    filler_hits: Dict[str, int] = {}
    for w in FILLER_WORDS:
        c = sum(s["text"].count(w) for s in wearer_segs)
        if c > 0:
            filler_hits[w] = c

    filler_summary = (
        "、".join(f"「{k}」{v}次" for k, v in filler_hits.items())
        if filler_hits else "未检出明显口头禅冗余"
    )
    pace_cpm = int(round((total_chars / max(total_s, 1.0)) * 60))
    longest = max(wearer_segs, key=lambda x: len(x["text"]))

    body = (
        f"本场共发言 {len(wearer_segs)} 句（合计 {total_s:.0f} 秒，约 {total_chars} 字，平均语速 {pace_cpm} 字/分钟）。\n"
        f"• 口水词统计：{filler_summary}\n"
        f"• 最长单次表达（{len(longest['text'])} 字）：建议检查是否做到结论先行。"
    )
    return {
        "category": "speech_coach",
        "title": f"个人音轨表达诊断（{wearer_name}）",
        "body": body,
        "evidence_quote": longest["text"][:120],
        "wall_time": longest.get("wall_start") or "",
    }


def _fmt_rel_hms(ms: int) -> str:
    sec = max(int(round(ms / 1000.0)), 0)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _parse_hms_to_ms(hms: str) -> int:
    parts = [int(x) for x in re.findall(r"\d+", hms or "")]
    if len(parts) == 3:
        return (parts[0] * 3600 + parts[1] * 60 + parts[2]) * 1000
    if len(parts) == 2:
        return (parts[0] * 60 + parts[1]) * 1000
    return 0


def _is_heavy_reasoning_model(model: str) -> bool:
    m = (model or "").strip().lower()
    return (
        "v4-pro" in m
        or "astra" in m
        or "fable" in m
        or "mythos" in m
        or "opus" in m
        or m.startswith("o3")
        or m.startswith("o4")
    )


_LATEX_N_PREFIXES = (
    "nabla", "neq", "nu", "not", "ni", "norm", "natural", "neg", "nleq", "ngeq", "nmid", "nparallel",
)


def _repair_latex_json_escapes(s: str) -> str:
    """Safely escape raw LaTeX backslashes (`\\Lambda`, `\\frac`, `\\theta`, `\\beta`, `\\rightarrow`, etc.) inside JSON strings."""
    out: List[str] = []
    in_str = False
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if not in_str:
            out.append(ch)
            if ch == '"':
                in_str = True
            i += 1
            continue

        if ch == '"':
            # Peek next non-whitespace char: a real closing quote in JSON is always followed by `:`, `,`, `}`, `]`, or EOF.
            j = i + 1
            while j < n and s[j] in (" ", "\t", "\r", "\n"):
                j += 1
            next_sig = s[j] if j < n else ""
            if next_sig in ("", ":", ",", "}", "]"):
                out.append('"')
                in_str = False
            else:
                out.append('\\"')
            i += 1
            continue

        if ch != "\\":
            if ch == "\n":
                out.append("\\n")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\t":
                out.append("\\t")
            else:
                out.append(ch)
            i += 1
            continue

        # Inside JSON string after a single `\`
        if i + 1 >= n:
            out.append("\\\\")
            i += 1
            continue

        nxt = s[i + 1]
        nxt2 = s[i + 2] if (i + 2) < n else ""

        if nxt == "\\":
            out.append("\\\\")
            i += 2
        elif nxt in ('"', "/"):
            out.append("\\" + nxt)
            i += 2
        elif nxt == "u" and i + 6 <= n and all(c in "0123456789abcdefABCDEF" for c in s[i + 2 : i + 6]):
            out.append(s[i : i + 6])
            i += 6
        elif nxt in ("b", "f", "r", "t"):
            if nxt2.isalpha():
                # LaTeX command like \beta, \frac, \rho, \rightarrow, \theta, \text, \times
                out.append("\\\\" + nxt)
            else:
                out.append("\\" + nxt)
            i += 2
        elif nxt == "n":
            tail = s[i + 1 : i + 14]
            is_latex_n = any(
                tail.startswith(pfx) and (len(tail) == len(pfx) or not tail[len(pfx)].isalpha())
                for pfx in _LATEX_N_PREFIXES
            )
            if is_latex_n:
                out.append("\\\\n")
            else:
                out.append("\\n")
            i += 2
        else:
            # Invalid JSON escape -> 100% LaTeX (\Lambda, \lambda, \mathrm, \dots, \sum, \, etc.)
            out.append("\\\\" + nxt)
            i += 2
    return "".join(out)


def _extract_json_dict(raw_content: str) -> Dict[str, Any]:
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", (raw_content or "").strip(), flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.MULTILINE).strip()

    candidates = [cleaned]
    first = cleaned.find("{")
    last = cleaned.rfind("}")
    if first >= 0 and last > first:
        sub = cleaned[first : last + 1]
        if sub != cleaned:
            candidates.append(sub)

    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        repaired = _repair_latex_json_escapes(cand)
        try:
            obj = json.loads(repaired)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    raise ValueError("模型返回内容不是合法 JSON 对象")


def _normalize_endpoint_base(raw_url: str) -> str:
    u = (raw_url or "").strip().rstrip("/")
    if not u:
        return "https://api.deepseek.com"
    for suffix in ("/chat/completions", "/v1/messages", "/messages", "/responses"):
        if u.endswith(suffix):
            u = u[: -len(suffix)].rstrip("/")
            break
    return u


def validate_llm_endpoint_safety(raw_url: str, allow_loopback: bool = False) -> str:
    """Prevent SSRF against cloud metadata endpoints, non-HTTP schemes, or private LAN ranges."""
    import ipaddress
    from urllib.parse import urlparse

    base = _normalize_endpoint_base(raw_url)
    parsed = urlparse(base)
    if parsed.scheme not in ("https", "http"):
        raise ValueError("LLM 接口地址必须以 https:// 或 http:// 开头")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("LLM 接口地址缺少有效主机名")
    if host in ("metadata.google.internal", "169.254.169.254", "100.100.100.200"):
        raise ValueError("禁止访问云元数据地址")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise ValueError("禁止访问本地链路或保留内网地址")
        if (ip.is_loopback or ip.is_private) and not allow_loopback:
            raise ValueError("出于安全保护，在线测试默认禁止请求内网或本机回环地址；本地模型请写入 config.local.json")
    except ValueError as exc:
        if "禁止" in str(exc) or "安全" in str(exc):
            raise
    if host in ("localhost", "localhost.localdomain") and not allow_loopback:
        raise ValueError("出于安全保护，在线测试默认禁止请求 localhost；本地模型请写入 config.local.json")
    return base


def _resolve_wire_protocol(llm_cfg: Dict[str, Any]) -> str:
    explicit = (llm_cfg.get("protocol") or "auto").strip().lower()
    if explicit in ("openai_chat", "anthropic_messages", "openai_responses"):
        return explicit
    b = _normalize_endpoint_base(llm_cfg.get("base_url") or "").lower()
    m = (llm_cfg.get("model") or "").strip().lower()
    if "api.anthropic.com" in b or b.endswith("/anthropic"):
        return "anthropic_messages"
    if m.startswith("claude-") and not any(
        k in b for k in ("openrouter", "siliconflow", "dashscope", "volces", "moonshot", "minimaxi")
    ):
        return "anthropic_messages"
    if "api.openai.com" in b and m.startswith("gpt-6"):
        return "openai_responses"
    return "openai_chat"


def _dispatch_llm_request(
    sys_prompt: str,
    user_prompt: str,
    llm_cfg: Dict[str, Any],
    max_out_tokens: int,
    timeout_s: float,
    temperature_override: Optional[float] = None,
) -> Tuple[str, str, str]:
    """
    Unified multi-protocol LLM dispatcher supporting:
      1) `openai_chat` — DeepSeek V4.1 Flash / V4 Pro, Qwen, Doubao, GLM, Kimi, MiniMax, SiliconFlow, OpenAI Chat
      2) `anthropic_messages` — Anthropic Claude 5.x (`/v1/messages`) & Anthropic-compatible endpoints
      3) `openai_responses` — OpenAI GPT-6 / Responses API (`/v1/responses`)
    Returns `(raw_text_content, actual_model_name, wire_protocol)`.
    """
    api_key = (llm_cfg.get("api_key") or "").strip()
    base_url = _normalize_endpoint_base(llm_cfg.get("base_url") or "https://api.deepseek.com")
    model = (llm_cfg.get("model") or "deepseek-flash").strip()
    protocol = _resolve_wire_protocol(llm_cfg)
    heavy = _is_heavy_reasoning_model(model)

    with httpx.Client(timeout=timeout_s) as client:
        if protocol == "anthropic_messages":
            endpoint = f"{base_url}/messages" if base_url.endswith("/v1") else f"{base_url}/v1/messages"
            headers = {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            }
            payload: Dict[str, Any] = {
                "model": model,
                "max_tokens": max_out_tokens,
                "system": sys_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            }
            if not heavy:
                payload["temperature"] = temperature_override if temperature_override is not None else 0.2
            r = client.post(endpoint, json=payload, headers=headers)
            if r.status_code == 401 and "api.anthropic.com" not in base_url.lower():
                # Some third-party Anthropic-format gateways expect Bearer auth
                alt_headers = dict(headers, Authorization=f"Bearer {api_key}")
                r = client.post(endpoint, json=payload, headers=alt_headers)
            if r.status_code == 400 and "temperature" in payload:
                fb = dict(payload)
                fb.pop("temperature", None)
                r = client.post(endpoint, json=fb, headers=headers)
            _raise_friendly_http_error(r, model)
            data = r.json()
            blocks = data.get("content") or []
            text_parts = [blk.get("text", "") for blk in blocks if isinstance(blk, dict) and blk.get("type") == "text"]
            return "\n".join(text_parts).strip(), (data.get("model") or model), protocol

        if protocol == "openai_responses":
            endpoint = f"{base_url}/responses" if base_url.endswith("/v1") else f"{base_url}/v1/responses"
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": model,
                "instructions": sys_prompt,
                "input": user_prompt,
                "max_output_tokens": max_out_tokens,
                "text": {"format": {"type": "json_object"}},
            }
            r = client.post(endpoint, json=payload, headers=headers)
            if r.status_code == 400 and "text" in payload:
                fb = dict(payload)
                fb.pop("text", None)
                r = client.post(endpoint, json=fb, headers=headers)
            _raise_friendly_http_error(r, model)
            data = r.json()
            out_txt = data.get("output_text") or ""
            if not out_txt:
                chunks: List[str] = []
                for item in data.get("output") or []:
                    for c in item.get("content") or []:
                        if isinstance(c, dict) and c.get("text"):
                            chunks.append(c["text"])
                out_txt = "\n".join(chunks)
            return out_txt.strip(), (data.get("model") or model), protocol

        # Default: OpenAI-compatible Chat Completions (DeepSeek, Qwen, Doubao, GLM, Kimi, MiniMax, OpenAI Chat)
        endpoint = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        is_openai_host = "api.openai.com" in base_url.lower() or model.lower().startswith(("gpt-5", "gpt-6", "o3", "o4"))
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if is_openai_host:
            payload["max_completion_tokens"] = max_out_tokens
        else:
            payload["max_tokens"] = max_out_tokens
        if not heavy and not is_openai_host:
            payload["temperature"] = temperature_override if temperature_override is not None else 0.2
        payload["response_format"] = {"type": "json_object"}

        r = client.post(endpoint, json=payload, headers=headers)
        if r.status_code == 400:
            err_lower = r.text.lower()
            fb = dict(payload)
            if "max_completion_tokens" in err_lower and "max_tokens" in fb:
                fb["max_completion_tokens"] = min(int(fb.pop("max_tokens")), 8192)
            elif "max_tokens" in err_lower and "max_tokens" in fb:
                cur_max = int(fb["max_tokens"])
                fb["max_tokens"] = 8192 if cur_max > 8192 else 4096
            else:
                fb.pop("response_format", None)
                fb.pop("temperature", None)
                if "max_tokens" in fb and int(fb["max_tokens"]) > 8192:
                    fb["max_tokens"] = 8192
            r = client.post(endpoint, json=fb, headers=headers)
            if r.status_code == 400:
                fb2 = dict(fb)
                fb2.pop("response_format", None)
                fb2.pop("temperature", None)
                if "max_tokens" in fb2 and int(fb2["max_tokens"]) > 4096:
                    fb2["max_tokens"] = 4096
                r = client.post(endpoint, json=fb2, headers=headers)
        _raise_friendly_http_error(r, model)
        data = r.json()
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        return (msg.get("content") or ""), (data.get("model") or model), protocol


def _raise_friendly_http_error(r: httpx.Response, model: str) -> None:
    if r.status_code < 400:
        return
    if r.status_code == 401:
        raise ValueError("API Key 无效或未授权 (HTTP 401)")
    if r.status_code == 402:
        raise ValueError("账户可用额度不足 (HTTP 402)")
    if r.status_code == 404:
        raise ValueError(f"接口路径或模型「{model}」不存在 (HTTP 404)")
    if r.status_code == 429:
        raise ValueError("请求频率超限或并发配额耗尽 (HTTP 429)")
    detail = ""
    try:
        body = r.json()
        err = body.get("error")
        if isinstance(err, dict):
            detail = err.get("message") or str(err)[:180]
        else:
            detail = str(body)[:180]
    except Exception:
        detail = r.text[:180]
    raise ValueError(f"接口返回 HTTP {r.status_code}：{detail}")


def _call_llm_json(
    user_prompt: str,
    llm_cfg: Dict[str, Any],
    timeout_s: float = 115.0,
    temperature_override: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    api_key = (llm_cfg.get("api_key") or "").strip()
    if not api_key:
        return None
    # DeepSeek V4.1 Flash / V4 Pro / GLM-5 / Qwen4 include reasoning_tokens inside max_tokens (supports 16k-64k);
    # legacy providers that cap at 8192 or 4096 step down automatically in `_dispatch_llm_request` while keeping json_object.
    max_out = 16384

    sys_prompt = (
        "你是个人工程搭子与专业课程/会议纪要分析师。要求：结论先行，说大白话，严禁互联网大厂黑话、公文套话与空泛总结；"
        "遇到理工科课程或技术讨论时，忠实保留公式符号、定理适用前提、步骤与数值，严禁篡改原意。"
        "必须只输出合法的 JSON 对象；JSON 字符串值内部如需引用字词，一律使用「」或单引号，禁止出现未转义的英文双引号。"
    )
    content, _, _ = _dispatch_llm_request(
        sys_prompt,
        user_prompt,
        llm_cfg,
        max_out,
        timeout_s,
        temperature_override=temperature_override,
    )
    return _extract_json_dict(content)


def test_llm_connection(llm_cfg: Dict[str, Any], timeout_s: float = 24.0) -> Dict[str, Any]:
    """Verify multi-vendor API connectivity (DeepSeek V4.1 / Domestic / Claude / GPT), model echo, and latency."""
    import time as _time

    api_key = (llm_cfg.get("api_key") or "").strip()
    if not api_key:
        raise ValueError("尚未填写 API Key")
    base_url = validate_llm_endpoint_safety(
        llm_cfg.get("base_url") or "https://api.deepseek.com",
        allow_loopback=bool(llm_cfg.get("allow_loopback")),
    )
    model = (llm_cfg.get("model") or "deepseek-flash").strip()
    max_out = 512 if _is_heavy_reasoning_model(model) else 64

    t0 = _time.perf_counter()
    try:
        content, actual_model, wire_proto = _dispatch_llm_request(
            "只输出合法的 JSON 对象。",
            '请执行连通性握手，严格返回 JSON：{"ok": true, "engine": "ready"}',
            llm_cfg,
            max_out,
            timeout_s,
        )
    except httpx.TimeoutException:
        raise ValueError(f"连接超时（>{int(timeout_s)}s），请检查网络或接口地址：{base_url}")
    except httpx.RequestError as exc:
        raise ValueError(f"网络连接失败：{exc}")

    latency_ms = int(round((_time.perf_counter() - t0) * 1000))
    parsed = _extract_json_dict(content or "{}")
    return {
        "ok": True,
        "base_url": base_url,
        "model": actual_model,
        "protocol": wire_proto,
        "latency_ms": latency_ms,
        "parsed": parsed,
    }


def run_llm_asr_rescoring(
    db: Database,
    session_id: str,
    cfg: Dict[str, Any],
    force: bool = False,
) -> Dict[str, Any]:
    """
    Stage 3 of DayTrace's Far-Field Pipeline (Seed-ASR style 2nd-Pass Phonetic & Domain Rescoring):
    Concurrently fixes far-field homophone errors, muffled consonant mishearings, and mathematical/technical
    symbol notation across 24-sentence windows while preserving 100% 1-to-1 segment alignment, speaker rhythm,
    and original raw ASR text (`raw_asr_text`) for instant UI comparison.
    """
    llm_cfg = cfg.get("llm") or {}
    if not (llm_cfg.get("api_key") or "").strip():
        return {"rescored_segments": 0, "skipped": "no_llm_key"}

    sess = db.get_session_detail(session_id)
    if not sess:
        raise ValueError(f"找不到录音批次: {session_id}")

    segments = sess.get("segments") or []
    if not segments:
        return {"rescored_segments": 0}

    # Skip if already rescored unless force=True
    if not force and any((s.get("raw_asr_text") or "") and s.get("raw_asr_text") != s.get("text") for s in segments):
        return {"rescored_segments": 0, "already_rescored": True}

    ctx_cfg = cfg.get("context_plugins") or {}
    matched_course = sess.get("matched_course") or match_course_from_schedule(
        sess["record_date"], sess["start_wall_time"], sess["end_wall_time"], ctx_cfg
    )
    domain_ctx = (sess.get("domain_context") or "").strip()
    spk_rows = db.list_speakers()
    spk_names = [s["name"] for s in spk_rows if len(s["name"]) >= 2]
    spk_by_name = {s["name"]: s for s in spk_rows}
    spk_role_desc = [
        f"{s['name']}" + (f"（{s['role']}）" if s.get("role") else ("（佩戴者本人）" if s.get("is_wearer") else ""))
        for s in spk_rows
    ]
    hw_lines = [r["rule_line"] for r in db.list_hotword_rules() if r.get("enabled")]
    term_rows = db.list_term_fixes()
    term_map = {r["wrong_term"]: r["right_term"] for r in term_rows}

    is_classroom = sess.get("mode") == "classroom" or bool(matched_course)
    context_header_parts = []
    if sess.get("title") and "随身录音" not in sess["title"]:
        context_header_parts.append(f"录音标题：{sess['title']}")
    if matched_course:
        context_header_parts.append(f"匹配课程：{matched_course}")
    if domain_ctx:
        context_header_parts.append(f"本场学科/业务术语参考：{domain_ctx}")
    if spk_role_desc and not is_classroom:
        context_header_parts.append(f"已知声纹人物及身份：{', '.join(spk_role_desc)}")
    if term_map:
        context_header_parts.append(
            "固定纠错词表：" + "；".join(f"{k}->{v}" for k, v in list(term_map.items())[:20])
        )
    context_header = "\n".join(context_header_parts) or "日常课程或会议远场录音"

    # Build source list using raw_asr_text if re-running with force=True
    src_items = [
        {
            "id": int(s["id"]),
            "orig": (s.get("raw_asr_text") or s["text"] or "").strip(),
            "cur": (s["text"] or "").strip(),
            "spk": (s.get("speaker_name") or ""),
            "low_spk": bool(
                not is_classroom
                and len(spk_by_name) >= 2
                and not int(s.get("is_manual_verified") or 0)
                and (s.get("speaker_name") or "") != "外放/来电"
                and (
                    (s.get("match_state") or "") in ("unknown", "suggest")
                    or float(s.get("confidence") or 0.0) < 0.56
                )
            ),
        }
        for s in segments
    ]

    # Auto-discover domain context first if session doesn't have one yet (e.g. legacy Paraformer session)
    if not domain_ctx and len(src_items) >= 8:
        sample_step = max(1, len(src_items) // 10)
        sample_lines = [src_items[i]["orig"] for i in range(0, len(src_items), sample_step)[:10]]
        disc_prompt = (
            f"{context_header}\n下面是本场远场录音均匀抽样的 10 句初转写草稿（含同音错字）。\n"
            "请推断本场的精确学科或业务主题，并列出 25 个最核心的标准专业术语、公式符号或英文词汇。\n"
            '严格输出 JSON: {"domain_context": "主题：... 核心术语：..."}。\n\n'
            + "\n".join(f"- {ln}" for ln in sample_lines)
        )
        try:
            disc_res = _call_llm_json(disc_prompt, llm_cfg, timeout_s=25.0)
            if disc_res and disc_res.get("domain_context"):
                domain_ctx = str(disc_res["domain_context"]).strip()
                context_header += f"\n本场推断术语库：{domain_ctx}"
                with db.connect() as conn:
                    conn.execute("UPDATE sessions SET domain_context = ? WHERE id = ?", (domain_ctx, session_id))
        except Exception:
            pass

    window_size = 24
    batches: List[Tuple[List[str], List[Dict[str, Any]], List[str]]] = []
    for start_i in range(0, len(src_items), window_size):
        prev_ctx = [x["orig"] for x in src_items[max(0, start_i - 3): start_i]]
        batch = src_items[start_i: start_i + window_size]
        next_ctx = [x["orig"] for x in src_items[start_i + window_size: start_i + window_size + 3]]
        batches.append((prev_ctx, batch, next_ctx))

    def _rescore_one_batch(args_tuple: Tuple[List[str], List[Dict[str, Any]], List[str]]) -> Tuple[Dict[int, str], Dict[int, str]]:
        prev_ctx, batch, next_ctx = args_tuple
        req_rows = [
            (
                {"id": b["id"], "spk": b["spk"], "low_spk_conf": True, "text": b["orig"]}
                if b.get("low_spk")
                else {"id": b["id"], "spk": b["spk"], "text": b["orig"]}
            )
            for b in batch
            if b["orig"]
        ]
        if not req_rows:
            return {}, {}
        has_low_spk = any(b.get("low_spk") for b in batch)
        spk_rule = (
            f"\n4. **低置信度短句说话人称谓核验**：仅针对标记了 `\"low_spk_conf\": true` 的句子，若句中出现明确的亲属称呼、直呼晚辈全名管教或问答接话角色矛盾（例如喊「妈」必为子女而非母亲；严厉点名弟弟写作业必为母亲），可在该条返回中附带 `\"speaker_fix\": \"已知声纹人物名\"`（仅限 {', '.join(spk_by_name.keys())}）；若无把握严禁乱改说话人。"
            if has_low_spk
            else ""
        )
        prev_str = "\n".join(f"(上文参考) {p}" for p in prev_ctx) if prev_ctx else ""
        next_str = "\n".join(f"(下文参考) {n}" for n in next_ctx) if next_ctx else ""
        prompt = (
            "你正在执行远场/模糊课堂或会议录音的「第二遍声学同音字与专业术语精修（ASR 2nd-Pass Rescoring）」。\n"
            f"【本场背景与术语库】\n{context_header}\n\n"
            "【严格精修准则】\n"
            "1. **结合前后句推导链还原近音误听（支持中文同音词 & 法国外教口音英语/法语力学词汇）**：\n"
            "   - 中文语句：大胆纠正远场声韵母近音误识（如「旁边的话」->「行变换」，「乘了若干个数的时候」->「乘了若干个初等矩阵」）。\n"
            "   - 英文/法文外教语句（如法国教授讲授 Basic Theory for Mechanics）：**必须保持原句语种不变（严禁将英文/法文句子翻译成中文！）**，重点修复法式口音导致的英语/法语近音错词与语法碎裂（例如 `A view and idea` -> `Have you an idea`；误听成日常词的 `composante dans le décor` 结合力学上下文还原为 `component of a vector` 或 `composante d'un vecteur`；修正 `fluid-structure interaction`、`reference frame`、`orthonormal basis`、`dot product`、`cross product`、`moment of a force`、`rigid body`、`equilibrium`、`torseur` 等专业词拼写）。\n"
            "2. **严禁合并、删除、翻译或总结句子**！每条 `id` 仍对应原时段的那一句话，保留说话人真实的口语互动词，并清理重复标点。\n"
            f"3. 仅返回需要修正文字或说话人的条目；本身准确无误的句子无需返回。{spk_rule}\n"
            '严格输出 JSON：{"fixes": [{"id": 123, "text": "修正后的完整单句"}]}\n\n'
            f"{f'{prev_str}\n' if prev_str else ''}"
            f"【待精修语句 JSON】\n{json.dumps(req_rows, ensure_ascii=False)}"
            f"{f'\n{next_str}' if next_str else ''}"
        )
        try:
            res = _call_llm_json(prompt, llm_cfg, timeout_s=65.0)
            fixes_map: Dict[int, str] = {}
            spk_fixes: Dict[int, str] = {}
            low_ids = {b["id"] for b in batch if b.get("low_spk")}
            for item in (res or {}).get("fixes") or []:
                sid = item.get("id")
                if not isinstance(sid, int):
                    continue
                new_t = str(item.get("text") or "").strip()
                if new_t:
                    fixes_map[sid] = new_t
                s_fix = str(item.get("speaker_fix") or "").strip()
                if sid in low_ids and s_fix in spk_by_name:
                    spk_fixes[sid] = s_fix
            return fixes_map, spk_fixes
        except Exception:
            return {}, {}

    merged_fixes: Dict[int, str] = {}
    merged_spk_fixes: Dict[int, str] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for batch_map, batch_spk in pool.map(_rescore_one_batch, batches):
            merged_fixes.update(batch_map)
            merged_spk_fixes.update(batch_spk)

    combined_hw_rules = list(hw_lines)
    updated_count = 0
    with db.connect() as conn:
        for item in src_items:
            sid = item["id"]
            orig_t = item["orig"]
            if not orig_t:
                continue
            cand = merged_fixes.get(sid, orig_t)
            if cand != orig_t:
                ratio = len(cand) / max(len(orig_t), 1)
                if (
                    ratio < 0.48
                    or ratio > 1.65
                    or "核心术语：" in cand
                    or "主题：" in cand
                    or (len(orig_t) <= 6 and len(cand) > 12)
                ):
                    cand = orig_t
            cand = apply_fuzzy_hotwords(cand, combined_hw_rules)
            for wt, rt in term_map.items():
                if wt in cand:
                    cand = cand.replace(wt, rt)

            if cand != orig_t:
                conn.execute(
                    "UPDATE segments SET raw_asr_text = CASE WHEN raw_asr_text = '' THEN ? ELSE raw_asr_text END, text = ? WHERE id = ?",
                    (orig_t, cand, sid),
                )
                updated_count += 1

            if sid in merged_spk_fixes and merged_spk_fixes[sid] != item["spk"]:
                target_s = spk_by_name[merged_spk_fixes[sid]]
                conn.execute(
                    "UPDATE segments SET speaker_id = ?, speaker_name = ?, match_state = 'auto', confidence = MAX(confidence, 0.58) WHERE id = ? AND is_manual_verified = 0",
                    (target_s["id"], target_s["name"], sid),
                )

    apply_voice_triggers(db, session_id)
    return {"rescored_segments": updated_count, "total_segments": len(src_items), "domain_context": domain_ctx}


def _build_compact_paragraph_transcript(segments: List[Dict[str, Any]], max_chars: int = 28000) -> str:
    if not segments:
        return ""
    blocks: List[str] = []
    cur_spk = ""
    cur_start_ms = 0
    cur_texts: List[str] = []

    for s in segments:
        spk = s.get("speaker_name") or "发言人"
        st_ms = int(s.get("start_ms") or 0)
        txt = (s.get("text") or "").strip()
        if not txt:
            continue
        if cur_texts and (spk != cur_spk or (st_ms - cur_start_ms) >= 60000):
            blocks.append(f"[{_fmt_rel_hms(cur_start_ms)}] {cur_spk}: {''.join(cur_texts)}")
            cur_texts = []
        if not cur_texts:
            cur_spk = spk
            cur_start_ms = st_ms
        cur_texts.append(txt)

    if cur_texts:
        blocks.append(f"[{_fmt_rel_hms(cur_start_ms)}] {cur_spk}: {''.join(cur_texts)}")

    joined = "\n".join(blocks)
    if len(joined) <= max_chars:
        return joined

    step = max(1, int(round(len(joined) / max_chars + 0.49)))
    sampled = [blocks[i] for i in range(0, len(blocks), step)]
    return "\n".join(sampled)[:max_chars]


def _generate_structured_notes(
    segments: List[Dict[str, Any]],
    scene: str,
    matched_course: str,
    llm_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    compact_tx = _build_compact_paragraph_transcript(segments, max_chars=28000)
    total_end_ms = max((int(s.get("end_ms") or 0) for s in segments), default=0)

    if compact_tx and llm_cfg.get("api_key"):
        prompt = (
            f"当前场景模式：{scene}。{f'匹配课程：{matched_course}。' if matched_course else ''}\n"
            f"录音总时长：{_fmt_rel_hms(total_end_ms)}。下面是带相对时间戳 `[HH:MM:SS]` 的完整分段转写文本。\n"
            "请生成一份结构清晰、简洁高效的「智能纪要 + 时间轴章节纪要」JSON（参考飞书妙记结构）：\n"
            "1) `auto_title`：准确概括本场核心主题的标题（12~26字，如《线性代数矩阵对角化与实对称矩阵正交对角化讲解》）\n"
            "2) `overview`：一段话（60~120字）直白概括本场讲了什么核心内容、解决了什么问题\n"
            "3) `outline_sections`：2~5 个核心主题模块，每个模块含 `title` 及 `items`（含 `subtitle` 与 2~4 条具体 `points`，课程须写清定义、公式关系、定理条件或易错点）\n"
            "4) `todos`：明确提到的课后作业、截止事项或行动待办；若本场确实没有待办，返回空数组 `[]`，严禁硬编\n"
            "5) `chapters`：按时间先后切分 3~8 个章节（短录音 1~3 个即可），`time_label` 必须取自原文出现的 `[HH:MM:SS]` 起点，配简明 `title` 与 1~2 句 `summary`\n\n"
            "严格输出如下 JSON 格式：\n"
            "{\n"
            '  "auto_title": "精准语义标题",\n'
            '  "overview": "一段式核心总括",\n'
            '  "outline_sections": [\n'
            '    {"title": "一级模块标题", "items": [{"subtitle": "二级小节", "points": ["具体知识点或结论1", "具体结论2"]}]}\n'
            "  ],\n"
            '  "todos": [{"task": "具体待办内容", "owner": "责任人或本人", "time_label": "HH:MM:SS"}],\n'
            '  "chapters": [\n'
            '    {"time_label": "00:00:00", "title": "章节标题", "summary": "本章节核心内容概述"}\n'
            "  ]\n"
            "}\n\n"
            f"【分段转写文本】\n{compact_tx}"
        )
        try:
            res = _call_llm_json(prompt, llm_cfg, timeout_s=105.0)
            if res and (res.get("overview") or res.get("chapters")):
                chapters_clean = []
                for ch in (res.get("chapters") or []):
                    tl = str(ch.get("time_label") or "00:00:00").strip()
                    chapters_clean.append({
                        "start_ms": _parse_hms_to_ms(tl),
                        "time_label": tl if len(tl.split(":")) == 3 else _fmt_rel_hms(_parse_hms_to_ms(tl)),
                        "title": str(ch.get("title") or "章节片段").strip(),
                        "summary": str(ch.get("summary") or "").strip(),
                    })
                return {
                    "auto_title": str(res.get("auto_title") or "").strip(),
                    "overview": str(res.get("overview") or "").strip(),
                    "outline_sections": res.get("outline_sections") or [],
                    "todos": res.get("todos") or [],
                    "chapters": chapters_clean,
                }
        except Exception:
            pass

    preview_txt = " ".join((s.get("text") or "") for s in segments[:6])[:120]
    return {
        "auto_title": "",
        "overview": f"本场共记录 {len(segments)} 句对话（总时长 {_fmt_rel_hms(total_end_ms)}）。开头摘录：{preview_txt}",
        "outline_sections": [],
        "todos": [],
        "chapters": [
            {
                "start_ms": int(segments[0]["start_ms"]) if segments else 0,
                "time_label": _fmt_rel_hms(int(segments[0]["start_ms"]) if segments else 0),
                "title": "开场片段",
                "summary": preview_txt,
            }
        ] if segments else [],
    }


def run_session_postprocess(
    db: Database,
    session_id: str,
    cfg: Dict[str, Any],
    scene_override: str = "auto",
) -> List[Dict[str, Any]]:
    """Run full post-processing pipeline on a session and persist structured insight cards."""
    sess = db.get_session_detail(session_id)
    if not sess:
        raise ValueError(f"找不到录音批次: {session_id}")

    segments = sess.get("segments") or []
    ctx_cfg = cfg.get("context_plugins") or {}
    llm_cfg = cfg.get("llm") or {}

    # 1. Scan voice triggers
    trig_events = apply_voice_triggers(db, session_id)

    # 2. Match course schedule if applicable
    matched_course = match_course_from_schedule(
        sess["record_date"], sess["start_wall_time"], sess["end_wall_time"], ctx_cfg
    )
    if matched_course:
        with db.connect() as conn:
            conn.execute("UPDATE sessions SET matched_course = ? WHERE id = ?", (matched_course, session_id))

    # Determine effective scene
    scene = scene_override if scene_override and scene_override != "auto" else (sess.get("scene_hint") or "auto")
    if scene == "auto":
        trig_types = {e["tag_type"] for e in trig_events}
        if "scene_fde" in trig_types:
            scene = "fde_research"
        elif "scene_classroom" in trig_types or matched_course or sess.get("mode") == "classroom":
            scene = "classroom"
        else:
            scene = "daily_review"

    cards: List[Dict[str, Any]] = []

    # 3. Deterministic cards from explicit voice command triggers (100% recall, never lost by LLM)
    TAG_TO_CAT = {
        "highlight": "highlight",
        "todo": "todo",
        "agent_task": "agent_task",
        "idea": "idea",
    }
    for ev in trig_events:
        cat = TAG_TO_CAT.get(ev["tag_type"])
        if not cat:
            continue
        cards.append({
            "category": cat,
            "title": f"语音口令「{ev['phrase']}」触发：{ev['label']}",
            "body": ev["context"],
            "evidence_quote": ev["text"],
            "wall_time": ev["wall_time"],
        })

    # 4. Wearer speech diagnostics
    speakers = db.list_speakers()
    wearer = next((s for s in speakers if s.get("is_wearer")), None)
    if wearer:
        diag = build_wearer_speech_diagnostics(segments, wearer["name"])
        if diag:
            cards.append(diag)

    # 5.5 Include emotion/event annotations in transcript passed to LLM
    full_transcript = "\n".join(
        f"[{s['wall_start']}] {s['speaker_name']}"
        + (f" ({s['emotion_tag']})" if s.get("emotion_tag") else "")
        + f": {s['text']}"
        for s in segments
    )
    if scene == "fde_research" and full_transcript:
        wh_checks = run_warehouse_factcheck(full_transcript, ctx_cfg, llm_cfg)
        for chk in wh_checks:
            cards.append({
                "category": "fde_factcheck",
                "title": f"数仓实测核对：{chk['claim']}",
                "body": f"查询 SQL：`{chk['sql']}`\n\n{chk['output']}",
                "evidence_quote": chk["claim"],
                "wall_time": "",
            })

    # 6. Structured Notes (Feishu Minutes style: auto_title + overview + outline + chapters + todos)
    structured_notes = _generate_structured_notes(segments, scene, matched_course, llm_cfg)

    # 7. LLM Scene-Routed Synthesis using editable DB Prompt Templates + enabled Extractor Mods
    focus_context = _read_focus_snippet(ctx_cfg)
    try:
        from .plugin_engine import get_effective_prompt_templates
        eff_tpls = get_effective_prompt_templates(db, cfg, demo_mode=False)
    except Exception:
        eff_tpls = db.list_prompt_templates()
    custom_templates = {t["key"]: t["instruction"] for t in eff_tpls}
    compact_for_cards = _build_compact_paragraph_transcript(segments, max_chars=20000)
    if len(segments) <= 80 and full_transcript.strip():
        llm_cards = _generate_llm_cards(
            full_transcript, scene, matched_course, focus_context, llm_cfg, custom_templates
        )
        cards.extend(llm_cards)
    elif structured_notes.get("outline_sections") or structured_notes.get("chapters"):
        # For long lectures/meetings (>80 segments), synthesize clean insight cards directly from structured_notes
        # to avoid a redundant second 20k-token LLM roundtrip while keeping Daily Hub 100% populated!
        for sec in (structured_notes.get("outline_sections") or [])[:5]:
            lines = []
            for it in (sec.get("items") or []):
                sub = it.get("subtitle") or ""
                pts = "；".join(it.get("points") or [])
                lines.append(f"• {sub}：{pts}" if sub else f"• {pts}")
            if lines:
                cards.append({
                    "category": "course_card" if scene == "classroom" else "daily_review",
                    "title": sec.get("title") or "核心要点",
                    "body": "\n".join(lines),
                    "evidence_quote": "",
                    "wall_time": "",
                })
        for td in (structured_notes.get("todos") or []):
            if td.get("task"):
                cards.append({
                    "category": "todo",
                    "title": str(td["task"])[:48],
                    "body": str(td["task"]),
                    "evidence_quote": "",
                    "wall_time": str(td.get("time_label") or ""),
                })
    elif compact_for_cards.strip():
        llm_cards = _generate_llm_cards(
            compact_for_cards, scene, matched_course, focus_context, llm_cfg, custom_templates
        )
        cards.extend(llm_cards)

    # Auto-upgrade generic / numeric recording filenames to semantic `auto_title`
    cur_title = sess.get("title") or ""
    auto_title = (structured_notes.get("auto_title") or "").strip()
    is_generic_title = bool(
        auto_title
        and (
            "随身录音" in cur_title
            or "record_audio" in cur_title.lower()
            or "自动收件箱" in cur_title
            or re.match(r"^\d{6,}", cur_title)
        )
    )
    new_title = auto_title if is_generic_title else cur_title

    ts = now_iso()
    with db.connect() as conn:
        conn.execute("DELETE FROM insight_cards WHERE session_id = ? AND approved = 0", (session_id,))
        for c in cards:
            conn.execute(
                "INSERT INTO insight_cards (session_id, category, title, body, evidence_quote, wall_time, meta_json, approved, exported, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, '{}', 0, 0, ?)",
                (
                    session_id,
                    c["category"],
                    c["title"],
                    c["body"],
                    c.get("evidence_quote") or "",
                    c.get("wall_time") or "",
                    ts,
                ),
            )
        conn.execute(
            "UPDATE sessions SET title = ?, structured_notes_json = ?, updated_at = ? WHERE id = ?",
            (new_title, json.dumps(structured_notes, ensure_ascii=False), ts, session_id),
        )
        conn.execute("DELETE FROM daily_reports WHERE record_date = ?", (sess["record_date"],))

    return cards


def _generate_llm_cards(
    transcript: str,
    scene: str,
    matched_course: str,
    focus_context: str,
    llm_cfg: Dict[str, Any],
    custom_templates: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    scene_instructions = {
        "classroom": (
            f"当前匹配课程：{matched_course or '课堂录音'}。请重点提炼：\n"
            "1) 老师强调的考试重点、定理适用前提或易错点（category='course_card'）\n"
            "2) 明确提到的作业、实验或考试截止时间（category='todo'）\n"
            "3) 佩戴者小声嘀咕没听懂的卡点或课后需补漏处（category='daily_review'）"
        ),
        "fde_research": (
            "当前为企业业务现场访谈模式。请重点提炼：\n"
            "1) 受访者描述的实际业务流转步骤、手工表格与痛点（category='daily_review'）\n"
            "2) 对方口述的关键经验数字、故障现象或价格信息（category='fde_factcheck'）\n"
            "3) 下一步需找谁核实或可切入改造的具体小工具建议（category='todo'）"
        ),
        "team_sync": (
            "当前为项目/实验室协作模式。请重点提炼：\n"
            "1) 双向承诺账单：明确区分「我答应给对方的交付物」与「对方承诺给我的上游条件」（category='commitment'）\n"
            "2) 若上下文中有沟通对象备忘（例如对不懂技术的负责人只报现象不报术语），直接附上拟好的跟进消息草稿（category='todo'）"
        ),
        "daily_review": (
            "当前为全天综合复盘模式。请重点提炼：\n"
            "1) 今日核心事实摘要：只写干成了什么、定下了什么结论（category='daily_review'）\n"
            "2) 偏航审计：对照【当前焦点】与【当前有效决定】，直接挑刺今天是否有偏离主线、乱立新坑或可砍掉的杂事（category='focus_audit'）\n"
            "3) 双向承诺与行动待办（category='commitment' 或 'todo'）\n"
            "4) 可直接交给 AI 在后台代跑的调研或代码工单（category='agent_task'）"
        ),
    }
    if custom_templates:
        scene_instructions.update(custom_templates)

    guide = scene_instructions.get(scene, scene_instructions["daily_review"])
    if matched_course and scene == "classroom":
        guide = f"当前匹配课表课程：{matched_course}\n{guide}"
    prompt = (
        f"{guide}\n\n"
        "请输出 JSON，格式严格为：\n"
        "{\"cards\": [{\"category\": \"daily_review|focus_audit|todo|commitment|agent_task|course_card|fde_factcheck|idea\", "
        "\"title\": \"简明直白标题\", \"body\": \"具体要点（多条可用 • 分行）\", \"evidence_quote\": \"对应原话摘录\", \"wall_time\": \"HH:MM:SS\"}]}\n"
        "卡片总数控制在 3 到 6 张，宁缺毋滥，没有证据支撑的不要编造。\n\n"
        f"{focus_context}\n\n"
        f"【录音分轨全文】\n{transcript[:12000]}"
    )

    try:
        res = _call_llm_json(prompt, llm_cfg)
        if res and isinstance(res.get("cards"), list):
            valid = []
            for item in res["cards"]:
                if item.get("title") and item.get("body"):
                    valid.append({
                        "category": item.get("category") or "daily_review",
                        "title": str(item["title"]).strip(),
                        "body": str(item["body"]).strip(),
                        "evidence_quote": str(item.get("evidence_quote") or "").strip(),
                        "wall_time": str(item.get("wall_time") or "").strip(),
                    })
            if valid:
                return valid
    except Exception:
        pass

    # Deterministic offline fallback when no LLM API key or network is available
    lines = [ln for ln in transcript.splitlines() if ln.strip()]
    preview = "\n".join(lines[:6])
    return [
        {
            "category": "daily_review",
            "title": f"本场录音基础摘要（共 {len(lines)} 句对话）",
            "body": f"已完成本地离线声纹分轨与口令扫描（当前模式：{scene}）。前排对话摘录：\n{preview}",
            "evidence_quote": lines[0] if lines else "",
            "wall_time": "",
        }
    ]


def ask_memory_rag(
    db: Database,
    question: str,
    cfg: Dict[str, Any],
    scope_session_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Inspired by BasedHardware/omi & Scriberr:
    Search historical (or current-session) utterances and answer strictly grounded in timestamped audio citations.
    """
    hits = db.search_across_sessions(question, session_id=scope_session_id, limit=28)
    if not hits:
        return {
            "answer": "本地音轨库中暂未检索到相关对话记录。",
            "citations": [],
        }

    evidence_lines = []
    for idx, h in enumerate(hits, 1):
        evidence_lines.append(
            f"[#{idx} | {h['record_date']} {h['wall_start']} | {h['speaker_name']} | 批次:{h['session_title']}] {h['text']}"
        )
    evidence_block = "\n".join(evidence_lines)

    llm_cfg = cfg.get("llm") or {}
    prompt = (
        f"用户提问：{question}\n\n"
        "下面是检索到的真实历史录音原话片段（带编号 #1, #2...）。\n"
        "请严格依据这些原话直接回答问题（若原话未提及请直说未查到，严禁编造），并指出引用了哪几条证据编号。\n"
        "严格输出 JSON：{\"answer\": \"结论先行的大白话回答\", \"cited_indices\": [1, 3]}\n\n"
        f"【检索到的原声片段】\n{evidence_block}"
    )

    try:
        res = _call_llm_json(prompt, llm_cfg)
        if res and res.get("answer"):
            indices = [int(i) for i in (res.get("cited_indices") or []) if isinstance(i, (int, str)) and str(i).isdigit()]
            cited = [hits[i - 1] for i in indices if 1 <= i <= len(hits)]
            if not cited:
                cited = hits[:4]
            return {
                "answer": str(res["answer"]).strip(),
                "citations": cited[:8],
            }
    except Exception:
        pass

    # Offline fallback: return matched snippets directly
    summary = "\n".join(f"• [{h['record_date']} {h['wall_start']}] {h['speaker_name']}：{h['text']}" for h in hits[:5])
    return {
        "answer": f"为您检索到以下最相关的 {min(len(hits), 5)} 条录音原话：\n{summary}",
        "citations": hits[:5],
    }
