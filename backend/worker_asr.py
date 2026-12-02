#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
worker_asr.py —— GPU Subprocess Worker (runs inside funasr/.venv, frees VRAM upon exit)

Capabilities:
  1. Converts arbitrary input files to 16kHz mono PCM float32 via ffmpeg.
  2. Supports 3 modes:
     - classroom: VAD + ASR + PUNC (no multi-speaker splitting overhead; keeps wearer whisper check)
     - standard: VAD + ASR + PUNC + rapid turn-change sub-window check + CAM++ 192-dim voiceprint
     - intense_overlap: standard + ConvTasNet dual-channel source separation on overlapping speech segments
  3. Supports 2 ASR engines:
     - funasr (SeACo-Paraformer 220M, 40-80x realtime, hotword support)
     - firered (delegates transcription to FireRedASR2-AED venv for heavy accents / mixed EN-FR-ZH)
  4. Slices each final utterance into a compact 16kHz Opus (.ogg) audio clip for instant 3-second replay in UI.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

M_ASR = "speech_seaco_paraformer_large_asr_nat-zh-cn-16k-common-vocab8404-pytorch"
M_SENSEVOICE = "SenseVoiceSmall"
M_VAD = "speech_fsmn_vad_zh-cn-16k-common-pytorch"
M_PUNC = "punc_ct-transformer_cn-en-common-vocab471067-large"
M_SV_CAMPPLUS = "speech_campplus_sv_zh-cn_16k-common"
M_SV_ERES2NET = "speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common"

SENSE_TAG_RE = re.compile(r"<\|([^|>]+)\|>")
EMOTION_LABELS = {
    "HAPPY": "情绪愉悦",
    "ANGRY": "语气激动",
    "SAD": "语气低沉",
    "FEARFUL": "语气紧张",
    "SURPRISED": "语气惊讶",
    "Laughter": "笑声",
    "Applause": "掌声",
    "Crying": "叹息/哭声",
    "Cough": "咳嗽",
    "Sneeze": "喷嚏",
}

PUNCT = set("，。？！；：,.?!;:")
SPOKEN_TIME_RE = re.compile(
    r"(?:现在时间是?|时间校准|校准时间|当前时间是?)\s*(?:上午|下午|晚上|凌晨)?\s*(\d{1,2})\s*[点时:]\s*(\d{1,2})?"
)


def log(msg: str) -> None:
    print(msg, flush=True)


def decode_to_16k_wav(src: str, dst_wav: str, ffmpeg_bin: str) -> None:
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
        "-err_detect", "ignore_err", "-fflags", "+discardcorrupt",
        "-i", src, "-vn", "-map", "0:a:0", "-af", "pan=mono|c0=c0",
        "-ar", "16000", "-acodec", "pcm_s16le", dst_wav,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not os.path.isfile(dst_wav):
        raise RuntimeError(f"FFmpeg 解码失败: {src}\n{r.stderr[:400]}")


def condition_farfield_wav(
    src_input: str,
    dst_wav: str,
    rms_db: float,
    ffmpeg_bin: str,
    mode: str = "standard",
    gain_boost_db: float = 0.0,
) -> str:
    """
    Stage 1 Acoustic Conditioning directly from original source precision (preserving 32-bit float pcm_f32le headroom!):
    - Explicit manual pre-gain (`gain_boost_db > 0`): applies user/agent pre-gain + anti-ducking compressor + dynaudnorm.
    - Ultra-quiet 32-bit float / far-field recordings (`rms_db < -34.0dB`, e.g. -48dB back-row Mic Pro with nearby chatter):
      1) +6..+17.5dB linear float pre-gain BEFORE quantization + 92..7700Hz speech band-pass;
      2) Downward near-field transient compressor (`threshold=-19dB, ratio=3.5`) tames loud nearby student chatter/bumps
         so they do NOT duck adjacent far-field lecturer speech;
      3) Fast-recovery `dynaudnorm` (`f=200:g=13:p=0.85`, 2.6s local window instead of 6.25s) lifts -49dB distant speech
         cleanly into Qwen3-ASR's -16dB..-15dB sweet spot without limiter pumping.
    - Moderate classroom / far-field (`mode == 'classroom'` or `rms_db < -28.0dB`):
      92..7700Hz band-pass + gentle near-field compressor + fast-recovery dynaudnorm + alimiter=0.90.
    - Standard slightly quiet (`rms_db < -22.5dB`): gentle 85Hz high-pass + linear gain + limiter.
    """
    if gain_boost_db > 0.1:
        pre_db = round(min(max(float(gain_boost_db), 1.0), 30.0), 1)
        af = (
            f"pan=mono|c0=c0,highpass=f=92,lowpass=f=7700,volume={pre_db}dB,"
            "acompressor=threshold=-19dB:ratio=3.5:attack=10:release=180:makeup=1,"
            "dynaudnorm=f=200:g=13:p=0.85:m=19.0:s=12.0,alimiter=limit=0.89"
        )
    elif rms_db < -34.0:
        pre_db = round(min(max(-31.5 - rms_db, 6.0), 17.5), 1)
        af = (
            f"pan=mono|c0=c0,highpass=f=92,lowpass=f=7700,volume={pre_db}dB,"
            "acompressor=threshold=-19dB:ratio=3.5:attack=10:release=180:makeup=1,"
            "dynaudnorm=f=200:g=13:p=0.85:m=19.0:s=12.0,alimiter=limit=0.89"
        )
    elif mode == "classroom" or rms_db < -28.0:
        af = (
            "pan=mono|c0=c0,highpass=f=90,lowpass=f=7700,"
            "acompressor=threshold=-18dB:ratio=3.0:attack=10:release=180:makeup=1,"
            "dynaudnorm=f=220:g=15:p=0.86:m=17.5:s=12.0,alimiter=limit=0.90"
        )
    else:
        gain_db = round(min(max(-20.5 - rms_db, 2.5), 8.5), 1)
        af = f"pan=mono|c0=c0,highpass=f=85,volume={gain_db}dB,alimiter=limit=0.93"

    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
        "-err_detect", "ignore_err", "-fflags", "+discardcorrupt",
        "-i", src_input, "-vn", "-map", "0:a:0",
        "-af", af, "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le", dst_wav,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return dst_wav if (r.returncode == 0 and os.path.isfile(dst_wav)) else src_input


def build_semantic_windows_with_subvad(
    vad_intervals: List[List[int]],
    total_ms: int,
    samples: Optional[np.ndarray] = None,
    target_max_ms: int = 15000,
    max_pause_merge_ms: int = 1450,
    pad_ms: int = 260,
    classroom_mode: bool = False,
    raw_samples: Optional[np.ndarray] = None,
) -> List[Dict[str, Any]]:
    """
    Merge micro-VAD intervals ONLY across brief natural speech pauses (<=850ms) up to 13.5s,
    never gluing multi-second blackboard/ambient silences into speech windows, and dropping dead-quiet room hiss.
    """
    clean_subs: List[List[int]] = []
    for item in vad_intervals:
        a = max(0, int(item[0]) - pad_ms)
        b = min(total_ms, int(item[1]) + pad_ms)
        if b - a < 280:
            continue
        if clean_subs and a <= clean_subs[-1][1] + 150:
            clean_subs[-1][1] = max(clean_subs[-1][1], b)
        else:
            clean_subs.append([a, b])

    cov_ms = sum(b - a for a, b in clean_subs)
    if not clean_subs or (total_ms >= 15000 and cov_ms < total_ms * 0.18):
        windows = []
        for st in range(0, total_ms, 13000):
            en = min(st + 13000, total_ms)
            if en - st >= 600:
                windows.append({"start_ms": st, "end_ms": en, "subs": [[st, en]]})
        return windows

    raw_windows: List[Dict[str, Any]] = []
    cur_st, cur_en = clean_subs[0][0], clean_subs[0][1]
    cur_subs = [[cur_st, cur_en]]
    for a, b in clean_subs[1:]:
        if (b - a) > 16000:
            if cur_subs:
                raw_windows.append({"start_ms": cur_st, "end_ms": cur_en, "subs": cur_subs})
                cur_subs = []
            for k in range(a, b, 13000):
                ke = min(k + 13000, b)
                if ke - k >= 600:
                    raw_windows.append({"start_ms": k, "end_ms": ke, "subs": [[k, ke]]})
            cur_st, cur_en = b, b
            continue

        if not cur_subs:
            cur_st, cur_en = a, b
            cur_subs = [[a, b]]
        elif (a - cur_en) <= max_pause_merge_ms and (b - cur_st) <= target_max_ms:
            # Never merge near-field student chatter (-26dB) with far-field lecturer speech (-48dB) into one ASR window!
            level_jump = False
            if classroom_mode and raw_samples is not None and cur_subs:
                prev_a, prev_b = cur_subs[-1]
                if (prev_b - prev_a) >= 400 and (b - a) >= 400:
                    r_prev = calc_rms_db(raw_samples[max(0, prev_a * 16): min(raw_samples.size, prev_b * 16)])
                    r_next = calc_rms_db(raw_samples[max(0, a * 16): min(raw_samples.size, b * 16)])
                    if abs(r_next - r_prev) >= 7.5:
                        level_jump = True
            if level_jump:
                raw_windows.append({"start_ms": cur_st, "end_ms": cur_en, "subs": cur_subs})
                cur_st, cur_en = a, b
                cur_subs = [[a, b]]
            else:
                cur_en = max(cur_en, b)
                cur_subs.append([a, b])
        else:
            raw_windows.append({"start_ms": cur_st, "end_ms": cur_en, "subs": cur_subs})
            cur_st, cur_en = a, b
            cur_subs = [[a, b]]

    if cur_subs and (cur_en - cur_st) >= 450:
        raw_windows.append({"start_ms": cur_st, "end_ms": cur_en, "subs": cur_subs})

    # Adaptive relative-RMS gate: drop ultra-faint ambient hiss windows while protecting quiet distant lecturer
    # when louder nearby classmates whisper in classroom mode.
    if samples is not None and len(raw_windows) >= 6:
        rms_vals = [
            calc_rms_db(samples[max(0, w["start_ms"] * 16): min(samples.size, w["end_ms"] * 16)])
            for w in raw_windows
        ]
        p85_rms = float(np.percentile(rms_vals, 85))
        if classroom_mode:
            floor_db = max(min(p85_rms - 22.0, -38.5), -45.0)
        else:
            floor_db = max(min(p85_rms - 16.5, -33.5), -41.0)
        filtered = [w for w, r_db in zip(raw_windows, rms_vals) if r_db >= floor_db]
        if filtered:
            return filtered

    return raw_windows


def split_sentences_for_timeline(text_p: str) -> List[str]:
    """Split Audio-LLM paragraph output into natural 2-9s sentences without breaking English decimals (8.2) or abbreviations (U.S.)."""
    major_punct = set("。？！；?!")
    minor_punct = set("，,：:;")
    sents: List[str] = []
    buf: List[str] = []
    n = len(text_p)
    for i, ch in enumerate(text_p):
        buf.append(ch)
        is_dot_end = False
        if ch == ".":
            prev_c = text_p[i - 1] if i > 0 else ""
            next_c = text_p[i + 1] if i + 1 < n else ""
            prev2_c = text_p[i - 2] if i > 1 else ""
            # Skip decimal points (8.2) and single-capital abbreviations (U.S.)
            if prev_c.isdigit() and next_c.isdigit():
                is_dot_end = False
            elif prev_c.isupper() and (not prev2_c or not prev2_c.isalpha()):
                is_dot_end = False
            else:
                is_dot_end = True

        if ch in major_punct or is_dot_end or (ch in minor_punct and len(buf) >= 28):
            s = "".join(buf).strip()
            if len(s) > 1 or any(c.isalnum() for c in s):
                sents.append(s)
            buf = []
    if buf:
        s = "".join(buf).strip()
        if s:
            if sents and len(s) <= 4:
                sents[-1] = sents[-1] + s
            else:
                sents.append(s)
    return sents


def align_sentences_to_vad_subintervals(
    chunk_text: str,
    subs: List[List[int]],
    win_start_ms: int,
    win_end_ms: int,
) -> List[Dict[str, Any]]:
    """Map punctuated sentences proportionally onto actual voiced sub-intervals inside a semantic window."""
    sents = split_sentences_for_timeline(chunk_text)
    if not sents:
        return []
    if not subs:
        subs = [[win_start_ms, win_end_ms]]

    voiced_spans = [(max(win_start_ms, int(a)), min(win_end_ms, int(b))) for a, b in subs if int(b) > int(a)]
    if not voiced_spans:
        voiced_spans = [(win_start_ms, win_end_ms)]

    total_voiced_ms = max(sum(b - a for a, b in voiced_spans), 1)
    weights = [max(sum(1 for c in s if not c.isspace() and c not in PUNCT), 1) for s in sents]
    total_w = max(sum(weights), 1)

    def voiced_pos_to_wall_ms(v_ms: float) -> int:
        rem = max(0.0, min(v_ms, float(total_voiced_ms)))
        for a, b in voiced_spans:
            seg_len = b - a
            if rem <= seg_len:
                return int(round(a + rem))
            rem -= seg_len
        return int(voiced_spans[-1][1])

    out: List[Dict[str, Any]] = []
    acc_w = 0
    for s, w in zip(sents, weights):
        v0 = (acc_w / total_w) * total_voiced_ms
        acc_w += w
        v1 = (acc_w / total_w) * total_voiced_ms
        st_ms = voiced_pos_to_wall_ms(v0)
        en_ms = max(voiced_pos_to_wall_ms(v1), st_ms + 380)
        out.append({"text": s, "start_ms": st_ms, "end_ms": min(en_ms, win_end_ms)})
    return out


def encode_full_opus_track(wav_paths: List[str], dst_ogg: Path, ffmpeg_bin: str) -> bool:
    """Encode a single continuous 32kbps Opus track for crisp full-session playback & scrubbing (~14MB per hour)."""
    if not wav_paths:
        return False
    dst_ogg.parent.mkdir(parents=True, exist_ok=True)
    if len(wav_paths) == 1:
        cmd = [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
            "-i", wav_paths[0], "-c:a", "libopus", "-b:a", "32k", "-vbr", "on", str(dst_ogg),
        ]
        r = subprocess.run(cmd, capture_output=True)
        return r.returncode == 0 and dst_ogg.is_file()

    concat_txt = dst_ogg.parent / "_concat_wavs.txt"
    try:
        concat_txt.write_text(
            "\n".join(f"file '{Path(p).as_posix()}'" for p in wav_paths),
            encoding="utf-8",
        )
        cmd = [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c:a", "libopus", "-b:a", "32k", "-vbr", "on", str(dst_ogg),
        ]
        r = subprocess.run(cmd, capture_output=True)
        return r.returncode == 0 and dst_ogg.is_file()
    finally:
        concat_txt.unlink(missing_ok=True)


def read_wav_float32(wav_path: str) -> np.ndarray:
    with wave.open(wav_path, "rb") as wf:
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm


def write_wav_float32(wav_path: str, samples: np.ndarray, sr: int = 16000) -> None:
    clipped = np.clip(samples, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())


def calc_rms_db(samples: np.ndarray) -> float:
    if samples.size == 0:
        return -60.0
    rms = float(np.sqrt(np.mean(np.square(samples)) + 1e-12))
    return round(20.0 * math.log10(max(rms, 1e-6)), 2)


def export_opus_clip(samples: np.ndarray, out_ogg: Path, ffmpeg_bin: str) -> None:
    out_ogg.parent.mkdir(parents=True, exist_ok=True)
    pcm16 = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "pipe:0",
        "-c:a", "libopus", "-b:a", "24k", "-vbr", "on", str(out_ogg),
    ]
    subprocess.run(cmd, input=pcm16, capture_output=True)


def split_sentences_with_punct(text_p: str) -> List[str]:
    sents: List[str] = []
    buf: List[str] = []
    for ch in text_p:
        buf.append(ch)
        if ch in PUNCT:
            s = "".join(buf).strip()
            if len(s) > 1 or any(c.isalnum() for c in s):
                sents.append(s)
            buf = []
    if buf:
        s = "".join(buf).strip()
        if s:
            sents.append(s)
    return sents


def tokenize_asr_text(raw_text: str) -> List[str]:
    """Tokenize FunASR raw output so each Chinese char or contiguous ASCII word maps 1:1 with timestamp entries."""
    tokens: List[str] = []
    i = 0
    n = len(raw_text)
    while i < n:
        ch = raw_text[i]
        if ch.isspace():
            i += 1
            continue
        if ch.isascii() and ch.isalnum():
            j = i + 1
            while j < n and raw_text[j].isascii() and (raw_text[j].isalnum() or raw_text[j] in "'-"):
                j += 1
            tokens.append(raw_text[i:j])
            i = j
        else:
            tokens.append(ch)
            i += 1
    return tokens


def segment_by_acoustic_pauses_and_punc(
    raw_text: str,
    ts_list: List[List[int]],
    m_punc: Any,
    pause_split_ms: int = 520,
) -> List[Dict[str, Any]]:
    """
    First split raw ASR tokens at true acoustic silence gaps (>=520ms) so two speakers never get
    glued together by text-only punctuation; then punctuate & further split long monologues.
    """
    tokens = tokenize_asr_text(raw_text)
    if not tokens or not ts_list:
        if not raw_text.strip():
            return []
        pr = m_punc.generate(input=raw_text, disable_pbar=True) if m_punc else [{"text": raw_text}]
        p_txt = ((pr[0] if isinstance(pr, list) else pr).get("text") or raw_text).strip()
        return [{"text": s, "start_ms": 0, "end_ms": 0} for s in split_sentences_with_punct(p_txt)]

    n = min(len(tokens), len(ts_list))
    tokens = tokens[:n]
    ts_list = ts_list[:n]

    # Group tokens into acoustic phrases separated by >= pause_split_ms silence
    phrases: List[Tuple[List[str], List[List[int]]]] = []
    cur_toks = [tokens[0]]
    cur_ts = [ts_list[0]]
    for k in range(1, n):
        gap = int(ts_list[k][0]) - int(ts_list[k - 1][1])
        if gap >= pause_split_ms:
            phrases.append((cur_toks, cur_ts))
            cur_toks = [tokens[k]]
            cur_ts = [ts_list[k]]
        else:
            cur_toks.append(tokens[k])
            cur_ts.append(ts_list[k])
    phrases.append((cur_toks, cur_ts))

    # Batch-punctuate phrases in blocks of ~18 phrases joined by newline/period to cut CPU overhead 15x on 80-min lectures
    punc_texts: List[str] = []
    if m_punc is not None and len(phrases) > 24:
        raw_joined_list = [
            re.sub(r"\s+", " ", "".join(t if not t.isascii() else f" {t} " for t in pt).strip())
            for pt, _ in phrases
        ]
        # Punctuate medium/long phrases (>=6 chars); short phrases ('好', '对吧') get natural period/comma
        for rj in raw_joined_list:
            if not rj:
                punc_texts.append("")
            elif len(rj) < 5:
                punc_texts.append(rj + "。")
            else:
                pr = m_punc.generate(input=rj, disable_pbar=True)
                punc_texts.append(((pr[0] if isinstance(pr, list) else pr).get("text") or rj).strip())
    else:
        for p_toks, _ in phrases:
            joined = re.sub(r"\s+", " ", "".join(t if not t.isascii() else f" {t} " for t in p_toks).strip())
            if not joined:
                punc_texts.append("")
            elif m_punc is not None:
                pr = m_punc.generate(input=joined, disable_pbar=True)
                punc_texts.append(((pr[0] if isinstance(pr, list) else pr).get("text") or joined).strip())
            else:
                punc_texts.append(joined)

    final_sents: List[Dict[str, Any]] = []
    for (p_toks, p_ts), punc_str in zip(phrases, punc_texts):
        if not punc_str:
            continue

        dur = int(p_ts[-1][1]) - int(p_ts[0][0])
        # Keep short/medium acoustic phrase intact; only sub-split if > 9s monologue
        if dur <= 9000:
            final_sents.append({
                "text": punc_str,
                "start_ms": int(p_ts[0][0]),
                "end_ms": max(int(p_ts[-1][1]), int(p_ts[0][0]) + 400),
            })
        else:
            sub_sents = split_sentences_with_punct(punc_str)
            total_c = max(sum(len(s) for s in sub_sents), 1)
            acc = 0
            for s in sub_sents:
                a_idx = min(int(round((acc / total_c) * len(p_ts))), len(p_ts) - 1)
                acc += len(s)
                b_idx = min(max(int(round((acc / total_c) * len(p_ts))) - 1, a_idx), len(p_ts) - 1)
                final_sents.append({
                    "text": s,
                    "start_ms": int(p_ts[a_idx][0]),
                    "end_ms": max(int(p_ts[b_idx][1]), int(p_ts[a_idx][0]) + 400),
                })

    return final_sents


def merge_short_adjacent_sentences(
    sents: List[Dict[str, Any]],
    min_ms: int = 1100,
    max_gap_ms: int = 350,
    samples: Optional[np.ndarray] = None,
    sv_model: Any = None,
) -> List[Dict[str, Any]]:
    """Merge tiny 2-word fragments when adjacent in time (<350ms gap) ONLY if same speaker, preserving turn boundaries."""
    if not sents:
        return []
    merged = [dict(sents[0])]
    for cur in sents[1:]:
        prev = merged[-1]
        prev_dur = prev["end_ms"] - prev["start_ms"]
        gap = cur["start_ms"] - prev["end_ms"]
        can_merge = prev_dur < min_ms and 0 <= gap <= max_gap_ms and (cur["end_ms"] - prev["start_ms"]) <= 8000
        if can_merge and samples is not None and sv_model is not None:
            p_pcm = samples[max(0, int(prev["start_ms"]) * 16): min(samples.size, int(prev["end_ms"]) * 16)]
            c_pcm = samples[max(0, int(cur["start_ms"]) * 16): min(samples.size, int(cur["end_ms"]) * 16)]
            if p_pcm.size >= 4800 and c_pcm.size >= 4800:
                e1 = extract_campplus_embedding(sv_model, p_pcm)
                e2 = extract_campplus_embedding(sv_model, c_pcm)
                if e1 and e2 and float(np.dot(np.asarray(e1), np.asarray(e2))) < 0.42:
                    can_merge = False
        if can_merge:
            p_txt = prev["text"].strip()
            if p_txt and p_txt[-1] in "。？！；.?!;":
                prev["text"] = p_txt + cur["text"].lstrip("，, ")
            else:
                prev["text"] = p_txt.rstrip("，, ") + "，" + cur["text"].lstrip("，, ")
            prev["end_ms"] = cur["end_ms"]
        else:
            merged.append(dict(cur))
    return merged


def run_sensevoice_on_samples(
    samples: np.ndarray,
    m_vad: Any,
    m_sense: Any,
) -> List[Dict[str, Any]]:
    """
    Use FSMN-VAD for millisecond-exact segment bounds + SenseVoiceSmall for fast multilingual ASR
    with native Emotion & Paralinguistic Audio Event tagging (<|HAPPY|>, <|Laughter|>, etc.).
    """
    vad_res = m_vad.generate(input=samples, disable_pbar=True)
    v0 = vad_res[0] if isinstance(vad_res, list) else vad_res
    intervals = v0.get("value") or []
    if not intervals:
        intervals = [[0, int(samples.size / 16)]]

    out_sents: List[Dict[str, Any]] = []
    for seg_bounds in intervals:
        st_ms, en_ms = int(seg_bounds[0]), int(seg_bounds[1])
        if en_ms - st_ms < 250:
            continue
        sub = samples[st_ms * 16: en_ms * 16]
        sr = m_sense.generate(input=sub, language="auto", use_itn=True, disable_pbar=True)
        r0 = sr[0] if isinstance(sr, list) else sr
        raw = (r0.get("text") or "").strip()
        if not raw:
            continue
        tags = SENSE_TAG_RE.findall(raw)
        clean_txt = SENSE_TAG_RE.sub("", raw).strip()
        if not clean_txt:
            continue
        emo_hits = [EMOTION_LABELS[t] for t in tags if t in EMOTION_LABELS]
        out_sents.append({
            "text": clean_txt,
            "start_ms": st_ms,
            "end_ms": en_ms,
            "emotion_tag": " · ".join(dict.fromkeys(emo_hits)),
        })
    return out_sents


def run_qwen3_asr_on_wav(
    cond_wav_path: str,
    windows: List[Dict[str, Any]],
    qwen_python: str,
    qwen_model_dir: str,
    device: str,
    seed_context: str,
    llm_cfg: Dict[str, Any],
    aligner_model_dir: str = "",
    enable_char_align: bool = False,
) -> Tuple[List[Dict[str, Any]], str, List[str], List[List[Dict[str, Any]]]]:
    """Run Qwen3-ASR-1.7B (+ optional ForcedAligner-0.6B) in its dedicated venv subprocess."""
    runner_script = str(Path(__file__).resolve().parent / "qwen3_asr_runner.py")
    with tempfile.TemporaryDirectory(prefix="dt_qwen3_") as qtmp:
        in_json = os.path.join(qtmp, "q_in.json")
        out_json = os.path.join(qtmp, "q_out.json")
        payload = {
            "model_dir": qwen_model_dir,
            "aligner_model_dir": aligner_model_dir,
            "enable_char_align": enable_char_align,
            "device": device,
            "batch_size": 12,
            "seed_context": seed_context,
            "llm": llm_cfg,
            "wav_path": cond_wav_path,
            "windows": [[w["start_ms"], w["end_ms"]] for w in windows],
        }
        Path(in_json).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ, PYTHONUTF8="1")
        proc = subprocess.run(
            [qwen_python, runner_script, "--input", in_json, "--output", out_json],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        if proc.stdout:
            for ln in proc.stdout.splitlines():
                if ln.strip():
                    log(ln)
        if proc.returncode != 0 or not os.path.isfile(out_json):
            raise RuntimeError(f"Qwen3-ASR-1.7B 执行失败:\n{(proc.stderr or proc.stdout)[-800:]}")
        q_out = json.loads(Path(out_json).read_text(encoding="utf-8"))

    texts: List[str] = q_out.get("texts") or []
    aligned_windows: List[List[Dict[str, Any]]] = q_out.get("aligned_windows") or []
    domain_ctx: str = q_out.get("domain_context") or seed_context
    sents: List[Dict[str, Any]] = []
    for win, txt in zip(windows, texts):
        if not txt or not txt.strip():
            continue
        sents.extend(
            align_sentences_to_vad_subintervals(
                txt.strip(),
                win.get("subs") or [],
                int(win["start_ms"]),
                int(win["end_ms"]),
            )
        )
    return sents, domain_ctx, texts, aligned_windows


def run_glm_asr_on_wav(
    cond_wav_path: str,
    windows: List[Dict[str, Any]],
    glm_model_dir: str,
    device: str,
) -> List[Dict[str, Any]]:
    """Run ZhipuAI/GLM-ASR-Nano-2512 natively via transformers >= 5.0 inside funasr venv."""
    import torch
    from transformers import AutoProcessor
    try:
        from transformers import GlmAsrForConditionalGeneration as GlmCls
    except ImportError:
        from transformers import AutoModel as GlmCls

    log(f"[GLM-ASR] 加载 GLM-ASR-Nano-2512 ({device}, bf16)...")
    proc = AutoProcessor.from_pretrained(glm_model_dir, trust_remote_code=True)
    net = GlmCls.from_pretrained(
        glm_model_dir, dtype=torch.bfloat16, device_map=device, trust_remote_code=True
    ).eval()

    samples = read_wav_float32(cond_wav_path)
    sents: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="dt_glm_") as gtmp:
        for idx, win in enumerate(windows):
            st_ms, en_ms = int(win["start_ms"]), int(win["end_ms"])
            cw = os.path.join(gtmp, f"g_{idx}.wav")
            write_wav_float32(cw, samples[st_ms * 16: en_ms * 16])
            msgs = [{"role": "user", "content": [{"type": "audio", "url": cw}, {"type": "text", "text": "Please transcribe this audio into text"}]}]
            inputs = proc.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt")
            moved = {
                k: (v.to(device, dtype=torch.bfloat16) if torch.is_tensor(v) and v.is_floating_point() else (v.to(device) if torch.is_tensor(v) else v))
                for k, v in inputs.items()
            }
            with torch.inference_mode():
                gen = net.generate(**moved, max_new_tokens=448, do_sample=False, repetition_penalty=1.12)
            in_len = moved["input_ids"].shape[1]
            decoded = proc.batch_decode(gen[:, in_len:], skip_special_tokens=True)[0].strip()
            decoded = re.sub(r"(.{2,10}?)\1{3,}", r"\1\1", decoded)
            if decoded:
                sents.extend(align_sentences_to_vad_subintervals(decoded, win.get("subs") or [], st_ms, en_ms))

    del net, proc
    torch.cuda.empty_cache()
    return sents


def run_firered_on_wav(wav_path: str, firered_python: str, firered_repo: str) -> List[Dict[str, Any]]:
    """Invoke FireRedASR2-AED inside its dedicated venv for mixed-language / heavy-accent audio."""
    helper_code = f"""
import json, os, sys
import sentencepiece as spm
orig_load = spm.SentencePieceProcessor.Load
def _load(self, mf, *a, **kw):
    try: return orig_load(self, mf, *a, **kw)
    except OSError:
        with open(mf, 'rb') as f: return self.LoadFromSerializedProto(f.read())
spm.SentencePieceProcessor.Load = _load
sys.path.insert(0, r"{firered_repo}")
from fireredasr2s import FireRedAsr2System, FireRedAsr2SystemConfig
from fireredasr2s.fireredasr2 import FireRedAsr2Config
from fireredasr2s.fireredvad import FireRedVadConfig
from fireredasr2s.fireredpunc import FireRedPuncConfig
models = os.path.join(r"{firered_repo}", "pretrained_models")
cfg = FireRedAsr2SystemConfig(
    vad_model_dir=os.path.join(models, "FireRedVAD", "VAD"),
    lid_model_dir=os.path.join(models, "FireRedLID"),
    asr_type="aed",
    asr_model_dir=os.path.join(models, "FireRedASR2-AED"),
    punc_model_dir=os.path.join(models, "FireRedPunc"),
    vad_config=FireRedVadConfig(use_gpu=True, max_speech_frame=1200),
    asr_config=FireRedAsr2Config(use_gpu=True, return_timestamp=True),
    punc_config=FireRedPuncConfig(use_gpu=True),
    enable_vad=True, enable_lid=False, enable_punc=True
)
sys_inst = FireRedAsr2System(cfg)
res = sys_inst.process(r"{wav_path}", uttid="item")
out = [{{"text": s.get("text","").strip(), "start_ms": int(s["start_ms"]), "end_ms": int(s["end_ms"])}} for s in res.get("sentences", []) if s.get("text","").strip()]
print("FIRERED_JSON_START:" + json.dumps(out, ensure_ascii=False))
"""
    env = dict(os.environ, PYTHONUTF8="1")
    proc = subprocess.run([firered_python, "-c", helper_code], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    for line in proc.stdout.splitlines():
        if line.startswith("FIRERED_JSON_START:"):
            return json.loads(line[len("FIRERED_JSON_START:"):])
    raise RuntimeError(f"FireRedASR 执行失败:\n{proc.stderr[-600:]}\n{proc.stdout[-400:]}")


def strip_interior_silence_16k(samples_16k: np.ndarray) -> np.ndarray:
    """
    Strip dead-silent interior pauses (>16dB below peak 64ms frame) before extracting utterance SV embedding
    so dramatic callouts like '李 ... [1.4s car rumble] ... 明德' embed pure voice rather than road noise.
    """
    if samples_16k.size < 16000:  # < 1.0s: keep intact
        return samples_16k
    win = 1024
    n_f = samples_16k.size // win
    if n_f < 4:
        return samples_16k
    framed = samples_16k[: n_f * win].reshape(n_f, win)
    f_rms_db = 20.0 * np.log10(np.maximum(np.sqrt(np.mean(framed * framed, axis=1) + 1e-12), 1e-6))
    p90 = float(np.percentile(f_rms_db, 90))
    keep = framed[f_rms_db >= max(p90 - 15.5, -39.0)].reshape(-1)
    return keep if keep.size >= 6400 else samples_16k


def extract_campplus_embedding(sv_model: Any, samples_16k: np.ndarray) -> List[float]:
    samples_16k = strip_interior_silence_16k(samples_16k)
    if hasattr(sv_model, "extract"):
        return sv_model.extract(samples_16k)
    if samples_16k.size < 4000:  # Pad very short (<0.25s) clips via tiling so fbank never underflows
        reps = int(math.ceil(5600 / max(samples_16k.size, 1)))
        samples_16k = np.tile(samples_16k, reps)[:5600]
    res = sv_model.generate(input=samples_16k, disable_pbar=True)
    r0 = res[0] if isinstance(res, list) else res
    emb = r0.get("spk_embedding")
    if emb is None:
        return []
    if hasattr(emb, "detach"):
        arr = emb.detach().cpu().numpy().reshape(-1)
    else:
        arr = np.asarray(emb, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm > 1e-8:
        arr = arr / norm
    return [round(float(x), 6) for x in arr.tolist()]


def _resolve_funasr_model(cache_dir: str, model_subpath: str) -> Tuple[str, bool]:
    """Return local cached directory if present; otherwise fall back to ModelScope hub ID (`iic/...`)."""
    cand = os.path.join(cache_dir, model_subpath) if cache_dir else ""
    if cand and os.path.isdir(cand):
        return cand, True
    hub_id = model_subpath if "/" in model_subpath else f"iic/{model_subpath}"
    return hub_id, False


def load_sv_backbone(cache_dir: str, device: str, preferred: str = "auto") -> Tuple[Any, str]:
    """Load ERes2NetV2-Large (w24s4ep4) if cached on disk, falling back cleanly to CAM++."""
    eres_dir = os.path.join(cache_dir, M_SV_ERES2NET) if cache_dir else ""
    if preferred in {"auto", "eres2netv2"} and eres_dir and os.path.isdir(eres_dir):
        from backend.eres2netv2_arch import ERes2NetV2Embedder
        log(f"[Worker] 加载 ERes2NetV2-Large (w24s4ep4, 192维高精度声纹模型) ({device})...")
        return ERes2NetV2Embedder(eres_dir, device=device), "eres2netv2"

    from funasr import AutoModel
    sv_path, is_local = _resolve_funasr_model(cache_dir, M_SV_CAMPPLUS)
    log(f"[Worker] 加载 CAM++ 192维声纹模型 ({device}, local={is_local})...")
    m_sv = AutoModel(
        model=sv_path,
        device=device,
        disable_update=is_local,
    )
    return m_sv, "campplus"


def split_rapid_speaker_turns(
    sents: List[Dict[str, Any]],
    samples: np.ndarray,
    sv_model: Any,
    sv_tag: str,
) -> List[Dict[str, Any]]:
    """
    Detect rapid <200ms speaker interruptions glued inside a single phrase (1.55s - 12.5s)
    using 0.95s sliding sub-window speaker embeddings (0.32s hop) + non-overlapping left/right split check.
    """
    cos_dip_thr = 0.36 if sv_tag == "eres2netv2" else 0.42
    refined: List[Dict[str, Any]] = []

    for s in sents:
        st_ms = int(s["start_ms"])
        en_ms = int(s["end_ms"])
        dur = en_ms - st_ms
        txt = s["text"].strip()
        if dur < 1550 or dur > 12500 or len(txt) < 5:
            refined.append(s)
            continue

        # Short rapid turn (1.55s .. 2.7s): directly compare first half vs second half embeddings
        if dur < 2700:
            mid_t = (st_ms + en_ms) // 2
            left_pcm = samples[st_ms * 16: mid_t * 16]
            right_pcm = samples[mid_t * 16: en_ms * 16]
            if calc_rms_db(left_pcm) > -38.0 and calc_rms_db(right_pcm) > -38.0:
                e_l = extract_campplus_embedding(sv_model, left_pcm)
                e_r = extract_campplus_embedding(sv_model, right_pcm)
                if e_l and e_r:
                    c_lr = float(np.dot(np.asarray(e_l, dtype=np.float32), np.asarray(e_r, dtype=np.float32)))
                    if c_lr < (0.28 if sv_tag == "eres2netv2" else 0.34):
                        change_ms = mid_t
                        min_cos = c_lr
                    else:
                        refined.append(s)
                        continue
                else:
                    refined.append(s)
                    continue
            else:
                refined.append(s)
                continue
        else:
            win_ms, hop_ms = 1000, 340
            sub_embs: List[Tuple[int, np.ndarray]] = []
            t_cur = st_ms
            while t_cur + win_ms <= en_ms:
                w_pcm = samples[t_cur * 16: (t_cur + win_ms) * 16]
                if calc_rms_db(w_pcm) > -38.0:
                    ev = extract_campplus_embedding(sv_model, w_pcm)
                    if ev:
                        sub_embs.append((t_cur + win_ms // 2, np.asarray(ev, dtype=np.float32)))
                t_cur += hop_ms

            min_cos = 1.0
            change_ms = -1
            # Compare non-overlapping windows (~1.0s apart, k vs k+3)
            for k in range(len(sub_embs) - 3):
                c_val = float(np.dot(sub_embs[k][1], sub_embs[k + 3][1]))
                mid_t = (sub_embs[k][0] + sub_embs[k + 3][0]) // 2
                if c_val < min_cos and (mid_t - st_ms) >= 680 and (en_ms - mid_t) >= 680:
                    min_cos = c_val
                    change_ms = mid_t

            if change_ms < 0 or min_cos >= cos_dip_thr:
                refined.append(s)
                continue

        # Snap split point to nearest clause punctuation near proportional char index
        ratio = (change_ms - st_ms) / max(dur, 1)
        approx_idx = max(2, min(int(round(ratio * len(txt))), len(txt) - 2))
        best_idx = approx_idx
        for delta in range(0, min(6, len(txt) // 3)):
            for cand in (approx_idx + delta, approx_idx - delta):
                if 2 <= cand <= len(txt) - 2 and txt[cand - 1] in "，。？！；,?!;":
                    best_idx = cand
                    break
            else:
                continue
            break

        p1 = txt[:best_idx].strip()
        p2 = txt[best_idx:].strip()
        if len(p1) >= 2 and len(p2) >= 2:
            refined.append({**s, "text": p1, "start_ms": st_ms, "end_ms": change_ms})
            refined.append({**s, "text": p2, "start_ms": change_ms, "end_ms": en_ms})
        else:
            refined.append(s)

    return refined


def try_separate_overlap(
    sep_bundle_holder: Dict[str, Any],
    chunk_16k: np.ndarray,
    device: str,
    sv_model: Any,
    asr_model: Any,
    punc_model: Any,
    torchaudio_cache: str,
) -> List[Tuple[np.ndarray, str, List[float]]]:
    """
    Separate simultaneous 2-speaker overlap using ConvTasNet (8kHz internal -> resampled back to 16kHz).
    Only keeps both separated channels if BOTH have speech energy > -33 dBFS and distinct voiceprints (cos < 0.72).
    """
    import torch
    import torchaudio

    os.environ["TORCH_HOME"] = torchaudio_cache
    Path(torchaudio_cache).mkdir(parents=True, exist_ok=True)

    if "model" not in sep_bundle_holder:
        bundle = torchaudio.pipelines.CONVTASNET_BASE_LIBRI2MIX
        model = bundle.get_model().to(device).eval()
        sep_bundle_holder["model"] = model
        sep_bundle_holder["sr"] = bundle.sample_rate  # 8000

    sep_model = sep_bundle_holder["model"]
    sep_sr = sep_bundle_holder["sr"]

    wav_t = torch.from_numpy(chunk_16k).unsqueeze(0).to(device)
    wav_8k = torchaudio.functional.resample(wav_t, 16000, sep_sr)
    with torch.no_grad():
        est_sources = sep_model(wav_8k.unsqueeze(0))[0]  # [2, T_8k]

    s0_16k = torchaudio.functional.resample(est_sources[0], sep_sr, 16000).cpu().numpy()
    s1_16k = torchaudio.functional.resample(est_sources[1], sep_sr, 16000).cpu().numpy()

    # Normalize peak to match input RMS roughly without clipping
    in_peak = max(float(np.max(np.abs(chunk_16k))), 1e-4)
    for arr in (s0_16k, s1_16k):
        pk = float(np.max(np.abs(arr)))
        if pk > 1e-4:
            arr *= min(in_peak / pk, 1.5)

    if calc_rms_db(s0_16k) < -34.0 or calc_rms_db(s1_16k) < -34.0:
        return []

    emb0 = extract_campplus_embedding(sv_model, s0_16k)
    emb1 = extract_campplus_embedding(sv_model, s1_16k)
    if not emb0 or not emb1:
        return []
    sim = float(np.dot(np.asarray(emb0), np.asarray(emb1)))
    if sim >= 0.72:
        return []  # Same speaker bled into both channels; keep original clean audio

    separated_out: List[Tuple[np.ndarray, str, List[float]]] = []
    for ch_audio, ch_emb in ((s0_16k, emb0), (s1_16k, emb1)):
        r = asr_model.generate(input=ch_audio, disable_pbar=True)
        r0 = r[0] if isinstance(r, list) else r
        raw_t = (r0.get("text") or "").strip()
        if len(raw_t) < 2:
            continue
        if punc_model is not None:
            pr = punc_model.generate(input=raw_t, disable_pbar=True)
            pr0 = pr[0] if isinstance(pr, list) else pr
            raw_t = (pr0.get("text") or raw_t).strip()
        separated_out.append((ch_audio, raw_t, ch_emb))

    return separated_out if len(separated_out) == 2 else []


def detect_spoken_time_anchor(text: str, seg_start_ms: int, recording_date: str) -> dt.datetime | None:
    """Optional spoken time calibration if user explicitly says e.g. '现在时间14点25分'."""
    m = SPOKEN_TIME_RE.search(text)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    if ("下午" in text or "晚上" in text) and hour < 12:
        hour += 12
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        base = dt.datetime.fromisoformat(f"{recording_date}T{hour:02d}:{minute:02d}:00")
        return base - dt.timedelta(milliseconds=seg_start_ms)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="DayTrace GPU ASR + Voiceprint Worker")
    ap.add_argument("--manifest", required=True, help="Input job JSON path")
    ap.add_argument("--output", required=True, help="Output result JSON path")
    args = ap.parse_args()

    job = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    mode = job.get("mode", "standard")  # classroom | standard | intense_overlap
    asr_engine = job.get("asr_engine", "funasr")  # funasr | firered
    cache_dir = job["funasr_cache_dir"]
    ffmpeg_bin = job["ffmpeg_bin"]
    device = job.get("device", "cuda:0")
    if str(device).startswith("cuda"):
        try:
            import torch
            if not torch.cuda.is_available():
                log("[Worker] 未检测到可用 CUDA GPU，自动回退至 CPU 模式运行。")
                device = "cpu"
        except Exception:
            device = "cpu"
    clips_dir = Path(job["clips_dir"])
    hotwords = job.get("hotwords", "")
    term_fixes: Dict[str, str] = job.get("term_fixes") or {}
    hotword_rule_lines: List[str] = job.get("hotword_rules") or []

    # Import phonetic hotword engine & character diarizer cleanly when running as standalone script
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from backend.char_diarizer import compute_segment_nearfield_metrics, diarize_aligned_windows
    from backend.hotword_rag import apply_fuzzy_hotwords

    # Special fast mode: single-clip voiceprint extraction (for speaker enrollment or split-segment)
    sv_pref = job.get("sv_model", "auto")
    if job.get("task") == "embed_only":
        sv_model, sv_tag = load_sv_backbone(cache_dir, device, preferred=sv_pref)
        out_vectors = []
        decoded_cache: Dict[str, np.ndarray] = {}
        clips_to_batch: List[np.ndarray] = []
        meta_per_item: List[Tuple[Any, int, Dict[str, float]]] = []
        with tempfile.TemporaryDirectory(prefix="dt_emb_") as tmp:
            for idx, item in enumerate(job["items"]):
                src_p = str(item["path"])
                if src_p not in decoded_cache:
                    wpath = os.path.join(tmp, f"e_{len(decoded_cache)}.wav")
                    decode_to_16k_wav(src_p, wpath, ffmpeg_bin)
                    decoded_cache[src_p] = read_wav_float32(wpath)
                full_samples = decoded_cache[src_p]
                s_ms = int(item.get("start_ms", 0))
                e_ms = int(item.get("end_ms", 0))
                samples = full_samples[int(s_ms * 16): int(e_ms * 16)] if e_ms > s_ms else full_samples
                nf = compute_segment_nearfield_metrics(samples)
                clips_to_batch.append(strip_interior_silence_16k(samples))
                meta_per_item.append((item.get("id"), int(samples.size / 16), nf))

        if hasattr(sv_model, "extract_batch") and len(clips_to_batch) >= 4:
            mat = sv_model.extract_batch(clips_to_batch, batch_size=48)
            for (it_id, dur_ms, nf), row_vec in zip(meta_per_item, mat):
                emb_l = [round(float(x), 6) for x in row_vec.tolist()] if float(np.linalg.norm(row_vec)) > 1e-6 else []
                out_vectors.append({
                    "id": it_id,
                    "duration_ms": dur_ms,
                    "rms_db": nf["rms_db"],
                    "nearfield": nf,
                    "embedding": emb_l,
                    "sv_model": sv_tag,
                })
        else:
            for (it_id, dur_ms, nf), clip_arr in zip(meta_per_item, clips_to_batch):
                out_vectors.append({
                    "id": it_id,
                    "duration_ms": dur_ms,
                    "rms_db": nf["rms_db"],
                    "nearfield": nf,
                    "embedding": extract_campplus_embedding(sv_model, clip_arr),
                    "sv_model": sv_tag,
                })
        Path(args.output).write_text(
            json.dumps({"sv_model": sv_tag, "items": out_vectors}, ensure_ascii=False),
            encoding="utf-8",
        )
        return 0

    from funasr import AutoModel

    # IMPORTANT: Keep ASR+VAD on GPU and PUNC on CPU in separate AutoModel instances (avoids funasr 1.3.14 exit -1 crash)
    m_asr = None
    m_punc = None
    m_vad_only = None
    m_sense = None

    vad_path, vad_local = _resolve_funasr_model(cache_dir, M_VAD)
    sense_path, sense_local = _resolve_funasr_model(cache_dir, M_SENSEVOICE)
    asr_path, asr_local = _resolve_funasr_model(cache_dir, M_ASR)
    punc_path, punc_local = _resolve_funasr_model(cache_dir, M_PUNC)

    if asr_engine == "sensevoice":
        log(f"[Worker] 加载 SenseVoiceSmall + FSMN-VAD ({device})...")
        m_vad_only = AutoModel(
            model=vad_path,
            speech_noise_thres=0.28,
            max_single_segment_time=14000,
            device=device,
            disable_update=vad_local,
        )
        m_sense = AutoModel(
            model=sense_path,
            device=device,
            disable_update=sense_local,
        )
    elif asr_engine in ("qwen3_asr", "glm_asr"):
        vad_end_sil = 780 if mode == "classroom" else 420
        vad_max_seg = 14000 if mode == "classroom" else 9500
        log(f"[Worker] 加载高灵敏 FSMN-VAD (mode={mode}, end_sil={vad_end_sil}ms, {device})...")
        m_vad_only = AutoModel(
            model=vad_path,
            speech_noise_thres=0.28,
            max_end_silence_time=vad_end_sil,
            max_single_segment_time=vad_max_seg,
            device=device,
            disable_update=vad_local,
        )
    if asr_engine == "funasr" or mode == "intense_overlap":
        log(f"[Worker] 加载 FunASR SeACo-Paraformer + FSMN-VAD ({device})...")
        m_asr = AutoModel(
            model=asr_path,
            vad_model=vad_path,
            vad_kwargs={"speech_noise_thres": 0.30, "max_single_segment_time": 25000},
            device=device,
            disable_update=(asr_local and vad_local),
            batch_size_s=120,
        )
        log("[Worker] 加载 CT-Transformer 标点模型 (CPU)...")
        m_punc = AutoModel(
            model=punc_path,
            device="cpu",
            disable_update=punc_local,
        )

    m_sv = None
    sv_tag = "eres2netv2"
    if asr_engine not in ("qwen3_asr", "glm_asr") or mode == "intense_overlap":
        m_sv, sv_tag = load_sv_backbone(cache_dir, device, preferred=sv_pref)

    sep_holder: Dict[str, Any] = {}
    all_segments: List[Dict[str, Any]] = []
    playback_wavs: List[str] = []
    discovered_contexts: List[str] = []
    global_offset_ms = 0
    total_speech_ms = 0
    seg_counter = 0
    full_audio_ogg = clips_dir.parent / "audio_full.ogg"
    gain_boost_db = float(job.get("gain_boost_db") or 0.0)

    with tempfile.TemporaryDirectory(prefix="daytrace_wav_") as tmpdir:
        # Pre-stage all files & VAD windows first when using 1.7B/Nano Audio-LLMs so VRAM stays 100% clean
        prepared_files: List[Dict[str, Any]] = []
        for f_idx, f_meta in enumerate(job["files"]):
            src_path = f_meta["staged_path"]
            wav_16k = os.path.join(tmpdir, f"f_{f_idx:03d}.wav")
            decode_to_16k_wav(src_path, wav_16k, ffmpeg_bin)
            samples = read_wav_float32(wav_16k)
            file_rms_db = calc_rms_db(samples)
            # Outlier-resistant frame RMS (p50/p75) so brief +14dB desk bumps or nearby shouts never mask -49dB back-row speech
            if samples.size >= 32000:
                n_f = (samples.size // 16000) * 16000
                fr_rms = np.sqrt(np.mean(np.square(samples[:n_f].reshape(-1, 16000).astype(np.float64)), axis=1) + 1e-12)
                fr_db = 20.0 * np.log10(np.maximum(fr_rms, 1e-6))
                file_p50_db = round(float(np.percentile(fr_db, 50)), 2)
                file_p75_db = round(float(np.percentile(fr_db, 75)), 2)
            else:
                file_p50_db = file_rms_db
                file_p75_db = file_rms_db
            eff_rms_db = min(file_rms_db, file_p75_db) if mode == "classroom" else min(file_rms_db, file_p75_db + 2.0)

            asr_wav = wav_16k
            cond_samples = samples
            if (
                gain_boost_db > 0.1
                or asr_engine in ("qwen3_asr", "glm_asr")
                or eff_rms_db < -22.5
                or mode == "classroom"
            ):
                cond_wav = os.path.join(tmpdir, f"f_{f_idx:03d}_cond.wav")
                cand_wav = condition_farfield_wav(
                    src_path,
                    cond_wav,
                    eff_rms_db,
                    ffmpeg_bin,
                    mode=mode,
                    gain_boost_db=gain_boost_db,
                )
                if os.path.isfile(cand_wav) and cand_wav == cond_wav:
                    asr_wav = cond_wav
                    cond_samples = read_wav_float32(asr_wav)

            use_boosted_playback = (
                asr_wav != wav_16k and (gain_boost_db > 0.1 or eff_rms_db < -26.5 or mode == "classroom")
            )
            playback_wavs.append(asr_wav if use_boosted_playback else wav_16k)
            boosted_rms_db = calc_rms_db(cond_samples) if asr_wav != wav_16k else file_rms_db

            windows: List[Dict[str, Any]] = []
            if asr_engine in ("qwen3_asr", "glm_asr") and m_vad_only is not None:
                v_res = m_vad_only.generate(input=asr_wav, disable_pbar=True)
                v0 = v_res[0] if isinstance(v_res, list) else v_res
                vad_intervals = v0.get("value") or []
                win_max = 15000 if mode == "classroom" else 9500
                pause_mrg = 1450 if mode == "classroom" else 340
                windows = build_semantic_windows_with_subvad(
                    vad_intervals,
                    int(samples.size / 16),
                    samples=cond_samples,
                    target_max_ms=win_max,
                    max_pause_merge_ms=pause_mrg,
                    pad_ms=260 if mode == "classroom" else 180,
                    classroom_mode=(mode == "classroom"),
                    raw_samples=samples,
                )
                log(
                    f"[Worker] 语义窗口切分 {f_meta['name']} (原始响度 {file_rms_db} dB / 中位 {file_p50_db} dB -> 增益后 {boosted_rms_db} dB): "
                    f"{len(windows)} 个有效人声窗口"
                )

            prepared_files.append({
                "meta": f_meta,
                "wav_16k": wav_16k,
                "asr_wav": asr_wav,
                "samples": samples,
                "play_samples": cond_samples if use_boosted_playback else samples,
                "file_rms_db": eff_rms_db,
                "file_p50_db": file_p50_db,
                "boosted_rms_db": boosted_rms_db,
                "windows": windows,
            })

        # Release FSMN-VAD before launching 4.5GB Audio-LLM so 8GB VRAM has maximum headroom
        if asr_engine in ("qwen3_asr", "glm_asr") and m_vad_only is not None:
            import torch
            del m_vad_only
            m_vad_only = None
            torch.cuda.empty_cache()

        for pf in prepared_files:
            f_meta = pf["meta"]
            file_dur_ms = int(f_meta["duration_ms"])
            file_start_dt = dt.datetime.fromisoformat(f_meta["start_iso"])
            rec_date = f_meta["record_date"]
            wav_16k = pf["wav_16k"]
            asr_wav = pf["asr_wav"]
            samples = pf["samples"]
            play_samples = pf["play_samples"]
            emb_source_samples = play_samples if pf["file_rms_db"] < -32.0 else samples

            if asr_engine == "qwen3_asr" and job.get("qwen3_asr_python") and os.path.isfile(job["qwen3_asr_python"]):
                aligner_dir = job.get("qwen3_aligner_model_dir") or ""
                use_char_diar = bool(
                    mode != "classroom"
                    and aligner_dir
                    and os.path.isdir(aligner_dir)
                    and file_dur_ms <= 5400_000
                )
                log(f"[Worker] 使用 Qwen3-ASR-1.7B 远场抗模糊大模型转写 {f_meta['name']} (字级对齐分轨={use_char_diar})...")
                sents, dom_ctx, q_texts, aligned_wins = run_qwen3_asr_on_wav(
                    cond_wav_path=asr_wav,
                    windows=pf["windows"],
                    qwen_python=job["qwen3_asr_python"],
                    qwen_model_dir=job["qwen3_asr_model_dir"],
                    device=device,
                    seed_context=job.get("seed_context", ""),
                    llm_cfg=job.get("llm") or {},
                    aligner_model_dir=aligner_dir,
                    enable_char_align=use_char_diar,
                )
                if dom_ctx:
                    discovered_contexts.append(dom_ctx)
                if m_sv is None:
                    m_sv, sv_tag = load_sv_backbone(cache_dir, device, preferred=sv_pref)
                if use_char_diar and any(aligned_wins):
                    diar_sents = diarize_aligned_windows(
                        samples_16k=samples,
                        windows=pf["windows"],
                        texts=q_texts,
                        aligned_windows=aligned_wins,
                        sv_model=m_sv,
                        enrolled_profiles=job.get("enrolled_profiles") or [],
                        log_fn=log,
                    )
                    if diar_sents:
                        sents = diar_sents
                elif mode != "classroom" and file_dur_ms <= 3600_000:
                    sents = split_rapid_speaker_turns(sents, samples, m_sv, sv_tag)
                    sents = merge_short_adjacent_sentences(sents, min_ms=950, max_gap_ms=220, samples=samples, sv_model=m_sv)
                else:
                    sents = merge_short_adjacent_sentences(sents, min_ms=1000, max_gap_ms=260)
            elif asr_engine == "glm_asr" and job.get("glm_asr_model_dir") and os.path.isdir(job["glm_asr_model_dir"]):
                log(f"[Worker] 使用 GLM-ASR-Nano-2512 语音大模型转写 {f_meta['name']} ...")
                sents = run_glm_asr_on_wav(
                    cond_wav_path=asr_wav,
                    windows=pf["windows"],
                    glm_model_dir=job["glm_asr_model_dir"],
                    device=device,
                )
                if m_sv is None:
                    m_sv, sv_tag = load_sv_backbone(cache_dir, device, preferred=sv_pref)
                if mode != "classroom" and file_dur_ms <= 3600_000:
                    sents = split_rapid_speaker_turns(sents, samples, m_sv, sv_tag)
                    sents = merge_short_adjacent_sentences(sents, min_ms=950, max_gap_ms=220, samples=samples, sv_model=m_sv)
                else:
                    sents = merge_short_adjacent_sentences(sents, min_ms=1000, max_gap_ms=260)
            elif asr_engine == "sensevoice" and m_sense is not None and m_vad_only is not None:
                log(f"[Worker] 使用 SenseVoiceSmall 转写并提取情绪事件 {f_meta['name']} ...")
                sents = run_sensevoice_on_samples(read_wav_float32(asr_wav), m_vad_only, m_sense)
            elif asr_engine == "firered" and job.get("firered_python") and os.path.isfile(job["firered_python"]):
                log(f"[Worker] 使用 FireRedASR2-AED 转写 {f_meta['name']} ...")
                sents = run_firered_on_wav(asr_wav, job["firered_python"], job["firered_repo_dir"])
            else:
                log(f"[Worker] 使用 FunASR 转写 {f_meta['name']} ...")
                res = m_asr.generate(
                    input=asr_wav,
                    batch_size_s=300,
                    hotword=hotwords or None,
                    return_raw_text=False,
                    disable_pbar=True,
                )
                r0 = res[0] if isinstance(res, list) else res
                raw_text = (r0.get("text") or "").strip()
                ts_list = r0.get("timestamp") or []
                if not raw_text:
                    global_offset_ms += file_dur_ms
                    continue
                sents = segment_by_acoustic_pauses_and_punc(raw_text, ts_list, m_punc, pause_split_ms=520)
                if mode != "classroom" and file_dur_ms <= 1500_000:
                    if m_sv is None:
                        m_sv, sv_tag = load_sv_backbone(cache_dir, device, preferred=sv_pref)
                    sents = split_rapid_speaker_turns(sents, samples, m_sv, sv_tag)
                sents = merge_short_adjacent_sentences(sents, min_ms=1100, max_gap_ms=280)

            # Ensure ERes2NetV2 voiceprint backbone is loaded for segment embedding extraction
            if m_sv is None:
                m_sv, sv_tag = load_sv_backbone(cache_dir, device, preferred=sv_pref)

            # Export per-segment .ogg files only for short/medium sessions (<=65 segments);
            # long lectures play & slice seamlessly from `audio_full.ogg`!
            export_individual_clips = len(sents) <= 65

            # Optional spoken time override inside this file
            for s in sents:
                anchor = detect_spoken_time_anchor(s["text"], s["start_ms"], rec_date)
                if anchor is not None:
                    file_start_dt = anchor
                    break

            for s_idx, s in enumerate(sents):
                st_ms = max(int(s["start_ms"]), 0)
                en_ms = min(max(int(s["end_ms"]), st_ms + 300), int(samples.size / 16))
                chunk = samples[st_ms * 16: en_ms * 16]
                play_chunk = play_samples[st_ms * 16: min(en_ms * 16, play_samples.size)]
                if chunk.size < 1600:
                    continue
                if play_chunk.size < 1600:
                    play_chunk = chunk
                prev_gap_ms = (st_ms - int(sents[s_idx - 1]["end_ms"])) if s_idx > 0 else 9999
                next_gap_ms = (int(sents[s_idx + 1]["start_ms"]) - en_ms) if s_idx + 1 < len(sents) else 9999

                text_val = apply_fuzzy_hotwords(s["text"], hotword_rule_lines)
                for wrong_t, right_t in term_fixes.items():
                    if wrong_t in text_val:
                        text_val = text_val.replace(wrong_t, right_t)
                emo_tag = s.get("emotion_tag") or ""

                # Check intense overlap separation if enabled and segment >= 2.2s
                separated_pairs: List[Tuple[np.ndarray, str, List[float]]] = []
                if mode == "intense_overlap" and (en_ms - st_ms) >= 2200:
                    try:
                        separated_pairs = try_separate_overlap(
                            sep_holder,
                            chunk,
                            device,
                            m_sv,
                            m_asr,
                            m_punc,
                            job.get("torchaudio_cache_dir", os.path.join(tmpdir, "ta_cache")),
                        )
                    except Exception as sep_err:
                        log(f"[Worker] 叠音分离跳过: {sep_err}")

                wall_s = (file_start_dt + dt.timedelta(milliseconds=st_ms)).strftime("%H:%M:%S")
                wall_e = (file_start_dt + dt.timedelta(milliseconds=en_ms)).strftime("%H:%M:%S")
                total_speech_ms += (en_ms - st_ms)

                if separated_pairs:
                    for ch_idx, (ch_audio, ch_text, ch_emb) in enumerate(separated_pairs):
                        seg_counter += 1
                        clip_name = f"seg_{seg_counter:04d}_sep{ch_idx}.ogg"
                        export_opus_clip(ch_audio, clips_dir / clip_name, ffmpeg_bin)
                        for wrong_t, right_t in term_fixes.items():
                            if wrong_t in ch_text:
                                ch_text = ch_text.replace(wrong_t, right_t)
                        all_segments.append({
                            "seq_idx": seg_counter,
                            "start_ms": global_offset_ms + st_ms,
                            "end_ms": global_offset_ms + en_ms,
                            "wall_start": wall_s,
                            "wall_end": wall_e,
                            "text": apply_fuzzy_hotwords(ch_text, hotword_rule_lines),
                            "rms_db": calc_rms_db(ch_audio),
                            "clip_rel_path": f"clips/{clip_name}",
                            "embedding": ch_emb,
                            "sv_model": sv_tag,
                            "emotion_tag": emo_tag,
                            "is_overlap_separated": 1,
                        })
                else:
                    seg_counter += 1
                    clip_name = f"seg_{seg_counter:04d}.ogg"
                    if export_individual_clips:
                        export_opus_clip(play_chunk, clips_dir / clip_name, ffmpeg_bin)
                    nf_metrics = compute_segment_nearfield_metrics(chunk)
                    rms_val = nf_metrics["rms_db"]
                    # Extract ERes2NetV2 embeddings on all >=850ms classroom segments (~1.5s GPU total per lecture)
                    # so lecturer voiceprint enrollment and target-speaker chatter filtering have 100% coverage!
                    if mode == "classroom" and (en_ms - st_ms) < 850 and rms_val < -36.0 and len(sents) > 120:
                        emb = []
                    else:
                        # Clamp 180ms off rapid speaker-change boundaries (<320ms gap) when utterance >= 1350ms
                        # so adjacent speaker coarticulation/reverb never contaminates the segment voiceprint!
                        dur_seg = en_ms - st_ms
                        trim_l = 180 if (dur_seg >= 1350 and prev_gap_ms <= 320) else 0
                        trim_r = 180 if (dur_seg >= 1350 and next_gap_ms <= 320) else 0
                        eff_st = st_ms + trim_l
                        eff_en = max(eff_st + 650, en_ms - trim_r) if dur_seg >= 1350 else en_ms
                        emb_chunk = emb_source_samples[eff_st * 16: min(eff_en * 16, emb_source_samples.size)]
                        emb = extract_campplus_embedding(m_sv, emb_chunk if emb_chunk.size >= 1600 else play_chunk)
                        # Intra-segment speaker turn consistency check on >=2.0s conversational turns
                        if mode != "classroom" and dur_seg >= 2000 and emb_chunk.size >= 25600:
                            mid_i = emb_chunk.size // 2
                            el = extract_campplus_embedding(m_sv, emb_chunk[:mid_i])
                            er = extract_campplus_embedding(m_sv, emb_chunk[mid_i:])
                            if el and er:
                                nf_metrics["intra_purity"] = round(
                                    float(np.dot(np.asarray(el, dtype=np.float32), np.asarray(er, dtype=np.float32))),
                                    4,
                                )
                    all_segments.append({
                        "seq_idx": seg_counter,
                        "start_ms": global_offset_ms + st_ms,
                        "end_ms": global_offset_ms + en_ms,
                        "wall_start": wall_s,
                        "wall_end": wall_e,
                        "text": text_val,
                        "rms_db": rms_val,
                        "nearfield": nf_metrics,
                        "diar_cluster": s.get("diar_cluster") or "",
                        "diar_centroid": s.get("diar_centroid") or [],
                        "diar_confidence": float(s.get("diar_confidence") or 0.0),
                        "clip_rel_path": f"clips/{clip_name}" if export_individual_clips else "",
                        "embedding": emb,
                        "sv_model": sv_tag,
                        "emotion_tag": emo_tag,
                        "is_overlap_separated": 0,
                    })

            global_offset_ms += file_dur_ms

        has_full_ogg = encode_full_opus_track(playback_wavs, full_audio_ogg, ffmpeg_bin)

    out_payload = {
        "sv_model": sv_tag,
        "domain_context": " | ".join(dict.fromkeys(discovered_contexts)),
        "full_audio_rel_path": "audio_full.ogg" if has_full_ogg else "",
        "total_duration_ms": global_offset_ms,
        "speech_duration_ms": total_speech_ms,
        "segments": all_segments,
    }
    Path(args.output).write_text(json.dumps(out_payload, ensure_ascii=False), encoding="utf-8")
    log(f"[Worker] 完成：{len(all_segments)} 条语句，有效语音 {total_speech_ms/1000:.1f}s / 总长 {global_offset_ms/1000:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
