"""Resolve Insights media using existing, account-owned publication receipts."""
from dataclasses import dataclass
import json
import re
from urllib.parse import urlsplit

_META_ID = re.compile(r"[0-9]{1,32}")
_POST_ID = re.compile(r"[0-9a-f]{32}")


@dataclass(frozen=True)
class Published:
    post_id: str
    remote_id: str
    format: str
    published_at: int
    label: str = ""
    permalink: str | None = None


def _permalink(details):
    """Instagram publication link from the stored receipt, or None.

    Same rule as the history recorder: https, instagram.com, a /p/, /reel/
    or /stories/ path, no query or fragment.
    """
    value = details.get("permalink") if isinstance(details, dict) else None
    if not isinstance(value, str) or len(value) > 400:
        return None
    parts = urlsplit(value)
    if (parts.scheme == "https" and parts.netloc in ("www.instagram.com", "instagram.com")
            and not parts.query and not parts.fragment
            and parts.path.startswith(("/p/", "/reel/", "/stories/"))):
        return value
    return None


def published_targets(store, account, *, start, now, post_id=None, remote_id=None):
    """Return only verified published rows; never use draft creation or schedule dates."""
    if (not isinstance(account, str) or not _META_ID.fullmatch(account)
            or type(start) is not int or type(now) is not int or not 0 <= start <= now
            or (post_id is not None and
                (not isinstance(post_id, str) or not _POST_ID.fullmatch(post_id)))
            or (remote_id is not None and
                (not isinstance(remote_id, str) or not _META_ID.fullmatch(remote_id)))):
        raise ValueError("Invalid Insights target")
    params = [account]
    query = """
        SELECT p.id, p.remote_id, p.format, p.remote_details, substr(p.caption,1,90) AS label,
               (SELECT MIN(a.at) FROM audit a
                 WHERE a.post_id=p.id AND a.event='publication_published') AS receipt
          FROM posts p
         WHERE p.state='published' AND p.publication_phase='done'
           AND p.publication_account_id=? AND p.remote_id IS NOT NULL
           AND NOT EXISTS (
               SELECT 1 FROM remote_deletions d
                WHERE d.account_id=p.publication_account_id AND d.remote_id=p.remote_id
                  AND d.status IN ('issued','unknown','confirmed')
           )
    """
    if post_id is not None:
        query += " AND p.id=?"
        params.append(post_id)
    if remote_id is not None:
        query += " AND p.remote_id=?"
        params.append(remote_id)
    out = []
    with store._db() as db:
        for row in db.execute(query, params):
            remote = row["remote_id"]
            if not isinstance(remote, str) or not _META_ID.fullmatch(remote):
                continue
            stamp = row["receipt"]
            details = {}
            try:
                details = json.loads(row["remote_details"] or "{}")
                if isinstance(details, dict) and type(details.get("timestamp")) is int:
                    stamp = details["timestamp"]
            except (TypeError, ValueError, RecursionError):
                details = {}
            if type(stamp) is int and start <= stamp <= now:
                label = " ".join((row["label"] or "").split())
                out.append(Published(row["id"], remote, row["format"], stamp, label,
                                     _permalink(details)))
    return tuple(sorted(out, key=lambda x: (-x.published_at, x.post_id)))
