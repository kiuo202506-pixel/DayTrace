#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
qwen3_asr_runner.py —— Isolated GPU Subprocess for Qwen/Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B
Runs inside an isolated Python virtual environment (transformers + CUDA torch)
and exits cleanly after batch inference so 100% of VRAM is returned immediately.

Anti-Hallucination & Millisecond Alignment Design:
  1. `context=""` (STRICTLY EMPTY system prompt during acoustic decoding):
     Prevents Whisper/Audio-LLM prompt-echo regurgitation during blackboard pauses or muffled segments.
     Domain terminology correction is delegated strictly to Stage-3 text-level rescoring!
  2. `language=None` (Native `language None` Silence & Noise Rejection enabled):
     Allows Qwen3-ASR-1.7B to natively emit empty text on desk bumps, chalk taps, coughs, and ambient hiss,
     while seamlessly supporting Chinese + English/French code-switching.
  3. Two-Phase Sequential GPU Loading (VRAM <= 4.5GB on 8GB Laptop GPUs):
     After Qwen3-ASR-1.7B finishes decoding, it is unloaded before Qwen3-ForcedAligner-0.6B (~1.8GB bf16)
     computes non-autoregressive character/word millisecond timestamps for rapid-turn speaker diarization.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import re
import sys
import time
import types
import wave
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

# Bypass unused Japanese/Korean tokenizer top-level imports inside qwen_forced_aligner
for _stub in ("nagisa", "soynlp", "soynlp.word"):
    sys.modules.setdefault(_stub, types.ModuleType(_stub))

ALLOWED_LANGS = {"Chinese", "English", "French", "Cantonese"}
MAJOR_PUNCT = set("。？！；?!")
ANY_PUNCT = set("，。？！；：、,.?!;:")


def log(msg: str) -> None:
    print(msg, flush=True)


def read_wav_float32(wav_path: str) -> np.ndarray:
    with wave.open(wav_path, "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def clean_repetitions(text: str) -> str:
    """Guard against rare autoregressive n-gram repetition or ambient counting hallucination on pure noise."""
    if not text:
        return ""
    stripped = text.strip()
    if re.match(r"^[\s，,。、.0-9]*一[\s，,。、]*二[\s，,。、]*三[\s，,。、]*四[\s，,。、]*五[\s，,。、]*六[\s，,。、七八九十0-9]*$", stripped):
        return ""
    if len(stripped) < 16:
        return stripped
    cleaned = re.sub(r"(.{2,12}?)\1{3,}", r"\1\1", stripped)
    return cleaned.strip()


def _choose_align_lang(raw_lg: str) -> str:
    parts = [p.strip() for p in (raw_lg or "").split(",") if p.strip()]
    if "Chinese" in parts or "Cantonese" in parts or not parts:
        return "Chinese"
    if "French" in parts:
        return "French"
    if "English" in parts:
        return "English"
    return "Chinese"


def map_aligned_items_to_surface_tokens(
    surface_text: str,
    align_items: List[Any],
    win_start_ms: int,
    win_end_ms: int,
) -> List[Dict[str, Any]]:
    """
    Map ForcedAlignItem tokens (which omit punctuation) back onto `surface_text` 1-to-1 so
    concatenating `disp` across any contiguous slice reproduces exact original text + punctuation.
    """
    if not surface_text or not align_items:
        return []

    n = len(surface_text)
    cursor = 0
    spans: List[Tuple[int, int, Any]] = []

    for it in align_items:
        tok_str = (getattr(it, "text", "") or "").strip()
        if not tok_str:
            continue
        # Find tok_str starting at or near cursor (case-insensitive)
        pos = surface_text.lower().find(tok_str.lower(), cursor)
        if pos < 0 or pos > cursor + 24:
            # Fallback: advance to next alphanumeric / CJK character
            p = cursor
            while p < n and (surface_text[p].isspace() or surface_text[p] in ANY_PUNCT):
                p += 1
            if p >= n:
                break
            pos = p
            end_pos = min(n, pos + len(tok_str))
        else:
            end_pos = pos + len(tok_str)
        spans.append((pos, end_pos, it))
        cursor = end_pos

    if not spans:
        return []

    tokens_out: List[Dict[str, Any]] = []
    total_spans = len(spans)
    for idx, (s_pos, e_pos, it) in enumerate(spans):
        # First token absorbs any leading quotes/brackets; each token absorbs trailing punctuation/spaces up to next token
        disp_start = 0 if idx == 0 else s_pos
        disp_end = n if idx == total_spans - 1 else spans[idx + 1][0]
        disp = surface_text[disp_start:disp_end]
        trailing = surface_text[e_pos:disp_end]

        st_ms = win_start_ms + int(round(float(it.start_time) * 1000.0))
        en_ms = win_start_ms + int(round(float(it.end_time) * 1000.0))
        st_ms = max(win_start_ms, min(st_ms, win_end_ms - 20))
        en_ms = max(st_ms + 30, min(en_ms, win_end_ms))

        is_dot_end = False
        if "." in trailing:
            prev_c = surface_text[e_pos - 1] if e_pos > 0 else ""
            next_c = surface_text[disp_end] if disp_end < n else ""
            if not (prev_c.isdigit() and next_c.isdigit()):
                is_dot_end = True

        has_major = any(c in MAJOR_PUNCT for c in trailing) or is_dot_end
        has_any = has_major or any(c in ANY_PUNCT for c in trailing)

        tokens_out.append({
            "tok": surface_text[s_pos:e_pos],
            "disp": disp,
            "start_ms": st_ms,
            "end_ms": en_ms,
            "any_punct": has_any,
            "major_punct": has_major,
        })

    return tokens_out


def main() -> int:
    ap = argparse.ArgumentParser(description="Qwen3-ASR-1.7B + ForcedAligner-0.6B Batched Runner")
    ap.add_argument("--input", required=True, help="Input job JSON")
    ap.add_argument("--output", required=True, help="Output result JSON")
    args = ap.parse_args()

    job = json.loads(Path(args.input).read_text(encoding="utf-8"))
    model_dir = job["model_dir"]
    aligner_dir = job.get("aligner_model_dir") or ""
    enable_char_align = bool(job.get("enable_char_align", False) and aligner_dir and os.path.isdir(aligner_dir))
    device = job.get("device", "cuda:0")
    batch_size = int(job.get("batch_size", 14))
    wav_path = job["wav_path"]
    windows: List[List[int]] = job["windows"]

    import torch
    from qwen_asr import Qwen3ASRModel

    t0 = time.perf_counter()
    log(f"[Qwen3-ASR] 加载 Qwen3-ASR-1.7B ({device}, bf16, batch={batch_size}, 原生静音拒识已开启)...")
    asr = Qwen3ASRModel.from_pretrained(
        model_dir,
        dtype=torch.bfloat16,
        device_map=device,
        max_inference_batch_size=batch_size,
        max_new_tokens=360,
    )
    log(f"[Qwen3-ASR] 模型就绪 ({time.perf_counter() - t0:.2f}s)，待转写窗口: {len(windows)}")

    samples = read_wav_float32(wav_path)
    sr = 16000
    win_audios: List[Tuple[np.ndarray, int]] = []
    for st_ms, en_ms in windows:
        arr = samples[max(0, int(st_ms * 16)): min(samples.size, int(en_ms * 16))]
        if arr.size < 1600:
            arr = np.pad(arr, (0, 1600 - arr.size))
        win_audios.append((arr, sr))

    if not win_audios:
        Path(args.output).write_text(
            json.dumps(
                {"domain_context": "", "detected_language": "Chinese", "texts": [], "aligned_windows": []},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return 0

    t_dec = time.perf_counter()
    n_win = len(win_audios)
    raw_pairs: List[Tuple[str, str]] = []
    lang_counter: Counter[str] = Counter()

    step = max(batch_size * 2, 28)
    for start_i in range(0, n_win, step):
        sub_audios = win_audios[start_i: start_i + step]
        # CRITICAL: context="" and language=None prevent prompt-echo hallucinations & enable native silence rejection!
        sub_res = asr.transcribe(
            audio=sub_audios,
            context="",
            language=None,
            return_time_stamps=False,
        )
        for r in sub_res:
            lg = (r.language or "").strip()
            txt = clean_repetitions(r.text or "")
            raw_pairs.append((lg, txt))
            if lg and txt:
                for sub_lg in lg.split(","):
                    lang_counter[sub_lg.strip()] += 1
        done_i = min(start_i + step, n_win)
        log(f"[Qwen3-ASR] 已完成窗口 {done_i}/{n_win} ({time.perf_counter() - t_dec:.1f}s)")

    dominant_lang = lang_counter.most_common(1)[0][0] if lang_counter else "Chinese"
    all_texts: List[str] = []
    win_langs: List[str] = []
    rejected_noise = 0
    for lg, txt in raw_pairs:
        if not txt:
            rejected_noise += 1
            all_texts.append("")
            win_langs.append("Chinese")
            continue
        lg_parts = {x.strip() for x in lg.split(",") if x.strip()}
        has_clean_latin = (
            sum(1 for c in txt if c.isascii() and c.isalpha()) >= 4
            and not re.search(r"[\u0400-\u06ff\u0e00-\u0eff\uac00-\ud7af\u3040-\u30ff]", txt)
        )
        if lg_parts and not (lg_parts & ALLOWED_LANGS) and not has_clean_latin:
            rejected_noise += 1
            all_texts.append("")
            win_langs.append("Chinese")
            continue
        if dominant_lang == "Chinese" and lg_parts == {"Cantonese"} and len(txt.strip("。？！，,.?! ")) <= 2:
            rejected_noise += 1
            all_texts.append("")
            win_langs.append("Chinese")
            continue
        all_texts.append(txt)
        win_langs.append(_choose_align_lang(lg))

    total_audio_s = sum((b - a) for a, b in windows) / 1000.0
    dec_s = max(time.perf_counter() - t_dec, 0.05)
    log(
        f"[Qwen3-ASR] 解码完成：{total_audio_s:.1f}s 窗口耗时 {dec_s:.1f}s ({total_audio_s / dec_s:.1f}x 实时) | "
        f"自动拒识非人声窗口: {rejected_noise} 个"
    )

    # Free 4.5GB ASR model before loading 0.6B ForcedAligner
    del asr
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    aligned_windows: List[List[Dict[str, Any]]] = [[] for _ in windows]
    if enable_char_align:
        non_empty_indices = [i for i, t in enumerate(all_texts) if t.strip()]
        if non_empty_indices:
            from qwen_asr import Qwen3ForcedAligner

            t_al = time.perf_counter()
            log(f"[ForcedAligner] 加载 Qwen3-ForcedAligner-0.6B 执行逐字毫秒对齐 ({len(non_empty_indices)} 个有声窗口)...")
            aligner = Qwen3ForcedAligner.from_pretrained(
                aligner_dir,
                dtype=torch.bfloat16,
                device_map=device,
            )
            al_batch = 16
            total_toks = 0
            for b0 in range(0, len(non_empty_indices), al_batch):
                idxs = non_empty_indices[b0: b0 + al_batch]
                b_aud = [win_audios[i] for i in idxs]
                b_txt = [all_texts[i] for i in idxs]
                b_lng = [win_langs[i] for i in idxs]
                try:
                    al_res = aligner.align(audio=b_aud, text=b_txt, language=b_lng)
                    for sub_i, win_idx in enumerate(idxs):
                        st_w, en_w = int(windows[win_idx][0]), int(windows[win_idx][1])
                        mapped = map_aligned_items_to_surface_tokens(
                            all_texts[win_idx],
                            al_res[sub_i].items,
                            st_w,
                            en_w,
                        )
                        aligned_windows[win_idx] = mapped
                        total_toks += len(mapped)
                except Exception as al_err:
                    log(f"[ForcedAligner] 批次 {b0} 降级为子句对齐: {al_err}")

            del aligner
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            log(
                f"[ForcedAligner] 逐字毫秒对齐完成：{total_toks} 个字词锚点，耗时 {time.perf_counter() - t_al:.2f}s"
            )

    out_data = {
        "domain_context": "",
        "detected_language": ",".join(k for k, _ in lang_counter.most_common(3)) or "Chinese",
        "texts": all_texts,
        "aligned_windows": aligned_windows,
    }
    Path(args.output).write_text(json.dumps(out_data, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
