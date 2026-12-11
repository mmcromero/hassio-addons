"""Thread-safe refresh policy shared by periodic, open and manual requests."""
from dataclasses import dataclass
from threading import Lock
import time
from uuid import uuid4


@dataclass
class _Target:
    last_success: int | None = None
    retry_at: float = 0
    due_at: float = 0
    failure: bool = False
    partial: bool = False
    queued: str | None = None
    ticket: str | None = None


@dataclass(frozen=True)
class Job:
    target: tuple[str, str | None]
    ticket: str


class Refresh:
    """A caller authorizes targets, calls request, and runs claimed jobs off UI."""

    def __init__(self, *, interval=900, cooldown=45, monotonic=time.monotonic,
                 wall=time.time):
        if not 0 < cooldown <= interval:
            raise ValueError("invalid refresh intervals")
        self.interval, self.cooldown = interval, cooldown
        self.monotonic, self.wall = monotonic, wall
        self.lock = Lock()
        self.targets = {}
        self.rate_limit_until = 0

    def request(self, target, *, reason):
        if reason not in ("periodic", "open", "manual"):
            raise ValueError("invalid refresh reason")
        with self.lock:
            state = self.targets.setdefault(target, _Target())
            now = self.monotonic()
            if state.ticket:
                return "running"
            if state.queued:
                if reason == "manual":
                    state.queued = "manual"
                return "queued"
            if now < max(state.retry_at, self.rate_limit_until):
                return "cooldown"
            if reason != "manual" and now < state.due_at:
                return "fresh"
            state.queued = reason
            return "queued"

    def claim(self):
        with self.lock:
            if (self.monotonic() < self.rate_limit_until or
                    any(v.ticket for v in self.targets.values())):
                return None
            pending = [(k, v) for k, v in self.targets.items() if v.queued]
            if not pending:
                return None
            target, state = min(pending, key=lambda item: item[1].queued != "manual")
            state.queued = None
            state.ticket = uuid4().hex
            return Job(target, state.ticket)

    def finish(self, job, *, success, partial=False, retry_after=0):
        with self.lock:
            state = self.targets.get(job.target)
            if not state or state.ticket != job.ticket:
                return False
            now = self.monotonic()
            state.ticket = None
            state.failure = not success
            state.partial = success and partial
            if success:
                state.last_success = int(self.wall())
            if retry_after > 0:
                self.rate_limit_until = max(self.rate_limit_until, now + retry_after)
            wait = max(self.cooldown, retry_after)
            state.retry_at = now + wait
            state.due_at = now + (self.interval if success else wait)
            return True

    def status(self, target):
        with self.lock:
            state = self.targets.get(target, _Target())
            return {
                "lastSuccessfulCheck": state.last_success,
                "state": ("refreshing" if state.ticket else
                          "queued" if state.queued else
                          "stale_error" if state.failure else
                          "partial" if state.partial else
                          "ready" if state.last_success is not None else "initial"),
            }
