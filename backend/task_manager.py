# -*- coding: utf-8 -*-
"""
task_manager.py —— Non-blocking Background Job Queue for GPU ASR, Dual-Pass Study Handouts & Batch Device Sync.

Allows the frontend ImportModal / Study actions to enqueue heavy 50+ min audio jobs and close immediately (<80ms),
while exposing live stage descriptions and progress percentages via `/api/tasks` for the bottom-left progress pill.
"""

from __future__ import annotations

import queue
import secrets
import threading
import time
import traceback
from typing import Any, Callable, Dict, List, Optional


class TaskManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._order: List[str] = []
        self._q: "queue.Queue[str]" = queue.Queue()
        self._runners: Dict[str, Callable[[Callable[[str, int], None]], Optional[Dict[str, Any]]]] = {}
        self._worker_started = False

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker_started:
                return
            self._worker_started = True
            t = threading.Thread(target=self._worker_loop, name="daytrace-bg-queue", daemon=True)
            t.start()

    def submit(
        self,
        kind: str,
        title: str,
        runner: Callable[[Callable[[str, int], None]], Optional[Dict[str, Any]]],
        meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        self._ensure_worker()
        task_id = f"job_{int(time.time() * 1000)}_{secrets.token_hex(3)}"
        now_ts = time.time()
        record: Dict[str, Any] = {
            "id": task_id,
            "kind": kind,
            "title": title,
            "status": "queued",  # queued | running | done | error
            "stage": "排队等待 GPU / 模型空闲…",
            "progress_pct": 4,
            "session_id": (meta or {}).get("session_id") or "",
            "analysis_track": (meta or {}).get("analysis_track") or "general",
            "subject_name": (meta or {}).get("subject_name") or "",
            "result": None,
            "error": "",
            "created_ts": now_ts,
            "updated_ts": now_ts,
            "finished_ts": None,
        }
        with self._lock:
            self._tasks[task_id] = record
            self._runners[task_id] = runner
            self._order.append(task_id)
            # Keep history bounded to latest 40 jobs
            if len(self._order) > 40:
                old_id = self._order.pop(0)
                self._tasks.pop(old_id, None)
                self._runners.pop(old_id, None)
        self._q.put(task_id)
        return dict(record)

    def _update(self, task_id: str, stage: str, pct: int) -> None:
        with self._lock:
            rec = self._tasks.get(task_id)
            if not rec:
                return
            rec["stage"] = stage
            rec["progress_pct"] = max(0, min(99, int(pct)))
            rec["updated_ts"] = time.time()

    def _worker_loop(self) -> None:
        while True:
            task_id = self._q.get()
            with self._lock:
                rec = self._tasks.get(task_id)
                runner = self._runners.pop(task_id, None)
                if not rec or not runner:
                    self._q.task_done()
                    continue
                rec["status"] = "running"
                rec["stage"] = "已启动处理…"
                rec["progress_pct"] = 10
                rec["updated_ts"] = time.time()

            def report_progress(stage_txt: str, pct_val: int) -> None:
                self._update(task_id, stage_txt, pct_val)

            try:
                res = runner(report_progress) or {}
                with self._lock:
                    rec = self._tasks.get(task_id)
                    if rec:
                        rec["status"] = "done"
                        rec["stage"] = "已完成"
                        rec["progress_pct"] = 100
                        if isinstance(res, dict):
                            if res.get("session_id"):
                                rec["session_id"] = res["session_id"]
                            elif isinstance(res.get("session"), dict) and res["session"].get("id"):
                                rec["session_id"] = res["session"]["id"]
                            if res.get("title"):
                                rec["title"] = res["title"]
                        rec["result"] = res
                        rec["updated_ts"] = time.time()
                        rec["finished_ts"] = time.time()
            except Exception as exc:
                traceback.print_exc()
                with self._lock:
                    rec = self._tasks.get(task_id)
                    if rec:
                        rec["status"] = "error"
                        rec["stage"] = "执行出错"
                        rec["error"] = str(exc)[:300]
                        rec["updated_ts"] = time.time()
                        rec["finished_ts"] = time.time()
            finally:
                self._q.task_done()

    def list_tasks(self, include_recent_sec: float = 180.0) -> List[Dict[str, Any]]:
        cutoff = time.time() - include_recent_sec
        out: List[Dict[str, Any]] = []
        with self._lock:
            for tid in reversed(self._order):
                rec = self._tasks.get(tid)
                if not rec:
                    continue
                if rec["status"] in ("queued", "running") or (rec["finished_ts"] and rec["finished_ts"] >= cutoff):
                    slim = dict(rec)
                    # Strip bulky session blobs from polling list
                    if isinstance(slim.get("result"), dict) and "session" in slim["result"]:
                        slim["result"] = {"session_id": slim["session_id"]}
                    out.append(slim)
        return out

    def dismiss_task(self, task_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rec = self._tasks.get(task_id)
            if rec and rec["status"] in ("done", "error"):
                self._tasks.pop(task_id, None)
                if task_id in self._order:
                    self._order.remove(task_id)
        return self.list_tasks()
