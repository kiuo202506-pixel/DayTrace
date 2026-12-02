#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scripts/privacy_guard.py —— Pre-publish, CI & Git pre-commit privacy/secret/jargon scanner for DayTrace.

Scans all non-ignored source, config, script, SVG, and markdown files in the repository against:
  1. Built-in credential, token, personal vault filename, local machine path, and forbidden jargon patterns.
  2. Git index safety check (when `.git` exists, fails immediately if `.db`, `.ogg`, `.wav`, `config.local.json`, or `.env` is tracked).
  3. Optional user-private keyword blocklist defined outside the repository (`privacy_blocklist_path` in `config.local.json`
     or `DAYTRACE_PRIVACY_BLOCKLIST` env var), so private names/companies/courses never enter the public codebase.
  4. Optional `--strict-disk` check before manual `.zip` packaging (fails if legacy untracked `data/` or `_归档_*` remain on disk).

Usage:
  python scripts/privacy_guard.py [--strict-disk]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import List, Tuple

sys.stdout.reconfigure(encoding="utf-8")

REPO_ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "dist_release",
    "__pycache__",
    ".venv",
    "venv",
    "data",
    "user_data",
    ".runtime",
    "models",
    ".pytest_cache",
    ".ruff_cache",
}

SKIP_FILES = {
    "config.local.json",
    ".mcp.json",
    ".env",
    ".env.local",
    ".privacy_blocklist.txt",
    "package-lock.json",
}

TEXT_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".css", ".html", ".svg",
    ".json", ".md", ".ps1", ".sh", ".bat", ".cmd", ".csv", ".sql",
    ".yml", ".yaml", ".toml", ".txt", ".webmanifest",
}

_FORBIDDEN_JARGON = (
    "\u53e3\u5f84",
    "\u843d\u4f4d",
    "\u69fd\u4f4d",
    "\u5b9e\u4f53\u5f52\u4e00",
    "\u6cbb\u7406",
    "\u95ed\u73af",
    "\u8d4b\u80fd",
    "\u6293\u624b",
    "L0-L3",
)

BUILTIN_REGEXES: List[Tuple[str, re.Pattern[str]]] = [
    ("API Secret / Cloud Token", re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{24,}|github_pat_[A-Za-z0-9_]{24,}|hf_[A-Za-z0-9]{20,}|AIzaSy[A-Za-z0-9_\-]{28,})\b")),
    ("Hardcoded Local Drive Path", re.compile(r"(?<![A-Za-z0-9_\\])[C-Z]:(?:\\\\|/|(?:\\(?![-\|sSwWdDbB])))[A-Za-z0-9_\-\u4e00-\u9fff]", re.IGNORECASE)),
    ("Hardcoded WSL Mount Path", re.compile(r"/mnt/[c-z]/[A-Za-z0-9_\-\u4e00-\u9fff]", re.IGNORECASE)),
    ("Personal Numbered Vault Filename", re.compile(r"\b(?:00-主索引|05-调研索引|10-我|15-人|20-现在|30-决定|40-项目|45-技术栈|50-环境)\.md\b")),
]

FORBIDDEN_GIT_TRACKED_PATTERNS = (
    "config.local.json",
    ".mcp.json",
    ".env",
    ".db",
    ".sqlite",
    ".ogg",
    ".wav",
    ".m4a",
    ".mp3",
    ".flac",
    ".opus",
    "_归档_",
)


def _load_private_blocklist() -> List[str]:
    env_p = os.environ.get("DAYTRACE_PRIVACY_BLOCKLIST", "").strip()
    cfg_p = REPO_ROOT / "config.local.json"
    candidates: List[Path] = []
    if env_p:
        candidates.append(Path(env_p))
    if cfg_p.is_file():
        try:
            cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
            bp = (cfg.get("privacy_blocklist_path") or "").strip()
            if bp:
                candidates.append(Path(bp))
        except Exception:
            pass
    words: List[str] = []
    for p in candidates:
        if p.is_file():
            for ln in p.read_text(encoding="utf-8").splitlines():
                w = ln.strip()
                if w and not w.startswith("#"):
                    words.append(w)
    return words


def _check_git_tracked_files(violations: List[str]) -> None:
    if not (REPO_ROOT / ".git").exists():
        return
    try:
        proc = subprocess.run(
            ["git", "ls-files"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
        if proc.returncode == 0:
            for rel in proc.stdout.splitlines():
                low = rel.lower()
                if any(pat.lower() in low for pat in FORBIDDEN_GIT_TRACKED_PATTERNS) or low.startswith("data/"):
                    violations.append(f"[GIT_TRACKED_SECRET_OR_DATA] {rel} is tracked in Git index!")
    except Exception:
        pass


def _check_local_untracked_dirs(strict_disk: bool, violations: List[str]) -> List[str]:
    notices: List[str] = []
    data_dir = REPO_ROOT / "data"
    if data_dir.is_dir() and any(data_dir.iterdir()):
        msg = "Local gitignored `data/` folder exists on disk (safe for `git push`, exclude if creating a manual `.zip`)."
        if strict_disk:
            violations.append(f"[STRICT_DISK] {msg}")
        else:
            notices.append(msg)
    for item in REPO_ROOT.iterdir():
        if item.is_dir() and item.name.startswith("_归档_"):
            msg = f"Local gitignored `{item.name}/` folder exists on disk (safe for `git push`, exclude if creating a manual `.zip`)."
            if strict_disk:
                violations.append(f"[STRICT_DISK] {msg}")
            else:
                notices.append(msg)
    return notices


def scan_repo(strict_disk: bool = False) -> int:
    block_words = _load_private_blocklist()
    violations: List[str] = []
    scanned_files = 0
    _check_git_tracked_files(violations)
    disk_notices = _check_local_untracked_dirs(strict_disk, violations)

    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith("_归档_")]
        root_p = Path(root)
        for fname in files:
            if fname in SKIP_FILES:
                continue
            fp = root_p / fname
            if fp.suffix.lower() not in TEXT_EXTS:
                continue
            rel = fp.relative_to(REPO_ROOT)
            is_self = rel.as_posix() == "scripts/privacy_guard.py"
            scanned_files += 1
            try:
                content = fp.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue

            for lineno, line in enumerate(content.splitlines(), start=1):
                if not is_self:
                    for label, rgx in BUILTIN_REGEXES:
                        if rgx.search(line):
                            violations.append(f"[BUILTIN:{label}] {rel}:{lineno} -> {line.strip()[:110]}")
                    for jw in _FORBIDDEN_JARGON:
                        if jw in line:
                            violations.append(f"[FORBIDDEN_JARGON] {rel}:{lineno} -> matched disallowed buzzword")
                            break
                for bw in block_words:
                    if bw.isascii() and len(bw) <= 4 and bw.isalnum():
                        if re.search(rf"(?<![A-Za-z0-9]){re.escape(bw)}(?![A-Za-z0-9])", line, re.IGNORECASE):
                            violations.append(f"[PRIVATE_WORD] {rel}:{lineno} -> matched private blocklist term")
                            break
                    elif bw.lower() in line.lower():
                        violations.append(f"[PRIVATE_WORD] {rel}:{lineno} -> matched private blocklist term")
                        break

    print(f"Scanned {scanned_files} repository files (private blocklist terms loaded: {len(block_words)}).")
    for n in disk_notices:
        print(f"  [DISK_NOTE] {n}")

    if violations:
        print(f"FAILED: Found {len(violations)} privacy/path/jargon violation(s):")
        for v in violations[:40]:
            print(f"  - {v}")
        return 1

    print("PASSED: Zero personal data, secrets, disallowed buzzwords, or hardcoded machine paths found in public repository files.")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="DayTrace Privacy & Secret Guard")
    ap.add_argument("--strict-disk", action="store_true", help="Also fail if gitignored local data/ or archive folders exist on disk")
    parsed = ap.parse_args()
    raise SystemExit(scan_repo(strict_disk=parsed.strict_disk))
