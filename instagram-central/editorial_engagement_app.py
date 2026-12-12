"""Initial Meta query policy and persistent runtime for Central Editorial."""
from datetime import datetime
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from editorial_engagement_collect import Query
from editorial_engagement_runtime import Runtime

START = int(datetime(2026, 12, 10, tzinfo=ZoneInfo("America/Sao_Paulo")).timestamp())
ACCOUNT_TOTAL_WINDOW_DAYS = 7
ACCOUNT_TOTAL_METRICS = ("views", "total_interactions", "profile_links_taps",
                         "accounts_engaged")
# Account-level splits the Meta API serves. There is no per-media
# follower_type or source breakdown, and no per-media demographics:
# those cards stay honest about where their numbers come from.
ACCOUNT_FOLLOWER_SPLIT = (("views", "follower_type"), ("reach", "follow_type"))
DEMOGRAPHIC_METRICS = ("follower_demographics", "engaged_audience_demographics")
DEMOGRAPHIC_BREAKDOWNS = ("age", "gender", "country", "city")
DEMOGRAPHIC_TIMEFRAME = "this_month"
_MEDIA_COMMON = ("reach", "views", "shares", "reposts")
_MEDIA_FEED = _MEDIA_COMMON + ("likes", "comments", "saved", "follows", "profile_visits")
_MEDIA_REEL = _MEDIA_COMMON + ("likes", "comments", "saved")
_MEDIA_STORY = _MEDIA_COMMON + ("follows", "profile_visits")


def plans(account, post):
    """Conservative first plan; unavailable metrics are never substituted."""
    if post is None:
        # Keep optional metrics isolated: a provider rejection must not erase reach.
        # Each total is a rolling window, not a point-in-time daily count.
        # "viewers" is not a Meta metric: the app label maps to reach
        # (unique accounts, estimated), which the media plan already reads.
        # "accounts_engaged" exists only at account level, never per media.
        return (
            Query("account", account, ("reach",), "day", "time_series", window_days=7),
            Query("account", account, ("profile_views",), "day", window_days=7),
            *(Query("account", account, (metric,), "day", "total_value",
                    window_days=ACCOUNT_TOTAL_WINDOW_DAYS) for metric in ACCOUNT_TOTAL_METRICS),
            *(Query("account", account, (metric,), "day", "total_value",
                    window_days=ACCOUNT_TOTAL_WINDOW_DAYS, breakdown=split)
              for metric, split in ACCOUNT_FOLLOWER_SPLIT),
            *(Query("account", account, (metric,), "lifetime", "total_value",
                    breakdown=dimension, timeframe=DEMOGRAPHIC_TIMEFRAME)
              for metric in DEMOGRAPHIC_METRICS for dimension in DEMOGRAPHIC_BREAKDOWNS),
        )
    metrics = {
        "feed": _MEDIA_FEED, "carousel": _MEDIA_FEED,
        "reel": _MEDIA_REEL, "story": _MEDIA_STORY,
    }.get(post.format, ())
    if not metrics:
        return ()
    queries = (Query("media", post.remote_id, metrics, "lifetime",
                     published_at=post.published_at),)
    if post.format in ("feed", "carousel", "story"):
        queries += (Query("media", post.remote_id, ("profile_activity",), "lifetime",
                          published_at=post.published_at, breakdown="action_type"),)
    return queries


def create(*, root, settings, accounts, store, credential):
    data = Path(root).absolute()
    path = data / "editorial-engagement.sqlite3"

    def open_db():
        if any(p.is_symlink() for p in (path, *path.parents)):
            raise OSError("Invalid Insights database location")
        data.mkdir(mode=0o700, parents=True, exist_ok=True)
        return sqlite3.connect(path, timeout=5)

    value = settings().get("insights_interval_minutes", 15)
    minutes = value if type(value) is int and 5 <= value <= 1440 else 15
    return Runtime(accounts=accounts, store=store, credential=credential,
                   queries=plans, open_db=open_db, start=START, interval=minutes * 60)
