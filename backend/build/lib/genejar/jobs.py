"""Tiny background job runner with progress reporting (one worker per project)."""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

_executors: dict[str, ThreadPoolExecutor] = {}
JOBS: dict[str, dict] = {}
_lock = threading.Lock()


class Progress:
    def __init__(self, job: dict):
        self.job = job

    def __call__(self, fraction: float, message: str = "") -> None:
        self.job["progress"] = max(0.0, min(1.0, float(fraction)))
        if message:
            self.job["message"] = message
        self.job["updated"] = time.time()


def submit(project_id: str, kind: str, fn: Callable[[Progress], object], label: str = "") -> dict:
    with _lock:
        ex = _executors.setdefault(project_id, ThreadPoolExecutor(max_workers=1))
        jid = uuid.uuid4().hex[:12]
        job = {"id": jid, "project": project_id, "kind": kind, "label": label or kind, "status": "queued",
               "progress": 0.0, "message": "Waiting to start", "error": None, "created": time.time(),
               "updated": time.time()}
        JOBS[jid] = job

    def run():
        job["status"] = "running"
        job["message"] = "Starting"
        try:
            res = fn(Progress(job))
            job["result"] = res if isinstance(res, (dict, list, str, int, float, type(None))) else None
            job["status"] = "done"
            job["progress"] = 1.0
            job["message"] = "Finished"
        except Exception as e:  # noqa: BLE001 - surface every failure to the UI
            job["status"] = "error"
            job["error"] = f"{type(e).__name__}: {e}"
            job["trace"] = traceback.format_exc()
        job["updated"] = time.time()

    ex.submit(run)
    return job


def for_project(project_id: str) -> list[dict]:
    return sorted([{k: v for k, v in j.items() if k != "trace"} for j in JOBS.values()
                   if j["project"] == project_id], key=lambda j: -j["created"])


def wait(job_id: str, timeout: float = 600) -> dict:
    t = time.time()
    while time.time() - t < timeout:
        j = JOBS[job_id]
        if j["status"] in ("done", "error"):
            return j
        time.sleep(0.1)
    raise TimeoutError(job_id)
