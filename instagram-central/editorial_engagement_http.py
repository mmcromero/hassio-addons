"""Owner-session-only HTTP boundary for the Central Editorial Insights panel."""
import hashlib
import hmac
import json
import logging
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from http.client import HTTPSConnection, HTTPException
from urllib.parse import parse_qs, urlencode
from zoneinfo import ZoneInfo

import panel_login
from editorial_engagement_app import ACCOUNT_TOTAL_METRICS, ACCOUNT_TOTAL_WINDOW_DAYS
from editorial_engagement_compute import (
    PARTS, delta_pct, engagement_rate, first_hour_buckets, latest_in_window,
    latest_value, lifetime_gain, quick_reads, ranked_shares, total_interactions,
    window_sum)
import editorial_engagement_feed as feed_mod
import editorial_engagement_post_cards as post_cards

LOGGER = logging.getLogger("instagram-central")


PATH = "/panel/insights/data"
FEED_PATH = "/panel/insights/feed"
_POST = re.compile(r"[0-9a-f]{32}")
_MAX_BODY = 2048
_MAX_FEED_BODY = 65536
_MIN_FEED_KEY_LEN = 32
_METRICS = ("reach", "views", "viewers", "likes", "comments", "shares",
            "saved", "reposts", "follows", "profile_visits", "profile_links_taps",
            "accounts_engaged")
_ACCOUNT_METRICS = ("reach", "views", "viewers", "total_interactions",
                    "profile_views", "follower_count", "profile_links_taps",
                    "accounts_engaged")


def _fields(raw, allowed):
    parsed = parse_qs(raw, keep_blank_values=True, strict_parsing=True,
                      errors="strict", max_num_fields=len(allowed))
    if set(parsed) - allowed or any(len(v) != 1 for v in parsed.values()):
        raise ValueError("Invalid fields")
    fields = {k: v[0] for k, v in parsed.items()}
    if fields.get("post") and not _POST.fullmatch(fields["post"]):
        raise ValueError("Invalid post")
    return fields


def _body(handler):
    headers = handler.headers
    if (headers.get("Content-Type", "").split(";")[0].strip().lower()
            != "application/x-www-form-urlencoded"):
        raise ValueError("Invalid content type")
    lengths = headers.get_all("Content-Length", [])
    if (headers.get("Transfer-Encoding") or len(lengths) != 1 or
            not re.fullmatch(r"[0-9]{1,4}", lengths[0])):
        raise ValueError("Invalid length")
    size = int(lengths[0])
    if not 0 < size <= _MAX_BODY:
        raise ValueError("Invalid length")
    raw = handler.rfile.read(size)
    if len(raw) != size:
        raise ValueError("Incomplete body")
    return _fields(raw.decode("ascii"), {"csrf", "reason", "post"})


def _latest(metrics, name):
    series = metrics.get(name, {}).get("series") or []
    return series[-1][1] if series else None


def _read_fed(runtime, account, remote_id):
    """Latest Clit-fed payload for a post, or None.

    Returns (payload, fed_at, fed_by). Never raises for a missing table or
    row: a post without fed data simply has none.
    """
    try:
        with closing(runtime.open_db()) as db:
            return feed_mod.read_feed(db, account, remote_id)
    except (sqlite3.Error, ValueError, OSError):
        return None


def _overlay_fed_metrics(metrics, fed, fed_at):
    """Fill metric gaps with Clit-fed values; live Graph API data wins.

    metrics is the live dict built from stored series. A fed metric is used
    only when the live series is empty. The fed value becomes a one-point
    series at the feed time, marked with source "clit" and fedAt.
    """
    if not fed:
        for entry in metrics.values():
            entry.setdefault("source", "live")
        return
    for name, value in (fed.get("metrics") or {}).items():
        entry = metrics.get(name)
        if entry is None:
            continue
        if not entry.get("available"):
            entry.update({"available": True, "series": [[fed_at, value]],
                          "source": "clit", "fedAt": fed_at,
                          "note": "Alimentado pela Clit — a API da Meta não "
                                  "devolve este dado por post."})
    for entry in metrics.values():
        entry.setdefault("source", "live")


def _graph_media_info(cred, remote_id):
    """Fetch one media object's id/caption/timestamp/permalink from Graph API.

    Returns the object dict, or None when the media is not accessible with
    this credential. Only the media's own fields are read; no insights are
    needed, so a fresh post verifies even before Meta has insights for it.
    Media objects live on the Facebook Graph API host; the Instagram host
    is tried as a fallback because a credential bound to it may not work
    on the Facebook host.
    """
    if not isinstance(cred, dict):
        return None
    version = cred.get("version")
    token = cred.get("access_token")
    if (not isinstance(version, str)
            or not re.fullmatch(r"v[1-9][0-9]{0,2}\.[0-9]{1,2}", version)
            or not isinstance(token, str) or not token
            or not re.fullmatch(r"[0-9]{1,32}", remote_id or "")):
        return None
    query = urlencode({"fields": "id,caption,timestamp,permalink"})
    hosts = ["graph.facebook.com"]
    mode_host = {"instagram": "graph.instagram.com",
                 "facebook": "graph.facebook.com"}.get(cred.get("mode"))
    if mode_host and mode_host not in hosts:
        hosts.append(mode_host)
    for host in hosts:
        try:
            with closing(HTTPSConnection(host, timeout=12)) as conn:
                conn.request("GET", "/%s/%s?%s" % (version, remote_id, query),
                             headers={"Authorization": "Bearer " + token,
                                      "Accept": "application/json"})
                with closing(conn.getresponse()) as response:
                    raw = response.read(65536 + 1)
                    status = response.status
                if len(raw) > 65536 or status != 200:
                    continue
                data = json.loads(raw)
        except (OSError, HTTPException, ValueError, UnicodeError):
            continue
        if isinstance(data, dict) and data.get("id") == remote_id and "error" not in data:
            return data
    return None


def _link_feed_target(runtime, business, account, remote_id):
    """Link an unlinked Central post row to its Instagram media id.

    A publication whose worker crashed between Meta's publish call and the
    local save ends up state='published', phase='done' with a missing or
    stale remote_id, so it never appears in published targets and the feed
    endpoint refuses it. When the Graph API confirms the media belongs to
    this account, set remote_id on the single published post row whose
    caption matches the media caption. Returns True only when exactly one
    row was linked; anything ambiguous or unverifiable returns False and
    leaves the database untouched.
    """
    try:
        getter = getattr(runtime, "_credential", None)
        cred = getter(business, account) if callable(getter) else None
    except (ValueError, sqlite3.Error, OSError):
        return False
    if cred is None:
        return False
    media = _graph_media_info(cred, remote_id)
    if media is None:
        return False
    caption = media.get("caption")
    if not isinstance(caption, str) or len(caption) < 10:
        return False
    # A short shared prefix identifies the post. Stop before emoji/newlines
    # (which may be stored differently) so the LIKE match is robust.
    safe = []
    for char in caption[:30]:
        if char.isalnum() or char in " ,.!?-":
            safe.append(char)
        else:
            break
    prefix = "".join(safe).strip()
    if len(prefix) < 10:
        return False
    prefix = (prefix.replace("\\", "\\\\")
              .replace("%", "\\%").replace("_", "\\_"))
    store_fn = getattr(runtime, "store", None)
    if not callable(store_fn):
        return False
    try:
        store = store_fn(business)
    except (ValueError, sqlite3.Error, OSError):
        return False
    try:
        with store._tx() as db:
            rows = db.execute(
                """SELECT id FROM posts WHERE publication_account_id=? AND state='published'
                   AND publication_phase='done' AND caption LIKE ? ESCAPE '\\'
                   AND (remote_id IS NULL OR remote_id<>?)""",
                (account, prefix + "%", remote_id)).fetchall()
            if len(rows) != 1:
                return False
            cur = db.execute(
                "UPDATE posts SET remote_id=? WHERE id=? AND (remote_id IS NULL OR remote_id<>?)",
                (remote_id, rows[0]["id"], remote_id))
            ok = cur.rowcount == 1
            return ok
    except (sqlite3.Error, ValueError, OSError):
        return False


def handle_feed(handler, route, runtime, settings_fn, *, wall=time.time):
    """POST /panel/insights/feed — receive Clit-fed per-post metrics.

    Authenticated by the insights_feed_api_key add-on option, sent as the
    X-API-Key header (constant-time compare). The body is one validated
    feed document (see editorial_engagement_feed.validate_feed). The
    remote_id must be a verified published post of the configured account.
    Returns 200 {"ok": true, "remote_id": ..., "fed_at": ...}.
    """
    if runtime is None:
        return handler.respond(503, {"error": "engagement unavailable"})
    try:
        cfg = handler.request_configuration()
    except (ValueError, sqlite3.Error):
        return handler.respond(503, {"error": "engagement unavailable"})
    try:
        key = settings_fn().get("insights_feed_api_key")
    except (ValueError, TypeError, AttributeError):
        key = None
    presented = handler.headers.get("X-API-Key", "")
    if (not isinstance(key, str) or len(key) < _MIN_FEED_KEY_LEN
            or not isinstance(presented, str)
            or not hmac.compare_digest(presented, key)):
        return handler.respond(403, {"error": "access denied"})
    if (handler.headers.get("Content-Type", "").split(";")[0].strip().lower()
            != "application/json"):
        return handler.respond(415, {"error": "invalid content type"})
    try:
        size = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        return handler.respond(400, {"error": "invalid length"})
    if size <= 0 or size > _MAX_FEED_BODY:
        return handler.respond(413, {"error": "size not allowed"})
    try:
        raw = handler.rfile.read(size)
        if len(raw) != size:
            raise ValueError("Incomplete body")
        payload = json.loads(raw.decode("utf-8"))
        clean = feed_mod.validate_feed(payload)
    except (ValueError, UnicodeError, TypeError):
        return handler.respond(400, {"error": "invalid feed payload"})
    account = cfg.get("instagram_account_id")
    # Resolve the business that owns this account from the registry. The
    # feed route has no business in its URL, so request_business() would
    # return the primary business, which may not own the account; _target
    # then rejects it before the linkage repair ever runs. Fall back to
    # the request business when the runtime has no registry (tests).
    business = None
    registry_fn = getattr(runtime, "_registry", None)
    if callable(registry_fn):
        try:
            registry = registry_fn()
            business = registry.get(account) if isinstance(registry, dict) else None
        except (ValueError, sqlite3.Error, OSError, AttributeError):
            business = None
    if not isinstance(business, str) or not business:
        business = handler.request_business()
    if not isinstance(business, str) or not business:
        return handler.respond(404, {"error": "Insights target unavailable"})
    try:
        posts = runtime.choices(business, account)
    except (ValueError, sqlite3.Error, OSError):
        return handler.respond(404, {"error": "Insights target unavailable"})
    if not any(post.remote_id == clean["remote_id"] for post in posts):
        # The media may be published on Instagram but unlinked in Central
        # (confirm-phase crash lost the media id). Verify it with Graph API
        # and repair the linkage; otherwise refuse it as before.
        if not _link_feed_target(runtime, business, account, clean["remote_id"]):
            return handler.respond(404, {"error": "Insights target unavailable"})
    fed_at = int(wall())
    try:
        with closing(runtime.open_db()) as db:
            with db:
                feed_mod.write_feed(db, account, clean["remote_id"], clean,
                                    fed_at)
    except (sqlite3.Error, ValueError, OSError):
        return handler.respond(503, {"error": "engagement unavailable"})
    return handler.respond(200, {"ok": True, "remote_id": clean["remote_id"],
                                 "fed_at": fed_at})


def _fed_breakdown(fed, name):
    """One fed breakdown dict, or None when the feed has none."""
    if not fed:
        return None
    found = (fed.get("breakdowns") or {}).get(name)
    if not isinstance(found, dict) or not isinstance(found.get("values"), dict):
        return None
    return found


def _post_sections(runtime, business, account, post, metrics, fed=None, fed_at=None):
    """Post sections; fed Clit data fills what the Graph API cannot serve.

    Live Graph API data always wins where it exists. A fed value is used
    only for a section the API does not deliver per post, and it is marked
    with source "clit" and fedAt so the panel shows where it came from.
    """
    info = runtime.selected_post(business, account, post)
    published_at = (info.published_at if info is not None
                    and type(info.published_at) is int else None)
    parts = {name: _latest(metrics, name) for name in
             ("likes", "comments", "shares", "saved", "reposts")}
    total = total_interactions(parts)
    views_series = []
    if published_at is not None:
        try:
            views_series = runtime.series(business, account, post, "views", "lifetime",
                                          start=published_at, end=published_at + 3601)
        except (sqlite3.Error, ValueError, OSError):
            views_series = []
    buckets = (first_hour_buckets(views_series, published_at)
               if published_at is not None else [None, None, None, None])
    first_hour_source = "live"
    if all(value is None for value in buckets) and fed \
            and isinstance(fed.get("first_hour"), list):
        buckets = list(fed["first_hour"])
        first_hour_source = "clit"
    card = None
    if info is not None:
        label = info.label if isinstance(info.label, str) else ""
        permalink = info.permalink if isinstance(info.permalink, str) else None
        card = {"label": label or (info.format.title()
                                    if isinstance(info.format, str) else "Publicação"),
                "format": info.format if isinstance(info.format, str) else "",
                "publishedAt": published_at, "permalink": permalink,
                "products": [{"number": number, "name": name, "note": note}
                             for number, name, note in post_cards.products_for(permalink)]}
    fed_followers = _fed_breakdown(fed, "follower_type")
    followers = {"available": False,
                 "reason": "A API da Meta não entrega a quebra seguidores × "
                           "não-seguidores por post — só da conta inteira, "
                           "nos últimos 7 dias."}
    follower_share = None
    if fed_followers is not None:
        values = fed_followers["values"]
        unit = fed_followers["unit"]
        got = values.get("FOLLOWER")
        others = values.get("NON_FOLLOWER")
        if isinstance(got, (int, float)) and isinstance(others, (int, float)):
            base = got + others if unit == "count" else 100
            followers = {"available": True, "followers": got,
                         "nonFollowers": others, "base": base,
                         "unit": unit, "source": "clit", "fedAt": fed_at,
                         "reason": None}
            if unit == "count" and base > 0:
                follower_share = {"followers": got, "non_followers": others}
    fed_source = _fed_breakdown(fed, "source")
    source = {"available": False,
              "reason": "A API da Meta não entrega a origem das views "
                        "(Feed × Perfil), nem por post nem por conta."}
    if fed_source is not None:
        values = fed_source["values"]
        unit = fed_source["unit"]
        base = (sum(values.values()) if unit == "count"
                else 100 if unit == "percent" else None)
        if base:
            source = {"available": True, "values": dict(values),
                      "unit": unit, "base": base,
                      "source": "clit", "fedAt": fed_at, "reason": None}
    fed_age = _fed_breakdown(fed, "age")
    fed_gender = _fed_breakdown(fed, "gender")
    fed_country = _fed_breakdown(fed, "country")
    demographics = {"available": False,
                    "reason": "A API da Meta não entrega idade, gênero e país "
                              "de quem viu um post — só do público da conta."}
    top_age = None
    if fed_age is not None or fed_gender is not None or fed_country is not None:
        unit = (fed_age or fed_gender or fed_country)["unit"]
        age = (fed_age or {}).get("values", {})
        gender = (fed_gender or {}).get("values", {})
        country = (fed_country or {}).get("values", {})
        demographics = {"available": True, "source": "clit", "fedAt": fed_at,
                        "origin": "post", "unit": unit,
                        "age": dict(age), "gender": dict(gender),
                        "country": dict(country), "reason": None}
        if age and sum(age.values()) > 0:
            name = max(age, key=age.get)
            top_age = {"bucket": name,
                       "share": age[name] / sum(age.values()) * 100}
    return {
        "post": card,
        "totals": {"totalInteractions": total,
                   "engagementRate": engagement_rate(total, _latest(metrics, "reach"))},
        "firstHour": {"buckets": buckets, "publishedAt": published_at,
                      "source": first_hour_source,
                      "fedAt": fed_at if first_hour_source == "clit" else None},
        "followers": followers,
        "source": source,
        "demographics": demographics,
        "readings": quick_reads(follower_share=follower_share,
                                first_hour={"buckets": buckets},
                                top_age=top_age, scope="post"),
    }


_DAY = 86400
_WINDOW_DAYS = 28
_FORMAT_LABELS = {"feed": "Feed", "carousel": "Carrossel", "reel": "Reels",
                  "story": "Stories"}


def _day(epoch):
    """dd/mm/yyyy in America/Sao_Paulo, or None without a valid timestamp."""
    if type(epoch) is not int or epoch < 0:
        return None
    return datetime.fromtimestamp(epoch, ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y")


def _safe_series(runtime, business, account, post_id, metric, period, start, end,
                 breakdown=None):
    """Stored series for one metric, or [] when it cannot be read."""
    try:
        found = runtime.series(business, account, post_id, metric, period,
                               start=start, end=end, breakdown=breakdown)
        return list(found) if found else []
    except (sqlite3.Error, ValueError, OSError, TypeError):
        return []


def _safe_breakdowns(runtime, business, account, metric, dimension, start, end):
    """Latest {bucket: value} for one demographic dimension, or {}."""
    try:
        found = runtime.breakdowns(business, account, None, metric, "lifetime",
                                   dimension, start=start, end=end)
        if isinstance(found, dict):
            return {key: value for key, value in found.items()
                    if isinstance(value, (int, float))}
    except (sqlite3.Error, ValueError, OSError, TypeError, KeyError):
        return {}
    return {}


def _safe_posts(runtime, business, account):
    """Central-published posts of the account, or [] when unreadable."""
    try:
        return list(runtime.choices(business, account) or ())
    except (sqlite3.Error, ValueError, OSError, TypeError):
        return []


def _media_series(runtime, business, account, posts, start, end):
    """{post_id: (post, {metric: lifetime series})} for posts with samples.

    A post whose series cannot be read is skipped, never zero-filled.
    """
    wanted = ("views", "likes", "comments", "shares", "saved", "reposts",
              "profile_visits", "profile_links_taps")
    out = {}
    for post in posts:
        post_id = getattr(post, "post_id", None)
        if not isinstance(post_id, str):
            continue
        series = {}
        for metric in wanted:
            got = _safe_series(runtime, business, account, post_id, metric,
                               "lifetime", start, end)
            if got:
                series[metric] = got
        if series:
            out[post_id] = (post, series)
    return out


def _post_label(post):
    """Caption start of a published post, or its format as a label."""
    label = getattr(post, "label", None)
    if isinstance(label, str) and label.strip():
        return label.strip()
    fmt = getattr(post, "format", None)
    return fmt.title() if isinstance(fmt, str) and fmt else "Publicação"


def _account_context(posts, start, current_start):
    """One honest context line: last feed post and history coverage."""
    stamps = [post.published_at for post in posts
              if getattr(post, "format", None) in ("feed", "carousel", "reel")
              and type(getattr(post, "published_at", None)) is int]
    if stamps:
        text = "Último post no feed: %s." % _day(max(stamps))
    else:
        text = ("Sem publicações no feed registadas pela Central desde %s."
                % _day(start))
    if current_start < start:
        text += (" Histórico de 28 dias incompleto — os dados da conta só "
                 "existem desde %s; a comparação com o período anterior "
                 "aparece quando houver histórico." % _day(start))
    return text


def _window_gains(media, window_start, end):
    """(views gained, interactions gained) per post inside the window.

    view_gains maps post_id to (gain, span_start); inter_gains maps post_id
    to the total-interactions gain (None parts make the total unknown, so
    the post is left out rather than summed partially).
    """
    view_gains, inter_gains = {}, {}
    for post_id, (post, series) in media.items():
        published_at = getattr(post, "published_at", None)
        found = lifetime_gain(series.get("views", []), window_start, end,
                              published_at)
        if found is not None:
            view_gains[post_id] = found
        parts = {}
        for name in PARTS:
            part = lifetime_gain(series.get(name, []), window_start, end,
                                 published_at)
            parts[name] = part[0] if part is not None else None
        total = total_interactions(parts)
        if total is not None:
            inter_gains[post_id] = total
    return view_gains, inter_gains


def _by_format(media, gains):
    """{content-type label: summed gain} for one gains mapping."""
    totals = {}
    for post_id, gain in gains.items():
        post = media[post_id][0]
        label = _FORMAT_LABELS.get(getattr(post, "format", ""), "Outros")
        value = gain[0] if isinstance(gain, tuple) else gain
        totals[label] = totals.get(label, 0) + value
    return totals


def _split_rows(values, empty_reason, note=None):
    """Ranked {label, value, share} rows for a split, or its honest gap."""
    rows, base = ranked_shares(values)
    return {"available": bool(rows),
            "rows": [{"label": label, "value": value, "share": share}
                     for label, value, share in rows],
            "base": base,
            "reason": None if rows else empty_reason,
            "note": note}


def _account_sections(runtime, business, account, metrics, start, end,
                      username=None, display_name=None):
    # The account view follows the static "Painel do Instagram" order:
    # header, highlight KPIs (28 days, with deltas), comparison, splits,
    # top content, best feed posts, best time, audience, retomada, footer.
    # Every number comes from the stored series; a missing source stays
    # missing ("Indisponível"/"Ainda sem dados"), never zero or invented.
    current_start = max(0, end - _WINDOW_DAYS * _DAY)
    previous_start = max(0, end - 2 * _WINDOW_DAYS * _DAY)
    week_start = max(0, end - 7 * _DAY)
    previous_week_start = max(0, current_start - 7 * _DAY)
    data_start = _day(start)
    reach = _safe_series(runtime, business, account, None, "reach", "day",
                         previous_start, end)
    profile_views = _safe_series(runtime, business, account, None,
                                 "profile_views", "day", previous_start, end)
    views = _safe_series(runtime, business, account, None, "views", "day",
                         previous_start, end)
    interactions = _safe_series(runtime, business, account, None,
                                "total_interactions", "day", previous_start, end)
    viewers_now, viewers_days = window_sum(reach, current_start, end)
    viewers_prev, _ = window_sum(reach, previous_start, current_start)
    pv_now, pv_days = window_sum(profile_views, current_start, end)
    pv_prev, _ = window_sum(profile_views, previous_start, current_start)
    views_now = latest_in_window(views, current_start, end)
    views_prev = latest_in_window(views, previous_start, current_start)
    inter_now = latest_in_window(interactions, current_start, end)
    inter_prev = latest_in_window(interactions, previous_start, current_start)
    reach_week, _ = window_sum(reach, week_start, end)
    reach_week_prev, _ = window_sum(reach, previous_week_start, current_start)
    rate_now = engagement_rate(inter_now, reach_week)
    rate_prev = engagement_rate(inter_prev, reach_week_prev)
    posts = _safe_posts(runtime, business, account)
    media = _media_series(runtime, business, account, posts, start, end)

    def _partial(days):
        if days >= _WINDOW_DAYS:
            return None
        return ("Parcial: %d de %d dias com dados (desde %s)."
                % (days, _WINDOW_DAYS, data_start)) if days else None

    header = {
        "handle": ("@" + username) if isinstance(username, str) and username else None,
        "displayName": display_name if isinstance(display_name, str) and display_name else None,
        "title": "Painel do Instagram · UmDoisLab",
        "phrase": "Da rua para o laboratório. Do laboratório para as suas mãos.",
        "bio": None,
        "accountType": None,
        "following": None,
        "posts": None,
        "followers": _latest(metrics, "follower_count"),
        "website": "https://umdoislab.com.br",
    }
    kpis = [
        {"key": "followers", "label": "Seguidores",
         "value": _latest(metrics, "follower_count"), "delta": None,
         "windowDays": None, "state": "unavailable",
         "note": "O Instagram não retornou esse dado — o coletor não lê "
                 "follower_count, que não é uma métrica de Insights."},
        {"key": "views", "label": "Views", "value": views_now,
         "delta": delta_pct(views_now, views_prev), "windowDays": 7,
         "state": "ok" if views_now is not None else "empty",
         "note": "Total dos últimos 7 dias — a API só devolve o total "
                 "rolante de 7 dias; o total de 28 dias não está disponível."},
        {"key": "viewers", "label": "Viewers (estimado)", "value": viewers_now,
         "delta": delta_pct(viewers_now, viewers_prev), "windowDays": 28,
         "state": "ok" if viewers_now is not None else "empty",
         "note": _partial(viewers_days) or
                 "Contas únicas que viram (estimado) — no app do Instagram "
                 "aparece como Espectadores."},
        {"key": "interactions", "label": "Interações de conteúdo",
         "value": inter_now, "delta": delta_pct(inter_now, inter_prev),
         "windowDays": 7,
         "state": "ok" if inter_now is not None else "empty",
         "note": "Total dos últimos 7 dias — a API só devolve o total "
                 "rolante de 7 dias; o total de 28 dias não está disponível."},
        {"key": "profileViews", "label": "Visitas ao perfil", "value": pv_now,
         "delta": delta_pct(pv_now, pv_prev), "windowDays": 28,
         "state": "ok" if pv_now is not None else "empty",
         "note": _partial(pv_days)},
        {"key": "netFollowers", "label": "Seguidores líquidos", "value": None,
         "delta": None, "windowDays": None, "state": "unavailable",
         "note": "O Instagram não retornou esse dado — sem follower_count e "
                 "sem follows_and_unfollows no coletor."},
    ]
    comparison = {
        "rows": [
            {"key": "views", "label": "Views", "current": views_now,
             "previous": views_prev, "windowDays": 7},
            {"key": "viewers", "label": "Viewers (estimado)",
             "current": viewers_now, "previous": viewers_prev, "windowDays": 28},
            {"key": "interactions", "label": "Interações de conteúdo",
             "current": inter_now, "previous": inter_prev, "windowDays": 7},
            {"key": "profileViews", "label": "Visitas ao perfil",
             "current": pv_now, "previous": pv_prev, "windowDays": 28},
            {"key": "netFollowers", "label": "Seguidores líquidos",
             "current": None, "previous": None, "windowDays": None},
        ],
        "engagementRate": {
            "current": rate_now, "previous": rate_prev,
            "note": "Interações dos últimos 7 dias ÷ alcance dos últimos "
                    "7 dias.",
        },
        "context": _account_context(posts, start, current_start),
    }

    def bucket(value):
        try:
            series = runtime.series(business, account, None, "views", "day",
                                    start=start, end=end,
                                    breakdown={"follow_type": value})
        except (sqlite3.Error, ValueError, OSError):
            return None
        return series[-1][1] if series else None

    followers = bucket("FOLLOWER")
    non_followers = bucket("NON_FOLLOWER")
    share = None
    if isinstance(followers, (int, float)) and isinstance(non_followers, (int, float)):
        share = {"followers": followers, "non_followers": non_followers}
    demographics = {"available": False, "source": "engaged_audience",
                    "timeframe": "this_month", "age": {}, "gender": {},
                    "country": {}, "city": {}, "reason": None}
    try:
        for dimension in ("age", "gender", "country", "city"):
            found = runtime.breakdowns(business, account, None,
                                       "engaged_audience_demographics", "lifetime",
                                       dimension, start=start, end=end)
            if isinstance(found, dict):
                demographics[dimension] = {key: value for key, value in found.items()
                                           if isinstance(value, (int, float))}
        demographics["available"] = bool(demographics["age"] or demographics["gender"]
                                         or demographics["country"] or demographics["city"])
    except (sqlite3.Error, ValueError, OSError):
        demographics = {"available": False, "source": "engaged_audience",
                        "timeframe": "this_month", "age": {}, "gender": {},
                        "country": {}, "city": {},
                        "reason": "Não foi possível ler a demografia."}
    if not demographics["available"] and not demographics["reason"]:
        demographics["reason"] = ("Ainda sem dados — a demografia precisa de 100 "
                                  "engajamentos no mês.")
    top_age = None
    age = demographics["age"]
    if age and sum(age.values()) > 0:
        name = max(age, key=age.get)
        top_age = {"bucket": name, "share": age[name] / sum(age.values()) * 100}

    view_gains, inter_gains = _window_gains(media, current_start, end)
    content_note = ("Só publicações feitas pela Central desde %s, com "
                    "amostras guardadas." % data_start)
    spans = [span for _, span in view_gains.values()]
    short = [span for span in spans if span > current_start]
    if short:
        content_note += " Ganhos a partir de %s." % _day(max(short))
    splits = {
        "followerType": _split_rows(
            {"Seguidores": share["followers"],
             "Não seguidores": share["non_followers"]} if share else {},
            "Ainda sem dados de quebra por seguidor."),
        "viewsByContent": _split_rows(
            _by_format(media, view_gains),
            "Ainda sem dados por tipo de conteúdo.", note=content_note),
        "interactionsByContent": _split_rows(
            _by_format(media, inter_gains),
            "Ainda sem dados por tipo de conteúdo.", note=content_note),
    }
    splits["followerType"]["base"] = (
        share["followers"] + share["non_followers"]) if share else None
    ranked = sorted(view_gains.items(), key=lambda item: -item[1][0])[:5]
    top_content = {
        "available": bool(ranked),
        "rows": [{"label": _post_label(media[post_id][0]),
                  "format": media[post_id][0].format,
                  "publishedAt": media[post_id][0].published_at,
                  "permalink": media[post_id][0].permalink
                  if isinstance(media[post_id][0].permalink, str) else None,
                  "views": gain, "since": span}
                 for post_id, (gain, span) in ranked],
        "reason": None if ranked else
            "Ainda sem dados de views por conteúdo nos últimos 28 dias.",
        "note": content_note,
    }
    best = []
    for post_id, (post, series) in media.items():
        if getattr(post, "format", None) not in ("feed", "carousel", "reel"):
            continue
        views_now_post = latest_value(series.get("views", []))
        if views_now_post is None:
            continue
        parts = {name: latest_value(series.get(name, [])) for name in PARTS}
        best.append({
            "label": _post_label(post), "format": post.format,
            "publishedAt": post.published_at,
            "permalink": post.permalink if isinstance(post.permalink, str) else None,
            "views": views_now_post,
            "interactions": total_interactions(parts),
            "likes": parts["likes"], "comments": parts["comments"],
            "shares": parts["shares"], "saved": parts["saved"],
            "reposts": parts["reposts"],
            "profileVisits": latest_value(series.get("profile_visits", [])),
            "profileLinksTaps": latest_value(series.get("profile_links_taps", [])),
        })
    best.sort(key=lambda item: -item["views"])
    best_posts = {
        "available": bool(best),
        "rows": best[:3],
        "reason": None if best else "Ainda sem dados de posts do feed.",
        "note": "Views vitalícias guardadas pela Central desde %s." % data_start,
    }
    audience = {"available": False, "source": "followers",
                "timeframe": "this_month", "age": {}, "gender": {},
                "country": {}, "city": {}, "reason": None}
    for dimension in ("age", "gender", "country", "city"):
        audience[dimension] = _safe_breakdowns(
            runtime, business, account, "follower_demographics", dimension,
            start, end)
    audience["available"] = bool(audience["age"] or audience["gender"]
                                 or audience["country"] or audience["city"])
    if not audience["available"]:
        audience["reason"] = ("Ainda sem dados — a demografia de seguidores "
                              "precisa de 100+ seguidores.")
    return {
        "post": None,
        "totals": None,
        "firstHour": None,
        "followers": {"available": share is not None,
                      "followers": share["followers"] if share else None,
                      "nonFollowers": share["non_followers"] if share else None,
                      "base": (share["followers"] + share["non_followers"]) if share else None,
                      "reason": None if share else "Ainda sem dados de quebra por seguidor."},
        "source": {"available": False,
                   "reason": "A API da Meta não entrega a origem das views "
                             "(Feed × Perfil), nem por post nem por conta."},
        "demographics": demographics,
        "readings": quick_reads(follower_share=share, first_hour=None, top_age=top_age),
        "header": header,
        "kpis": kpis,
        "comparison": comparison,
        "splits": splits,
        "topContent": top_content,
        "bestPosts": best_posts,
        "bestTime": {"available": False,
                     "reason": "O Instagram não retornou esse dado — a API "
                               "da Meta não entrega seguidores online nem "
                               "melhor horário para postar, e a Central não "
                               "tem outra fonte ao vivo para isso."},
        "audience": audience,
        "retomada": {"available": False,
                     "reason": "O plano da retomada vive no workspace da "
                               "Central (campanhas/roadmap); o backend de "
                               "Engajamento não tem leitura desse workspace — "
                               "seria uma integração nova."},
        "footer": {"text": "Fonte dos dados: API da Meta (ao vivo) + dados "
                           "alimentados pela Clit quando a API não entrega. "
                           "Nada aqui é inventado — sem dado, aparece "
                           "“Ainda sem dados”."},
    }


def handle(handler, method, route, runtime, authorize, *, wall=time.time):
    try:
        cfg = handler.request_configuration()
    except (ValueError, sqlite3.Error):
        return handler.respond(503, {"error": "engagement unavailable"})
    if (method not in ("GET", "POST") or not authorize(handler.headers, cfg)
            or not handler.central_origin(cfg, write=method == "POST")):
        return handler.respond(403, {"error": "access denied"})
    if runtime is None:
        return handler.respond(503, {"error": "engagement unavailable"})
    business = handler.request_business()
    account = cfg.get("instagram_account_id")
    cookie = handler.headers.get("Cookie", "")
    password = cfg.get("panel_password")
    action = "insights:refresh:" + business
    try:
        if len(route.query) > 256 or (method == "POST" and route.query):
            raise ValueError("Invalid query")
        fields = _body(handler) if method == "POST" else _fields(route.query, {"post"})
    except (ValueError, UnicodeError):
        return handler.respond(400, {"error": "invalid Insights request"})
    post = fields.get("post") or None
    try:
        if method == "POST":
            reason, csrf = fields.get("reason"), fields.get("csrf", "")
            if reason not in ("manual", "open") or not panel_login.admin_csrf_valid(
                    cookie, password, action, csrf):
                return handler.respond(403, {"error": "access denied"})
            result = runtime.request(business, account, post, reason=reason)
            return handler.respond(202, {"request": result})
        csrf = panel_login.admin_csrf_token(cookie, password, action)
        if not csrf:
            return handler.respond(403, {"error": "access denied"})
        state = runtime.status(business, account, post)
        end = int(wall()) + 1
        start = max(runtime.start, end - 30 * 86400)
        metrics = {}
        for name in (_METRICS if post else _ACCOUNT_METRICS):
            # "viewers" is not a Meta metric: the app label maps to reach
            # (unique accounts, estimated), which is already collected.
            source = "reach" if name == "viewers" else name
            series = runtime.series(business, account, post, source,
                                    "lifetime" if post else "day",
                                    start=start, end=end) if start < end else []
            metrics[name] = {"available": bool(series), "series": series}
            if name == "viewers":
                metrics[name]["note"] = ("Contas únicas que viram (estimado) — no app "
                                         "do Instagram aparece como Espectadores.")
            if post and name == "accounts_engaged":
                metrics[name]["note"] = ("A API da Meta não entrega contas engajadas "
                                         "por post — só da conta inteira.")
            if not post and name in ACCOUNT_TOTAL_METRICS:
                metrics[name]["windowDays"] = ACCOUNT_TOTAL_WINDOW_DAYS
        payload = {**state, "csrf": csrf, "metrics": metrics}
        if post:
            fed = fed_at = None
            try:
                selected = runtime.selected_post(business, account, post)
                remote = getattr(selected, 'remote_id', None) if selected is not None else None
            except (sqlite3.Error, ValueError, OSError):
                remote = None
            if remote:
                found = _read_fed(runtime, account, remote)
                if found is not None:
                    fed, fed_at, _fed_by = found
                    _overlay_fed_metrics(metrics, fed, fed_at)
            payload.update(_post_sections(runtime, business, account, post,
                                          metrics, fed=fed, fed_at=fed_at))
        else:
            payload.update(_account_sections(runtime, business, account, metrics,
                                            start, end,
                                            username=cfg.get("instagram_expected_username"),
                                            display_name=cfg.get("account_display_name")))
        return handler.respond(200, payload)
    except sqlite3.Error:
        return handler.respond(503, {"error": "engagement unavailable"})
    except (ValueError, OSError):
        return handler.respond(404, {"error": "Insights target unavailable"})
