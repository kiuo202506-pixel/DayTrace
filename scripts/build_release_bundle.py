#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_release_bundle.py —— Clean Distributable Portable ZIP & Windows Installer Builder.

Guarantees:
  1. Runs `scripts/privacy_guard.py` BEFORE staging a single file so personal `daytrace.db`,
     `config.local.json`, audio clips, or private plugins can NEVER leak into a distributable package.
  2. Verifies `frontend/dist` is built (so end users do NOT need Node.js installed).
  3. Produces:
     - `dist_release/DayTrace-Portable-<version>/` (clean ready-to-run folder with 1-click `.bat` / `.sh` launchers)
     - `dist_release/DayTrace-Portable-<version>-Win64.zip`
     - Optional `dist_release/DayTrace-Setup-<version>.exe` if Inno Setup (`ISCC.exe`) is available.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.changelog_data import CURRENT_VERSION  # noqa: E402


EXCLUDE_PY_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache"}


def _copy_clean_tree(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store", "*.db", "*.sqlite*"),
        dirs_exist_ok=True,
    )


def _write_windows_launchers(stage_dir: Path) -> None:
    app_bat = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "set PYTHONUTF8=1\r\n"
        "cd /d \"%~dp0\"\r\n"
        "if exist \".venv\\Scripts\\python.exe\" (\r\n"
        "  \".venv\\Scripts\\python.exe\" cli.py app\r\n"
        ") else (\r\n"
        "  python cli.py app\r\n"
        ")\r\n"
        "if errorlevel 1 (\r\n"
        "  echo.\r\n"
        "  echo [提示] 首次运行请先双击「一键初始化环境与模型.bat」完成依赖安装。\r\n"
        "  pause\r\n"
        ")\r\n"
    )
    (stage_dir / "启动昼迹桌面端.bat").write_bytes(app_bat.encode("utf-8"))

    init_bat = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "set PYTHONUTF8=1\r\n"
        "cd /d \"%~dp0\"\r\n"
        "echo ============================================================\r\n"
        "echo   DayTrace 昼迹 · 首次运行环境初始化向导\r\n"
        "echo ============================================================\r\n"
        "if not exist \".venv\\Scripts\\python.exe\" (\r\n"
        "  echo [1/3] 正在创建独立 Python 虚拟环境 .venv ...\r\n"
        "  python -m venv .venv\r\n"
        ")\r\n"
        "echo [2/3] 正在安装核心运行依赖 ...\r\n"
        "\".venv\\Scripts\\python.exe\" -m pip install --upgrade pip\r\n"
        "\".venv\\Scripts\\python.exe\" -m pip install -r requirements.txt\r\n"
        "if not exist \"config.local.json\" copy \"config.example.json\" \"config.local.json\" >nul\r\n"
        "echo [3/3] 正在运行环境自检 ...\r\n"
        "\".venv\\Scripts\\python.exe\" cli.py doctor\r\n"
        "echo.\r\n"
        "echo 如需下载本地离线声纹与语音识别模型，可执行：\r\n"
        "echo   .venv\\Scripts\\python.exe cli.py setup-models --tier fast\r\n"
        "echo   .venv\\Scripts\\python.exe cli.py setup-models --tier flagship\r\n"
        "echo.\r\n"
        "pause\r\n"
    )
    (stage_dir / "一键初始化环境与模型.bat").write_bytes(init_bat.encode("utf-8"))


def build_bundle(output_root: Path, skip_zip: bool = False) -> Path:
    print("[1/4] 执行发布前隐私与敏感路径守卫检查 (privacy_guard.py)...")
    pg = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "privacy_guard.py"), "--strict-disk"],
        cwd=str(PROJECT_ROOT),
    )
    if pg.returncode != 0:
        raise RuntimeError("隐私扫描未通过，已中止打包！")

    dist_index = PROJECT_ROOT / "frontend" / "dist" / "index.html"
    if not dist_index.is_file():
        raise RuntimeError("未找到 frontend/dist/index.html，请先构建前端静态包后再打包。")

    ver_clean = CURRENT_VERSION.lstrip("v")
    bundle_name = f"DayTrace-Portable-v{ver_clean}"
    stage_dir = output_root / bundle_name
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    print(f"[2/4] 正在归集纯净发行文件 -> {stage_dir}")
    _copy_clean_tree(PROJECT_ROOT / "backend", stage_dir / "backend")
    _copy_clean_tree(PROJECT_ROOT / "frontend" / "dist", stage_dir / "frontend" / "dist")
    _copy_clean_tree(PROJECT_ROOT / "plugins", stage_dir / "plugins")
    _copy_clean_tree(PROJECT_ROOT / "examples", stage_dir / "examples")
    _copy_clean_tree(PROJECT_ROOT / "docs", stage_dir / "docs")

    (stage_dir / "scripts").mkdir(parents=True, exist_ok=True)
    for s_name in ("setup_models.py", "smoke_test.py", "privacy_guard.py"):
        sp = PROJECT_ROOT / "scripts" / s_name
        if sp.is_file():
            shutil.copy2(sp, stage_dir / "scripts" / s_name)

    root_files = [
        "cli.py",
        "config.example.json",
        "mcp.example.json",
        "models.manifest.json",
        "requirements.txt",
        "requirements-gpu.txt",
        "README.md",
        "CHANGELOG.md",
        "LICENSE",
        "SECURITY.md",
        "Dockerfile",
        "docker-compose.yml",
        "start.ps1",
        "start-widget.ps1",
        "start.sh",
    ]
    for rf in root_files:
        src_f = PROJECT_ROOT / rf
        if src_f.is_file():
            shutil.copy2(src_f, stage_dir / rf)

    (stage_dir / "data").mkdir(exist_ok=True)
    _write_windows_launchers(stage_dir)

    zip_path = output_root / f"{bundle_name}-Win64.zip"
    if not skip_zip:
        print(f"[3/4] 正在压缩免安装便携包 -> {zip_path}")
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for item in sorted(stage_dir.rglob("*")):
                if item.is_file():
                    zf.write(item, arcname=str(Path(bundle_name) / item.relative_to(stage_dir)))

    iscc = shutil.which("ISCC") or shutil.which("iscc")
    for env_k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base_v = os.environ.get(env_k, "")
        if not iscc and base_v:
            cand_p = Path(base_v) / "Inno Setup 6" / "ISCC.exe"
            if cand_p.is_file():
                iscc = str(cand_p)
    iss_script = PROJECT_ROOT / "installer" / "DayTrace.iss"
    if iscc and iss_script.is_file():
        print(f"[4/4] 检测到 Inno Setup ({iscc})，正在编译标准 Windows 安装程序 (.exe)...")
        subprocess.run(
            [
                iscc,
                f"/DMyAppVersion={ver_clean}",
                f"/DSourceStageDir={stage_dir}",
                f"/DOutputDir={output_root}",
                str(iss_script),
            ],
            check=True,
        )
    else:
        print("[4/4] 已生成免 Node 免配置绿色便携包；如需编译单文件 Setup.exe，安装 Inno Setup 6 后重跑本脚本即可自动编译 installer/DayTrace.iss。")

    return zip_path if not skip_zip else stage_dir


def main() -> int:
    ap = argparse.ArgumentParser(description="构建 DayTrace 纯净发行便携包与 Windows 安装器")
    ap.add_argument("--out-dir", default=str(PROJECT_ROOT / "dist_release"), help="输出目录（已被 .gitignore 忽略）")
    ap.add_argument("--no-zip", action="store_true")
    args = ap.parse_args()
    out = build_bundle(Path(args.out_dir).resolve(), skip_zip=args.no_zip)
    print(f"\n打包完成：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
