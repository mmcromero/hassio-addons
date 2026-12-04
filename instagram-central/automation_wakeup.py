"""Durable event outbox and signed wakeup delivery for the private n8n adapter."""
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

N8N_WEBHOOK_URL = "http://a0d7b954-n8n:5678/webhook/central-instagram-wakeup"
N8N_WEBHOOK_TIMEOUT_SECONDS = 3
DISPATCH_SIGNATURE_MAX_AGE_SECONDS = 300
_EVENT_NAME = "instagram.inbound.available"
_DISPATCH_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{32,128}")
_SIGNATURE_PATTERN = re.compile(r"[a-f0-9]{64}")
_TERMINAL_STATES = {"completed", "ignored"}


def _utc_now():
    return datetime.now(timezone.utc)


def ensure_schema(conn):
    """Create the durable outbox without changing existing inbound records."""
    conn.execute("""CREATE TABLE IF NOT EXISTS automation_outbox (
      dispatch_id TEXT PRIMARY KEY,
      recipient_id TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      message_id TEXT NOT NULL,
      state TEXT NOT NULL DEFAULT 'pending'
        CHECK(state IN ('pending','sending','awaiting_ack','claimed','completed','ignored')),
      attempts INTEGER NOT NULL DEFAULT 0,
      next_attempt_at TEXT NOT NULL,
      lease_until TEXT,
      last_error TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      completed_at TEXT,
      UNIQUE(recipient_id,sender_id,message_id)
    )""")
    conn.execute("""CREATE INDEX IF NOT EXISTS automation_outbox_due
      ON automation_outbox(state,next_attempt_at,lease_until,created_at)""")


def enqueue(conn, recipient_id, sender_id, message_id):
    """Create one durable dispatch only for a newly persisted inbound message."""
    now = _utc_now().isoformat()
    dispatch_id = secrets.token_urlsafe(24)
    cursor = conn.execute("""INSERT INTO automation_outbox
      (dispatch_id,recipient_id,sender_id,message_id,state,attempts,
       next_attempt_at,created_at,updated_at)
      VALUES(?,?,?,?, 'pending',0,?,?,?)
      ON CONFLICT(recipient_id,sender_id,message_id) DO NOTHING""",
      (dispatch_id, recipient_id, sender_id, message_id, now, now, now))
    if cursor.rowcount == 1:
        return dispatch_id
    row = conn.execute("""SELECT dispatch_id FROM automation_outbox
      WHERE recipient_id=? AND sender_id=? AND message_id=?""",
      (recipient_id, sender_id, message_id)).fetchone()
    return row[0] if row else None


class AutomationWakeup:
    """Deliver persisted outbox rows and resume them after process restarts."""

    def __init__(self, settings, database, *, opener=None, logger=None,
                 completion_timeout_seconds=130, retry_initial_seconds=1,
                 retry_max_seconds=30):
        self._settings = settings
        self._database = database
        self._opener = opener or urlopen
        self._logger = logger or logging.getLogger("instagram-central")
        self._completion_timeout = completion_timeout_seconds
        self._retry_initial = retry_initial_seconds
        self._retry_max = retry_max_seconds
        self._send_lease_seconds = N8N_WEBHOOK_TIMEOUT_SECONDS + 5
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._completed = threading.Event()
        self._lock = threading.Lock()
        self._active_dispatch_id = None

    @staticmethod
    def signature(secret, dispatch_id, timestamp):
        canonical = "%s\n%s\n%s" % (_EVENT_NAME, dispatch_id, timestamp)
        return hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"),
                        hashlib.sha256).hexdigest()

    def notify(self):
        """Wake the worker; SQLite remains the source of truth."""
        self._wake.set()

    def verify(self, data, cfg=None):
        """Verify a short-lived signature and an existing non-terminal outbox row."""
        if not isinstance(data, dict) or set(data) != {
                "event", "dispatchId", "timestamp", "signature"}:
            return False
        dispatch_id = data.get("dispatchId")
        timestamp = data.get("timestamp")
        signature = data.get("signature")
        if (data.get("event") != _EVENT_NAME or
                not isinstance(dispatch_id, str) or
                not _DISPATCH_ID_PATTERN.fullmatch(dispatch_id) or
                not isinstance(timestamp, str) or
                not re.fullmatch(r"[0-9]{10}", timestamp) or
                not isinstance(signature, str) or
                not _SIGNATURE_PATTERN.fullmatch(signature)):
            return False
        if abs(int(time.time()) - int(timestamp)) > DISPATCH_SIGNATURE_MAX_AGE_SECONDS:
            return False
        current = self._settings() if cfg is None else cfg
        secret = current.get("bridge_secret") if isinstance(current, dict) else None
        if not isinstance(secret, str) or len(secret) < 32:
            return False
        expected = self.signature(secret, dispatch_id, timestamp)
        if not hmac.compare_digest(signature, expected):
            return False
        with self._database() as conn:
            row = conn.execute(
                "SELECT state FROM automation_outbox WHERE dispatch_id=?",
                (dispatch_id,)).fetchone()
        return row is not None and row[0] not in _TERMINAL_STATES

    def complete(self, dispatch_id):
        """Complete only a processed or explicitly ignored outbox event."""
        if not isinstance(dispatch_id, str) or not _DISPATCH_ID_PATTERN.fullmatch(dispatch_id):
            return False
        now = _utc_now()
        now_iso = now.isoformat()
        accepted = False
        with self._database() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""SELECT o.state,i.processed_at,i.claim_until,
                    COALESCE(h.state,'bot'),i.message_id
                FROM automation_outbox o
                LEFT JOIN inbound i ON i.recipient_id=o.recipient_id
                  AND i.sender_id=o.sender_id AND i.message_id=o.message_id
                LEFT JOIN handoff h ON h.recipient_id=o.recipient_id
                  AND h.sender_id=o.sender_id
                WHERE o.dispatch_id=?""", (dispatch_id,)).fetchone()
            if row is None:
                return False
            state, processed_at, claim_until, handoff_state, message_id = row
            if state in _TERMINAL_STATES:
                accepted = True
            elif processed_at is not None:
                conn.execute("""UPDATE automation_outbox
                    SET state='completed',lease_until=NULL,last_error=NULL,
                        completed_at=?,updated_at=? WHERE dispatch_id=?""",
                    (now_iso, now_iso, dispatch_id))
                accepted = True
            elif message_id is None or handoff_state != "bot":
                conn.execute("""UPDATE automation_outbox
                    SET state='ignored',lease_until=NULL,last_error=NULL,
                        completed_at=?,updated_at=? WHERE dispatch_id=?""",
                    (now_iso, now_iso, dispatch_id))
                accepted = True
            elif claim_until:
                try:
                    if datetime.fromisoformat(claim_until.replace("Z", "+00:00")) > now:
                        return False
                except (TypeError, ValueError):
                    return False
        if accepted:
            with self._lock:
                if self._active_dispatch_id == dispatch_id:
                    self._completed.set()
            self._wake.set()
        return accepted

    def send_once(self, dispatch_id):
        """Send only a generic event and a temporary HMAC signature."""
        if not isinstance(dispatch_id, str) or not _DISPATCH_ID_PATTERN.fullmatch(dispatch_id):
            return "invalid_dispatch"
        cfg = self._settings()
        secret = cfg.get("bridge_secret") if isinstance(cfg, dict) else None
        if not isinstance(secret, str) or len(secret) < 32:
            return "not_configured"
        timestamp = str(int(time.time()))
        payload = json.dumps({
            "event": _EVENT_NAME,
            "dispatchId": dispatch_id,
            "timestamp": timestamp,
            "signature": self.signature(secret, dispatch_id, timestamp),
        }, separators=(",", ":")).encode("utf-8")
        request = Request(
            N8N_WEBHOOK_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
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

    def _claim_next_due(self):
        now = _utc_now()
        now_iso = now.isoformat()
        lease_until = (now + timedelta(seconds=self._send_lease_seconds)).isoformat()
        with self._database() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""SELECT o.dispatch_id,o.attempts
                FROM automation_outbox o
                WHERE ((o.state='pending' AND o.next_attempt_at<=?)
                   OR (o.state IN ('sending','awaiting_ack','claimed')
                       AND o.lease_until IS NOT NULL AND o.lease_until<=?))
                  AND NOT EXISTS (SELECT 1 FROM automation_outbox prior
                    WHERE prior.recipient_id=o.recipient_id
                      AND prior.sender_id=o.sender_id
                      AND (prior.created_at<o.created_at OR
                           (prior.created_at=o.created_at AND prior.rowid<o.rowid))
                      AND prior.state NOT IN ('completed','ignored'))
                ORDER BY o.created_at,o.rowid LIMIT 1""", (now_iso, now_iso)).fetchone()
            if row is None:
                return None
            dispatch_id, attempts = row[0], row[1] + 1
            conn.execute("""UPDATE automation_outbox SET state='sending',attempts=?,
                lease_until=?,last_error=NULL,updated_at=?
                WHERE dispatch_id=? AND state NOT IN ('completed','ignored')""",
                (attempts, lease_until, now_iso, dispatch_id))
        return dispatch_id, attempts

    def _mark_awaiting_ack(self, dispatch_id):
        now = _utc_now()
        now_iso = now.isoformat()
        lease_until = (now + timedelta(seconds=self._completion_timeout)).isoformat()
        with self._database() as conn:
            conn.execute("""UPDATE automation_outbox SET state='awaiting_ack',
                lease_until=?,updated_at=? WHERE dispatch_id=? AND state='sending'""",
                (lease_until, now_iso, dispatch_id))

    def _retry_delay(self, attempts):
        return min(self._retry_initial * (2 ** max(0, attempts - 1)), self._retry_max)

    def _schedule_retry(self, dispatch_id, attempts, reason):
        now = _utc_now()
        now_iso = now.isoformat()
        delay = self._retry_delay(attempts)
        next_attempt = (now + timedelta(seconds=delay)).isoformat()
        safe_reason = re.sub(r"[^A-Za-z0-9_]", "", str(reason))[:80] or "delivery_failed"
        with self._database() as conn:
            conn.execute("""UPDATE automation_outbox SET state='pending',
                next_attempt_at=?,lease_until=NULL,last_error=?,updated_at=?
                WHERE dispatch_id=? AND state NOT IN ('completed','ignored')""",
                (next_attempt, safe_reason, now_iso, dispatch_id))
        return delay

    def _is_terminal(self, dispatch_id):
        with self._database() as conn:
            row = conn.execute(
                "SELECT state FROM automation_outbox WHERE dispatch_id=?",
                (dispatch_id,)).fetchone()
        return row is None or row[0] in _TERMINAL_STATES

    def _next_wait_seconds(self):
        with self._database() as conn:
            values = [row[0] for row in conn.execute("""SELECT o.next_attempt_at
                FROM automation_outbox o WHERE o.state='pending'
                  AND NOT EXISTS (SELECT 1 FROM automation_outbox prior
                    WHERE prior.recipient_id=o.recipient_id
                      AND prior.sender_id=o.sender_id
                      AND (prior.created_at<o.created_at OR
                           (prior.created_at=o.created_at AND prior.rowid<o.rowid))
                      AND prior.state NOT IN ('completed','ignored'))
                UNION ALL
                SELECT o.lease_until FROM automation_outbox o
                WHERE o.state IN ('sending','awaiting_ack','claimed')
                  AND o.lease_until IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM automation_outbox prior
                    WHERE prior.recipient_id=o.recipient_id
                      AND prior.sender_id=o.sender_id
                      AND (prior.created_at<o.created_at OR
                           (prior.created_at=o.created_at AND prior.rowid<o.rowid))
                      AND prior.state NOT IN ('completed','ignored'))""")]
        moments = []
        for value in values:
            try:
                moments.append(datetime.fromisoformat(value.replace("Z", "+00:00")))
            except (TypeError, ValueError):
                continue
        if not moments:
            return None
        return max(0.05, (min(moments) - _utc_now()).total_seconds())

    def run(self):
        """Deliver due outbox rows in order and retry after failure or missing ACK."""
        while not self._stop.is_set():
            self._wake.clear()
            item = self._claim_next_due()
            if item is None:
                self._wake.wait(self._next_wait_seconds())
                continue
            dispatch_id, attempts = item
            with self._lock:
                self._active_dispatch_id = dispatch_id
                self._completed.clear()
            result = self.send_once(dispatch_id)
            if result == "sent":
                self._mark_awaiting_ack(dispatch_id)
                completed = self._completed.wait(self._completion_timeout)
                if not completed and not self._is_terminal(dispatch_id):
                    self._logger.warning("Instagram n8n outbox retry: reason=ack_timeout")
                    self._schedule_retry(dispatch_id, attempts, "ack_timeout")
            else:
                if result == "not_configured":
                    self._logger.warning("Instagram n8n outbox waiting: reason=bridge_secret_unavailable")
                else:
                    self._logger.warning("Instagram n8n outbox retry: reason=%s", result)
                self._schedule_retry(dispatch_id, attempts, result)
            with self._lock:
                if self._active_dispatch_id == dispatch_id:
                    self._active_dispatch_id = None

    def stop(self):
        self._stop.set()
        self._wake.set()
        self._completed.set()
