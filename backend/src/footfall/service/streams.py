"""Bounds on live-stream subscribers, so open connections cannot exhaust the process."""

import threading
from collections import Counter


class StreamLimiter:
    def __init__(self, per_session: int = 8, total: int = 32) -> None:
        self._per_session = per_session
        self._total = total
        self._lock = threading.Lock()
        self._open: Counter[str] = Counter()

    def acquire(self, session_id: str) -> bool:
        with self._lock:
            if self._open[session_id] >= self._per_session or sum(self._open.values()) >= self._total:
                return False
            self._open[session_id] += 1
            return True

    def release(self, session_id: str) -> None:
        with self._lock:
            self._open[session_id] -= 1
            if self._open[session_id] <= 0:
                del self._open[session_id]
