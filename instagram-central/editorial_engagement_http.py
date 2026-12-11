"""Owner-session-only HTTP boundary for the Central Editorial Insights panel."""
import re
import sqlite3
import time
from urllib.parse import parse_qs

import panel_login
from editorial_engagement_app import ACCOUNT_TOTAL_METRICS, ACCOUNT_TOTAL_WINDOW_DAYS
from editorial_engagement_compute import (
    engagement_rate, first_hour_buckets, quick_reads, total_interactions)
import editorial_engagement_post_cards as post_cards

PATH = "/panel/insights/data"
_POST = re.compile(r"[0-9a-f]{32}")
_MAX_BODY = 2048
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


def _post_sections(runtime, business, account, post, metrics):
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
    return {
        "post": card,
        "totals": {"totalInteractions": total,
                   "engagementRate": engagement_rate(total, _latest(metrics, "reach"))},
        "firstHour": {"buckets": buckets, "publishedAt": published_at},
        "followers": {"available": False,
                      "reason": "A API da Meta não entrega a quebra seguidores × "
                                "não-seguidores por post — só da conta inteira, "
                                "nos últimos 7 dias."},
        "source": {"available": False,
                   "reason": "A API da Meta não entrega a origem das views "
                             "(Feed × Perfil), nem por post nem por conta."},
        "demographics": {"available": False,
                         "reason": "A API da Meta não entrega idade, gênero e país "
                                   "de quem viu um post — só do público da conta."},
        "readings": quick_reads(follower_share=None,
                                first_hour={"buckets": buckets}, top_age=None),
    }


def _account_sections(runtime, business, account, metrics, start, end):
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
                    "country": {}, "reason": None}
    try:
        for dimension in ("age", "gender", "country"):
            found = runtime.breakdowns(business, account, None,
                                       "engaged_audience_demographics", "lifetime",
                                       dimension, start=start, end=end)
            if isinstance(found, dict):
                demographics[dimension] = {key: value for key, value in found.items()
                                           if isinstance(value, (int, float))}
        demographics["available"] = bool(demographics["age"] or demographics["gender"]
                                         or demographics["country"])
    except (sqlite3.Error, ValueError, OSError):
        demographics = {"available": False, "source": "engaged_audience",
                        "timeframe": "this_month", "age": {}, "gender": {},
                        "country": {}, "reason": "Não foi possível ler a demografia."}
    if not demographics["available"] and not demographics["reason"]:
        demographics["reason"] = ("Ainda sem dados — a demografia precisa de 100 "
                                  "engajamentos no mês.")
    top_age = None
    age = demographics["age"]
    if age and sum(age.values()) > 0:
        name = max(age, key=age.get)
        top_age = {"bucket": name, "share": age[name] / sum(age.values()) * 100}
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
            payload.update(_post_sections(runtime, business, account, post, metrics))
        else:
            payload.update(_account_sections(runtime, business, account, metrics,
                                            start, end))
        return handler.respond(200, payload)
    except sqlite3.Error:
        return handler.respond(503, {"error": "engagement unavailable"})
    except (ValueError, OSError):
        return handler.respond(404, {"error": "Insights target unavailable"})
