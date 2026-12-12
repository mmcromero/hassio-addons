"""Collect insights for one selected account; transport and clock are injected."""
from dataclasses import dataclass
import logging
import re

from editorial_engagement_normalize import normalize
from editorial_engagement_store import write_snapshots

LOGGER = logging.getLogger("instagram-central")

_ID = re.compile(r"[0-9]{1,32}")
_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")


@dataclass(frozen=True)
class Query:
    scope: str
    entity_id: str
    metrics: tuple[str, ...]
    period: str
    metric_type: str | None = None
    published_at: int | None = None
    window_days: int | None = None
    breakdown: str | None = None
    timeframe: str | None = None


# Breakdowns the Meta Insights API actually serves. Media supports only
# action_type (profile_activity); follower/source splits exist at account
# level only -- there is no per-media follower_type or source breakdown.
_ACCOUNT_BREAKDOWNS = {
    "views": {"follower_type", "media_product_type"},
    "reach": {"follow_type", "media_product_type"},
    "total_interactions": {"media_product_type"},
    "likes": {"media_product_type"},
    "comments": {"media_product_type"},
    "saves": {"media_product_type"},
    "shares": {"media_product_type"},
    "follows_and_unfollows": {"follow_type"},
    "profile_links_taps": {"contact_button_type"},
}
_DEMOGRAPHICS = ("follower_demographics", "engaged_audience_demographics")
_DEMOGRAPHIC_BREAKDOWNS = ("age", "city", "country", "gender")
_TIMEFRAMES = ("last_14_days", "last_30_days", "last_90_days",
               "prev_month", "this_month", "this_week")


class RateLimited(Exception):
    def __init__(self, retry_after):
        if type(retry_after) is not int or not 1 <= retry_after <= 86400:
            raise ValueError("invalid retry interval")
        super().__init__("Insights rate limit")
        self.retry_after = retry_after


@dataclass(frozen=True)
class Collection:
    attempted: int
    succeeded: int
    failed: int
    skipped: int
    samples: int
    retry_after: int = 0


def _matched(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value)


def _request(query, account, start, slot, authorized_media):
    if (not _matched(_ID, query.entity_id) or
            not _matched(_NAME, query.period) or
            not 1 <= len(query.metrics) <= 25 or
            any(not _matched(_NAME, name) for name in query.metrics) or
            len(set(query.metrics)) != len(query.metrics) or
            query.metric_type not in (None, "time_series", "total_value")):
        raise ValueError("invalid Insights query")
    params = {"metric": ",".join(query.metrics)}
    if query.scope == "account":
        if query.entity_id != account or query.published_at is not None:
            raise ValueError("query is outside selected account")
        if query.timeframe is not None:
            # Demographics: period lifetime, one breakdown, no since/until.
            if (query.metrics[0] not in _DEMOGRAPHICS or len(query.metrics) != 1
                    or query.period != "lifetime" or query.metric_type != "total_value"
                    or query.breakdown not in _DEMOGRAPHIC_BREAKDOWNS
                    or query.timeframe not in _TIMEFRAMES
                    or query.window_days is not None):
                raise ValueError("invalid Insights demographics query")
            params.update(period="lifetime", metric_type="total_value",
                          breakdown=query.breakdown, timeframe=query.timeframe)
            return f"/{query.entity_id}/insights", params
        if query.breakdown is not None:
            if (len(query.metrics) != 1 or query.metric_type != "total_value"
                    or query.breakdown not in
                    _ACCOUNT_BREAKDOWNS.get(query.metrics[0], ())):
                raise ValueError("invalid Insights account breakdown")
            params["breakdown"] = query.breakdown
        since = start
        if query.window_days is not None:
            if type(query.window_days) is not int or not 1 <= query.window_days <= 30:
                raise ValueError("invalid Insights rolling window")
            since = max(start, slot - query.window_days * 86400)
        params.update(period=query.period, since=str(since), until=str(slot))
        if query.metric_type:
            params["metric_type"] = query.metric_type
    elif query.scope == "media":
        if (query.entity_id not in authorized_media or
                type(query.published_at) is not int or query.metric_type or
                query.window_days is not None or query.timeframe is not None):
            raise ValueError("query is outside selected published media")
        if query.breakdown is not None:
            if (query.breakdown != "action_type" or query.metrics != ("profile_activity",)
                    or query.period != "lifetime"):
                raise ValueError("invalid media breakdown")
            params["breakdown"] = query.breakdown
        if not start <= query.published_at <= slot:
            return None
    else:
        raise ValueError("invalid Insights scope")
    return f"/{query.entity_id}/insights", params


def collect(db, account_id, *, queries, authorized_media, start, slot, get):
    """Persist observed samples; keep last good results on fetch/parse errors.

    authorized_media must come from the selected account's verified publication
    records, not from browser input. get(path, params) is a GET-only callable
    bound to that account by the production adapter. No raw response is stored.
    """
    if (not _matched(_ID, account_id) or type(start) is not int or
            type(slot) is not int or not 0 <= start < slot <= 2**63 - 1):
        raise ValueError("invalid collection account or range")
    plans = [(q, _request(q, account_id, start, slot, authorized_media))
             for q in queries]
    tried = passed = failed = skipped = retry_after = 0
    observed = []
    for query, request in plans:
        if request is None:
            skipped += 1
            continue
        tried += 1
        try:
            payload = get(*request)
            points = normalize(payload, scope=query.scope, entity_id=query.entity_id,
                               requested=((m, query.period) for m in query.metrics),
                               sampled_at=slot, not_before=start, breakdown=query.breakdown)
        except RateLimited as limited:
            # Diagnostic only: metric + retry delay. Never token/URL/body.
            LOGGER.info("INSIGHTS_COLLECT rate_limited metric=%s retry_after=%s",
                        ",".join(query.metrics), limited.retry_after)
            failed += 1
            retry_after = limited.retry_after
            break
        except Exception as exc:
            # Diagnostic only: query identity + exception type. The adapter
            # response/exception can contain a token or raw URL, so neither
            # the message nor the object is ever logged.
            LOGGER.info("INSIGHTS_COLLECT fail scope=%s metric=%s period=%s err=%s",
                        query.scope, ",".join(query.metrics), query.period,
                        type(exc).__name__)
            failed += 1
            continue
        observed.extend(points)
        passed += 1
    write_snapshots(db, account_id, observed)
    return Collection(tried, passed, failed, skipped, len(observed), retry_after)
