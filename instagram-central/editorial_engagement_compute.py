"""Pure calculations for the Engajamento panel; no I/O, no Meta calls.

Every function returns None for the piece it cannot compute, so the panel
shows "Ainda sem dados" instead of inventing a number. Values are always
taken from stored samples; nothing here estimates or rescales.
"""
import math


def _pct(value):
    """One decimal, pt-BR separator (99,9%)."""
    return ("%.1f" % value).replace(".", ",")

QUARTER = 900
PARTS = ("likes", "comments", "shares", "saved", "reposts")


def _last(series):
    """Latest (at, value) of a stored series, or None when empty."""
    if not series:
        return None
    return series[-1]


def latest_value(series):
    point = _last(series)
    return None if point is None else point[1]


def total_interactions(parts):
    """Sum of the interaction parts of one post; None if any part is missing.

    parts maps each of likes/comments/shares/saved/reposts to its latest
    lifetime value (or None). A missing part means the total is unknown,
    not zero.
    """
    values = [parts.get(name) for name in PARTS]
    if any(value is None or type(value) is bool or not isinstance(value, (int, float))
           or not math.isfinite(value) or value < 0 for value in values):
        return None
    return sum(values)


def engagement_rate(interactions, reach):
    """Interactions per 100 unique accounts, or None without reach."""
    if (interactions is None or reach is None or type(reach) is bool
            or not isinstance(reach, (int, float)) or not math.isfinite(reach)
            or reach <= 0):
        return None
    return interactions / reach * 100


def first_hour_buckets(series, published_at):
    """Views gained in each 15-minute bucket of the first hour.

    series is the stored lifetime views series [(at, value), ...] in
    ascending order. Each bucket is the last sample at or before the end
    of the quarter minus the last sample at or before its start (0 at
    publication when there is no earlier sample). A quarter with no sample
    at or before its end is None -- unknown, not zero.
    """
    if type(published_at) is not int or published_at < 0:
        raise ValueError("invalid publication time")
    points = [(at, value) for at, value in series
              if isinstance(at, int) and isinstance(value, (int, float))
              and not isinstance(value, bool) and math.isfinite(value)]
    if not points:
        return [None, None, None, None]

    def at_or_before(moment):
        found = None
        for at, value in points:
            if at <= moment:
                found = value
            else:
                break
        return found

    buckets = []
    for quarter in range(4):
        start = published_at + quarter * QUARTER
        end = start + QUARTER
        # A quarter is only computable when a sample landed inside it;
        # reusing the previous quarter's sample would invent zero growth.
        if not any(start < at <= end for at, _ in points):
            buckets.append(None)
            continue
        end_value = at_or_before(end)
        start_value = at_or_before(start)
        if start_value is None:
            # First quarter: the post starts at zero views when published.
            # Later quarters: with no sample at or before the start, the
            # views accumulated before the quarter cannot be separated out.
            buckets.append(end_value if quarter == 0 else None)
            continue
        buckets.append(end_value - start_value)
    return buckets


def shares(buckets):
    """(value, percent of the known total) per bucket; base is declared.

    The base is the sum of the known buckets only. Unknown buckets are
    left out of both the value and the base, never rescaled to the post
    total: a breakdown that does not cover every view says so.
    """
    known = [value for value in buckets if value is not None]
    base = sum(known) if known else None
    out = []
    for value in buckets:
        if value is None or base is None or base <= 0:
            out.append((value, None))
        else:
            out.append((value, value / base * 100))
    return out, base


def _clean_points(series):
    """(at, value) pairs with a finite numeric value, in stored order."""
    return [(at, value) for at, value in series
            if type(at) is int and isinstance(value, (int, float))
            and not isinstance(value, bool) and math.isfinite(value)]


def window_sum(series, start, end):
    """(total, days) of daily samples with reference_at in [start, end).

    None total when no sample falls in the window; days counts the samples,
    so a partial window can say so instead of passing as complete.
    """
    points = [(at, value) for at, value in _clean_points(series)
              if start <= at < end]
    if not points:
        return None, 0
    return sum(value for _, value in points), len(points)


def latest_in_window(series, start, end):
    """Latest sample value with reference_at in [start, end), or None."""
    found = None
    for at, value in _clean_points(series):
        if start <= at < end:
            found = value
    return found


def delta_pct(current, previous):
    """Percent change of current vs previous, or None without a base."""
    if (current is None or previous is None
            or not isinstance(previous, (int, float)) or previous == 0):
        return None
    return (current - previous) / previous * 100


def lifetime_gain(series, window_start, window_end, published_at=None):
    """(gain, span_start) of a lifetime series inside [window_start, window_end).

    The baseline is the last sample before the window, or zero when the media
    was published inside the window. When neither exists the gain only covers
    from the first stored sample inside the window, and span_start says so --
    the caller must declare the shorter span. None when no sample falls
    inside the window.
    """
    points = sorted(_clean_points(series))
    inside = [(at, value) for at, value in points
              if window_start <= at < window_end]
    if not inside:
        return None
    before = [value for at, value in points if at < window_start]
    if before:
        return inside[-1][1] - before[-1], window_start
    if type(published_at) is int and window_start <= published_at < window_end:
        return inside[-1][1], published_at
    return inside[-1][1] - inside[0][1], inside[0][0]


def ranked_shares(values):
    """[(label, value, share)] sorted by value desc; share of the known total.

    The base is the sum of the known values only, never rescaled. Returns
    ([], None) when there is nothing known.
    """
    known = [(label, value) for label, value in values.items()
             if isinstance(value, (int, float)) and not isinstance(value, bool)
             and math.isfinite(value) and value >= 0]
    if not known:
        return [], None
    total = sum(value for _, value in known)
    return [(label, value, value / total * 100 if total > 0 else 0)
            for label, value in sorted(known, key=lambda item: -item[1])], total


def quick_reads(*, follower_share, first_hour, top_age, scope="account"):
    """The three "Leitura rápida" readings, computed from real numbers.

    Each argument is a dict with the numbers that reading needs, or None
    when that data is unavailable; a reading without its data is None.
    follower_share: {"followers": n, "non_followers": n}
    first_hour: {"buckets": [v|None x4]} (views gained per quarter)
    top_age: {"bucket": "25-34", "share": pct} of the engaged audience
    scope "account" reads the account window; scope "post" reads one post
    (used for Clit-fed per-post data) and says so in the text.
    """
    readings = []
    if follower_share is not None:
        followers = follower_share.get("followers")
        others = follower_share.get("non_followers")
        if (isinstance(followers, (int, float)) and isinstance(others, (int, float))
                and followers + others > 0):
            pct = followers / (followers + others) * 100
            where = ("deste post" if scope == "post"
                     else "da conta nos últimos 7 dias")
            if pct >= 90:
                readings.append({"title": "Ainda é a base",
                                 "text": "%s%% das visualizações %s "
                                         "são de seguidores." % (_pct(pct), where)})
            else:
                readings.append({"title": "A base está se abrindo",
                                 "text": "%s%% das visualizações %s "
                                         "são de seguidores; o resto chegou de fora."
                                         % (_pct(pct), where)})
        else:
            readings.append(None)
    else:
        readings.append(None)
    buckets = (first_hour or {}).get("buckets") if isinstance(first_hour, dict) else None
    if isinstance(buckets, list) and len(buckets) == 4 and all(
            isinstance(v, (int, float)) for v in buckets if v is not None) and any(
            v is not None for v in buckets):
        known = [v for v in buckets if v is not None]
        total = sum(known)
        first = buckets[0]
        if total > 0 and first is not None:
            pct = first / total * 100
            if pct >= 30:
                readings.append({"title": "A primeira hora manda",
                                 "text": "%s%% das views da primeira hora chegaram nos "
                                         "primeiros 15 minutos." % _pct(pct)})
            else:
                readings.append({"title": "A primeira hora foi distribuída",
                                 "text": "Os primeiros 15 minutos trouxeram %s%% das views "
                                         "da primeira hora." % _pct(pct)})
        else:
            readings.append(None)
    else:
        readings.append(None)
    if top_age is not None:
        bucket = top_age.get("bucket")
        share = top_age.get("share")
        if isinstance(bucket, str) and bucket and isinstance(share, (int, float)):
            if scope == "post":
                readings.append({"title": "Quem viu tem %s anos" % bucket,
                                 "text": "%s%% de quem viu este post está na faixa "
                                         "de %s anos." % (_pct(share), bucket)})
            else:
                readings.append({"title": "Quem engaja tem %s anos" % bucket,
                                 "text": "%s%% do público engajado da conta está na faixa "
                                         "de %s anos." % (_pct(share), bucket)})
        else:
            readings.append(None)
    else:
        readings.append(None)
    return readings
