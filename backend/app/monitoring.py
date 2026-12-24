"""Journalisation horodatée (JSON lines) et mesure de latence (moyenne, P95) par point d'accès."""
import json
import logging
import threading
import time
from collections import deque, defaultdict

import numpy as np

from . import db
from .config import LOG_DIR
from .feature_store import iso

_logger = logging.getLogger("organic")
_logger.setLevel(logging.INFO)
_fh = logging.FileHandler(LOG_DIR / "app.jsonl", encoding="utf-8")
_fh.setFormatter(logging.Formatter("%(message)s"))
_logger.addHandler(_fh)


def log_event(kind: str, **fields):
    """Trace horodatée UTC ; ne contient jamais d'identifiant brut (pseudonymes uniquement)."""
    _logger.info(json.dumps({"ts": iso(), "kind": kind, **fields}, ensure_ascii=False, default=str))


class Latency:
    def __init__(self, maxlen=20000):
        self.buf = defaultdict(lambda: deque(maxlen=maxlen))
        self.pending = deque()
        self.lock = threading.Lock()
        self.started = time.time()
        self.n_total = 0
        self.n_err = 0
        self.db_total = 0
        self.db_err = 0

    def record(self, path, method, status, ms):
        with self.lock:
            self.buf[path].append((time.time(), ms, status))
            self.pending.append((path, method, status, ms, iso()))
            self.n_total += 1
            self.n_err += int(status >= 500)

    def flush(self):
        with self.lock:
            rows = list(self.pending)
            self.pending.clear()
        if rows:
            with db.tx() as c:
                c.executemany("INSERT INTO request_log(path,method,status,ms,ts) VALUES (?,?,?,?,?)", rows)

    def summary(self, window_s=None, last_n=20000):
        """Statistiques tous workers confondus : tampons vidés dans request_log (toutes les 2 s) + tampon local
        non encore vidé. Repli sur la mémoire locale si la base est indisponible."""
        try:
            with self.lock:
                pend = [(p, ms, st) for p, _m, st, ms, _ts in self.pending]
            rows = db.q("SELECT path, ms, status FROM request_log ORDER BY id DESC LIMIT ?", (last_n,))
            by = defaultdict(list)
            for r in rows:
                by[r["path"]].append(r["ms"])
            for p, ms, _st in pend:
                by[p].append(ms)
            tot = db.q1("SELECT COUNT(*) n, COALESCE(SUM(status>=500),0) e FROM request_log")
            self.db_total, self.db_err = tot["n"] + len(pend), tot["e"] + sum(st >= 500 for *_x, st in pend)
            return {p: self._stats(np.array(v)) for p, v in by.items() if v}
        except Exception:
            return self._local_summary(window_s)

    @staticmethod
    def _stats(ms):
        return {"n": int(len(ms)), "mean_ms": float(ms.mean()), "p50_ms": float(np.percentile(ms, 50)),
                "p95_ms": float(np.percentile(ms, 95)), "p99_ms": float(np.percentile(ms, 99)), "max_ms": float(ms.max())}

    def _local_summary(self, window_s=None):
        out = {}
        now = time.time()
        with self.lock:
            items = {p: list(d) for p, d in self.buf.items()}
        for p, vals in items.items():
            ms = np.array([v[1] for v in vals if window_s is None or now - v[0] <= window_s])
            if len(ms) == 0:
                continue
            out[p] = self._stats(ms)
        return out


LATENCY = Latency()


def _flusher():
    while True:
        time.sleep(2)
        try:
            LATENCY.flush()
        except Exception as e:  # pragma: no cover
            _logger.error(json.dumps({"ts": iso(), "kind": "flush_error", "error": str(e)}))


threading.Thread(target=_flusher, daemon=True).start()
