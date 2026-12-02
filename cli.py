#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Command-line entrypoint for DayTrace (web server, desktop window, model setup, PDF export, batch ingest)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

from backend.app import CFG, DB, _run_gpu_worker, ingest_audio_files_pipeline
from backend.daily_hub import render_standalone_daily_html
from backend.db import now_iso
from backend.device_sync import AUDIO_EXTENSIONS, scan_removable_recorders
from backend.voiceprint import recompute_speaker_centroid


def cmd_serve(args: argparse.Namespace) -> int:
    import os
    import secrets
    import uvicorn

    host = args.host or CFG.get("host", "127.0.0.1")
    port = int(args.port or CFG.get("port", 8320))
    loopback_hosts = {"127.0.0.1", "localhost", "::1"}
    active_token = (os.environ.get("DAYTRACE_API_TOKEN") or CFG.get("api_token") or "").strip()
    if host not in loopback_hosts and not active_token:
        active_token = secrets.token_urlsafe(18)
        os.environ["DAYTRACE_API_TOKEN"] = active_token
        print("================================================================")
        print("[安全保护] 检测到非本机回环监听，已自动启用局域网访问令牌保护：")
        print(f"  带令牌访问地址: http://{host}:{port}/?token={active_token}")
        print(f"  Header 鉴权方式: Authorization: Bearer {active_token}")
        print("================================================================")
    print(f"DayTrace 服务启动: http://{host}:{port}")
    uvicorn.run("backend.app:app", host=host, port=port, reload=False)
    return 0


def cmd_scan(_args: argparse.Namespace) -> int:
    devs = scan_removable_recorders(CFG["engines"]["ffprobe_bin"])
    print(json.dumps(devs, ensure_ascii=False, indent=2))
    return 0


def cmd_enroll(args: argparse.Namespace) -> int:
    audio_p = Path(args.audio).resolve()
    if not audio_p.is_file():
        print(f"找不到声纹音频: {audio_p}")
        return 2
    spk = DB.create_or_update_speaker(
        name=args.name,
        role=args.role or "",
        comm_note=args.note or "",
        is_wearer=args.wearer,
    )
    w_out = _run_gpu_worker({
        "task": "embed_only",
        "sv_model": (CFG.get("voiceprint") or {}).get("sv_model", "auto"),
        "funasr_cache_dir": CFG["engines"]["funasr_cache_dir"],
        "ffmpeg_bin": CFG["engines"]["ffmpeg_bin"],
        "device": CFG["engines"].get("device", "cuda:0"),
        "clips_dir": str(Path(CFG["data_dir"]) / "voice_enroll"),
        "items": [{"id": spk["id"], "path": str(audio_p)}],
    })
    it = (w_out.get("items") or [{}])[0]
    if not it.get("embedding"):
        print("未能提取到有效声纹向量")
        return 1
    sv_tag = it.get("sv_model") or w_out.get("sv_model") or "eres2netv2"
    with DB.connect() as conn:
        conn.execute(
            "INSERT INTO voice_samples (speaker_id, source_segment_id, duration_ms, rms_db, embedding_json, sv_model, source_label, created_at) "
            "VALUES (?, NULL, ?, ?, ?, ?, 'cli_enroll', ?)",
            (spk["id"], it["duration_ms"], it["rms_db"], json.dumps(it["embedding"]), sv_tag, now_iso()),
        )
    recompute_speaker_centroid(DB, spk["id"])
    print(f"声纹建档完成: {spk['name']} (id={spk['id']}, 模型={sv_tag}, 时长={it['duration_ms']}ms, 响度={it['rms_db']}dB)")
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    collected = []
    for raw in args.paths:
        p = Path(raw).resolve()
        if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS:
            collected.append(p)
        elif p.is_dir():
            for ch in sorted(p.rglob("*")):
                if ch.is_file() and ch.suffix.lower() in AUDIO_EXTENSIONS:
                    collected.append(ch)
    if not collected:
        print("没有找到音频文件")
        return 2
    sess = ingest_audio_files_pipeline(
        collected,
        title=args.title,
        manual_start_time=args.start_time,
        mode=args.mode,
        asr_engine=args.engine,
        scene_hint=args.scene,
        delete_device_originals=args.delete_device_source,
    )
    print(f"处理完成: {sess['id']} | {sess['title']}")
    print(f"  对话句数: {len(sess['segments'])} | 提炼卡片: {len(sess['insights'])}")
    for s in sess["segments"]:
        tag = f" [{s['voice_tag']}]" if s.get("voice_tag") else ""
        print(f"  [{s['wall_start']}] {s['speaker_name']} ({s['match_state']} {s['confidence']:.2f}){tag}: {s['text']}")
    return 0


def cmd_export_pdf(args: argparse.Namespace) -> int:
    from backend.app import DATA_DIR
    from backend.pdf_exporter import (
        export_lesson_plan_long_pdf,
        export_session_study_long_pdf,
        export_subject_compiled_long_pdf,
    )

    if args.session.strip():
        meta = export_session_study_long_pdf(
            DB, DATA_DIR, session_id=args.session.strip(), include_boards=not args.no_boards
        )
    elif args.plan.strip():
        meta = export_lesson_plan_long_pdf(
            DB, DATA_DIR, plan_id=args.plan.strip(), include_answers=not args.blank_sheet
        )
    else:
        meta = export_subject_compiled_long_pdf(
            DB, DATA_DIR, subject_name=args.subject.strip(), include_boards=not args.no_boards
        )
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return 0


def cmd_desktop_app(args: argparse.Namespace) -> int:
    import socket
    import subprocess
    import threading
    import time
    import webbrowser
    import uvicorn
    from backend.pdf_exporter import _locate_browser_executable

    host = "127.0.0.1"
    port = int(args.port or CFG.get("port", 8320))
    url = f"http://{host}:{port}/"

    def _is_port_open() -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            return s.connect_ex((host, port)) == 0

    already_running = _is_port_open()
    if not already_running:
        srv_thread = threading.Thread(
            target=lambda: uvicorn.run("backend.app:app", host=host, port=port, log_level="warning"),
            daemon=True,
        )
        srv_thread.start()
        for _ in range(50):
            if _is_port_open():
                break
            time.sleep(0.15)

    browser_bin = _locate_browser_executable()
    if browser_bin:
        print(f"已唤起 DayTrace 独立桌面窗口: {url}")
        proc = subprocess.Popen([browser_bin, f"--app={url}", "--window-size=1360,880"])
        if not already_running:
            try:
                proc.wait()
            except KeyboardInterrupt:
                pass
    else:
        webbrowser.open(url)
        if not already_running:
            print(f"DayTrace 运行中 ({url})，按 Ctrl+C 退出...")
            try:
                while True:
                    time.sleep(1.0)
            except KeyboardInterrupt:
                pass
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from scripts.setup_models import run_doctor

    return run_doctor(args.models_root)


def cmd_setup_models(args: argparse.Namespace) -> int:
    from scripts.setup_models import run_download

    return run_download(
        tier=args.tier,
        hub=args.hub,
        models_root_arg=args.models_root,
        write_config=True,
        dry_run=args.dry_run,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="DayTrace CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="启动本地 Web 应用")
    p_serve.add_argument("--host", default="")
    p_serve.add_argument("--port", type=int, default=0)
    p_serve.set_defaults(func=cmd_serve)

    p_app = sub.add_parser("app", help="启动本地后端并打开独立无地址栏原生桌面窗口")
    p_app.add_argument("--port", type=int, default=0)
    p_app.set_defaults(func=cmd_desktop_app)

    p_doc = sub.add_parser("doctor", help="运行环境、显卡与标准声学模型自检")
    p_doc.add_argument("--models-root", default="")
    p_doc.set_defaults(func=cmd_doctor)

    p_dl = sub.add_parser("setup-models", help="按硬件档位一键断点续传下载标准声学与声纹模型")
    p_dl.add_argument("--tier", choices=["web_only", "fast", "flagship"], default="flagship")
    p_dl.add_argument("--hub", choices=["modelscope", "huggingface"], default="modelscope")
    p_dl.add_argument("--models-root", default="")
    p_dl.add_argument("--dry-run", action="store_true")
    p_dl.set_defaults(func=cmd_setup_models)

    p_scan = sub.add_parser("scan-devices", help="扫描外接影石 Mic Pro / 录音设备")
    p_scan.set_defaults(func=cmd_scan)

    p_enroll = sub.add_parser("enroll", help="录入人物声纹样本")
    p_enroll.add_argument("audio", help="单人清晰语音文件")
    p_enroll.add_argument("--name", required=True, help="人物姓名")
    p_enroll.add_argument("--role", default="", help="角色说明")
    p_enroll.add_argument("--note", default="", help="沟通备注")
    p_enroll.add_argument("--wearer", action="store_true", help="设为麦克风随身佩戴者")
    p_enroll.set_defaults(func=cmd_enroll)

    p_ing = sub.add_parser("ingest", help="转写并分轨一段或多段录音")
    p_ing.add_argument("paths", nargs="+", help="音频文件或目录")
    p_ing.add_argument("--title", default="")
    p_ing.add_argument("--start-time", default="", help="手动指定首段开始时间 HH:MM:SS")
    p_ing.add_argument("--mode", choices=["standard", "classroom", "intense_overlap"], default="standard")
    p_ing.add_argument("--engine", choices=["qwen3_asr", "funasr", "glm_asr", "sensevoice", "firered"], default="qwen3_asr")
    p_ing.add_argument("--scene", default="auto")
    p_ing.add_argument("--delete-device-source", action="store_true")
    p_ing.set_defaults(func=cmd_ingest)

    p_html = sub.add_parser("export-html", help="导出指定日期的零依赖单文件 HTML 汇报看板")
    p_html.add_argument("date", help="日期 YYYY-MM-DD")
    p_html.add_argument("--preset", choices=["external", "personal"], default="external")
    p_html.add_argument("--title", default="")
    p_html.set_defaults(
        func=lambda a: (
            print(
                render_standalone_daily_html(
                    DB, a.date, CFG, preset=a.preset, custom_title=a.title
                )["path"]
            )
            or 0
        )
    )

    p_pdf = sub.add_parser("export-pdf", help="导出单讲讲义、教案或整科无缝单页矢量长 PDF")
    p_pdf.add_argument("--session", default="", help="按录音批次 ID 导出单讲讲义长 PDF")
    p_pdf.add_argument("--plan", default="", help="按教案 ID 导出复习/预习教案长 PDF")
    p_pdf.add_argument("--subject", default="", help="按科目名称导出全科合集长 PDF")
    p_pdf.add_argument("--blank-sheet", action="store_true", help="导出教案时隐去解析生成空白题卷")
    p_pdf.add_argument("--no-boards", action="store_true", help="不包含课堂黑板实拍缩略图")
    p_pdf.set_defaults(func=cmd_export_pdf)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
