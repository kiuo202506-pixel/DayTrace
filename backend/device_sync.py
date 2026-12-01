# -*- coding: utf-8 -*-
"""Insta360 Mic Pro & USB recorder sync: BWF/mtime wall-clock alignment + SHA256 verify + safe cleanup."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

AUDIO_EXTENSIONS = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".webm", ".mp4"}


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(chunk_size)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def probe_audio_metadata(file_path: Path, ffprobe_bin: str) -> Dict[str, Any]:
    """
    Extract duration and exact wall-clock start timestamp from an audio file.
    Priority:
      1. Broadcast Wave Format (BWF) origination_date + origination_time / creation_time tag
      2. Filesystem mtime minus duration (standard on Mic Pro / FAT32 recorders where mtime = file close time)
    """
    cmd = [
        ffprobe_bin,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    info: Dict[str, Any] = {}
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                info = json.loads(proc.stdout)
            except json.JSONDecodeError:
                info = {}
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        info = {}

    fmt = info.get("format") or {}
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    duration_s = float(fmt.get("duration") or 0.0)
    if duration_s <= 0:
        for st in info.get("streams") or []:
            if st.get("codec_type") == "audio" and st.get("duration"):
                duration_s = float(st["duration"])
                break

    start_dt: Optional[dt.datetime] = None
    time_source = "mtime_minus_duration"

    # Check BWF tags (origination_date + origination_time)
    orig_date = tags.get("origination_date") or tags.get("date")
    orig_time = tags.get("origination_time")
    if orig_date and orig_time:
        try:
            clean_t = orig_time.replace("-", ":").split(".")[0]
            start_dt = dt.datetime.fromisoformat(f"{orig_date}T{clean_t}")
            time_source = "bwf_header"
        except ValueError:
            start_dt = None

    # Check ISO creation_time tag (M4A/MP4/WAV)
    if start_dt is None and tags.get("creation_time"):
        raw_ct = tags["creation_time"]
        try:
            parsed = dt.datetime.fromisoformat(raw_ct.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone().replace(tzinfo=None)
            start_dt = parsed
            time_source = "creation_time_tag"
        except ValueError:
            start_dt = None

    # Check 64-bit Snowflake ID filename prefix (e.g. `7713785922278689798_record_audio.m4a` -> id >> 32 is exact Unix start seconds)
    if start_dt is None:
        m_sf = re.match(r"^(\d{18,20})_", file_path.name)
        if m_sf:
            sf_sec = int(m_sf.group(1)) >> 32
            if 1577836800 <= sf_sec <= 2082758400:
                start_dt = dt.datetime.fromtimestamp(sf_sec)
                time_source = "snowflake_filename"

    # Fallback: filesystem modification time is when the recorder closed the WAV segment
    stat = file_path.stat()
    if duration_s <= 0 and stat.st_size > 0:
        # Rough bitrate fallback (~128kbps) when ffprobe is not installed yet
        duration_s = max(round(stat.st_size / 16000.0, 2), 1.0)
    mtime_dt = dt.datetime.fromtimestamp(stat.st_mtime)
    if start_dt is None:
        start_dt = mtime_dt - dt.timedelta(seconds=duration_s)

    end_dt = start_dt + dt.timedelta(seconds=duration_s)

    streams = [s for s in (info.get("streams") or []) if s.get("codec_type") == "audio"]
    s0 = streams[0] if streams else {}

    return {
        "name": file_path.name,
        "path": str(file_path),
        "size_bytes": stat.st_size,
        "duration_s": round(duration_s, 3),
        "duration_ms": int(round(duration_s * 1000)),
        "start_iso": start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "end_iso": end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "record_date": start_dt.strftime("%Y-%m-%d"),
        "wall_start": start_dt.strftime("%H:%M:%S"),
        "wall_end": end_dt.strftime("%H:%M:%S"),
        "time_source": time_source,
        "sample_rate": int(s0.get("sample_rate") or 0),
        "channels": int(s0.get("channels") or 0),
        "codec": s0.get("codec_name") or "",
    }


def scan_removable_recorders(ffprobe_bin: str) -> List[Dict[str, Any]]:
    """Scan mounted removable drives on Windows for Insta360 Mic Pro or generic audio recorder folders."""
    candidates: List[Dict[str, Any]] = []
    if os.name == "nt":
        import ctypes
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if not (bitmask & (1 << i)):
                continue
            drive = f"{chr(65 + i)}:\\"
            drive_type = ctypes.windll.kernel32.GetDriveTypeW(drive)
            # 2 = DRIVE_REMOVABLE, 3 = DRIVE_FIXED (some USB-C flash controllers report 3)
            if drive_type not in (2, 3):
                continue
            # Always skip C:\; skip D:\ E:\ F:\ only when they are internal fixed disks (drive_type == 3)
            if drive.upper() == "C:\\" or (drive_type == 3 and drive.upper() in {"D:\\", "E:\\", "F:\\"}):
                continue
            root = Path(drive)
            if not root.exists():
                continue
            audio_files: List[Path] = []
            try:
                for p in root.rglob("*"):
                    if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS and not p.name.startswith("._"):
                        audio_files.append(p)
            except OSError:
                continue
            if audio_files:
                audio_files.sort(key=lambda x: x.stat().st_mtime)
                probed = [probe_audio_metadata(f, ffprobe_bin) for f in audio_files[:50]]
                candidates.append({
                    "drive": drive,
                    "file_count": len(audio_files),
                    "total_bytes": sum(f.stat().st_size for f in audio_files),
                    "files": probed,
                })
    return candidates


def stage_and_verify_files(
    source_paths: List[Path],
    dest_raw_dir: Path,
    ffprobe_bin: str,
    delete_device_originals: bool = False,
) -> List[Dict[str, Any]]:
    """
    Copy audio files to local staging directory, verify byte size + SHA256 + audio decode duration,
    and ONLY delete device originals if delete_device_originals=True AND verification succeeds 100%.
    Protected drives (C:, D:, E:, F:) are NEVER deleted even if delete_device_originals=True.
    """
    dest_raw_dir.mkdir(parents=True, exist_ok=True)
    staged_meta: List[Dict[str, Any]] = []

    for idx, src in enumerate(source_paths):
        src = src.resolve()
        if not src.is_file():
            raise FileNotFoundError(f"找不到音频文件: {src}")

        orig_meta = probe_audio_metadata(src, ffprobe_bin)
        if orig_meta["duration_ms"] <= 0:
            raise RuntimeError(f"音频时长为 0 或文件损坏，中止导入: {src.name}")

        src_hash = sha256_file(src)
        dst = dest_raw_dir / f"{idx:03d}_{src.name}"
        shutil.copy2(src, dst)
        # Preserve original mtime explicitly
        os.utime(dst, (src.stat().st_atime, src.stat().st_mtime))

        dst_hash = sha256_file(dst)
        if dst_hash != src_hash or dst.stat().st_size != src.stat().st_size:
            raise RuntimeError(f"SHA256 校验不一致，拒绝删除源文件: {src.name}")

        deleted_source = False
        if delete_device_originals:
            drive_prefix = src.drive.upper()
            # Safety rail: only delete from external removable drives (never C/D/E/F local disks!)
            if drive_prefix and drive_prefix not in {"C:", "D:", "E:", "F:"}:
                src.unlink()
                deleted_source = True

        orig_meta["staged_path"] = str(dst)
        orig_meta["sha256"] = dst_hash
        orig_meta["deleted_device_source"] = deleted_source
        staged_meta.append(orig_meta)

    staged_meta.sort(key=lambda m: m["start_iso"])
    return staged_meta
