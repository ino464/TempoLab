"""Simple in-memory rate limits, so nobody can drain the DeepSeek balance.

Counts live in this process, which is fine for a single Fly machine. They
reset when the machine restarts, so the daily cap is a backstop rather than
an exact budget; DeepSeek's prepaid balance is the hard limit.
"""

import time
from collections import deque
from collections.abc import Callable
from threading import Lock

HOUR = 60 * 60
DAY = 24 * HOUR


class RateLimiter:
    """Sliding-window limits: per client (by IP) and for everyone together."""

    def __init__(
        self,
        per_client: int,
        client_window: float,
        total: int,
        total_window: float,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.per_client = per_client
        self.client_window = client_window
        self.total = total
        self.total_window = total_window
        self._clock = clock
        self._clients: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = Lock()

    def check(self, client: str) -> str | None:
        """Record a request and return None, or say why it's over a limit.

        Refused requests are not recorded, so waiting is enough to recover.
        """
        with self._lock:
            now = self._clock()
            _drop_older_than(self._all, now - self.total_window)
            hits = self._clients.setdefault(client, deque())
            _drop_older_than(hits, now - self.client_window)
            if len(self._all) >= self.total:
                return "TempoLab has reached its coaching limit for today."
            if len(hits) >= self.per_client:
                return "You've asked for a lot of coaching. Try again later."
            hits.append(now)
            self._all.append(now)
            self._forget_idle_clients(now)
            return None

    def _forget_idle_clients(self, now: float) -> None:
        if len(self._clients) < 1000:
            return
        cutoff = now - self.client_window
        for client in [c for c, hits in self._clients.items() if hits[-1] < cutoff]:
            del self._clients[client]


def _drop_older_than(hits: deque[float], cutoff: float) -> None:
    while hits and hits[0] <= cutoff:
        hits.popleft()
