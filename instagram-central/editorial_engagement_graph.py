"""Read-only, account-bound transport for the Meta Insights collector."""
from contextlib import closing
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection, HTTPException
import json
import logging
import math
import re
import time
from urllib.parse import urlencode

from editorial_engagement_collect import RateLimited

LOGGER = logging.getLogger("instagram-central")

_HOSTS = {"instagram": "graph.instagram.com", "facebook": "graph.facebook.com"}
_PARAMS = {"metric", "period", "since", "until", "metric_type", "breakdown",
           "timeframe"}
_BREAKDOWNS = {
    ("profile_activity", "action_type"),
    ("views", "follower_type"),
    ("reach", "follow_type"),
    ("total_interactions", "media_product_type"),
    ("likes", "media_product_type"),
    ("comments", "media_product_type"),
    ("saves", "media_product_type"),
    ("shares", "media_product_type"),
    ("follows_and_unfollows", "follow_type"),
    ("profile_links_taps", "contact_button_type"),
    ("follower_demographics", "age"),
    ("follower_demographics", "city"),
    ("follower_demographics", "country"),
    ("follower_demographics", "gender"),
    ("engaged_audience_demographics", "age"),
    ("engaged_audience_demographics", "city"),
    ("engaged_audience_demographics", "country"),
    ("engaged_audience_demographics", "gender"),
}
_LIMIT = 1024 * 1024
_THROTTLE = (4, 17, 32, 613, 80002)


class GraphUnavailable(RuntimeError):
    pass


def _backoff(raw, now):
    try:
        if raw and raw.isascii() and raw.isdigit() and len(raw) <= 12:
            seconds = int(raw)
        else:
            seconds = math.ceil(parsedate_to_datetime(raw).timestamp() - now())
        return max(1, min(seconds, 86400))
    except (ValueError, TypeError, IndexError, AttributeError, OverflowError, OSError):
        return 900


def reader(mode, version, token, ids, *, connection=HTTPSConnection, now=time.time):
    """Bind to a locally selected Meta login mode and server-resolved IDs."""
    if not isinstance(mode, str) or mode not in _HOSTS:
        raise ValueError("Invalid Insights login mode")
    if not isinstance(version, str) or not re.fullmatch(r"v[1-9][0-9]{0,2}\.[0-9]{1,2}", version):
        raise ValueError("Invalid Insights API version")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_.~+/=-]{16,4096}", token):
        raise ValueError("Invalid Insights credential")
    allowed_ids = frozenset(ids)
    if not allowed_ids or any(not isinstance(i, str) or not re.fullmatch(r"[0-9]{1,32}", i)
                              for i in allowed_ids):
        raise ValueError("Invalid Insights IDs")
    paths = frozenset(f"/{i}/insights" for i in allowed_ids)

    def get(path, params):
        if (not isinstance(path, str) or path not in paths or not isinstance(params, dict)
                or not params.get("metric") or set(params) - _PARAMS
                or any(not isinstance(v, str) or len(v) > 1700 for v in params.values())):
            raise ValueError("Invalid Insights request")
        if "breakdown" in params and (params.get("metric"), params["breakdown"]) not in _BREAKDOWNS:
            raise ValueError("Invalid Insights breakdown")
        if "timeframe" in params and params.get("metric") not in (
                "follower_demographics", "engaged_audience_demographics"):
            raise ValueError("Invalid Insights timeframe")
        try:
            with closing(connection(_HOSTS[mode], timeout=12)) as conn:
                conn.request("GET", f"/{version}{path}?{urlencode(params)}",
                             headers={"Authorization": "Bearer " + token,
                                      "Accept": "application/json"})
                with closing(conn.getresponse()) as response:
                    if response.status == 429:
                        raise RateLimited(_backoff(response.getheader("Retry-After"), now))
                    if 300 <= response.status < 400:
                        raise GraphUnavailable("Insights redirect refused")
                    body = response.read(_LIMIT + 1)
                    if len(body) > _LIMIT:
                        raise GraphUnavailable("Insights response too large")
                    result = json.loads(body)
                    if not isinstance(result, dict):
                        raise GraphUnavailable("Invalid Insights response")
                    error = result.get("error")
                    if isinstance(error, dict) and error.get("code") in _THROTTLE:
                        raise RateLimited(_backoff(response.getheader("Retry-After"), now))
                    if response.status != 200 or "error" in result:
                        # Diagnostic only: status + metric name. Never the
                        # token, URL or body.
                        LOGGER.info("INSIGHTS_GRAPH status=%s metric=%s",
                                    response.status, params.get("metric"))
                        raise GraphUnavailable("Meta denied the Insights request")
        except (OSError, HTTPException, UnicodeError, ValueError, RecursionError) as exc:
            LOGGER.info("INSIGHTS_GRAPH transport err=%s", type(exc).__name__)
            raise GraphUnavailable("Insights transport unavailable") from None
        return result

    return get
