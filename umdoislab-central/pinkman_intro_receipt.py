"""Candidate shared receipt for a one-time Pinkman introduction (SQLite)."""
from dataclasses import dataclass
import math
import sqlite3
import uuid

SCHEMA = """CREATE TABLE IF NOT EXISTS pinkman_intro_receipts (
 channel TEXT NOT NULL CHECK(channel IN ('whatsapp','instagram')),
 account_ref TEXT NOT NULL,
 conversation_ref TEXT NOT NULL,
 inbound_ref TEXT NOT NULL,
 claim_id TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('reserved','dispatching','accepted')),
 reserve_until REAL NOT NULL,
 PRIMARY KEY(channel, account_ref, conversation_ref)
)"""

@dataclass(frozen=True)
class Claim:
    channel: str
    account: str
    conversation: str
    inbound: str
    claim_id: str

    def params(self):
        return self.channel, self.account, self.conversation, self.inbound, self.claim_id

KEY = "channel=? AND account_ref=? AND conversation_ref=? AND inbound_ref=? AND claim_id=?"

def reserve(db, channel, account, conversation, inbound, now, *, lease_seconds=120):
    """Call only within the existing authorization boundary; commit before returning."""
    if channel not in ("whatsapp", "instagram"):
        raise ValueError("invalid channel")
    if not all(isinstance(x, str) and 0 < len(x) <= 256 for x in (account, conversation, inbound)):
        raise ValueError("invalid identity")
    if not math.isfinite(now) or not 1 <= lease_seconds <= 600:
        raise ValueError("invalid lease")
    claim = Claim(channel, account, conversation, inbound, uuid.uuid4().hex)
    result = db.execute("""INSERT INTO pinkman_intro_receipts VALUES (?,?,?,?,?,'reserved',?)
        ON CONFLICT(channel,account_ref,conversation_ref) DO UPDATE SET
        inbound_ref=excluded.inbound_ref, claim_id=excluded.claim_id,
        state=excluded.state, reserve_until=excluded.reserve_until
        WHERE pinkman_intro_receipts.state='reserved'
          AND pinkman_intro_receipts.reserve_until<=?""",
        (*claim.params(), now + lease_seconds, now))
    return claim if result.rowcount == 1 else None

def before_send(db, claim, now):
    """Commit this transition before calling the provider; failed CAS means no intro."""
    result = db.execute("UPDATE pinkman_intro_receipts SET state='dispatching' WHERE "
        + KEY + " AND state='reserved' AND reserve_until>?", (*claim.params(), now))
    return result.rowcount == 1

def abandon_unsent(db, claim):
    """Release when no attempt began, e.g. the core returned handoff."""
    return db.execute("DELETE FROM pinkman_intro_receipts WHERE "
        + KEY + " AND state='reserved'", claim.params()).rowcount == 1

def accept(db, claim):
    """Store only a confirmed provider acceptance, not a claimed delivery/read."""
    return db.execute("UPDATE pinkman_intro_receipts SET state='accepted' WHERE "
        + KEY + " AND state='dispatching'", claim.params()).rowcount == 1

def reject_definitively(db, claim):
    """Never call for timeout, crash, transport disconnect or ambiguous provider error."""
    return db.execute("DELETE FROM pinkman_intro_receipts WHERE "
        + KEY + " AND state='dispatching'", claim.params()).rowcount == 1


INTRO = "Yo! Eu sou o Pinkman, assistente virtual da UmDoisLab."
DIRECT_SEPARATOR = INTRO + "\n\n"

def has_intro(text):
    return text == INTRO or text.startswith((INTRO + " ", INTRO + "\n"))

def _lookup(db, channel, account, conversation, inbound, now=None):
    sql = """SELECT claim_id FROM pinkman_intro_receipts
             WHERE channel=? AND account_ref=? AND conversation_ref=? AND inbound_ref=?
               AND state='reserved'"""
    params = (channel, account, conversation, inbound)
    if now is not None:
        sql += " AND reserve_until>?"
        params += (now,)
    row = db.execute(sql, params).fetchone()
    return Claim(channel, account, conversation, inbound, row[0]) if row else None

def reserve_or_reuse(db, channel, account, conversation, inbound, now):
    return (_lookup(db, channel, account, conversation, inbound, now)
            or reserve(db, channel, account, conversation, inbound, now))

def release_for_inbound(db, channel, account, conversation, inbound):
    claim = _lookup(db, channel, account, conversation, inbound)
    if claim is not None:
        return abandon_unsent(db, claim)
    return False

def prepare_text(db, channel, account, conversation, inbound, text, now):
    """Run inside the same transaction as the Central's existing send fence."""
    if not has_intro(text):
        release_for_inbound(db, channel, account, conversation, inbound)
        return text, None
    claim = _lookup(db, channel, account, conversation, inbound, now)
    if claim is not None and before_send(db, claim, now):
        return text, claim
    if text.startswith(DIRECT_SEPARATOR):
        answer = text[len(DIRECT_SEPARATOR):].strip()
        return (answer if answer and not has_intro(answer) else None), None
    return None, None

# Regra de apresentação (decisão do Marco, 26/12/2026): o Pinkman se apresenta
# na primeira conversa, depois de 24 h sem mensagens e quando volta a responder
# depois de um atendimento humano. No meio de uma conversa ativa não repete.
# Só esquece um recibo já aceito; reservas em andamento nunca são tocadas.
RENEW_AFTER_SECONDS = 24 * 3600

def forget_accepted(db, channel, account, conversation):
    """Next automated reply in this conversation presents Pinkman again.

    account=None covers a database that already belongs to a single account."""
    db.execute(SCHEMA)
    sql = "DELETE FROM pinkman_intro_receipts WHERE channel=? AND conversation_ref=? AND state='accepted'"
    params = (channel, conversation)
    if account is not None:
        sql += " AND account_ref=?"
        params += (account,)
    return db.execute(sql, params).rowcount >= 1

def renew_if_idle(db, channel, account, conversation, last_activity, now,
                  *, idle_seconds=RENEW_AFTER_SECONDS):
    """last_activity: epoch seconds of the previous message (either side), or None."""
    if last_activity is not None and math.isfinite(last_activity) and now - last_activity < idle_seconds:
        return False
    return forget_accepted(db, channel, account, conversation)

def epoch(value):
    """ISO-8601 text from either Central to epoch seconds; None when unreadable."""
    from datetime import datetime, timezone
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()
