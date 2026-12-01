# -*- coding: utf-8 -*-
"""Lossless server-side undo snapshot manager for destructive / high-impact DayTrace actions."""

from __future__ import annotations

import json
import secrets
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .db import Database, now_iso

UNDO_TTL_SECONDS = 900.0  # Keep undo snapshots & trashed session audio for 15 minutes


class UndoManager:
    def __init__(self, db: Database, data_dir: Path):
        self.db = db
        self.data_dir = data_dir
        self.trash_dir = data_dir / "_trash_sessions"
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        self._init_table()

    def _init_table(self) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS undo_snapshots ("
                "  token TEXT PRIMARY KEY,"
                "  kind TEXT NOT NULL,"
                "  label TEXT NOT NULL DEFAULT '',"
                "  payload_json TEXT NOT NULL,"
                "  created_ts REAL NOT NULL"
                ")"
            )

    def cleanup_expired(self) -> None:
        cutoff = time.time() - UNDO_TTL_SECONDS
        with self.db.connect() as conn:
            expired = conn.execute(
                "SELECT token, kind, payload_json FROM undo_snapshots WHERE created_ts < ?",
                (cutoff,),
            ).fetchall()
            if expired:
                conn.execute("DELETE FROM undo_snapshots WHERE created_ts < ?", (cutoff,))
        for row in expired:
            if row["kind"] == "delete_session":
                try:
                    p = json.loads(row["payload_json"])
                    trash_rel = p.get("trash_dir_name")
                    if trash_rel:
                        shutil.rmtree(self.trash_dir / trash_rel, ignore_errors=True)
                except Exception:
                    pass

    def _save_snapshot(self, kind: str, label: str, payload: Dict[str, Any]) -> str:
        self.cleanup_expired()
        token = f"u_{int(time.time() * 1000)}_{secrets.token_hex(4)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO undo_snapshots (token, kind, label, payload_json, created_ts) VALUES (?, ?, ?, ?, ?)",
                (token, kind, label, json.dumps(payload, ensure_ascii=False), time.time()),
            )
        return token

    # ---------- Snapshot Creators ----------
    def snapshot_delete_speaker(self, speaker_id: str) -> Optional[str]:
        with self.db.connect() as conn:
            spk = conn.execute("SELECT * FROM speakers WHERE id = ?", (speaker_id,)).fetchone()
            if not spk:
                return None
            samples = [
                dict(r)
                for r in conn.execute("SELECT * FROM voice_samples WHERE speaker_id = ?", (speaker_id,)).fetchall()
            ]
            negatives = [
                dict(r)
                for r in conn.execute("SELECT * FROM negative_samples WHERE speaker_id = ?", (speaker_id,)).fetchall()
            ]
            segs = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, session_id, speaker_id, speaker_name, match_state, is_manual_verified, confidence "
                    "FROM segments WHERE speaker_id = ?",
                    (speaker_id,),
                ).fetchall()
            ]
        return self._save_snapshot(
            "delete_speaker",
            f"已删除声纹档案「{spk['name']}」",
            {
                "speaker": dict(spk),
                "voice_samples": samples,
                "negative_samples": negatives,
                "segments": segs,
            },
        )

    def snapshot_and_move_session(self, session_id: str) -> Optional[str]:
        with self.db.connect() as conn:
            sess = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not sess:
                return None
            segs = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM segments WHERE session_id = ? ORDER BY start_ms ASC, seq_idx ASC",
                    (session_id,),
                ).fetchall()
            ]
            cards = [
                dict(r)
                for r in conn.execute("SELECT * FROM insight_cards WHERE session_id = ?", (session_id,)).fetchall()
            ]
            day_rep = conn.execute(
                "SELECT * FROM daily_reports WHERE record_date = ?",
                (sess["record_date"],),
            ).fetchone()

        trash_name = f"{int(time.time() * 1000)}_{secrets.token_hex(3)}_{session_id}"
        src_dir = self.data_dir / "sessions" / session_id
        if src_dir.is_dir():
            shutil.move(str(src_dir), str(self.trash_dir / trash_name))
        else:
            trash_name = ""

        return self._save_snapshot(
            "delete_session",
            f"已删除录音批次「{sess['title']}」",
            {
                "session": dict(sess),
                "segments": segs,
                "insight_cards": cards,
                "daily_report": dict(day_rep) if day_rep else None,
                "trash_dir_name": trash_name,
            },
        )

    def snapshot_segments_mutation(self, session_id: str, segment_ids: List[int], label: str) -> Optional[str]:
        if not segment_ids:
            return None
        ph = ",".join("?" for _ in segment_ids)
        with self.db.connect() as conn:
            rows = [
                dict(r)
                for r in conn.execute(f"SELECT * FROM segments WHERE id IN ({ph})", segment_ids).fetchall()
            ]
        if not rows:
            return None
        return self._save_snapshot(
            "segments_mutation",
            label,
            {"session_id": session_id, "segments": rows, "extra_delete_ids": []},
        )

    def snapshot_reassign(
        self,
        session_id: str,
        segment_ids: Optional[List[int]],
        cluster_label: Optional[str],
    ) -> Optional[str]:
        with self.db.connect() as conn:
            if segment_ids:
                ph = ",".join("?" for _ in segment_ids)
                segs = [
                    dict(r)
                    for r in conn.execute(
                        f"SELECT id, speaker_id, speaker_name, cluster_label, confidence, match_state, "
                        f"suggested_speaker_id, suggested_speaker_name, is_manual_verified "
                        f"FROM segments WHERE session_id = ? AND id IN ({ph})",
                        [session_id, *segment_ids],
                    ).fetchall()
                ]
            elif cluster_label:
                segs = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT id, speaker_id, speaker_name, cluster_label, confidence, match_state, "
                        "suggested_speaker_id, suggested_speaker_name, is_manual_verified "
                        "FROM segments WHERE session_id = ? AND (cluster_label = ? OR speaker_name = ?)",
                        (session_id, cluster_label, cluster_label),
                    ).fetchall()
                ]
            else:
                segs = []
            if not segs:
                return None
            speakers = [dict(r) for r in conn.execute("SELECT * FROM speakers").fetchall()]
            max_vs_id = int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM voice_samples").fetchone()[0])
            max_ns_id = int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM negative_samples").fetchone()[0])
        return self._save_snapshot(
            "reassign_speaker",
            "已撤销说话人归属变更",
            {
                "session_id": session_id,
                "segments": segs,
                "speakers": speakers,
                "max_vs_id": max_vs_id,
                "max_ns_id": max_ns_id,
            },
        )

    def snapshot_delete_insight(self, card_id: int) -> Optional[str]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM insight_cards WHERE id = ?", (card_id,)).fetchone()
        if not row:
            return None
        return self._save_snapshot(
            "delete_insight",
            f"已删除卡片「{row['title'][:18]}」",
            {"card": dict(row)},
        )

    def snapshot_delete_hotword(self, rule_id: int) -> Optional[str]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM hotword_rules WHERE id = ?", (rule_id,)).fetchone()
        if not row:
            return None
        return self._save_snapshot(
            "delete_hotword",
            f"已删除热词规则「{row['rule_line'][:18]}」",
            {"rule": dict(row)},
        )

    def snapshot_delete_trigger(self, trigger_id: int) -> Optional[str]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM voice_triggers WHERE id = ?", (trigger_id,)).fetchone()
        if not row:
            return None
        return self._save_snapshot(
            "delete_trigger",
            f"已删除语音口令「{row['phrase']}」",
            {"trigger": dict(row)},
        )

    def snapshot_delete_vocab(self, vocab_id: int) -> Optional[str]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM vocab_items WHERE id = ?", (vocab_id,)).fetchone()
        if not row:
            return None
        return self._save_snapshot(
            "delete_vocab",
            f"已从单词本移除「{row['term']}」",
            {"vocab": dict(row)},
        )

    def snapshot_delete_inbox(self, item_id: int) -> Optional[str]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM personal_inbox WHERE id = ?", (item_id,)).fetchone()
        if not row:
            return None
        return self._save_snapshot(
            "delete_inbox",
            f"已删除暂存项「{row['title'][:18]}」",
            {"item": dict(row)},
        )

    def snapshot_archive_inbox(
        self,
        done_rows: List[Dict[str, Any]],
        file_path: Optional[Path] = None,
    ) -> Optional[str]:
        if not done_rows:
            return None
        import base64

        row_snaps = [
            {
                "id": int(r["id"]),
                "status": str(r.get("status") or "done"),
                "archived_at": str(r.get("archived_at") or ""),
                "updated_at": str(r.get("updated_at") or ""),
            }
            for r in done_rows
        ]
        payload: Dict[str, Any] = {"rows": row_snaps}
        if file_path is not None and file_path.is_file():
            payload["file_path"] = str(file_path)
            payload["orig_b64"] = base64.b64encode(file_path.read_bytes()).decode("ascii")
        return self._save_snapshot(
            "archive_inbox",
            f"已归档 {len(row_snaps)} 条已完成待办",
            payload,
        )

    def snapshot_voice_card_triage(self, card_id: int, created_inbox_id: Optional[int] = None) -> Optional[str]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM insight_cards WHERE id = ?", (card_id,)).fetchone()
        if not row:
            return None
        return self._save_snapshot(
            "voice_card_triage",
            f"已处理录音待办「{row['title'][:16]}」",
            {"card_id": int(card_id), "prev_exported": int(row["exported"]), "created_inbox_id": created_inbox_id},
        )

    def snapshot_class_notice_triage(
        self,
        state_file_path: Path,
        notice_key: str,
        title: str,
        created_inbox_id: Optional[int] = None,
    ) -> Optional[str]:
        if not notice_key:
            return None
        return self._save_snapshot(
            "class_notice_triage",
            f"已处理课堂通知「{title[:16]}」",
            {
                "state_file_path": str(state_file_path),
                "notice_key": notice_key,
                "created_inbox_id": created_inbox_id,
            },
        )

    def snapshot_delete_media(self, media_id: int) -> Optional[str]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM session_media WHERE id = ?", (media_id,)).fetchone()
        if not row:
            return None
        rec = dict(row)
        sess_dir = self.data_dir / "sessions" / rec["session_id"]
        src_p = sess_dir / rec["file_rel_path"]
        trash_file = ""
        if src_p.is_file():
            trash_file = f"media_{int(time.time() * 1000)}_{secrets.token_hex(3)}_{src_p.name}"
            shutil.copy2(str(src_p), str(self.trash_dir / trash_file))
        return self._save_snapshot(
            "delete_media",
            f"已移除课堂配图「{(rec.get('caption') or '板书照片')[:16]}」",
            {"media": rec, "trash_file": trash_file},
        )

    def snapshot_file_patch(self, file_path: Path, label: str) -> Optional[str]:
        if not file_path.is_file():
            return None
        import base64

        orig_b64 = base64.b64encode(file_path.read_bytes()).decode("ascii")
        return self._save_snapshot(
            "file_patch",
            label,
            {"file_path": str(file_path), "orig_b64": orig_b64},
        )

    # ---------- Atomic Restore ----------
    def restore(
        self,
        token: str,
        resequence_fn: Callable[[Any, str], None],
        apply_triggers_fn: Callable[[Database, str], Any],
    ) -> Dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM undo_snapshots WHERE token = ?", (token,)).fetchone()
            if not row:
                raise KeyError("撤销记录已过期或不存在")
            conn.execute("DELETE FROM undo_snapshots WHERE token = ?", (token,))

        kind = row["kind"]
        payload = json.loads(row["payload_json"])
        touched_session_id: Optional[str] = None

        if kind == "delete_speaker":
            spk = payload["speaker"]
            with self.db.connect() as conn:
                if spk.get("is_wearer"):
                    conn.execute("UPDATE speakers SET is_wearer = 0 WHERE is_wearer = 1")
                cols = list(spk.keys())
                ph = ",".join("?" for _ in cols)
                conn.execute(
                    f"INSERT OR REPLACE INTO speakers ({','.join(cols)}) VALUES ({ph})",
                    [spk[c] for c in cols],
                )
                for vs in payload.get("voice_samples") or []:
                    vcols = list(vs.keys())
                    conn.execute(
                        f"INSERT OR REPLACE INTO voice_samples ({','.join(vcols)}) VALUES ({','.join('?' for _ in vcols)})",
                        [vs[c] for c in vcols],
                    )
                for ns in payload.get("negative_samples") or []:
                    ncols = list(ns.keys())
                    conn.execute(
                        f"INSERT OR REPLACE INTO negative_samples ({','.join(ncols)}) VALUES ({','.join('?' for _ in ncols)})",
                        [ns[c] for c in ncols],
                    )
                touched_sids = set()
                for sg in payload.get("segments") or []:
                    conn.execute(
                        "UPDATE segments SET speaker_id=?, speaker_name=?, match_state=?, is_manual_verified=?, confidence=? WHERE id=?",
                        (
                            sg["speaker_id"],
                            sg["speaker_name"],
                            sg["match_state"],
                            sg["is_manual_verified"],
                            sg["confidence"],
                            sg["id"],
                        ),
                    )
                    touched_sids.add(sg["session_id"])
                for sid in touched_sids:
                    for wf in (self.data_dir / "sessions" / sid).glob("waveform_*.json"):
                        wf.unlink(missing_ok=True)
                    touched_session_id = sid

        elif kind == "delete_session":
            sess = payload["session"]
            sid = sess["id"]
            trash_name = payload.get("trash_dir_name") or ""
            if trash_name and (self.trash_dir / trash_name).is_dir():
                dst_dir = self.data_dir / "sessions" / sid
                if dst_dir.exists():
                    shutil.rmtree(dst_dir, ignore_errors=True)
                shutil.move(str(self.trash_dir / trash_name), str(dst_dir))

            with self.db.connect() as conn:
                scols = list(sess.keys())
                conn.execute(
                    f"INSERT OR REPLACE INTO sessions ({','.join(scols)}) VALUES ({','.join('?' for _ in scols)})",
                    [sess[c] for c in scols],
                )
                for sg in payload.get("segments") or []:
                    gcols = list(sg.keys())
                    conn.execute(
                        f"INSERT OR REPLACE INTO segments ({','.join(gcols)}) VALUES ({','.join('?' for _ in gcols)})",
                        [sg[c] for c in gcols],
                    )
                for cd in payload.get("insight_cards") or []:
                    ccols = list(cd.keys())
                    conn.execute(
                        f"INSERT OR REPLACE INTO insight_cards ({','.join(ccols)}) VALUES ({','.join('?' for _ in ccols)})",
                        [cd[c] for c in ccols],
                    )
                drep = payload.get("daily_report")
                if drep:
                    dcols = list(drep.keys())
                    conn.execute(
                        f"INSERT OR REPLACE INTO daily_reports ({','.join(dcols)}) VALUES ({','.join('?' for _ in dcols)})",
                        [drep[c] for c in dcols],
                    )
                else:
                    conn.execute("DELETE FROM daily_reports WHERE record_date = ?", (sess["record_date"],))
            touched_session_id = sid

        elif kind == "segments_mutation":
            sid = payload["session_id"]
            with self.db.connect() as conn:
                extra_del = payload.get("extra_delete_ids") or []
                if extra_del:
                    conn.execute(
                        f"DELETE FROM segments WHERE id IN ({','.join('?' for _ in extra_del)})",
                        extra_del,
                    )
                for sg in payload.get("segments") or []:
                    gcols = list(sg.keys())
                    conn.execute(
                        f"INSERT OR REPLACE INTO segments ({','.join(gcols)}) VALUES ({','.join('?' for _ in gcols)})",
                        [sg[c] for c in gcols],
                    )
                resequence_fn(conn, sid)
            apply_triggers_fn(self.db, sid)
            touched_session_id = sid

        elif kind == "reassign_speaker":
            sid = payload["session_id"]
            prev_speakers = payload.get("speakers") or []
            prev_ids = {s["id"] for s in prev_speakers}
            with self.db.connect() as conn:
                conn.execute("DELETE FROM voice_samples WHERE id > ?", (int(payload.get("max_vs_id", 0)),))
                conn.execute("DELETE FROM negative_samples WHERE id > ?", (int(payload.get("max_ns_id", 0)),))
                cur_ids = [r["id"] for r in conn.execute("SELECT id FROM speakers").fetchall()]
                for cid in cur_ids:
                    if cid not in prev_ids:
                        conn.execute("DELETE FROM speakers WHERE id = ?", (cid,))
                for sp in prev_speakers:
                    scols = list(sp.keys())
                    conn.execute(
                        f"INSERT OR REPLACE INTO speakers ({','.join(scols)}) VALUES ({','.join('?' for _ in scols)})",
                        [sp[c] for c in scols],
                    )
                for sg in payload.get("segments") or []:
                    conn.execute(
                        "UPDATE segments SET speaker_id=?, speaker_name=?, cluster_label=?, confidence=?, "
                        "match_state=?, suggested_speaker_id=?, suggested_speaker_name=?, is_manual_verified=? WHERE id=?",
                        (
                            sg["speaker_id"],
                            sg["speaker_name"],
                            sg["cluster_label"],
                            sg["confidence"],
                            sg["match_state"],
                            sg["suggested_speaker_id"],
                            sg["suggested_speaker_name"],
                            sg["is_manual_verified"],
                            sg["id"],
                        ),
                    )
                sess_row = conn.execute("SELECT record_date FROM sessions WHERE id = ?", (sid,)).fetchone()
                if sess_row:
                    conn.execute("DELETE FROM daily_reports WHERE record_date = ?", (sess_row["record_date"],))
            for wf in (self.data_dir / "sessions" / sid).glob("waveform_*.json"):
                wf.unlink(missing_ok=True)
            touched_session_id = sid

        elif kind == "delete_insight":
            cd = payload["card"]
            with self.db.connect() as conn:
                ccols = list(cd.keys())
                conn.execute(
                    f"INSERT OR REPLACE INTO insight_cards ({','.join(ccols)}) VALUES ({','.join('?' for _ in ccols)})",
                    [cd[c] for c in ccols],
                )
            touched_session_id = cd["session_id"]

        elif kind == "delete_hotword":
            rl = payload["rule"]
            with self.db.connect() as conn:
                rcols = list(rl.keys())
                conn.execute(
                    f"INSERT OR REPLACE INTO hotword_rules ({','.join(rcols)}) VALUES ({','.join('?' for _ in rcols)})",
                    [rl[c] for c in rcols],
                )

        elif kind == "delete_trigger":
            tr = payload["trigger"]
            with self.db.connect() as conn:
                tcols = list(tr.keys())
                conn.execute(
                    f"INSERT OR REPLACE INTO voice_triggers ({','.join(tcols)}) VALUES ({','.join('?' for _ in tcols)})",
                    [tr[c] for c in tcols],
                )

        elif kind == "delete_vocab":
            vb = payload["vocab"]
            with self.db.connect() as conn:
                vcols = list(vb.keys())
                conn.execute(
                    f"INSERT OR REPLACE INTO vocab_items ({','.join(vcols)}) VALUES ({','.join('?' for _ in vcols)})",
                    [vb[c] for c in vcols],
                )

        elif kind == "delete_inbox":
            it = payload["item"]
            with self.db.connect() as conn:
                icols = list(it.keys())
                conn.execute(
                    f"INSERT OR REPLACE INTO personal_inbox ({','.join(icols)}) VALUES ({','.join('?' for _ in icols)})",
                    [it[c] for c in icols],
                )

        elif kind == "archive_inbox":
            import base64

            with self.db.connect() as conn:
                for rs in payload.get("rows") or []:
                    conn.execute(
                        "UPDATE personal_inbox SET status = ?, archived_at = ?, updated_at = ? WHERE id = ?",
                        (
                            rs.get("status") or "done",
                            rs.get("archived_at") or "",
                            rs.get("updated_at") or now_iso(),
                            int(rs["id"]),
                        ),
                    )
                if payload.get("file_path") and payload.get("orig_b64"):
                    fp = Path(payload["file_path"])
                    if fp.parent.is_dir():
                        fp.write_bytes(base64.b64decode(payload["orig_b64"]))
                        conn.execute("DELETE FROM md_file_index WHERE file_path = ?", (str(fp),))

        elif kind == "voice_card_triage":
            with self.db.connect() as conn:
                conn.execute(
                    "UPDATE insight_cards SET exported = ? WHERE id = ?",
                    (int(payload.get("prev_exported", 0)), int(payload["card_id"])),
                )
                if payload.get("created_inbox_id"):
                    conn.execute("DELETE FROM personal_inbox WHERE id = ?", (int(payload["created_inbox_id"]),))

        elif kind == "class_notice_triage":
            sf = Path(payload.get("state_file_path") or "")
            nkey = payload.get("notice_key") or ""
            if sf.is_file() and nkey:
                try:
                    st_obj = json.loads(sf.read_text(encoding="utf-8"))
                    dis = [x for x in (st_obj.get("dismissed_class_notices") or []) if x != nkey]
                    st_obj["dismissed_class_notices"] = dis
                    sf.write_text(json.dumps(st_obj, ensure_ascii=False, indent=2), encoding="utf-8")
                except Exception:
                    pass
            if payload.get("created_inbox_id"):
                with self.db.connect() as conn:
                    conn.execute("DELETE FROM personal_inbox WHERE id = ?", (int(payload["created_inbox_id"]),))

        elif kind == "delete_media":
            md = payload["media"]
            trash_f = payload.get("trash_file") or ""
            if trash_f and (self.trash_dir / trash_f).is_file():
                dst_p = self.data_dir / "sessions" / md["session_id"] / md["file_rel_path"]
                dst_p.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(self.trash_dir / trash_f), str(dst_p))
            with self.db.connect() as conn:
                mcols = list(md.keys())
                conn.execute(
                    f"INSERT OR REPLACE INTO session_media ({','.join(mcols)}) VALUES ({','.join('?' for _ in mcols)})",
                    [md[c] for c in mcols],
                )
            touched_session_id = md["session_id"]

        elif kind == "file_patch":
            import base64

            fp = Path(payload["file_path"])
            if fp.parent.is_dir():
                if payload.get("orig_b64"):
                    fp.write_bytes(base64.b64decode(payload["orig_b64"]))
                elif "orig_text" in payload:
                    fp.write_bytes(payload["orig_text"].encode("utf-8"))
            with self.db.connect() as conn:
                conn.execute("DELETE FROM md_file_index WHERE file_path = ?", (str(fp),))

        return {"ok": True, "kind": kind, "touched_session_id": touched_session_id}
