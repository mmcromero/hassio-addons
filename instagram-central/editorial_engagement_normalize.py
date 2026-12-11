"""Normalize scalar Instagram Insights responses without storing raw payloads."""
from datetime import datetime
import math

from editorial_engagement_store import Snapshot


class InsightsResponseError(ValueError):
    pass


def _seconds(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            return int(parsed.timestamp())
    except (ValueError, OverflowError, OSError):
        pass
    return None


def _number(value):
    return ((type(value) is int and abs(value) < 2**63)
            or (type(value) is float and math.isfinite(value)))


def normalize(payload, *, scope, entity_id, requested, sampled_at, not_before, breakdown=None):
    """Accept only requested (metric, period) pairs, scoped by the caller.

    For totals and lifetime metrics without a timestamp, use the caller's
    collection slot. The caller must use a stable window for ranged totals.
    Non-scalar values are intentionally not treated as zero or flattened.
    """
    if (not isinstance(payload, dict) or "error" in payload or
            not isinstance(payload.get("data"), list)):
        raise InsightsResponseError("invalid Insights response")
    if (type(sampled_at) is not int or type(not_before) is not int or
            not 0 <= not_before <= sampled_at):
        raise ValueError("invalid collection timestamps")
    if scope not in ("account", "media"):
        raise ValueError("invalid scope")
    wanted = set(requested)
    # Breakdowns the Meta Insights API serves, by response shape. Media
    # supports only action_type; follower_type/follow_type and the
    # demographic dimensions exist at account level only. The store holds
    # follower_type under the "follow_type" dimension.
    _STORE_DIMENSION = {"follower_type": "follow_type", "follow_type": "follow_type",
                        "age": "age", "gender": "gender", "country": "country"}
    if breakdown is not None and breakdown != "action_type" and (
            scope != "account" or breakdown not in _STORE_DIMENSION):
        raise ValueError("invalid Insights breakdown")
    if breakdown == "action_type" and (scope != "media"
                                        or wanted != {("profile_activity", "lifetime")}):
        raise ValueError("invalid Insights breakdown")
    result = {}

    def record(name, period, at, value, breakdown_values=None):
        if at is not None and not_before <= at <= sampled_at and _number(value):
            key = (name, period, at, tuple(sorted((breakdown_values or {}).items())))
            if key in result and result[key].value != value:
                raise InsightsResponseError("conflicting Insights samples")
            result[key] = Snapshot(scope, entity_id, name, period, at, value,
                                   dict(breakdown_values or {}))

    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        name, period = item.get("name"), item.get("period")
        if not isinstance(name, str) or not isinstance(period, str):
            continue
        if (name, period) not in wanted:
            continue
        total = item.get("total_value")
        if breakdown == "action_type":
            groups = total.get("breakdowns") if isinstance(total, dict) else None
            for group in groups if isinstance(groups, list) else ():
                if not isinstance(group, dict) or group.get("dimension_keys") != ["action_type"]:
                    continue
                rows = group.get("results")
                for row in rows if isinstance(rows, list) else ():
                    if not isinstance(row, dict):
                        continue
                    key, value = row.get("dimension_values"), row.get("value")
                    if (isinstance(key, list) and len(key) == 1 and isinstance(key[0], str)
                            and key[0].lower() == "bio_link_clicked" and type(value) is int
                            and value >= 0):
                        record("profile_links_taps", period, sampled_at, value)
            continue
        if breakdown is not None:
            # Account breakdown: one bucket per row, stored with its dimension.
            groups = total.get("breakdowns") if isinstance(total, dict) else None
            dimension = _STORE_DIMENSION[breakdown]
            for group in groups if isinstance(groups, list) else ():
                if not isinstance(group, dict) or group.get("dimension_keys") != [breakdown]:
                    continue
                rows = group.get("results")
                for row in rows if isinstance(rows, list) else ():
                    if not isinstance(row, dict):
                        continue
                    key, value = row.get("dimension_values"), row.get("value")
                    if (isinstance(key, list) and len(key) == 1 and isinstance(key[0], str)
                            and key[0] and type(value) is int and value >= 0):
                        record(name, period, sampled_at, value, {dimension: key[0]})
            continue
        if isinstance(total, dict):
            record(name, period, sampled_at, total.get("value"))
        values = item.get("values")
        if not isinstance(values, list):
            continue
        for point in values:
            if not isinstance(point, dict):
                continue
            at = (_seconds(point.get("end_time")) if "end_time" in point
                  else sampled_at if period == "lifetime" else None)
            record(name, period, at, point.get("value"))
    return list(result.values())
