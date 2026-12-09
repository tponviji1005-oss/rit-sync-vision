"""
RIT Sync Vision - Login throttling.

After LOGIN_MAX_FAILURES failed logins for the same account from the same client within
LOGIN_LOCKOUT_MINUTES, further attempts are refused with 429 until the window passes.
A successful login clears the counter. In memory: one process, reset on restart.
"""

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

from backend.app.core.config import settings


class LoginThrottle:
    def __init__(self):
        self._failures: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _window(self) -> float:
        return settings.LOGIN_LOCKOUT_MINUTES * 60.0

    def _prune(self, key, now: float) -> Deque[float]:
        q = self._failures[key]
        while q and now - q[0] > self._window():
            q.popleft()
        return q

    def retry_after(self, username: str, client: str) -> int:
        """Seconds until another attempt is allowed (0 = allowed now)."""
        key = (username.strip().lower(), client)
        now = time.monotonic()
        with self._lock:
            q = self._prune(key, now)
            if len(q) < settings.LOGIN_MAX_FAILURES:
                return 0
            return max(1, int(self._window() - (now - q[0])))

    def failed(self, username: str, client: str) -> None:
        with self._lock:
            self._failures[(username.strip().lower(), client)].append(time.monotonic())

    def succeeded(self, username: str, client: str) -> None:
        with self._lock:
            self._failures.pop((username.strip().lower(), client), None)


login_throttle = LoginThrottle()
