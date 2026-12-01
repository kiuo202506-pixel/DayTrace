# -*- coding: utf-8 -*-
"""
192-dim High-Precision Voiceprint Engine (ERes2NetV2-Large & CAM++ compatible):
  - Sample Purity Gating & Outlier Rejection (prevents noisy/mixed samples from poisoning centroids)
  - Multi-Prototype Acoustic Bank (up to 4 sub-centroids per speaker for near-field / reverb / whisper)
  - Cohort AS-Norm (Adaptive Score Normalization) for separating similar-pitch voices
  - Collar Near-Field Proximity Physics (loudness + 90-280Hz chest proximity + direct-wave crest factor)
  - Character-Level Diarizer Cluster Fusion + Anti-Bleed Sandwich Continuity Protection
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .db import Database, now_iso


def l2_normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm < 1e-8:
        return vec
    return vec / norm


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    if a.size == 0 or b.size == 0 or a.shape != b.shape:
        return 0.0
    return float(np.dot(l2_normalize(a), l2_normalize(b)))


def _build_multi_prototypes(
    vecs: List[np.ndarray],
    weights: List[float],
    max_prototypes: int = 4,
    dist_cutoff: float = 0.26,
) -> List[List[float]]:
    """Cluster a speaker's clean historical voice samples into up to K acoustic prototypes."""
    if not vecs:
        return []
    if len(vecs) == 1:
        return [[round(float(x), 6) for x in vecs[0].tolist()]]

    mat = np.stack(vecs, axis=0)
    w_arr = np.asarray(weights, dtype=np.float32)
    try:
        from scipy.cluster.hierarchy import fcluster, linkage
        from scipy.spatial.distance import pdist

        dists = np.maximum(pdist(mat, metric="cosine"), 0.0)
        Z = linkage(dists, method="average")
        cids = fcluster(Z, t=dist_cutoff, criterion="distance")

        groups: Dict[int, Tuple[np.ndarray, float]] = {}
        for idx, cid in enumerate(cids):
            c_int = int(cid)
            wv = mat[idx] * float(w_arr[idx])
            if c_int not in groups:
                groups[c_int] = (wv, float(w_arr[idx]))
            else:
                pv, pw = groups[c_int]
                groups[c_int] = (pv + wv, pw + float(w_arr[idx]))

        ranked = sorted(groups.values(), key=lambda item: item[1], reverse=True)[:max_prototypes]
        protos = []
        for sum_v, sum_w in ranked:
            p_vec = l2_normalize(sum_v / max(sum_w, 1e-6))
            protos.append([round(float(x), 6) for x in p_vec.tolist()])
        return protos
    except Exception:
        avg_v = l2_normalize(np.sum(mat * w_arr[:, None], axis=0) / max(float(np.sum(w_arr)), 1e-6))
        return [[round(float(x), 6) for x in avg_v.tolist()]]


def recompute_speaker_centroid(db: Database, speaker_id: str) -> List[float]:
    """
    Compute global centroid AND up to 4 multi-condition prototypes per speaker with Sample Purity Gating:
      - Filters out ultra-quiet (< -40 dBFS) or ultra-short (< 600ms) correction clips.
      - When >= 5 samples exist, computes pairwise cosine consistency and rejects outlier samples
        whose median similarity to the speaker's core bank is < 0.28 (e.g. mixed/crosstalk clips).
      - Caps stored auto/correction samples at 140 cleanest clips so matching stays fast and drift-free.
    """
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, embedding_json, duration_ms, rms_db, sv_model, source_label "
            "FROM voice_samples WHERE speaker_id = ? ORDER BY id DESC",
            (speaker_id,),
        ).fetchall()
        if not rows:
            conn.execute(
                "UPDATE speakers SET sample_count = 0, centroid_json = '[]', prototypes_json = '[]', updated_at = ? WHERE id = ?",
                (now_iso(), speaker_id),
            )
            return []

        has_eres = any((r["sv_model"] or "") == "eres2netv2" for r in rows)
        active_sv = "eres2netv2" if has_eres else (rows[0]["sv_model"] or "campplus")
        filtered_rows = [r for r in rows if (r["sv_model"] or "campplus") == active_sv]

        cand_ids: List[int] = []
        cand_vecs: List[np.ndarray] = []
        cand_weights: List[float] = []
        cand_labels: List[str] = []

        for r in filtered_rows:
            is_upload = (r["source_label"] or "") == "enroll_upload"
            dur_ms = int(r["duration_ms"] or 1500)
            rms_db = float(r["rms_db"] if r["rms_db"] is not None else -25.0)
            if not is_upload and (dur_ms < 600 or rms_db < -40.0):
                continue
            arr = np.asarray(json.loads(r["embedding_json"] or "[]"), dtype=np.float32)
            if arr.size == 0:
                continue
            arr = l2_normalize(arr)
            dur_s = max(dur_ms / 1000.0, 0.75)
            w = min(max(math.sqrt(dur_s), 0.9), 3.2) * (1.35 if is_upload else 1.0)
            cand_ids.append(int(r["id"]))
            cand_vecs.append(arr)
            cand_weights.append(w)
            cand_labels.append(r["source_label"] or "manual")

        valid_vecs: List[np.ndarray] = []
        valid_weights: List[float] = []
        kept_ids: List[int] = []

        if len(cand_vecs) >= 5:
            mat = np.stack(cand_vecs, axis=0)
            sim_mat = mat @ mat.T
            med_sims = np.median(sim_mat, axis=1)
            peak_med = float(np.max(med_sims))
            purity_floor = max(0.26, min(0.34, peak_med - 0.28))
            ranked_indices = sorted(
                range(len(cand_vecs)),
                key=lambda i: (1 if cand_labels[i] == "enroll_upload" else 0, float(med_sims[i])),
                reverse=True,
            )
            for i in ranked_indices:
                if cand_labels[i] != "enroll_upload" and float(med_sims[i]) < purity_floor:
                    continue
                valid_vecs.append(cand_vecs[i])
                # Weight cleaner core samples higher
                purity_mult = min(max(float(med_sims[i]) / max(peak_med, 0.35), 0.65), 1.25)
                valid_weights.append(cand_weights[i] * purity_mult)
                kept_ids.append(cand_ids[i])
                if len(valid_vecs) >= 140:
                    break

            # Fallback if all samples were unusually diverse
            if not valid_vecs:
                valid_vecs = cand_vecs[:80]
                valid_weights = cand_weights[:80]
                kept_ids = cand_ids[:80]
        else:
            valid_vecs = cand_vecs
            valid_weights = cand_weights
            kept_ids = cand_ids

        # Prune surplus >140 auto/correction samples from DB to keep storage lean
        if len(filtered_rows) > 150 and kept_ids:
            keep_set = set(kept_ids)
            stale_ids = [
                int(r["id"])
                for r in filtered_rows
                if int(r["id"]) not in keep_set and (r["source_label"] or "") != "enroll_upload"
            ]
            if stale_ids:
                ph = ",".join("?" for _ in stale_ids)
                conn.execute(f"DELETE FROM voice_samples WHERE id IN ({ph})", stale_ids)

        if not valid_vecs:
            centroid_list: List[float] = []
            protos_list: List[List[float]] = []
        else:
            w_arr = np.asarray(valid_weights, dtype=np.float32)
            mat_clean = np.stack(valid_vecs, axis=0)
            centroid = l2_normalize(np.sum(mat_clean * w_arr[:, None], axis=0) / float(np.sum(w_arr)))
            centroid_list = [round(float(x), 6) for x in centroid.tolist()]
            protos_list = _build_multi_prototypes(valid_vecs, valid_weights, max_prototypes=4)

        conn.execute(
            "UPDATE speakers SET sample_count = ?, centroid_json = ?, prototypes_json = ?, sv_model = ?, updated_at = ? WHERE id = ?",
            (
                len(valid_vecs),
                json.dumps(centroid_list),
                json.dumps(protos_list),
                active_sv,
                now_iso(),
                speaker_id,
            ),
        )
        return centroid_list


def score_embedding_against_profiles(
    emb: np.ndarray,
    rms_db: float,
    profiles: List[Dict[str, Any]],
    vp_cfg: Dict[str, Any],
    session_p85_rms: float = -18.0,
    nearfield: Optional[Dict[str, float]] = None,
) -> Tuple[Optional[Dict[str, Any]], float, str]:
    """
    Score utterance against speaker bank using:
      1. Multi-Prototype Max-Match + Global Centroid Blend (0.78 / 0.22)
      2. Negative Repulsion Penalty
      3. Cohort AS-Norm margin calibration
      4. Collar Near-Field Proximity Physics (RMS + 90-280Hz chest proximity + direct-wave crest)
    """
    if emb.size == 0 or not profiles:
        return None, 0.0, "unknown"

    emb_n = l2_normalize(emb)
    neg_weight = float(vp_cfg.get("negative_penalty_weight", 0.24))
    wearer_boost = float(vp_cfg.get("wearer_loudness_boost", 0.05))
    wearer_min_db = float(vp_cfg.get("wearer_min_rms_db", -24.0))
    auto_th = float(vp_cfg.get("auto_match_threshold", 0.50))
    suggest_th = float(vp_cfg.get("suggest_threshold", 0.35))

    low_ratio = float((nearfield or {}).get("low_band_ratio") or 0.0)
    crest_db = float((nearfield or {}).get("crest_db") or 0.0)

    scored_candidates: List[Tuple[Dict[str, Any], float]] = []

    for prof in profiles:
        c_list = prof.get("centroid") or []
        p_lists = prof.get("prototypes") or ([] if not c_list else [c_list])
        if not c_list and not p_lists:
            continue

        c_sim = 0.0
        if len(c_list) == emb_n.size:
            c_sim = float(np.dot(emb_n, l2_normalize(np.asarray(c_list, dtype=np.float32))))

        proto_sims = [
            float(np.dot(emb_n, l2_normalize(np.asarray(pv, dtype=np.float32))))
            for pv in p_lists
            if len(pv) == emb_n.size
        ]
        max_p_sim = max(proto_sims) if proto_sims else c_sim
        sim = 0.78 * max_p_sim + 0.22 * (c_sim if c_list else max_p_sim)

        # Negative sample repulsion
        negs = prof.get("negatives") or []
        if negs:
            max_neg_sim = max(
                (
                    float(np.dot(emb_n, l2_normalize(np.asarray(nv, dtype=np.float32))))
                    for nv in negs
                    if len(nv) == emb_n.size
                ),
                default=0.0,
            )
            if max_neg_sim > 0.50:
                sim -= neg_weight * (max_neg_sim - 0.50)

        # Collar microphone near-field vs far-field physics (Insta360 Mic Pro / lapel clip)
        if prof.get("is_wearer"):
            near_ref = max(wearer_min_db, session_p85_rms - 3.5)
            has_prox = (low_ratio == 0.0 and crest_db == 0.0) or (low_ratio >= 0.18 or crest_db >= 10.5)
            if rms_db >= near_ref and has_prox and sim >= suggest_th - 0.04:
                sim += wearer_boost + (0.015 if low_ratio >= 0.28 and crest_db >= 11.5 else 0.0)
            elif rms_db <= session_p85_rms - 11.5:
                sim -= 0.06

        scored_candidates.append((prof, sim))

    if not scored_candidates:
        return None, 0.0, "unknown"

    scored_candidates.sort(key=lambda x: x[1], reverse=True)
    best_prof, best_score = scored_candidates[0]

    # Cohort AS-Norm margin adjustment when >= 3 enrolled profiles exist
    if len(scored_candidates) >= 3:
        cohort = np.asarray([s for _, s in scored_candidates[1:]], dtype=np.float32)
        c_mean = float(np.mean(cohort))
        c_std = max(float(np.std(cohort)), 0.06)
        z_score = (best_score - c_mean) / c_std
        best_score += float(np.clip((z_score - 1.8) * 0.025, -0.03, 0.045))

    # Margin penalty when #1 and #2 profiles are nearly tied (< 0.05 apart)
    if len(scored_candidates) >= 2:
        runner_up_score = scored_candidates[1][1]
        if (best_score - runner_up_score) < 0.045 and best_score < auto_th + 0.08:
            best_score = min(best_score, auto_th - 0.01)

    if best_score >= auto_th:
        return best_prof, round(best_score, 4), "auto"
    if best_score >= suggest_th:
        return best_prof, round(best_score, 4), "suggest"
    return best_prof, round(max(best_score, 0.0), 4), "unknown"


def cluster_unknown_embeddings(
    embeddings: List[Optional[np.ndarray]],
    durations_ms: Optional[List[int]] = None,
    threshold: float = 0.45,
) -> List[str]:
    """Two-Stage Anchor Diarization Clustering fallback when ForcedAligner char_diarizer wasn't used."""
    valid_indices = [i for i, e in enumerate(embeddings) if e is not None and e.size > 0]
    if not valid_indices:
        return ["未分轨" for _ in embeddings]
    if len(valid_indices) == 1:
        out = ["未分轨" for _ in embeddings]
        out[valid_indices[0]] = "说话人 #1"
        return out

    mat = np.stack([l2_normalize(embeddings[i]) for i in valid_indices], axis=0)
    durs = [
        max((durations_ms[i] if durations_ms and i < len(durations_ms) else 1500), 350)
        for i in valid_indices
    ]

    try:
        from scipy.cluster.hierarchy import fcluster, linkage
        from scipy.spatial.distance import pdist

        anchor_pos = [p for p, d in enumerate(durs) if d >= 1150]
        if len(anchor_pos) < 3:
            anchor_pos = list(range(len(valid_indices)))

        anchor_mat = mat[anchor_pos]
        dists = np.maximum(pdist(anchor_mat, metric="cosine"), 0.0)
        Z = linkage(dists, method="average")
        eff_thr = min(threshold, 0.36)
        anchor_cids = [int(c) for c in fcluster(Z, t=max(1.0 - eff_thr, 0.12), criterion="distance")]

        cluster_vecs: Dict[int, Tuple[np.ndarray, float, int]] = {}
        for sub_i, cid in enumerate(anchor_cids):
            pos = anchor_pos[sub_i]
            w = float(durs[pos]) / 1000.0
            if cid not in cluster_vecs:
                cluster_vecs[cid] = (mat[pos] * w, w, 1)
            else:
                sv, sw, cnt = cluster_vecs[cid]
                cluster_vecs[cid] = (sv + mat[pos] * w, sw + w, cnt + 1)

        major_centroids = {
            cid: l2_normalize(sv / max(sw, 1e-6))
            for cid, (sv, sw, cnt) in cluster_vecs.items()
            if cnt >= 3 or sw >= 5.0
        }
        if not major_centroids:
            major_centroids = {
                cid: l2_normalize(sv / max(sw, 1e-6))
                for cid, (sv, sw, _) in cluster_vecs.items()
            }

        assigned_cids: List[int] = []
        next_extra_cid = max(cluster_vecs.keys(), default=0) + 1
        for pos in range(len(valid_indices)):
            best_cid, best_sim = -1, -1.0
            for m_cid, m_vec in major_centroids.items():
                sim = float(np.dot(mat[pos], m_vec))
                if sim > best_sim:
                    best_sim, best_cid = sim, m_cid
            if best_cid > 0 and (best_sim >= 0.18 or durs[pos] < 2400):
                assigned_cids.append(best_cid)
            else:
                assigned_cids.append(next_extra_cid)
                major_centroids[next_extra_cid] = mat[pos]
                next_extra_cid += 1

        remap: Dict[int, int] = {}
        ordered_labels: Dict[int, str] = {}
        for idx_pos, cid_int in zip(valid_indices, assigned_cids):
            if cid_int not in remap:
                remap[cid_int] = len(remap) + 1
            ordered_labels[idx_pos] = f"说话人 #{remap[cid_int]}"
        return [ordered_labels.get(i, "未分轨") for i in range(len(embeddings))]
    except Exception:
        clusters: List[Tuple[np.ndarray, int]] = []
        labels: List[str] = []
        for emb in embeddings:
            if emb is None or emb.size == 0:
                labels.append("未分轨")
                continue
            emb_n = l2_normalize(emb)
            best_idx, best_sim = -1, -1.0
            for idx, (c_sum, cnt) in enumerate(clusters):
                sim = float(np.dot(emb_n, l2_normalize(c_sum / max(cnt, 1))))
                if sim > best_sim:
                    best_sim, best_idx = sim, idx
            if best_idx >= 0 and best_sim >= threshold:
                c_sum, cnt = clusters[best_idx]
                clusters[best_idx] = (c_sum + emb_n, cnt + 1)
                labels.append(f"说话人 #{best_idx + 1}")
            else:
                clusters.append((emb_n.copy(), 1))
                labels.append(f"说话人 #{len(clusters)}")
        return labels


def assign_session_speakers(
    raw_segments: List[Dict[str, Any]],
    db: Database,
    vp_cfg: Dict[str, Any],
    classroom_mode: bool = False,
) -> List[Dict[str, Any]]:
    """
    Match segment embeddings + CharDiarizer session clusters against multi-prototype voiceprint bank,
    preserving rapid-turn boundaries without overwriting opposite-speaker backchannels.
    """
    if not raw_segments:
        return raw_segments

    session_sv = next((s.get("sv_model") for s in raw_segments if s.get("sv_model")), None) or "eres2netv2"
    profiles = db.get_speaker_profiles_with_vectors(sv_model=session_sv)
    wearer_prof = next((p for p in profiles if p.get("is_wearer")), None)

    rms_vals = [float(s.get("rms_db", -28.0)) for s in raw_segments]
    session_p85_rms = float(np.percentile(rms_vals, 85)) if rms_vals else -18.0
    low_ratios = [
        float((s.get("nearfield") or {}).get("low_band_ratio") or 0.0)
        for s in raw_segments
        if (int(s.get("end_ms", 0)) - int(s.get("start_ms", 0))) >= 1200
        and float((s.get("nearfield") or {}).get("low_band_ratio") or 0.0) > 0.0
    ]
    session_med_low_ratio = float(np.median(low_ratios)) if len(low_ratios) >= 5 else 0.0

    if classroom_mode:
        for seg in raw_segments:
            emb_arr = np.asarray(seg.get("embedding") or [], dtype=np.float32)
            rms_db = float(seg.get("rms_db", -30.0))
            prof, sc, state = score_embedding_against_profiles(
                emb_arr, rms_db, profiles, vp_cfg, session_p85_rms=session_p85_rms, nearfield=seg.get("nearfield")
            )
            if prof and prof.get("is_wearer") and state == "auto":
                seg["speaker_id"] = prof["id"]
                seg["speaker_name"] = prof["name"]
                seg["cluster_label"] = prof["name"]
                seg["confidence"] = sc
                seg["match_state"] = "auto"
            else:
                seg["speaker_id"] = None
                seg["speaker_name"] = "授课讲师"
                seg["cluster_label"] = "授课讲师"
                seg["confidence"] = 0.9
                seg["match_state"] = "classroom"
        return raw_segments

    emb_list = [
        np.asarray(s.get("embedding"), dtype=np.float32) if s.get("embedding") else None
        for s in raw_segments
    ]
    durs_ms = [max(int(s.get("end_ms", 1000)) - int(s.get("start_ms", 0)), 300) for s in raw_segments]

    has_char_diar = any(bool(s.get("diar_cluster")) for s in raw_segments)
    if has_char_diar:
        cluster_labels = [s.get("diar_cluster") or "说话人 #1" for s in raw_segments]
    else:
        default_cl_thr = 0.44 if session_sv == "eres2netv2" else 0.48
        cluster_labels = cluster_unknown_embeddings(
            emb_list,
            durations_ms=durs_ms,
            threshold=float(vp_cfg.get("cluster_threshold", default_cl_thr)),
        )

    # Pooled cluster centroids weighted by duration (emphasizing clean >=1.1s utterances)
    cluster_accum: Dict[str, Tuple[np.ndarray, float, float]] = {}
    cluster_counts: Dict[str, int] = {}
    for seg, cl_label, emb_arr, d_ms in zip(raw_segments, cluster_labels, emb_list, durs_ms):
        cluster_counts[cl_label] = cluster_counts.get(cl_label, 0) + 1
        if emb_arr is None or emb_arr.size == 0 or cl_label == "未分轨":
            continue
        dur_w = (d_ms / 1000.0) * (1.5 if d_ms >= 1200 else 0.35)
        emb_n = l2_normalize(emb_arr) * dur_w
        rms = float(seg.get("rms_db", -30.0)) * dur_w
        if cl_label not in cluster_accum:
            cluster_accum[cl_label] = (emb_n, rms, dur_w)
        else:
            prev_v, prev_rms, prev_w = cluster_accum[cl_label]
            cluster_accum[cl_label] = (prev_v + emb_n, prev_rms + rms, prev_w + dur_w)

    cluster_pooled_vecs: Dict[str, np.ndarray] = {}
    cluster_matches: Dict[str, Tuple[Optional[Dict[str, Any]], float, str]] = {}
    for cl_label, (sum_v, sum_rms, sum_w) in cluster_accum.items():
        pooled_vec = l2_normalize(sum_v / max(sum_w, 1e-6))
        cluster_pooled_vecs[cl_label] = pooled_vec
        mean_rms = sum_rms / max(sum_w, 1e-6)
        cluster_matches[cl_label] = score_embedding_against_profiles(
            pooled_vec, mean_rms, profiles, vp_cfg, session_p85_rms=session_p85_rms
        )

    auto_th = float(vp_cfg.get("auto_match_threshold", 0.50))
    suggest_th = float(vp_cfg.get("suggest_threshold", 0.35))

    for seg, cl_label, emb_arr, d_ms in zip(raw_segments, cluster_labels, emb_list, durs_ms):
        seg["cluster_label"] = cl_label
        rms_db = float(seg.get("rms_db", -30.0))
        nf = seg.get("nearfield") or {}
        seg_low_ratio = float(nf.get("low_band_ratio") or 0.0)

        if emb_arr is None or emb_arr.size == 0:
            seg["speaker_id"] = None
            seg["speaker_name"] = cl_label
            seg["confidence"] = float(seg.get("diar_confidence") or 0.0)
            seg["match_state"] = "unknown"
            continue

        raw_prof, raw_sc, raw_state = score_embedding_against_profiles(
            emb_arr, rms_db, profiles, vp_cfg, session_p85_rms=session_p85_rms, nearfield=nf
        )

        # Physical Speakerphone / Media Playback Gate:
        # Mobile loudspeakers cut off <300Hz (low_band_ratio < 0.062 vs live human voice 0.16..0.55).
        # Only isolate when the clip does NOT strongly match an enrolled human speaker (raw_sc < auto_th + 0.08),
        # protecting high-pitched live female speech while cleanly isolating bandlimited phone calls!
        if (
            session_med_low_ratio >= 0.13
            and d_ms >= 1600
            and 0.0 < seg_low_ratio < 0.062
            and raw_sc < (auto_th + 0.08)
        ):
            seg["speaker_id"] = None
            seg["speaker_name"] = "外放/来电"
            seg["cluster_label"] = "外放/来电"
            seg["confidence"] = 0.82
            seg["match_state"] = "unknown"
            seg["suggested_speaker_id"] = ""
            seg["suggested_speaker_name"] = ""
            continue

        # For brief rapid-turn utterances (<1350ms, e.g. '销售啊', '李明德'), fuse utterance embedding with
        # its Viterbi-assigned session speaker prototype so sub-second turns inherit clean speaker identity
        pooled_v = cluster_pooled_vecs.get(cl_label)
        prof, sc, state = raw_prof, raw_sc, raw_state

        if pooled_v is not None and d_ms < 1350:
            agree = cosine_sim(emb_arr, pooled_v)
            if (has_char_diar and agree >= 0.08) or agree >= 0.18:
                blend_w = 0.52 if d_ms < 850 else 0.36
                query_emb = l2_normalize((1.0 - blend_w) * l2_normalize(emb_arr) + blend_w * pooled_v)
                prof, sc, state = score_embedding_against_profiles(
                    query_emb, rms_db, profiles, vp_cfg, session_p85_rms=session_p85_rms, nearfield=nf
                )

        cl_prof, cl_sc, cl_state = cluster_matches.get(cl_label, (None, 0.0, "unknown"))

        # Allow cluster-level profile match ONLY for short (<1800ms) segments or medium segments that genuinely
        # match the enrolled profile themselves (raw_sc >= suggest_th + 0.06), never forcing >=2s stranger calls onto known speakers!
        if cl_prof and pooled_v is not None:
            agree_cl = cosine_sim(emb_arr, pooled_v)
            if has_char_diar and d_ms < 1100 and agree_cl >= 0.08 and cl_sc > sc:
                sc = max(sc, round(0.45 * sc + 0.55 * cl_sc, 4))
                prof = cl_prof
                state = "auto" if sc >= auto_th else ("suggest" if sc >= suggest_th else "unknown")
            elif d_ms < 2000 and raw_sc >= (suggest_th + 0.05) and agree_cl >= 0.28 and cl_sc > sc + 0.03:
                sc = max(sc, round(0.62 * sc + 0.38 * cl_sc, 4))
                prof = cl_prof
                state = "auto" if sc >= auto_th else ("suggest" if sc >= suggest_th else "unknown")

        if state == "auto" and prof:
            seg["speaker_id"] = prof["id"]
            seg["speaker_name"] = prof["name"]
            seg["confidence"] = sc
            seg["match_state"] = "auto"
            seg["suggested_speaker_id"] = ""
            seg["suggested_speaker_name"] = ""
        elif state == "suggest" and prof:
            seg["speaker_id"] = None
            seg["speaker_name"] = cl_label
            seg["confidence"] = sc
            seg["match_state"] = "suggest"
            seg["suggested_speaker_id"] = prof["id"]
            seg["suggested_speaker_name"] = prof["name"]
        else:
            seg["speaker_id"] = None
            seg["speaker_name"] = cl_label
            seg["confidence"] = max(sc, float(seg.get("diar_confidence") or 0.0))
            seg["match_state"] = "unknown"
            if wearer_prof and not wearer_prof.get("centroid") and rms_db > session_p85_rms - 2.0:
                seg["match_state"] = "suggest"
                seg["suggested_speaker_id"] = wearer_prof["id"]
                seg["suggested_speaker_name"] = wearer_prof["name"]

    # Post-pass: Safe Short-Utterance Smoothing (strictly guarded against overwriting opposite-speaker chime-ins!)
    for i, seg in enumerate(raw_segments):
        if has_char_diar:
            # CharDiarizer already solved turn continuity via Segmental Viterbi + F0!
            continue
        dur = int(seg.get("end_ms", 0)) - int(seg.get("start_ms", 0))
        txt_clean = (seg.get("text") or "").strip("，。？！、,.?! ")
        conf = float(seg.get("confidence") or 0.0)
        if dur >= 1500 or len(txt_clean) > 4 or conf >= 0.48:
            continue

        cur_emb = emb_list[i]
        if 0 < i < len(raw_segments) - 1:
            prev_nb, next_nb = raw_segments[i - 1], raw_segments[i + 1]
            next_emb = emb_list[i + 1]
            gap_prev = int(seg["start_ms"]) - int(prev_nb["end_ms"])
            gap_next = int(next_nb["start_ms"]) - int(seg["end_ms"])
            emb_compat = (
                cur_emb is None
                or next_emb is None
                or cosine_sim(cur_emb, next_emb) >= 0.30
            )
            if (
                emb_compat
                and prev_nb.get("speaker_name") == next_nb.get("speaker_name")
                and prev_nb.get("speaker_name") not in ("", "未分轨")
                and 0 <= gap_prev <= 500
                and 0 <= gap_next <= 400
            ):
                seg["speaker_id"] = next_nb.get("speaker_id")
                seg["speaker_name"] = next_nb["speaker_name"]
                seg["cluster_label"] = next_nb.get("cluster_label") or next_nb["speaker_name"]
                seg["match_state"] = next_nb.get("match_state") or "auto"
                seg["confidence"] = max(conf, 0.52)

    return raw_segments


def reassign_speaker_and_learn(
    db: Database,
    session_id: str,
    target_speaker_id: str,
    segment_ids: Optional[List[int]] = None,
    cluster_label: Optional[str] = None,
    learn_voiceprint: bool = True,
    vp_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Manual speaker correction:
      1. Updates target segments to target speaker (marks manual_verified=1).
      2. Enrolls clean embeddings (>=850ms, >= -38dBFS) into speaker's multi-prototype voiceprint bank.
      3. Adds negative repulsion sample to displaced speaker.
      4. Re-runs purity-gated centroid recomputation & re-scores unverified segments in session.
    """
    ts = now_iso()
    vp_cfg = vp_cfg or {}
    session_sv = "eres2netv2"

    with db.connect() as conn:
        target_spk = conn.execute("SELECT * FROM speakers WHERE id = ?", (target_speaker_id,)).fetchone()
        if not target_spk:
            raise ValueError(f"找不到目标说话人: {target_speaker_id}")

        if cluster_label:
            rows = conn.execute(
                "SELECT * FROM segments WHERE session_id = ? AND (cluster_label = ? OR speaker_name = ?) AND is_manual_verified = 0",
                (session_id, cluster_label, cluster_label),
            ).fetchall()
        elif segment_ids:
            placeholders = ",".join("?" for _ in segment_ids)
            rows = conn.execute(
                f"SELECT * FROM segments WHERE session_id = ? AND id IN ({placeholders})",
                [session_id, *segment_ids],
            ).fetchall()
        else:
            rows = []

        if not rows:
            return {"updated_segments": 0, "learned_samples": 0, "auto_propagated": 0, "speaker_name": target_spk["name"]}

        displaced_speaker_ids = set()
        learned = 0

        for r in rows:
            seg_id = r["id"]
            old_spk_id = r["speaker_id"]
            seg_sv = r["sv_model"] if "sv_model" in r.keys() and r["sv_model"] else "campplus"
            session_sv = seg_sv
            if old_spk_id and old_spk_id != target_speaker_id:
                displaced_speaker_ids.add(old_spk_id)

            conn.execute(
                "UPDATE segments SET speaker_id = ?, speaker_name = ?, match_state = 'verified', "
                "confidence = 1.0, suggested_speaker_id = '', suggested_speaker_name = '', is_manual_verified = 1 "
                "WHERE id = ?",
                (target_speaker_id, target_spk["name"], seg_id),
            )

            emb_raw = r["embedding_json"] or "[]"
            emb_list = json.loads(emb_raw)
            dur_ms = int(r["end_ms"] - r["start_ms"])
            rms_val = float(r["rms_db"] if r["rms_db"] is not None else -25.0)
            if learn_voiceprint and len(emb_list) >= 64 and dur_ms >= 850 and rms_val >= -38.5:
                conn.execute("DELETE FROM voice_samples WHERE source_segment_id = ?", (seg_id,))
                conn.execute(
                    "INSERT INTO voice_samples (speaker_id, source_segment_id, duration_ms, rms_db, embedding_json, sv_model, source_label, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'correction', ?)",
                    (target_speaker_id, seg_id, dur_ms, rms_val, emb_raw, seg_sv, ts),
                )
                learned += 1
                if old_spk_id and old_spk_id != target_speaker_id:
                    conn.execute(
                        "INSERT INTO negative_samples (speaker_id, source_segment_id, embedding_json, sv_model, created_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (old_spk_id, seg_id, emb_raw, seg_sv, ts),
                    )

    recompute_speaker_centroid(db, target_speaker_id)
    for old_id in displaced_speaker_ids:
        recompute_speaker_centroid(db, old_id)

    profiles = db.get_speaker_profiles_with_vectors(sv_model=session_sv)
    auto_propagated = 0
    with db.connect() as conn:
        all_rms = [
            float(x["rms_db"] or -28.0)
            for x in conn.execute("SELECT rms_db FROM segments WHERE session_id = ?", (session_id,)).fetchall()
        ]
        p85_rms = float(np.percentile(all_rms, 85)) if all_rms else -18.0
        unverified = conn.execute(
            "SELECT id, embedding_json, rms_db, cluster_label, speaker_id FROM segments "
            "WHERE session_id = ? AND is_manual_verified = 0",
            (session_id,),
        ).fetchall()
        for u in unverified:
            emb_l = json.loads(u["embedding_json"] or "[]")
            if not emb_l:
                continue
            prof, sc, state = score_embedding_against_profiles(
                np.asarray(emb_l, dtype=np.float32),
                float(u["rms_db"] or -30.0),
                profiles,
                vp_cfg,
                session_p85_rms=p85_rms,
            )
            if state == "auto" and prof:
                if u["speaker_id"] != prof["id"]:
                    auto_propagated += 1
                conn.execute(
                    "UPDATE segments SET speaker_id=?, speaker_name=?, confidence=?, match_state='auto', "
                    "suggested_speaker_id='', suggested_speaker_name='' WHERE id=?",
                    (prof["id"], prof["name"], sc, u["id"]),
                )
            elif state == "suggest" and prof:
                conn.execute(
                    "UPDATE segments SET speaker_id=NULL, speaker_name=?, confidence=?, match_state='suggest', "
                    "suggested_speaker_id=?, suggested_speaker_name=? WHERE id=?",
                    (u["cluster_label"] or "未分轨", sc, prof["id"], prof["name"], u["id"]),
                )

    return {
        "updated_segments": len(rows),
        "learned_samples": learned,
        "auto_propagated": auto_propagated,
        "speaker_name": target_spk["name"],
    }
