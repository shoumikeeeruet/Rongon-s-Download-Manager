import threading
import time


class RateLimiter:
    """Token bucket shared by many threads. rate = bytes per second, 0 = no limit."""

    def __init__(self, rate=0):
        self._lock = threading.Lock()
        self.rate = rate
        self._tokens = 0.0
        self._last = time.monotonic()

    def set_rate(self, rate):
        with self._lock:
            self.rate = max(0, int(rate or 0))
            self._tokens = 0.0
            self._last = time.monotonic()

    def consume(self, n, stop_event=None):
        rate = self.rate
        if rate <= 0:
            return
        with self._lock:
            now = time.monotonic()
            self._tokens = min(rate * 0.5, self._tokens + (now - self._last) * rate)
            self._last = now
            self._tokens -= n
            deficit = -self._tokens if self._tokens < 0 else 0.0
        if deficit > 0:
            wait = deficit / rate
            end = time.monotonic() + wait
            while True:
                left = end - time.monotonic()
                if left <= 0 or (stop_event is not None and stop_event.is_set()):
                    break
                time.sleep(min(left, 0.2))
