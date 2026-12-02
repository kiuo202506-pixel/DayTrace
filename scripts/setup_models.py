#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
setup_models.py —— Environment Doctor & Standardized Model Downloader for DayTrace.

Usage:
  python scripts/setup_models.py doctor
  python scripts/setup_models.py download --tier flagship --hub modelscope --write-config
  python scripts/setup_models.py download --tier fast --hub huggingface --models-root ./models/modelscope
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = PROJECT_ROOT / "models.manifest.json"
CONFIG_EXAMPLE = PROJECT_ROOT / "config.example.json"
CONFIG_LOCAL = PROJECT_ROOT / "config.local.json"


def load_manifest() -> Dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _resolve_active_config() -> Dict[str, Any]:
    base = json.loads(CONFIG_EXAMPLE.read_text(encoding="utf-8")) if CONFIG_EXAMPLE.is_file() else {}
    if CONFIG_LOCAL.is_file():
        try:
            loc = json.loads(CONFIG_LOCAL.read_text(encoding="utf-8"))
            for k, v in loc.items():
                if isinstance(v, dict) and isinstance(base.get(k), dict):
                    base[k] = {**base[k], **v}
                else:
                    base[k] = v
        except Exception:
            pass
    return base


def _model_present_on_disk(m_spec: Dict[str, Any], models_root: Path, cfg: Dict[str, Any]) -> tuple[bool, Path]:
    eng = cfg.get("engines") or {}
    ckey = m_spec.get("config_key") or ""
    if ckey == "funasr_cache_dir" and eng.get("funasr_cache_dir"):
        sub_name = Path(m_spec["local_rel_dir"]).name
        p_cfg = (PROJECT_ROOT / str(eng["funasr_cache_dir"])).resolve() / sub_name
        if p_cfg.is_dir() and any(p_cfg.iterdir()):
            return True, p_cfg
    elif ckey and eng.get(ckey):
        p_cfg = (PROJECT_ROOT / str(eng[ckey])).resolve()
        if p_cfg.is_dir() and any(p_cfg.iterdir()):
            return True, p_cfg

    cand = (models_root / m_spec["local_rel_dir"]).resolve()
    if cand.is_dir() and any(cand.iterdir()):
        return True, cand
    return False, cand


def run_doctor(models_root_arg: str = "") -> int:
    manifest = load_manifest()
    cfg = _resolve_active_config()
    eng = cfg.get("engines") or {}
    default_root = Path(models_root_arg or eng.get("modelscope_root_dir") or manifest["default_root"])
    if not default_root.is_absolute():
        default_root = (PROJECT_ROOT / default_root).resolve()

    print("============================================================")
    print("DayTrace · 昼迹 运行环境与声学模型自检报告 (Doctor)")
    print("============================================================")
    print(f"  Python 运行时   : {sys.version.split()[0]} ({sys.executable})")

    dist_ok = (PROJECT_ROOT / "frontend" / "dist" / "index.html").is_file()
    print(f"  前端静态构建包  : {'[已就绪] frontend/dist' if dist_ok else '[未构建] 请在 frontend 目录执行 npm install && npm run build'}")

    ff_bin = eng.get("ffmpeg_bin") or "ffmpeg"
    ff_resolved = ff_bin if os.path.isfile(ff_bin) else (shutil.which(ff_bin) or shutil.which("ffmpeg"))
    print(f"  FFmpeg 音频引擎 : {f'[已就绪] {ff_resolved}' if ff_resolved else '[未安装] 本地音频转写需要安装 ffmpeg 并加入 PATH'}")

    sys.path.insert(0, str(PROJECT_ROOT))
    from backend.pdf_exporter import _locate_browser_executable, _locate_katex_dir

    br_bin = _locate_browser_executable()
    katex_dir = _locate_katex_dir()
    print(f"  长 PDF 矢量引擎 : {f'[已就绪] {br_bin}' if br_bin else '[未检出] 需安装 Edge / Chrome 或 Playwright Chromium'}")
    print(f"  离线公式字体包  : {f'[已就绪] {katex_dir}' if katex_dir else '[缺失] vendor/katex'}")

    gpu_desc = "未安装 torch（当前为轻量纯 Web 模式）"
    try:
        import torch

        if torch.cuda.is_available():
            dev_name = torch.cuda.get_device_name(0)
            vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
            gpu_desc = f"[CUDA 就绪] {dev_name} ({vram_gb:.1f} GB VRAM, torch {torch.__version__})"
        elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            gpu_desc = f"[Apple MPS 就绪] torch {torch.__version__}"
        else:
            gpu_desc = f"[CPU 模式] torch {torch.__version__}（未检出可用 CUDA 设备）"
    except Exception:
        worker_py = str(eng.get("funasr_python") or eng.get("qwen3_asr_python") or "").strip()
        if worker_py and os.path.isfile(worker_py):
            import subprocess

            probe = subprocess.run(
                [
                    worker_py,
                    "-c",
                    "import torch; print(f'[独立 Worker CUDA 就绪] {torch.cuda.get_device_name(0)} ({torch.cuda.get_device_properties(0).total_memory/1024**3:.1f} GB VRAM, torch {torch.__version__})' if torch.cuda.is_available() else f'[独立 Worker CPU] torch {torch.__version__}')",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            if probe.returncode == 0 and probe.stdout.strip():
                gpu_desc = probe.stdout.strip()
    print(f"  深度学习加速卡  : {gpu_desc}")

    print("\n--- 标准模型清单状态 (models.manifest.json) ---")
    for m_key, m_spec in (manifest.get("models") or {}).items():
        ok, path_res = _model_present_on_disk(m_spec, default_root, cfg)
        status = "[已就绪]" if ok else "[未下载]"
        print(f"  {status} {m_key:<26} ({m_spec['size_mb']:>4} MB) · {m_spec['role']}")
        if ok:
            print(f"           路径: {path_res}")

    print("\n提示：运行 `python cli.py setup-models --tier flagship` 可一键断点续传下载全量模型。")
    return 0


def run_download(
    tier: str = "flagship",
    hub: str = "modelscope",
    models_root_arg: str = "",
    write_config: bool = True,
    dry_run: bool = False,
) -> int:
    manifest = load_manifest()
    tiers = manifest.get("tiers") or {}
    if tier not in tiers:
        print(f"不支持的 tier: {tier}（可选：{', '.join(tiers.keys())}）")
        return 2

    target_keys: List[str] = tiers[tier].get("models") or []
    models_root = Path(models_root_arg or manifest["default_root"])
    if not models_root.is_absolute():
        models_root = (PROJECT_ROOT / models_root).resolve()

    print(f"准备配置 [{tiers[tier]['label']}] -> 目标目录: {models_root}")
    if not target_keys:
        print("Tier 0 无需下载本地声学模型。")
        return 0

    models_root.mkdir(parents=True, exist_ok=True)
    all_specs = manifest["models"]

    for idx, key in enumerate(target_keys, 1):
        spec = all_specs[key]
        local_dir = models_root / spec["local_rel_dir"]
        repo_id = spec["modelscope_id"] if hub == "modelscope" else spec["huggingface_id"]
        print(f"\n[{idx}/{len(target_keys)}] {key} ({spec['size_mb']} MB) <- {hub}:{repo_id}")
        if local_dir.is_dir() and any(local_dir.iterdir()):
            print(f"  已存在本地缓存，跳过重复下载: {local_dir}")
            continue
        if dry_run:
            print(f"  [Dry-Run] 将下载至: {local_dir}")
            continue

        local_dir.parent.mkdir(parents=True, exist_ok=True)
        if hub == "modelscope":
            try:
                from modelscope.hub.snapshot_download import snapshot_download
            except ImportError:
                print("缺少 modelscope 依赖，请先执行: pip install modelscope")
                return 1
            snapshot_download(model_id=repo_id, local_dir=str(local_dir))
        else:
            try:
                from huggingface_hub import snapshot_download
            except ImportError:
                print("缺少 huggingface_hub 依赖，请先执行: pip install huggingface_hub")
                return 1
            snapshot_download(repo_id=repo_id, local_dir=str(local_dir))
        print(f"  下载完成: {local_dir}")

    if write_config and not dry_run:
        cfg_data = json.loads(CONFIG_LOCAL.read_text(encoding="utf-8")) if CONFIG_LOCAL.is_file() else json.loads(CONFIG_EXAMPLE.read_text(encoding="utf-8"))
        eng = cfg_data.setdefault("engines", {})
        eng["modelscope_root_dir"] = str(models_root)
        eng["funasr_cache_dir"] = str(models_root / "iic")
        if "qwen3_asr_1_7b" in target_keys:
            eng["qwen3_asr_model_dir"] = str(models_root / all_specs["qwen3_asr_1_7b"]["local_rel_dir"])
            if not eng.get("qwen3_asr_python"):
                eng["qwen3_asr_python"] = sys.executable
        if "qwen3_forced_aligner_0_6b" in target_keys:
            eng["qwen3_aligner_model_dir"] = str(models_root / all_specs["qwen3_forced_aligner_0_6b"]["local_rel_dir"])
        if not eng.get("funasr_python") or eng.get("funasr_python") == "python":
            eng["funasr_python"] = sys.executable
        CONFIG_LOCAL.write_text(json.dumps(cfg_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\n已自动将模型路径写入本地配置: {CONFIG_LOCAL}")

    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="DayTrace 环境自检与标准化模型下载工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor", help="检查 Python / 前端构建 / FFmpeg / 浏览器长 PDF / GPU 与模型就绪状态")
    p_doc.add_argument("--models-root", default="")

    p_dl = sub.add_parser("download", help="按硬件档位一键断点续传下载标准模型并写入 config.local.json")
    p_dl.add_argument("--tier", choices=["web_only", "fast", "flagship"], default="flagship")
    p_dl.add_argument("--hub", choices=["modelscope", "huggingface"], default="modelscope")
    p_dl.add_argument("--models-root", default="")
    p_dl.add_argument("--no-write-config", action="store_true")
    p_dl.add_argument("--dry-run", action="store_true")

    args = ap.parse_args()
    if args.cmd == "doctor":
        return run_doctor(args.models_root)
    return run_download(
        tier=args.tier,
        hub=args.hub,
        models_root_arg=args.models_root,
        write_config=not args.no_write_config,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
