"""Bounded in-process token buckets; keys never contain raw IPs or emails."""

import hashlib
import hmac
import threading
import time
from collections.abc import Callable
from typing import Protocol


class RateLimiter(Protocol):
    def allow(self, namespace: str, identity: str, limit: int, window: float) -> bool: ...


class MemoryRateLimiter:
    def __init__(self, secret: str, clock: Callable[[], float] = time.monotonic):
        self.secret = secret.encode()
        self.clock = clock
        self.buckets: dict[str, tuple[float, float, float]] = {}
        self.lock = threading.Lock()

    def allow(self, namespace: str, identity: str, limit: int, window: float) -> bool:
        key = hmac.new(self.secret, f"{namespace}:{identity}".encode(), hashlib.sha256).hexdigest()
        instant = self.clock()
        with self.lock:
            if len(self.buckets) >= 10000:
                self.buckets = {k: v for k, v in self.buckets.items() if instant - v[1] < v[2]}
                if key not in self.buckets and len(self.buckets) >= 10000:
                    return False
            tokens, touched, _ = self.buckets.get(key, (float(limit), instant, window))
            tokens = min(float(limit), tokens + (instant - touched) * limit / window)
            allowed = tokens >= 1
            self.buckets[key] = (tokens - 1 if allowed else tokens, instant, window)
            return allowed
