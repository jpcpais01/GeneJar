"""On-disk project storage. Everything stays on the machine that runs GeneJar."""
from __future__ import annotations

import json
import os
import pickle
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(os.environ.get("GENEJAR_DATA", Path.home() / ".genejar")) / "projects"
_locks: dict[str, threading.RLock] = {}


def _lock(pid: str) -> threading.RLock:
    return _locks.setdefault(pid, threading.RLock())


class NpEncoder(json.JSONEncoder):
    def default(self, o: Any):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            f = float(o)
            return None if not np.isfinite(f) else f
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, (np.bool_,)):
            return bool(o)
        if isinstance(o, (pd.Timestamp,)):
            return o.isoformat()
        if isinstance(o, (set, frozenset)):
            return sorted(o)
        return super().default(o)


def clean_json(obj: Any) -> Any:
    """Round-trip through JSON so NaN/inf become null and numpy types become native."""
    return json.loads(json.dumps(obj, cls=NpEncoder, allow_nan=True).replace("NaN", "null")
                      .replace("-Infinity", "null").replace("Infinity", "null"))


STEPS = ["upload", "qc", "deconvolution", "de", "why", "virtual_lab", "report"]


class Project:
    def __init__(self, pid: str):
        self.id = pid
        self.dir = ROOT / pid
        if not (self.dir / "project.json").exists():
            raise KeyError(pid)

    # ---- creation / listing ---------------------------------------------------------
    @staticmethod
    def create(name: str, description: str = "") -> "Project":
        pid = uuid.uuid4().hex[:10]
        d = ROOT / pid
        (d / "results").mkdir(parents=True, exist_ok=True)
        meta = {"id": pid, "name": name, "description": description, "created": time.time(),
                "updated": time.time(), "species": "human",
                "steps": {s: {"status": "todo"} for s in STEPS},
                "settings": {"excluded": [], "design": None, "thresholds": {"padj": 0.05, "lfc": 0.58}}}
        (d / "project.json").write_text(json.dumps(meta, indent=1))
        return Project(pid)

    @staticmethod
    def list() -> list[dict]:
        ROOT.mkdir(parents=True, exist_ok=True)
        out = []
        for p in ROOT.iterdir():
            f = p / "project.json"
            if f.exists():
                try:
                    out.append(json.loads(f.read_text()))
                except json.JSONDecodeError:
                    continue
        return sorted(out, key=lambda m: -m.get("updated", 0))

    def delete(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---- metadata -------------------------------------------------------------------
    @property
    def meta(self) -> dict:
        return json.loads((self.dir / "project.json").read_text())

    def update_meta(self, fn) -> dict:
        with _lock(self.id):
            m = self.meta
            fn(m)
            m["updated"] = time.time()
            tmp = self.dir / "project.json.tmp"
            tmp.write_text(json.dumps(clean_json(m), indent=1))
            tmp.replace(self.dir / "project.json")
            return m

    def set_step(self, step: str, status: str, **extra) -> None:
        def f(m):
            m["steps"].setdefault(step, {})
            m["steps"][step].update({"status": status, "at": time.time(), **extra})
        self.update_meta(f)

    def invalidate_from(self, step: str) -> None:
        """Mark the given step and everything after it as stale (results kept but outdated)."""
        idx = STEPS.index(step)

        def f(m):
            for s in STEPS[idx:]:
                st = m["steps"].get(s, {})
                if st.get("status") == "done":
                    st["status"] = "stale"
        self.update_meta(f)

    @property
    def settings(self) -> dict:
        return self.meta["settings"]

    def update_settings(self, **kw) -> dict:
        def f(m):
            m["settings"].update(kw)
        return self.update_meta(f)["settings"]

    # ---- artifacts ------------------------------------------------------------------
    def path(self, name: str) -> Path:
        p = (self.dir / "results" / name).resolve()
        if not str(p).startswith(str((self.dir / "results").resolve())):
            raise ValueError("bad artifact path")
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def save_json(self, name: str, obj: Any) -> None:
        p = self.path(name + ".json")
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(clean_json(obj)))
        tmp.replace(p)

    def load_json(self, name: str, default: Any = None) -> Any:
        p = self.path(name + ".json")
        if not p.exists():
            return default
        return json.loads(p.read_text())

    def save_obj(self, name: str, obj: Any) -> None:
        with open(self.path(name + ".pkl"), "wb") as fh:
            pickle.dump(obj, fh)

    def load_obj(self, name: str, default: Any = None) -> Any:
        p = self.path(name + ".pkl")
        if not p.exists():
            return default
        with open(p, "rb") as fh:
            return pickle.load(fh)

    def has(self, name: str) -> bool:
        return self.path(name + ".pkl").exists() or self.path(name + ".json").exists()

    # ---- convenience ------------------------------------------------------------------
    def counts(self) -> pd.DataFrame:
        c = self.load_obj("counts")
        if c is None:
            raise RuntimeError("No data uploaded yet")
        return c

    def samples(self) -> pd.DataFrame:
        s = self.load_obj("samples")
        if s is None:
            raise RuntimeError("No sample sheet uploaded yet")
        return s

    def active_samples(self) -> list[str]:
        ex = set(self.settings.get("excluded", []))
        return [s for s in self.samples().index if s not in ex]
