"""Owner-session-only HTTP boundary for the Central Editorial Insights panel."""
import re
import sqlite3
import time
from urllib.parse import parse_qs

import panel_login
from editorial_engagement_app import ACCOUNT_TOTAL_METRICS, ACCOUNT_TOTAL_WINDOW_DAYS

PATH = "/panel/insights/data"
_POST = re.compile(r"[0-9a-f]{32}")
_MAX_BODY = 2048
_METRICS = ("reach", "views", "viewers", "likes", "comments", "shares",
            "saved", "reposts", "follows", "profile_visits", "profile_links_taps")
_ACCOUNT_METRICS = ("reach", "views", "viewers", "total_interactions",
                    "profile_views", "follower_count", "profile_links_taps")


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
            series = runtime.series(business, account, post, name,
                                    "lifetime" if post else "day",
                                    start=start, end=end) if start < end else []
            metrics[name] = {"available": bool(series), "series": series}
            if not post and name in ACCOUNT_TOTAL_METRICS:
                metrics[name]["windowDays"] = ACCOUNT_TOTAL_WINDOW_DAYS
        return handler.respond(200, {**state, "csrf": csrf, "metrics": metrics})
    except sqlite3.Error:
        return handler.respond(503, {"error": "engagement unavailable"})
    except (ValueError, OSError):
        return handler.respond(404, {"error": "Insights target unavailable"})
