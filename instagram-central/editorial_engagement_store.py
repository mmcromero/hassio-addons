"""SQLite persistence for Instagram Insights snapshots.

The caller owns the transaction and must authorize the account and resolve the
remote media ID before using this module. No network or Meta credentials here.
"""
from dataclasses import dataclass, field
import json
import math
import re


_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
_ID = re.compile(r"[0-9]{1,32}")
_DIMENSIONS = frozenset({
    "age", "gender", "country", "follow_type", "source",
})
_MAX_INT = 2**63 - 1


@dataclass(frozen=True)
class Snapshot:
    scope: str
    entity_id: str
    metric: str
    period: str
    reference_at: int
    value: int | float
    breakdown: dict[str, str] = field(default_factory=dict)


def prepare(db):
    db.execute("""CREATE TABLE IF NOT EXISTS engagement_snapshots (
        account_id TEXT NOT NULL,
        scope TEXT NOT NULL CHECK (scope IN ('account', 'media')),
        entity_id TEXT NOT NULL,
        metric TEXT NOT NULL,
        period TEXT NOT NULL,
        reference_at INTEGER NOT NULL,
        breakdown TEXT NOT NULL,
        value NUMERIC NOT NULL,
        CHECK (scope != 'account' OR entity_id = account_id),
        PRIMARY KEY(account_id, scope, entity_id, metric, period,
                    reference_at, breakdown)
    ) WITHOUT ROWID""")


def _identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("invalid remote identifier")
    return value


def _descriptor(value):
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise ValueError("invalid metric or period")
    return value


def _timestamp(value):
    if type(value) is not int or not 0 <= value <= _MAX_INT:
        raise ValueError("invalid timestamp")
    return value


def _breakdown(value):
    if not isinstance(value, dict) or not set(value).issubset(_DIMENSIONS):
        raise ValueError("invalid breakdown dimension")
    if any(not isinstance(v, str) or not 1 <= len(v) <= 40 or
           not re.fullmatch(r"[A-Za-z0-9_+ .-]+", v, re.ASCII)
           for v in value.values()):
        raise ValueError("invalid breakdown bucket")
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _value(value):
    if type(value) is int and -_MAX_INT <= value <= _MAX_INT:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise ValueError("only finite numeric values may be stored")


def _scope(account, scope, entity):
    if scope not in ("account", "media"):
        raise ValueError("invalid scope")
    if scope == "account" and account != entity:
        raise ValueError("account snapshot must match the selected account")
    return scope


def write_snapshots(db, account_id, snapshots):
    """Upsert valid observed values; missing metrics produce no row."""
    account = _identifier(account_id)
    rows = []
    for s in snapshots:
        entity = _identifier(s.entity_id)
        rows.append((account, _scope(account, s.scope, entity), entity,
                     _descriptor(s.metric), _descriptor(s.period),
                     _timestamp(s.reference_at), _breakdown(s.breakdown),
                     _value(s.value)))
    db.executemany("""INSERT INTO engagement_snapshots
        (account_id, scope, entity_id, metric, period, reference_at,
         breakdown, value)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(account_id, scope, entity_id, metric, period, reference_at,
                    breakdown) DO UPDATE SET value = excluded.value""", rows)


def read_latest_breakdowns(db, account_id, scope, entity_id, metric, period,
                           dimension, *, start, end):
    """Latest {bucket: value} for one breakdown dimension, or {} when absent.

    Only the most recent reference_at in [start, end) is used, so a partial
    demographic response never mixes two collection slots.
    """
    account = _identifier(account_id)
    entity = _identifier(entity_id)
    start, end = _timestamp(start), _timestamp(end)
    if start >= end or dimension not in _DIMENSIONS:
        raise ValueError("invalid range or dimension")
    rows = db.execute("""SELECT reference_at, breakdown, value
        FROM engagement_snapshots
        WHERE account_id = ? AND scope = ? AND entity_id = ? AND metric = ?
          AND period = ? AND reference_at >= ? AND reference_at < ?
        ORDER BY reference_at DESC""",
        (account, _scope(account, scope, entity), entity, _descriptor(metric),
         _descriptor(period), start, end))
    latest = None
    out = {}
    for at, raw, value in rows:
        if latest is None:
            latest = at
        if at != latest:
            break
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if (isinstance(parsed, dict) and set(parsed) == {dimension}
                and isinstance(parsed[dimension], str)):
            out[parsed[dimension]] = value
    return out


def read_series(db, account_id, scope, entity_id, metric, period, *,
                start, end, breakdown=None, limit=500):
    """Read [start, end) for exactly one account, metric and breakdown."""
    account = _identifier(account_id)
    entity = _identifier(entity_id)
    start, end = _timestamp(start), _timestamp(end)
    if start >= end or type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("invalid range or limit")
    rows = db.execute("""SELECT reference_at, value FROM engagement_snapshots
        WHERE account_id = ? AND scope = ? AND entity_id = ? AND metric = ?
          AND period = ? AND breakdown = ?
          AND reference_at >= ? AND reference_at < ?
        ORDER BY reference_at DESC LIMIT ?""",
        (account, _scope(account, scope, entity), entity, _descriptor(metric),
         _descriptor(period), _breakdown({} if breakdown is None else breakdown),
         start, end, limit))
    return [(at, value) for at, value in reversed(list(rows))]
