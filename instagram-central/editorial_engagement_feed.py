"""Clit-fed Insights: metrics the Meta Graph API does not return per post.

The Central collector reads live data from the Graph API. Several per-post
metrics do not exist there (viewers, accounts engaged per post, per-post
demographics, per-post follower split, per-post view source, first-hour
buckets). Clit pulls those from its own Instagram access and feeds them to
the add-on through POST /panel/insights/feed, authenticated by the
insights_feed_api_key add-on option. This module validates the fed payload
and stores it; the data endpoint merges it under live Graph API data and
marks every fed value with its origin and feed time. Nothing here invents
a value: only what was fed is shown, and only for a verified published
post of the account.
"""
import json
import math
import re

FEED_VERSION = 1
FED_BY = "clit"

# Metrics Clit may feed. The Graph API serves the basic lifetime ones, but
# the feed may also carry them as a fallback when the Graph API lags; the
# data endpoint always prefers live Graph API data when it exists.
FEEDABLE_METRICS = frozenset({
    "viewers", "accounts_engaged", "views", "reach", "likes", "comments",
    "shares", "saved", "reposts", "follows", "profile_visits",
    "profile_activity", "total_interactions",
})

_AGE_BUCKETS = frozenset({
    "13-17", "18-24", "25-34", "35-44", "45-54", "55-64", "65+",
})
_GENDER_BUCKETS = frozenset({"M", "F", "U"})
_FOLLOWER_BUCKETS = frozenset({"FOLLOWER", "NON_FOLLOWER"})
_SOURCE_BUCKETS = frozenset({"feed", "stories", "profile", "other"})
_COUNTRY = re.compile(r"[A-Z]{2}")
_ID = re.compile(r"[0-9]{1,32}")
_MAX_INT = 2**63 - 1


def _number(value):
    """A finite, non-negative number (bool is not a number here)."""
    if type(value) is bool or not isinstance(value, (int, float)):
        raise ValueError("not a number")
    if not math.isfinite(value) or value < 0:
        raise ValueError("number out of range")
    return value


def _percent_sum(values):
    total = sum(values)
    if not total > 0 or total > 101:
        raise ValueError("percent breakdown does not add up")
    return total


def _breakdown(name, raw):
    if not isinstance(raw, dict) or set(raw) != {"unit", "values"}:
        raise ValueError("invalid breakdown for " + name)
    unit = raw["unit"]
    if unit not in ("count", "percent"):
        raise ValueError("invalid breakdown unit for " + name)
    values = raw["values"]
    if not isinstance(values, dict) or not values:
        raise ValueError("empty breakdown for " + name)
    if name == "follower_type":
        allowed = _FOLLOWER_BUCKETS
    elif name == "source":
        allowed = _SOURCE_BUCKETS
    elif name == "age":
        allowed = _AGE_BUCKETS
    elif name == "gender":
        allowed = _GENDER_BUCKETS
    elif name == "country":
        allowed = None
    else:
        raise ValueError("unknown breakdown " + name)
    clean = {}
    for bucket, value in values.items():
        if not isinstance(bucket, str) or not bucket:
            raise ValueError("invalid breakdown bucket for " + name)
        if allowed is not None and bucket not in allowed:
            raise ValueError("unknown bucket for " + name)
        if allowed is None and not _COUNTRY.fullmatch(bucket):
            raise ValueError("invalid country bucket")
        number = _number(value)
        if unit == "percent" and number > 100:
            raise ValueError("percent above 100 for " + name)
        clean[bucket] = number
    if unit == "percent":
        _percent_sum(clean.values())
    return {"unit": unit, "values": clean}


def validate_feed(payload):
    """Validate a fed payload; return a normalized copy or raise ValueError.

    Shape (version 1):
      {"version": 1, "remote_id": "<ig media id>",
       "metrics": {"viewers": 279, "accounts_engaged": 13, ...},
       "first_hour": [157, 186, 163, 87],
       "breakdowns": {"follower_type": {"unit": "count",
                       "values": {"FOLLOWER": 629, "NON_FOLLOWER": 50}}, ...}}
    metrics, first_hour and breakdowns are each optional, but at least one
    must carry data. Unknown keys are rejected.
    """
    if not isinstance(payload, dict):
        raise ValueError("feed payload must be an object")
    if set(payload) - {"version", "remote_id", "metrics", "first_hour",
                       "breakdowns"}:
        raise ValueError("unknown feed field")
    if payload.get("version") != FEED_VERSION:
        raise ValueError("unsupported feed version")
    remote = payload.get("remote_id")
    if not isinstance(remote, str) or not _ID.fullmatch(remote):
        raise ValueError("invalid remote_id")
    clean = {"version": FEED_VERSION, "remote_id": remote}
    metrics = payload.get("metrics", {})
    if not isinstance(metrics, dict):
        raise ValueError("metrics must be an object")
    clean_metrics = {}
    for name, value in metrics.items():
        if name not in FEEDABLE_METRICS:
            raise ValueError("metric not feedable: " + str(name))
        clean_metrics[name] = _number(value)
    if clean_metrics:
        clean["metrics"] = clean_metrics
    first_hour = payload.get("first_hour")
    if first_hour is not None:
        if not isinstance(first_hour, list) or len(first_hour) != 4:
            raise ValueError("first_hour must have four buckets")
        buckets = []
        for value in first_hour:
            buckets.append(None if value is None else _number(value))
        if not any(value is not None for value in buckets):
            raise ValueError("first_hour is empty")
        clean["first_hour"] = buckets
    breakdowns = payload.get("breakdowns", {})
    if not isinstance(breakdowns, dict):
        raise ValueError("breakdowns must be an object")
    clean_breakdowns = {}
    for name, raw in breakdowns.items():
        if name not in ("follower_type", "source", "age", "gender", "country"):
            raise ValueError("breakdown not feedable: " + str(name))
        clean_breakdowns[name] = _breakdown(name, raw)
    if clean_breakdowns:
        clean["breakdowns"] = clean_breakdowns
    if "metrics" not in clean and "first_hour" not in clean \
            and "breakdowns" not in clean:
        raise ValueError("feed payload is empty")
    return clean


def prepare_feed(db):
    db.execute("""CREATE TABLE IF NOT EXISTS engagement_feed (
        account_id TEXT NOT NULL,
        remote_id TEXT NOT NULL,
        payload TEXT NOT NULL,
        fed_at INTEGER NOT NULL,
        fed_by TEXT NOT NULL,
        PRIMARY KEY(account_id, remote_id)
    ) WITHOUT ROWID""")


def _identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("invalid remote identifier")
    return value


def _fed_at(value):
    if type(value) is not int or not 0 <= value <= _MAX_INT:
        raise ValueError("invalid fed_at")
    return value


def write_feed(db, account_id, remote_id, payload, fed_at, fed_by=FED_BY):
    """Upsert the latest validated fed payload for one published post."""
    account = _identifier(account_id)
    remote = _identifier(remote_id)
    clean = validate_feed(payload)
    if clean["remote_id"] != remote:
        raise ValueError("payload remote_id does not match target")
    if not isinstance(fed_by, str) or not fed_by or len(fed_by) > 40:
        raise ValueError("invalid fed_by")
    prepare_feed(db)
    db.execute("""INSERT INTO engagement_feed
        (account_id, remote_id, payload, fed_at, fed_by)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(account_id, remote_id) DO UPDATE SET
            payload = excluded.payload, fed_at = excluded.fed_at,
            fed_by = excluded.fed_by""",
        (account, remote,
         json.dumps(clean, sort_keys=True, separators=(",", ":")),
         _fed_at(fed_at), fed_by))


def read_feed(db, account_id, remote_id):
    """Latest fed payload for a post, or None.

    Returns (payload, fed_at, fed_by). The payload is the validated
    document as fed; callers must not trust values beyond that shape.
    """
    account = _identifier(account_id)
    remote = _identifier(remote_id)
    row = db.execute("""SELECT payload, fed_at, fed_by FROM engagement_feed
        WHERE account_id = ? AND remote_id = ?""", (account, remote)).fetchone()
    if row is None:
        return None
    try:
        payload = json.loads(row[0])
        if not isinstance(payload, dict):
            return None
    except (TypeError, ValueError):
        return None
    return payload, row[1], row[2]
