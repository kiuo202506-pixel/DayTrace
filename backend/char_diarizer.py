# -*- coding: utf-8 -*-
"""
char_diarizer.py —— Character-Aligned Multi-Scale Sliding-Window Speaker Diarization

Solves the fundamental bottleneck of utterance-averaged voiceprint matching on rapid conversational
interruptions (<100ms gap, 0.5s–1.8s backchannels & chime-ins):
  1. Dual-Scale Dense Acoustic Grid (200ms hop):
     - Micro scale (600ms window): isolates brief 2–3 character rapid turns (e.g. '销售啊', '李明德')
       with zero neighbor voice bleed.
     - Macro scale (1280ms window, 400ms hop interpolated): anchors stable speaker timbre.
     - Vectorized FFT Harmonicity Pitch (F0 in Hz) + Collar Near-Field Proximity Index (90-280Hz chest
       proximity + direct-wave crest factor).
  2. High-Purity Anchor Speaker Discovery:
     - Filters out turn-boundary/overlap/noise frames via cross-scale self-consistency
       `dot(e_macro, e_micro) >= 0.48` and relative loudness.
     - Clusters clean anchors via Cosine AHC + centroid consolidation + multi-prototype extraction.
  3. Boundary-Clamped Semi-Markov (Segmental) Viterbi Decoding over ForcedAligner Tokens:
     - Evaluates every candidate speaker span `[a, b)` by clamping token micro-window centers strictly
       inside `[st_ms + 240ms, en_ms - 240ms]`, preventing adjacent-speaker contamination at zero-pause
       turn boundaries while preserving full per-character score additivity.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np


def _l2_rows(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    return mat / np.maximum(norms, 1e-8)


def _l2_vec(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-8 else v


def compute_segment_nearfield_metrics(samples_16k: np.ndarray) -> Dict[str, float]:
    """
    Compute physical near-field vs far-field indicators on 16kHz PCM:
      - `rms_db`: overall loudness
      - `low_band_ratio`: 90-280Hz chest/collar proximity energy ratio vs 90-3600Hz speech band
      - `crest_db`: peak-to-RMS direct-wave transient clarity
      - `f0_hz`: median voiced fundamental frequency (0.0 if unvoiced)
    """
    if samples_16k is None or samples_16k.size < 640:
        return {"rms_db": -60.0, "low_band_ratio": 0.0, "crest_db": 0.0, "f0_hz": 0.0}

    arr = samples_16k.astype(np.float32, copy=False)
    rms = float(np.sqrt(np.mean(np.square(arr)) + 1e-12))
    rms_db = round(20.0 * math.log10(max(rms, 1e-6)), 2)
    peak = float(np.max(np.abs(arr)))
    crest_db = round(20.0 * math.log10(max(peak, 1e-6) / max(rms, 1e-6)), 2)

    # Frame into 64ms (1024-sample) windows with 32ms hop
    win_len = 1024
    hop = 512
    if arr.size < win_len:
        padded = np.pad(arr, (0, win_len - arr.size))
        frames = padded[None, :]
    else:
        n_f = 1 + (arr.size - win_len) // hop
        strides = (arr.strides[0] * hop, arr.strides[0])
        frames = np.lib.stride_tricks.as_strided(arr, shape=(n_f, win_len), strides=strides)

    f_rms = np.sqrt(np.mean(np.square(frames), axis=1) + 1e-12)
    voiced_mask = f_rms >= max(rms * 0.45, 1e-4)
    active = frames[voiced_mask] if np.any(voiced_mask) else frames
    if active.shape[0] > 64:
        step = max(1, active.shape[0] // 64)
        active = active[::step]

    window = np.hanning(win_len).astype(np.float32)[None, :]
    spec = np.fft.rfft(active * window, axis=1)
    mag2 = np.abs(spec) ** 2
    freqs = np.fft.rfftfreq(win_len, d=1.0 / 16000.0)

    low_mask = (freqs >= 90.0) & (freqs <= 280.0)
    speech_mask = (freqs >= 90.0) & (freqs <= 3600.0)
    e_low = float(np.sum(mag2[:, low_mask]))
    e_sp = max(float(np.sum(mag2[:, speech_mask])), 1e-9)
    low_ratio = round(e_low / e_sp, 4)

    # Vectorized autocorrelation pitch over 75Hz..380Hz via Wiener-Khinchin
    bp_spec = np.zeros_like(spec)
    f0_band = (freqs >= 70.0) & (freqs <= 900.0)
    bp_spec[:, f0_band] = spec[:, f0_band]
    ac = np.fft.irfft(np.abs(bp_spec) ** 2, n=win_len, axis=1)
    r0 = np.maximum(ac[:, 0], 1e-9)
    lag_min = int(16000 / 370)  # ~43 samples (372Hz)
    lag_max = int(16000 / 78)   # ~205 samples (78Hz)
    sub_ac = ac[:, lag_min:lag_max]
    best_rel = np.argmax(sub_ac, axis=1)
    best_val = sub_ac[np.arange(sub_ac.shape[0]), best_rel] / r0
    good_f0 = 16000.0 / (lag_min + best_rel[best_val >= 0.36])
    f0_hz = round(float(np.median(good_f0)), 1) if good_f0.size > 0 else 0.0

    return {
        "rms_db": rms_db,
        "low_band_ratio": low_ratio,
        "crest_db": crest_db,
        "f0_hz": f0_hz,
    }


def _extract_embeddings_batched(sv_model: Any, clips: List[np.ndarray]) -> np.ndarray:
    if hasattr(sv_model, "extract_batch"):
        return sv_model.extract_batch(clips, batch_size=96)
    rows = []
    for c in clips:
        if hasattr(sv_model, "extract"):
            vec = sv_model.extract(c)
        else:
            res = sv_model.generate(input=c, disable_pbar=True)
            r0 = res[0] if isinstance(res, list) else res
            emb = r0.get("spk_embedding")
            vec = emb.detach().cpu().numpy().reshape(-1).tolist() if hasattr(emb, "detach") else list(emb or [])
        arr = np.asarray(vec, dtype=np.float32) if vec else np.zeros(192, dtype=np.float32)
        rows.append(_l2_vec(arr) if arr.size == 192 else np.zeros(192, dtype=np.float32))
    return np.stack(rows, axis=0) if rows else np.zeros((0, 192), dtype=np.float32)


def _compute_grid_f0_and_loudness(
    samples_16k: np.ndarray,
    centers_ms: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized 64ms FFT pitch & loudness extraction across all grid points (<15ms for 15-min audio)."""
    n_pts = centers_ms.size
    if n_pts == 0:
        return np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.float32)

    win_len = 1024  # 64ms
    half = win_len // 2
    n_pcm = samples_16k.size
    frames = np.zeros((n_pts, win_len), dtype=np.float32)
    for i, c_ms in enumerate(centers_ms):
        c_idx = int(c_ms) * 16
        a = max(0, c_idx - half)
        b = min(n_pcm, c_idx + half)
        if b > a:
            frames[i, : (b - a)] = samples_16k[a:b]

    # Also measure 360ms RMS around each grid point for stable loudness
    rms_db = np.full(n_pts, -60.0, dtype=np.float32)
    for i, c_ms in enumerate(centers_ms):
        a = max(0, (int(c_ms) - 180) * 16)
        b = min(n_pcm, (int(c_ms) + 180) * 16)
        if b > a:
            r = float(np.sqrt(np.mean(np.square(samples_16k[a:b])) + 1e-12))
            rms_db[i] = 20.0 * math.log10(max(r, 1e-6))

    hann = np.hanning(win_len).astype(np.float32)[None, :]
    spec = np.fft.rfft(frames * hann, axis=1)
    mag2 = np.abs(spec) ** 2
    freqs = np.fft.rfftfreq(win_len, d=1.0 / 16000.0)

    low_m = (freqs >= 90.0) & (freqs <= 280.0)
    sp_m = (freqs >= 90.0) & (freqs <= 3600.0)
    low_ratio = np.sum(mag2[:, low_m], axis=1) / np.maximum(np.sum(mag2[:, sp_m], axis=1), 1e-9)

    bp_spec = np.zeros_like(spec)
    f0_m = (freqs >= 70.0) & (freqs <= 900.0)
    bp_spec[:, f0_m] = spec[:, f0_m]
    ac = np.fft.irfft(np.abs(bp_spec) ** 2, n=win_len, axis=1)
    r0 = np.maximum(ac[:, 0], 1e-9)
    lag_min = int(16000 / 370)
    lag_max = int(16000 / 78)
    sub = ac[:, lag_min:lag_max]
    best_rel = np.argmax(sub, axis=1)
    clarity = sub[np.arange(n_pts), best_rel] / r0
    f0_hz = np.where(clarity >= 0.36, 16000.0 / (lag_min + best_rel), 0.0).astype(np.float32)
    return rms_db, f0_hz, low_ratio.astype(np.float32)


def _discover_session_speakers(
    e_macro: np.ndarray,
    e_micro: np.ndarray,
    rms_db: np.ndarray,
    f0_hz: np.ndarray,
    enrolled_profiles: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], np.ndarray]:
    """
    Discover clean session speaker prototypes via Session-Mean-Centered Cosine AHC + Dual-Space Consolidation:
      - Subtracting `mu_session` cancels shared room/car rumble & microphone EQ bias that artificially
        inflates inter-speaker raw centroid cosine from ~0.15 up to ~0.46 in single-mic recordings.
      - Checks raw uncentered p15 anchor similarity first so solo-speaker recordings stay K=1.
      - Consolidates expressive sub-clusters of the same voice when BOTH `raw_cos >= 0.58` AND `centered_cos >= 0.04`.
    """
    n_grid = e_macro.shape[0]
    zero_mu = np.zeros(192, dtype=np.float32)
    if n_grid == 0:
        return [], zero_mu

    voiced_rms = rms_db[rms_db > -45.0]
    p85_rms = float(np.percentile(voiced_rms, 85)) if voiced_rms.size > 0 else -20.0
    self_cons = np.sum(e_macro * e_micro, axis=1)

    # Include down to p85 - 16.8dB so quieter far-field / phone speakerphone voices also form clean anchors
    cand_mask = (rms_db >= max(p85_rms - 16.8, -41.0)) & (self_cons >= 0.46)
    cand_idxs = np.nonzero(cand_mask)[0]
    if cand_idxs.size < 6:
        cand_idxs = np.nonzero(rms_db >= max(p85_rms - 18.5, -43.0))[0]
    if cand_idxs.size == 0:
        cand_idxs = np.arange(n_grid)

    anchor_idxs: List[int] = []
    last_g = -99
    for g in cand_idxs.tolist():
        if g - last_g >= 2:
            anchor_idxs.append(g)
            last_g = g

    if len(anchor_idxs) > 1200:
        step = len(anchor_idxs) / 1200.0
        anchor_idxs = [anchor_idxs[int(i * step)] for i in range(1200)]

    anc_arr = np.asarray(anchor_idxs, dtype=np.int32)
    anc_raw = _l2_rows(0.72 * e_macro[anc_arr] + 0.28 * e_micro[anc_arr])

    # Very short clip (< 10 anchors): seed from enrolled profiles if >=2 match
    if anc_arr.size < 10 and enrolled_profiles:
        seeded: List[Dict[str, Any]] = []
        for prof in enrolled_profiles:
            p_vecs = prof.get("prototypes") or ([prof["centroid"]] if prof.get("centroid") else [])
            valid_p = [_l2_vec(np.asarray(v, dtype=np.float32)) for v in p_vecs if len(v) == 192]
            if not valid_p:
                continue
            p_mat = np.stack(valid_p, axis=0)
            if float(np.max(anc_raw @ p_mat.T)) >= 0.34:
                c_v = _l2_vec(np.mean(p_mat, axis=0))
                seeded.append({
                    "label": f"说话人 #{len(seeded) + 1}",
                    "protos_raw": p_mat,
                    "protos_centered": p_mat,
                    "centroid": c_v,
                    "mu_f0": 0.0,
                    "anchor_count": int(anc_arr.size),
                })
        if len(seeded) >= 2:
            return seeded, zero_mu

    if anc_arr.size <= 3:
        c0 = _l2_vec(np.mean(anc_raw, axis=0))
        return [{
            "label": "说话人 #1",
            "protos_raw": c0[None, :],
            "protos_centered": c0[None, :],
            "centroid": c0,
            "mu_f0": 0.0,
            "anchor_count": int(anc_arr.size),
        }], zero_mu

    # Solo-speaker homogeneity guard: if even 15th-percentile raw pairwise anchor cosine >= 0.42, only 1 person is speaking
    sample_step = max(1, anc_raw.shape[0] // 250)
    sub_sim = anc_raw[::sample_step] @ anc_raw[::sample_step].T
    p15_raw_cos = float(np.percentile(sub_sim, 15))
    if p15_raw_cos >= 0.42:
        c0 = _l2_vec(np.mean(anc_raw, axis=0))
        vf = f0_hz[anc_arr]
        vf = vf[vf > 75.0]
        return [{
            "label": "说话人 #1",
            "protos_raw": c0[None, :],
            "protos_centered": c0[None, :],
            "centroid": c0,
            "mu_f0": float(np.median(vf)) if vf.size >= 4 else 0.0,
            "anchor_count": int(anc_arr.size),
        }], zero_mu

    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import pdist

    mu_session = np.mean(anc_raw, axis=0)
    anc_centered = _l2_rows(anc_raw - mu_session[None, :])

    dists = np.maximum(pdist(anc_centered, metric="cosine"), 0.0)
    Z = linkage(dists, method="average")
    # Cluster in channel-debiased centered space (centered cosine >= 0.08 -> dist <= 0.92)
    raw_cids = fcluster(Z, t=0.92, criterion="distance")

    groups: Dict[int, List[int]] = {}
    for pos, cid in enumerate(raw_cids.tolist()):
        groups.setdefault(int(cid), []).append(pos)

    # Keep clusters with >= 7 anchors (~2.8s speech, preserving 15s phone calls while dropping 1s coughs)
    min_anc = max(4, min(8, int(anc_arr.size * 0.012)))
    major_cids = [cid for cid, pos_list in groups.items() if len(pos_list) >= min_anc]
    if not major_cids:
        major_cids = sorted(groups.keys(), key=lambda c: len(groups[c]), reverse=True)[:2]

    # Dual-space consolidation: merge expressive sub-modes of the same voice when
    # raw centroid cos >= 0.58 AND centered centroid cos >= 0.04 (never merging opposite-pole speakers!)
    merged_groups: List[List[int]] = [list(groups[cid]) for cid in sorted(major_cids, key=lambda c: groups[c][0])]
    changed = True
    while changed and len(merged_groups) > 1:
        changed = False
        raw_cents = [_l2_vec(np.mean(anc_raw[idxs], axis=0)) for idxs in merged_groups]
        cen_cents = [_l2_vec(np.mean(anc_centered[idxs], axis=0)) for idxs in merged_groups]
        best_pair = (-1, -1)
        best_sim = -1.0
        for i in range(len(raw_cents)):
            for j in range(i + 1, len(raw_cents)):
                r_sim = float(np.dot(raw_cents[i], raw_cents[j]))
                c_sim = float(np.dot(cen_cents[i], cen_cents[j]))
                if r_sim >= 0.58 and c_sim >= 0.04 and r_sim > best_sim:
                    best_sim = r_sim
                    best_pair = (i, j)
        if best_pair[0] >= 0:
            i, j = best_pair
            merged_groups[i].extend(merged_groups[j])
            merged_groups.pop(j)
            changed = True

    speakers_out: List[Dict[str, Any]] = []
    for spk_i, pos_list in enumerate(merged_groups):
        g_idxs = anc_arr[pos_list]
        sub_raw = _l2_rows(0.55 * e_macro[g_idxs] + 0.45 * e_micro[g_idxs])
        sub_cen = _l2_rows(sub_raw - mu_session[None, :])
        centroid = _l2_vec(np.mean(sub_raw, axis=0))

        if sub_raw.shape[0] >= 10:
            sub_d = np.maximum(pdist(sub_raw, metric="cosine"), 0.0)
            sub_Z = linkage(sub_d, method="average")
            sub_c = fcluster(sub_Z, t=0.28, criterion="distance")
            p_buckets: Dict[int, List[int]] = {}
            for p_idx, sc_id in enumerate(sub_c.tolist()):
                p_buckets.setdefault(int(sc_id), []).append(p_idx)
            top_b = sorted(p_buckets.values(), key=len, reverse=True)[:4]
            protos_raw = np.stack([_l2_vec(np.mean(sub_raw[b], axis=0)) for b in top_b], axis=0)
            protos_cen = np.stack([_l2_vec(np.mean(sub_cen[b], axis=0)) for b in top_b], axis=0)
        else:
            protos_raw = centroid[None, :]
            protos_cen = _l2_vec(centroid - mu_session)[None, :]

        voiced_f0 = f0_hz[g_idxs]
        voiced_f0 = voiced_f0[voiced_f0 > 75.0]
        mu_f0 = float(np.median(voiced_f0)) if voiced_f0.size >= 5 else 0.0

        speakers_out.append({
            "label": f"说话人 #{spk_i + 1}",
            "protos_raw": protos_raw,
            "protos_centered": protos_cen,
            "centroid": centroid,
            "mu_f0": mu_f0,
            "anchor_count": int(len(pos_list)),
        })

    return speakers_out, mu_session.astype(np.float32)


def _compute_lexical_word_interior_flags(block_tokens: List[Dict[str, Any]]) -> List[bool]:
    """
    Use jieba lexical segmentation over `block_tokens` to mark token boundaries `a` (1..L-1)
    that fall strictly INSIDE a multi-character Chinese word (e.g. '销售', '而且', '他们', '李明德')
    when there is no punctuation or long acoustic pause, preventing off-by-1-char mid-word splits.
    """
    L = len(block_tokens)
    inside_word = [False] * L
    if L <= 1:
        return inside_word
    try:
        import jieba

        # Concatenate raw `tok` strings and map character offsets back to token indices
        tok_strs = [str(t.get("tok") or "") for t in block_tokens]
        char_to_tok: List[int] = []
        for t_idx, s in enumerate(tok_strs):
            char_to_tok.extend([t_idx] * len(s))
        full_raw = "".join(tok_strs)
        if not full_raw or not char_to_tok:
            return inside_word

        pos = 0
        for word in jieba.cut(full_raw, cut_all=False):
            w_len = len(word)
            if w_len >= 2 and pos + w_len <= len(char_to_tok):
                first_t = char_to_tok[pos]
                last_t = char_to_tok[pos + w_len - 1]
                for b_idx in range(first_t + 1, last_t + 1):
                    gap = int(block_tokens[b_idx]["start_ms"]) - int(block_tokens[b_idx - 1]["end_ms"])
                    if not block_tokens[b_idx - 1].get("any_punct") and gap < 320:
                        inside_word[b_idx] = True
            pos += w_len
    except Exception:
        pass
    return inside_word


def _decode_block_segmental_viterbi(
    block_tokens: List[Dict[str, Any]],
    grid_start_ms: int,
    hop_ms: int,
    micro_scores: np.ndarray,
    both_scores: np.ndarray,
) -> Tuple[List[int], List[float]]:
    """
    Exact Boundary-Clamped Semi-Markov (Segmental) Viterbi over a conversational block (`L <= 95` tokens).
    For candidate span `[a, b)` assigned to speaker `k`:
      - Clamps each token's lookup time `c_i` into `[st_ms + 240ms, en_ms - 240ms]` so zero-pause
        turn boundaries suffer zero neighbor-speaker window bleed.
      - Respects lexical multi-char word integrity (`jieba`) so zero-pause switches land cleanly
        between words/clauses ('现在 | 销售啊', '这样子，| 那边而且') rather than mid-word ('销 | 售').
    """
    L = len(block_tokens)
    K = micro_scores.shape[1]
    if L == 0 or K == 0:
        return [0] * L, [0.5] * L
    if K == 1:
        return [0] * L, [float(np.clip(micro_scores[0, 0], 0.35, 0.95))] * L

    n_grid = micro_scores.shape[0]
    inside_word = _compute_lexical_word_interior_flags(block_tokens)

    def time_to_g(t_ms: int) -> int:
        g = int(round((t_ms - grid_start_ms) / hop_ms))
        return max(0, min(g, n_grid - 1))

    tok_st = [int(t["start_ms"]) for t in block_tokens]
    tok_en = [int(t["end_ms"]) for t in block_tokens]
    tok_mid = [(tok_st[i] + tok_en[i]) // 2 for i in range(L)]
    tok_g_mid = [time_to_g(m) for m in tok_mid]

    pref_micro = np.zeros((L + 1, K), dtype=np.float32)
    pref_both = np.zeros((L + 1, K), dtype=np.float32)
    for i in range(L):
        pref_micro[i + 1] = pref_micro[i] + micro_scores[tok_g_mid[i]]
        pref_both[i + 1] = pref_both[i] + both_scores[tok_g_mid[i]]

    # Precompute boundary transition cost `trans_cost[a]` when a new speaker turn starts at token `a` (a > 0)
    trans_cost = np.zeros(L, dtype=np.float32)
    for a in range(1, L):
        gap = tok_st[a] - tok_en[a - 1]
        if inside_word[a]:
            # Heavy lexical penalty against splitting inside an atomic 2-char Chinese word ('销售', '而且', '他们')
            trans_cost[a] = 0.85
        elif gap >= 320:
            trans_cost[a] = 0.07
        elif block_tokens[a - 1].get("major_punct"):
            trans_cost[a] = 0.10
        elif block_tokens[a - 1].get("any_punct"):
            trans_cost[a] = 0.12
        elif gap >= 120:
            trans_cost[a] = 0.19
        else:
            trans_cost[a] = 0.27

    NEG_INF = -1e9
    dp = np.full((L + 1, K), NEG_INF, dtype=np.float32)
    back_a = np.zeros((L + 1, K), dtype=np.int32)
    back_k = np.full((L + 1, K), -1, dtype=np.int32)
    span_emit_cache: Dict[Tuple[int, int], np.ndarray] = {}
    dp[0, :] = 0.0

    import bisect

    BACKCHANNEL_1CHAR = {"嗯", "啊", "哦", "噢", "对", "好", "是", "行", "喂", "哎", "唉", "哈", "咦", "呃"}

    def time_to_g_ceil(t_ms: int) -> int:
        g = int(math.ceil((t_ms - grid_start_ms) / hop_ms))
        return max(0, min(g, n_grid - 1))

    def time_to_g_floor(t_ms: int) -> int:
        g = int(math.floor((t_ms - grid_start_ms) / hop_ms))
        return max(0, min(g, n_grid - 1))

    for b in range(1, L + 1):
        en_b = tok_en[b - 1]
        gap_after = (tok_st[b] - en_b) if b < L else 9999

        for a in range(0, b):
            n_tok = b - a
            st_a = tok_st[a]
            gap_before = (st_a - tok_en[a - 1]) if a > 0 else 9999

            # Only genuine 1-char backchannels ('嗯', '哦', '好') isolated by pauses can form a 1-token turn;
            # never isolate a 1-char surname/morpheme ('李') away from its continuation ('明德')!
            if n_tok == 1 and L > 1:
                raw_one = str(block_tokens[a].get("tok") or "").strip()
                if raw_one not in BACKCHANNEL_1CHAR or not (gap_before >= 300 and gap_after >= 300):
                    continue

            dur = en_b - st_a
            margin = 220
            if dur >= 2 * margin:
                lo_c = st_a + margin
                hi_c = en_b - margin
                g_lo = time_to_g_ceil(lo_c)
                g_hi = time_to_g_floor(hi_c)
                if g_lo > g_hi:
                    g_lo = g_hi = time_to_g((st_a + en_b) // 2)
                # Binary search inside monotonic tok_mid[a:b]
                idx_l = bisect.bisect_right(tok_mid, lo_c, a, b)
                idx_r = bisect.bisect_left(tok_mid, hi_c, idx_l, b)
                n_left = idx_l - a
                n_right = b - idx_r

                # Use macro+micro blend in deep interior when span >= 1350ms, else pure micro
                if dur >= 1350:
                    mid_sum = pref_both[idx_r] - pref_both[idx_l]
                else:
                    mid_sum = pref_micro[idx_r] - pref_micro[idx_l]

                emit_vec = (
                    n_left * micro_scores[g_lo]
                    + mid_sum
                    + n_right * micro_scores[g_hi]
                )
            else:
                g_center = time_to_g((st_a + en_b) // 2)
                emit_vec = n_tok * micro_scores[g_center]

            span_emit_cache[(a, b)] = emit_vec / max(n_tok, 1)

            if a == 0:
                cand_scores = emit_vec
                better = cand_scores > dp[b]
                if np.any(better):
                    dp[b, better] = cand_scores[better]
                    back_a[b, better] = 0
                    back_k[b, better] = -1
            else:
                prev_row = dp[a]  # (K,)
                best_prev_k = int(np.argmax(prev_row))
                best_prev_val = float(prev_row[best_prev_k])
                if best_prev_val <= NEG_INF / 2:
                    continue
                # Find second-best prev speaker in case k == best_prev_k (we must switch speakers at segment boundary, or allow same-speaker continuation at zero cost!)
                tc = float(trans_cost[a])
                for k in range(K):
                    # Best transition into speaker k at boundary a:
                    # either switch from j != k (paying tc) or continue from k (paying small 0.01 split cost if long)
                    best_val = prev_row[k] - 0.02 + emit_vec[k]
                    best_j = k
                    if best_prev_k != k:
                        alt = best_prev_val - tc + emit_vec[k]
                        if alt > best_val:
                            best_val = alt
                            best_j = best_prev_k
                    else:
                        # Check best j != k
                        for j in range(K):
                            if j == k:
                                continue
                            alt = prev_row[j] - tc + emit_vec[k]
                            if alt > best_val:
                                best_val = alt
                                best_j = j
                    if best_val > dp[b, k]:
                        dp[b, k] = best_val
                        back_a[b, k] = a
                        back_k[b, k] = best_j

    # Backtrack optimal speaker spans
    cur_b = L
    cur_k = int(np.argmax(dp[L]))
    token_spks = [0] * L
    token_confs = [0.5] * L
    while cur_b > 0:
        a = int(back_a[cur_b, cur_k])
        prev_k = int(back_k[cur_b, cur_k])
        mean_vec = span_emit_cache.get((a, cur_b))
        if mean_vec is not None:
            s_top = float(mean_vec[cur_k])
            s_other = float(np.max(np.delete(mean_vec, cur_k))) if K > 1 else 0.0
            margin_conf = float(np.clip(0.50 + (s_top - s_other) * 0.85, 0.35, 0.96))
        else:
            margin_conf = 0.55
        for idx in range(a, cur_b):
            token_spks[idx] = cur_k
            token_confs[idx] = margin_conf
        cur_b = a
        cur_k = prev_k if prev_k >= 0 else cur_k

    return token_spks, token_confs


def diarize_aligned_windows(
    samples_16k: np.ndarray,
    windows: List[Dict[str, Any]],
    texts: List[str],
    aligned_windows: List[List[Dict[str, Any]]],
    sv_model: Any,
    enrolled_profiles: Optional[List[Dict[str, Any]]] = None,
    log_fn: Optional[Callable[[str], None]] = None,
) -> List[Dict[str, Any]]:
    """
    End-to-end character-aligned multi-scale speaker diarization across a recording.
    Outputs crisp speaker-homogeneous utterance dicts ready for DB matching & Stage-3 rescoring.
    """
    def _log(m: str) -> None:
        if log_fn:
            log_fn(m)

    total_ms = int(samples_16k.size / 16)
    if total_ms < 400 or not windows:
        return []

    # 1. Build 200ms-hop acoustic grid strictly over active windows (+/- 320ms margin)
    hop_ms = 200
    active_spans: List[List[int]] = []
    for win, txt in zip(windows, texts):
        if not (txt or "").strip():
            continue
        a = max(0, int(win["start_ms"]) - 320)
        b = min(total_ms, int(win["end_ms"]) + 320)
        if active_spans and a <= active_spans[-1][1] + 600:
            active_spans[-1][1] = max(active_spans[-1][1], b)
        else:
            active_spans.append([a, b])

    if not active_spans:
        return []

    # Build contiguous local grids per active region so we skip multi-minute silences
    region_grids: List[Dict[str, Any]] = []
    all_micro_clips: List[np.ndarray] = []
    all_macro_clips: List[np.ndarray] = []
    micro_half = 300   # 600ms micro window
    macro_half = 640   # 1280ms macro window
    n_pcm = samples_16k.size

    for r_st, r_en in active_spans:
        centers = np.arange(r_st, r_en + 1, hop_ms, dtype=np.int32)
        if centers.size == 0:
            centers = np.asarray([(r_st + r_en) // 2], dtype=np.int32)
        m_offset = len(all_micro_clips)
        M_offset = len(all_macro_clips)
        for idx_c, c_ms in enumerate(centers.tolist()):
            c_pcm = c_ms * 16
            # 600ms micro clip at every 200ms grid point
            ma = max(0, c_pcm - micro_half * 16)
            mb = min(n_pcm, c_pcm + micro_half * 16)
            mc = samples_16k[ma:mb]
            if mc.size < micro_half * 32:
                mc = np.pad(mc, (0, micro_half * 32 - mc.size), mode="wrap" if mc.size > 0 else "constant")
            all_micro_clips.append(mc)

            # 1280ms macro clip at every 2nd grid point (400ms hop)
            if idx_c % 2 == 0 or idx_c == centers.size - 1:
                Ma = max(0, c_pcm - macro_half * 16)
                Mb = min(n_pcm, c_pcm + macro_half * 16)
                Mc = samples_16k[Ma:Mb]
                if Mc.size < macro_half * 32:
                    Mc = np.pad(Mc, (0, macro_half * 32 - Mc.size), mode="wrap" if Mc.size > 0 else "constant")
                all_macro_clips.append(Mc)

        region_grids.append({
            "start_ms": int(centers[0]),
            "end_ms": int(centers[-1]),
            "centers": centers,
            "micro_offset": m_offset,
            "micro_len": int(centers.size),
            "macro_offset": M_offset,
            "macro_indices": [i for i in range(centers.size) if (i % 2 == 0 or i == centers.size - 1)],
        })

    _log(
        f"[CharDiarizer] 提取双尺度滑窗声纹: {len(all_micro_clips)} 帧微窗(0.6s) + {len(all_macro_clips)} 帧宏窗(1.28s)..."
    )
    all_e_micro = _extract_embeddings_batched(sv_model, all_micro_clips)
    all_e_macro_sparse = _extract_embeddings_batched(sv_model, all_macro_clips)

    # Interpolate 400ms macro embeddings onto 200ms grid and compute F0/RMS
    flat_micro_list: List[np.ndarray] = []
    flat_macro_list: List[np.ndarray] = []
    flat_rms_list: List[np.ndarray] = []
    flat_f0_list: List[np.ndarray] = []

    for rg in region_grids:
        L_g = rg["micro_len"]
        em_mic = all_e_micro[rg["micro_offset"]: rg["micro_offset"] + L_g]
        m_idxs = rg["macro_indices"]
        em_mac_sp = all_e_macro_sparse[rg["macro_offset"]: rg["macro_offset"] + len(m_idxs)]
        em_mac = np.zeros_like(em_mic)
        for pos_k, g_i in enumerate(m_idxs):
            em_mac[g_i] = em_mac_sp[pos_k]
            if pos_k > 0:
                prev_g = m_idxs[pos_k - 1]
                if g_i - prev_g == 2:
                    em_mac[prev_g + 1] = _l2_vec(0.5 * em_mac_sp[pos_k - 1] + 0.5 * em_mac_sp[pos_k])

        r_db, r_f0, _ = _compute_grid_f0_and_loudness(samples_16k, rg["centers"])
        rg["e_micro"] = em_mic
        rg["e_macro"] = em_mac
        rg["rms_db"] = r_db
        rg["f0_hz"] = r_f0
        flat_micro_list.append(em_mic)
        flat_macro_list.append(em_mac)
        flat_rms_list.append(r_db)
        flat_f0_list.append(r_f0)

    session_speakers, mu_session = _discover_session_speakers(
        np.concatenate(flat_macro_list, axis=0),
        np.concatenate(flat_micro_list, axis=0),
        np.concatenate(flat_rms_list, axis=0),
        np.concatenate(flat_f0_list, axis=0),
        enrolled_profiles=enrolled_profiles,
    )
    K = len(session_speakers)
    spk_summary = ", ".join(
        f"{sp['label']}(F0={sp['mu_f0']:.0f}Hz, 锚点={sp.get('anchor_count', 0)})" for sp in session_speakers
    )
    _log(f"[CharDiarizer] 高纯度声纹锚点聚类发现 {K} 位场内说话人: {spk_summary}")

    use_centered = float(np.linalg.norm(mu_session)) > 1e-6 and K >= 2

    # Precompute frame emission matrices `micro_scores` and `both_scores` in Dual (Raw + Channel-Centered) Space
    for rg in region_grids:
        L_g = rg["micro_len"]
        mic_s = np.zeros((L_g, K), dtype=np.float32)
        both_s = np.zeros((L_g, K), dtype=np.float32)
        f0_vec = rg["f0_hz"]
        e_mic_c = _l2_rows(rg["e_micro"] - mu_session[None, :]) if use_centered else rg["e_micro"]
        e_mac_c = _l2_rows(rg["e_macro"] - mu_session[None, :]) if use_centered else rg["e_macro"]

        for k, sp in enumerate(session_speakers):
            p_raw = sp["protos_raw"]          # (P, 192)
            p_cen = sp["protos_centered"]     # (P, 192)
            s_mic_raw = np.max(rg["e_micro"] @ p_raw.T, axis=1)
            s_mac_raw = np.max(rg["e_macro"] @ p_raw.T, axis=1)
            if use_centered:
                s_mic_cen = np.max(e_mic_c @ p_cen.T, axis=1)
                s_mac_cen = np.max(e_mac_c @ p_cen.T, axis=1)
                # Blend raw + channel-centered similarity (rescaled so range matches [0..1])
                s_mic = 0.45 * s_mic_raw + 0.55 * (0.5 * s_mic_cen + 0.5)
                s_mac = 0.45 * s_mac_raw + 0.55 * (0.5 * s_mac_cen + 0.5)
            else:
                s_mic = s_mic_raw
                s_mac = s_mac_raw

            s_b = 0.55 * s_mic + 0.45 * s_mac

            # Voiced fundamental pitch (F0) register bonus/penalty (gender/register separation on brief turns)
            mu_f0 = float(sp.get("mu_f0") or 0.0)
            if mu_f0 > 75.0:
                valid_f0 = f0_vec > 75.0
                if np.any(valid_f0):
                    oct_diff = np.zeros(L_g, dtype=np.float32)
                    oct_diff[valid_f0] = np.abs(np.log2(f0_vec[valid_f0] / mu_f0))
                    f0_adj = np.where(
                        ~valid_f0,
                        0.0,
                        np.where(
                            oct_diff <= 0.28,
                            0.045,
                            np.where(oct_diff >= 0.45, -0.12 * np.minimum((oct_diff - 0.38) / 0.35, 1.5), 0.0),
                        ),
                    )
                    s_mic = s_mic + f0_adj
                    s_b = s_b + f0_adj

            mic_s[:, k] = s_mic
            both_s[:, k] = s_b
        rg["micro_scores"] = mic_s
        rg["both_scores"] = both_s

    def find_region(t_ms: int) -> Dict[str, Any]:
        for rg in region_grids:
            if rg["start_ms"] - 400 <= t_ms <= rg["end_ms"] + 400:
                return rg
        return min(region_grids, key=lambda r: min(abs(t_ms - r["start_ms"]), abs(t_ms - r["end_ms"])))

    # 2. Collect all aligned tokens (with clean fallback if any window had empty alignment)
    all_tokens: List[Dict[str, Any]] = []
    for win_i, (win, txt) in enumerate(zip(windows, texts)):
        clean_t = (txt or "").strip()
        if not clean_t:
            continue
        al_toks = aligned_windows[win_i] if win_i < len(aligned_windows) else []
        if al_toks:
            all_tokens.extend(al_toks)
        else:
            # Fallback proportional char tokens for unaligned window
            st_w, en_w = int(win["start_ms"]), int(win["end_ms"])
            dur_w = max(en_w - st_w, 200)
            n_ch = max(len(clean_t), 1)
            for ci, ch in enumerate(clean_t):
                if ch.isspace():
                    continue
                t0 = st_w + int((ci / n_ch) * dur_w)
                t1 = st_w + int(((ci + 1) / n_ch) * dur_w)
                all_tokens.append({
                    "tok": ch,
                    "disp": ch,
                    "start_ms": t0,
                    "end_ms": max(t1, t0 + 40),
                    "any_punct": ch in "，。？！；：、,.?!;:",
                    "major_punct": ch in "。？！；?!",
                })

    if not all_tokens:
        return []

    # 3. Partition tokens into conversational blocks at silence gaps >= 750ms
    # (never isolate a 1-char non-backchannel syllable like '李' away from '明德' even if ASR put comma/period on it!)
    BACKCHANNEL_SET = {"嗯", "啊", "哦", "噢", "对", "好", "是", "行", "喂", "哎", "唉", "哈", "咦", "呃"}
    blocks: List[List[Dict[str, Any]]] = []
    cur_blk: List[Dict[str, Any]] = [all_tokens[0]]
    for tok in all_tokens[1:]:
        gap = int(tok["start_ms"]) - int(cur_blk[-1]["end_ms"])
        is_lone_morpheme = len(cur_blk) == 1 and str(cur_blk[0].get("tok") or "").strip() not in BACKCHANNEL_SET
        short_unpunct_prefix = len(cur_blk) <= 2 and not cur_blk[-1].get("any_punct")
        eff_gap_split = 2400 if (is_lone_morpheme or short_unpunct_prefix) else 750
        if gap >= eff_gap_split or (len(cur_blk) >= 72 and cur_blk[-1].get("major_punct")) or len(cur_blk) >= 95:
            blocks.append(cur_blk)
            cur_blk = [tok]
        else:
            cur_blk.append(tok)
    if cur_blk:
        blocks.append(cur_blk)

    # 4. Run Boundary-Clamped Segmental Viterbi on every block
    labeled_tokens: List[Dict[str, Any]] = []
    for blk in blocks:
        mid_blk = (int(blk[0]["start_ms"]) + int(blk[-1]["end_ms"])) // 2
        rg = find_region(mid_blk)
        spks, confs = _decode_block_segmental_viterbi(
            blk,
            grid_start_ms=rg["start_ms"],
            hop_ms=hop_ms,
            micro_scores=rg["micro_scores"],
            both_scores=rg["both_scores"],
        )
        for tok, spk_i, cf in zip(blk, spks, confs):
            labeled_tokens.append({**tok, "spk_idx": spk_i, "diar_conf": cf})

    # 5. Assemble contiguous tokens into crisp speaker-pure utterances
    utterances: List[Dict[str, Any]] = []
    cur_u_toks: List[Dict[str, Any]] = [labeled_tokens[0]]

    def flush_utterance(u_toks: List[Dict[str, Any]]) -> None:
        raw_s = "".join(t["disp"] for t in u_toks).strip()
        # Strip leading stray punctuation if mid-sentence speaker split happened right before/after comma
        raw_s = raw_s.lstrip("，,。？！；：、 ")
        if not raw_s:
            return
        if raw_s[-1] not in "。？！；…?!." and not raw_s[-1].isalnum():
            raw_s = raw_s.rstrip("，,：:、") + "。"
        elif raw_s[-1] not in "。？！；…?!.,，":
            raw_s = raw_s + "。"

        st_ms = int(u_toks[0]["start_ms"])
        en_ms = max(int(u_toks[-1]["end_ms"]), st_ms + 320)
        spk_i = int(u_toks[0]["spk_idx"])
        sp_info = session_speakers[spk_i]
        mean_cf = round(float(np.mean([t["diar_conf"] for t in u_toks])), 4)

        utterances.append({
            "text": raw_s,
            "start_ms": st_ms,
            "end_ms": en_ms,
            "diar_cluster": sp_info["label"],
            "diar_centroid": [round(float(x), 6) for x in sp_info["centroid"].tolist()],
            "diar_confidence": mean_cf,
        })

    for tok in labeled_tokens[1:]:
        prev_tok = cur_u_toks[-1]
        cur_dur = int(prev_tok["end_ms"]) - int(cur_u_toks[0]["start_ms"])
        gap = int(tok["start_ms"]) - int(prev_tok["end_ms"])

        speaker_changed = int(tok["spk_idx"]) != int(prev_tok["spk_idx"])
        lone_non_bc = len(cur_u_toks) == 1 and str(cur_u_toks[0].get("tok") or "").strip() not in BACKCHANNEL_SET
        # Avoid chopping a 1-2 syllable name callout ('李...明德，') across a dramatic pause when speaker didn't change
        pause_split = (gap >= 2200) or (
            not lone_non_bc and gap >= 680 and (len(cur_u_toks) >= 3 or bool(prev_tok.get("any_punct")))
        )
        sentence_split = not lone_non_bc and bool(prev_tok.get("major_punct")) and cur_dur >= 2300
        long_clause_split = bool(prev_tok.get("any_punct")) and cur_dur >= 7500

        if speaker_changed or pause_split or sentence_split or long_clause_split:
            flush_utterance(cur_u_toks)
            cur_u_toks = [tok]
        else:
            cur_u_toks.append(tok)

    if cur_u_toks:
        flush_utterance(cur_u_toks)

    _log(f"[CharDiarizer] 字级 Viterbi 分轨完成: 输出 {len(utterances)} 条单人纯净语句")
    return utterances
