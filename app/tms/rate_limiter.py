from collections import deque
from threading import Lock
import time


class TokenBucket:
    """Token refill plus a rolling cap, including retries."""

    def __init__(self, limit=30):
        self.limit = min(30, max(1, limit))
        self.tokens = self.limit
        self.last = time.monotonic()
        self.history = deque()
        self.lock = Lock()
        self.until = 0

    def pause(self, seconds):
        with self.lock:
            self.until = max(self.until, time.monotonic() + seconds)

    def acquire(self):
        while True:
            with self.lock:
                now = time.monotonic()
                self.tokens = min(
                    self.limit, self.tokens + (now - self.last) * self.limit / 60
                )
                self.last = now
                while self.history and now - self.history[0] >= 60:
                    self.history.popleft()
                delay = max(self.until - now, (1 - self.tokens) * 60 / self.limit)
                if len(self.history) >= self.limit:
                    delay = max(delay, self.history[0] + 60 - now)
                if delay <= 0:
                    self.history.append(now)
                    self.tokens -= 1
                    return
            time.sleep(delay)


_buckets = {}
_lock = Lock()


def bucket(tenant, limit):
    with _lock:
        return _buckets.setdefault(tenant, TokenBucket(limit))
