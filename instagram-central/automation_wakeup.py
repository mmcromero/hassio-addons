"""Event-driven wakeup delivery to the private n8n Instagram adapter."""
import hmac
import json
import logging
import re
import secrets
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

N8N_WEBHOOK_URL = "http://a0d7b954-n8n:5678/webhook/central-instagram-wakeup"
N8N_WEBHOOK_TIMEOUT_SECONDS = 3
_EVENT_NAME = "instagram.inbound.available"
_DISPATCH_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{32,128}")


class AutomationWakeup:
    """Coalesce inbound events, retry delivery, and wait for queue-drained ACK."""

    def __init__(self, settings, *, opener=None, logger=None,
                 completion_timeout_seconds=130, retry_initial_seconds=1,
                 retry_max_seconds=30):
        self._settings = settings
        self._opener = opener or urlopen
        self._logger = logger or logging.getLogger("instagram-central")
        self._completion_timeout = completion_timeout_seconds
        self._retry_initial = retry_initial_seconds
        self._retry_max = retry_max_seconds
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._completed = threading.Event()
        self._lock = threading.Lock()
        self._active_dispatch_id = None
        self._last_completed_dispatch_id = None

    def notify(self):
        """Signal that the durable inbound queue may contain new work."""
        self._wake.set()

    def complete(self, dispatch_id):
        """Accept only the active dispatch ID; duplicate completion is idempotent."""
        if not isinstance(dispatch_id, str) or not _DISPATCH_ID_PATTERN.fullmatch(dispatch_id):
            return False
        with self._lock:
            if (self._active_dispatch_id is not None and
                    hmac.compare_digest(self._active_dispatch_id, dispatch_id)):
                self._completed.set()
                return True
            if (self._last_completed_dispatch_id is not None and
                    hmac.compare_digest(self._last_completed_dispatch_id, dispatch_id)):
                return True
        return False

    def send_once(self, dispatch_id):
        """POST a generic wakeup; never include message text or customer identifiers."""
        if not isinstance(dispatch_id, str) or not _DISPATCH_ID_PATTERN.fullmatch(dispatch_id):
            return "invalid_dispatch"
        cfg = self._settings()
        secret = cfg.get("bridge_secret") if isinstance(cfg, dict) else None
        if not isinstance(secret, str) or len(secret) < 32:
            return "not_configured"
        payload = json.dumps(
            {"event": _EVENT_NAME, "dispatchId": dispatch_id},
            separators=(",", ":"),
        ).encode("utf-8")
        request = Request(
            N8N_WEBHOOK_URL,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "X-Instagram-Bridge-Secret": secret,
            },
            method="POST",
        )
        try:
            with self._opener(request, timeout=N8N_WEBHOOK_TIMEOUT_SECONDS) as response:
                status = getattr(response, "status", None)
                if status is None:
                    status = response.getcode()
        except HTTPError as exc:
            return "http_%s" % exc.code
        except Exception as exc:
            return type(exc).__name__
        if isinstance(status, int) and 200 <= status < 300:
            return "sent"
        return "http_%s" % status if isinstance(status, int) else "invalid_response"

    def stop(self):
        self._stop.set()
        self._wake.set()
        self._completed.set()

    def run(self):
        """Wait for events; retry unaccepted notifications and unfinished drains."""
        while not self._stop.is_set():
            self._wake.wait()
            if self._stop.is_set():
                break
            self._wake.clear()
            dispatch_id = secrets.token_urlsafe(24)
            with self._lock:
                self._active_dispatch_id = dispatch_id
                self._completed.clear()

            delay = self._retry_initial
            sent = False
            while not self._stop.is_set():
                result = self.send_once(dispatch_id)
                if result == "sent" or self._completed.is_set():
                    sent = True
                    break
                if result == "not_configured":
                    self._logger.warning("Instagram n8n wakeup skipped: bridge secret unavailable")
                    break
                self._logger.warning("Instagram n8n wakeup retry: reason=%s", result)
                if self._stop.wait(delay):
                    break
                delay = min(delay * 2, self._retry_max)

            if self._stop.is_set():
                with self._lock:
                    if self._active_dispatch_id == dispatch_id:
                        self._active_dispatch_id = None
                break
            if not sent:
                with self._lock:
                    if self._active_dispatch_id == dispatch_id:
                        self._active_dispatch_id = None
                continue

            completed = self._completed.wait(self._completion_timeout)
            if not completed:
                completed = self._completed.is_set()
            if self._stop.is_set():
                break
            with self._lock:
                if self._active_dispatch_id == dispatch_id:
                    if completed:
                        self._last_completed_dispatch_id = dispatch_id
                    self._active_dispatch_id = None
            if not completed:
                self._logger.warning("Instagram n8n queue drain timeout; scheduling a new wakeup")
                self._wake.set()
