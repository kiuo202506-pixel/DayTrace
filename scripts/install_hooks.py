#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Install Git pre-commit hook running `scripts/privacy_guard.py` before every commit."""

from __future__ import annotations

import os
import stat
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK_PATH = REPO_ROOT / ".git" / "hooks" / "pre-commit"

HOOK_SCRIPT = """#!/usr/bin/env sh
set -e
if command -v python3 >/dev/null 2>&1; then
  python3 scripts/privacy_guard.py
else
  python scripts/privacy_guard.py
fi
"""


def main() -> int:
    if not (REPO_ROOT / ".git").is_dir():
        print("Git repository not initialized yet. Run `git init` first.")
        return 1
    HOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    HOOK_PATH.write_text(HOOK_SCRIPT, encoding="utf-8", newline="\n")
    try:
        st = os.stat(HOOK_PATH)
        os.chmod(HOOK_PATH, st.st_mode | stat.S_IEXEC)
    except OSError:
        pass
    print(f"Installed Git pre-commit privacy guard hook at: {HOOK_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
