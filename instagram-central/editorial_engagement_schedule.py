"""Drive engagement collection independently of HTTP or an open browser."""
from threading import Event
import time


class Schedule:
    def __init__(self, worker, refresh, eligible_targets, *, wall=time.time,
                 monotonic=time.monotonic):
        self.worker, self.refresh = worker, refresh
        self.eligible_targets = eligible_targets
        self.wall, self.monotonic = wall, monotonic
        self.stop, self.wake = Event(), Event()
        self.next_scan = None

    def request(self, target, *, reason):
        # The HTTP caller must resolve permissions and identity before this call.
        if reason in ("open", "periodic"):
            checked = self.worker.status(target)["lastSuccessfulCheck"]
            if checked is not None and 0 <= self.wall() - checked < self.refresh.interval:
                return "fresh"
        result = self.refresh.request(target, reason=reason)
        if result == "queued":
            self.wake.set()
        return result

    def tick(self):
        now = self.monotonic()
        if self.next_scan is None or now >= self.next_scan:
            self.next_scan = now + self.refresh.interval
            try:
                targets = tuple(self.eligible_targets())
                for target in targets:
                    self.request(target, reason="periodic")
            except Exception:
                # A temporarily unavailable registry cannot stop manual collection.
                # Never log exceptions which may contain connection details.
                pass
        return self.worker.step()

    def run(self):
        self.worker.initialize()
        while not self.stop.is_set():
            self.wake.clear()
            if not self.tick():
                # Retry claimed work after provider backoff without another visit.
                self.wake.wait(1)

    def close(self):
        self.stop.set()
        self.wake.set()
