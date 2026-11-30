"""Per-visitor request budgets for the public demo, checked before any upload is read or any run starts.

A visitor is identified by the connecting IP address. ``X-Forwarded-For`` is believed only when the connection
comes from a configured proxy (for example Caddy on the same machine), and then only its last entry, the one that
proxy added. This is a single-process limit: it protects one server, not a fleet.
"""

import ipaddress
import math
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable

from starlette.requests import Request

_MAX_CLIENTS = 10_000  # bounded memory: the oldest idle visitors are forgotten first


class RateLimitedError(Exception):
    """Too many expensive requests from one visitor."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("too many requests from this address; try again later")
        self.retry_after = retry_after


def client_key(request: Request, trusted_proxies: frozenset[str]) -> str:
    peer = request.client.host if request.client else "unknown"
    if peer in trusted_proxies:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        try:
            return str(ipaddress.ip_address(forwarded))
        except ValueError:
            return peer
    return peer


class RateLimiter:
    """A sliding window: at most ``limit`` requests per ``window`` seconds for each key."""

    def __init__(self, limit: int, window: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._limit, self._window, self._clock = limit, window, clock
        self._lock = threading.Lock()
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def admit(self, key: str) -> None:
        """Count a request, or raise RateLimitedError with the seconds until one is allowed again."""
        now = self._clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            self._hits.move_to_end(key)
            while hits and hits[0] <= now - self._window:
                hits.popleft()
            if len(hits) >= self._limit:
                raise RateLimitedError(max(math.ceil(hits[0] + self._window - now), 1))
            hits.append(now)
            while len(self._hits) > _MAX_CLIENTS:
                self._hits.popitem(last=False)
