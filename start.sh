#!/usr/bin/env bash
# DayTrace · 昼迹 macOS / Linux 本地按需启动脚本（不做开机自启）
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

export PYTHONUTF8=1

if [ -x ".venv/bin/python" ]; then
  PY_EXE=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PY_EXE="python3"
else
  PY_EXE="python"
fi

exec "$PY_EXE" cli.py serve --host "${HOST:-127.0.0.1}" --port "${PORT:-8320}"
