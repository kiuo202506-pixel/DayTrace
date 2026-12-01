# -*- coding: utf-8 -*-
"""Configuration loader with clean separation between open-source defaults and local paths."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _parse_env_file(path_str: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    if not path_str:
        return result
    p = Path(path_str)
    if not p.is_file():
        return result
    for raw_line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            result[key] = val
    return result


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return k[:2] + "••••" + k[-2:]
    return f"{k[:6]}••••{k[-4:]}"


def normalize_llm_base_url(raw_url: str) -> str:
    u = (raw_url or "").strip().rstrip("/")
    if not u:
        return "https://api.deepseek.com"
    for suffix in ("/chat/completions", "/v1/messages", "/messages", "/responses"):
        if u.endswith(suffix):
            u = u[: -len(suffix)].rstrip("/")
            break
    return u


def load_config() -> Dict[str, Any]:
    example_path = PROJECT_ROOT / "config.example.json"
    local_path = PROJECT_ROOT / "config.local.json"

    cfg: Dict[str, Any] = {}
    local_cfg: Dict[str, Any] = {}
    if example_path.is_file():
        cfg = json.loads(example_path.read_text(encoding="utf-8"))
    if local_path.is_file():
        local_cfg = json.loads(local_path.read_text(encoding="utf-8"))
        cfg = _deep_merge(cfg, local_cfg)

    env_data_dir = os.environ.get("DAYTRACE_DATA_DIR", "").strip()
    data_dir = Path(env_data_dir or cfg.get("data_dir") or "./data")
    if not data_dir.is_absolute():
        data_dir = (PROJECT_ROOT / data_dir).resolve()
    cfg["data_dir"] = str(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "sessions").mkdir(parents=True, exist_ok=True)
    (data_dir / "voice_enroll").mkdir(parents=True, exist_ok=True)
    (data_dir / "exports").mkdir(parents=True, exist_ok=True)

    llm = cfg.setdefault("llm", {})
    local_llm = local_cfg.get("llm") if isinstance(local_cfg.get("llm"), dict) else {}
    local_explicit_key = (local_llm.get("api_key") or "").strip()
    disable_env_fallback = bool(local_llm.get("disable_env_fallback"))
    env_vars = _parse_env_file(llm.get("env_file", ""))

    if local_explicit_key:
        llm["api_key"] = local_explicit_key
        llm["key_source"] = "local_config"
    elif disable_env_fallback:
        llm["api_key"] = ""
        llm["key_source"] = "none"
    else:
        env_key = (
            os.environ.get("DAYTRACE_LLM_API_KEY")
            or os.environ.get("DEEPSEEK_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or env_vars.get("DEEPSEEK_API_KEY")
            or env_vars.get("OPENAI_API_KEY")
            or ""
        ).strip()
        llm["api_key"] = env_key
        llm["key_source"] = "env" if env_key else "none"

    raw_base = (
        (local_llm.get("base_url") or "").strip()
        or os.environ.get("DAYTRACE_LLM_BASE_URL")
        or os.environ.get("DEEPSEEK_BASE_URL")
        or env_vars.get("DEEPSEEK_BASE_URL")
        or llm.get("base_url")
        or "https://api.deepseek.com"
    )
    llm["base_url"] = normalize_llm_base_url(raw_base)

    raw_protocol = (local_llm.get("protocol") or llm.get("protocol") or "auto").strip().lower()
    llm["protocol"] = raw_protocol if raw_protocol in ("auto", "openai_chat", "anthropic_messages", "openai_responses") else "auto"

    raw_model = (
        (local_llm.get("model") or "").strip()
        or os.environ.get("DAYTRACE_LLM_MODEL")
        or os.environ.get("DEEPSEEK_MODEL")
        or env_vars.get("DEEPSEEK_MODEL")
        or llm.get("model")
        or "deepseek-flash"
    ).strip()
    if raw_model in ("deepseek-chat", "deepseek-v4-flash"):
        raw_model = "deepseek-flash"
    llm["model"] = raw_model or "deepseek-flash"
    return cfg


def save_llm_config(
    base_url: str,
    model: str,
    protocol: str = "auto",
    api_key: str | None = None,
    clear_key: bool = False,
) -> Dict[str, Any]:
    """Persist LLM provider settings into `config.local.json` (UTF-8 no BOM) and return reloaded `cfg`."""
    local_path = PROJECT_ROOT / "config.local.json"
    local_cfg: Dict[str, Any] = {}
    if local_path.is_file():
        local_cfg = json.loads(local_path.read_text(encoding="utf-8"))

    llm_block = local_cfg.setdefault("llm", {})
    llm_block["base_url"] = normalize_llm_base_url(base_url)
    llm_block["model"] = (model or "").strip() or "deepseek-flash"
    proto_clean = (protocol or "auto").strip().lower()
    llm_block["protocol"] = (
        proto_clean if proto_clean in ("auto", "openai_chat", "anthropic_messages", "openai_responses") else "auto"
    )

    if clear_key:
        llm_block["api_key"] = ""
        llm_block["disable_env_fallback"] = True
    elif api_key is not None and api_key.strip():
        llm_block["api_key"] = api_key.strip()
        llm_block.pop("disable_env_fallback", None)

    local_path.write_text(json.dumps(local_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return load_config()
