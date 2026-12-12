"""Compose the native Insights service without dependencies on publishing."""
from contextlib import closing
import logging
import re
import time

from editorial_engagement_graph import reader
from editorial_engagement_refresh import Refresh
from editorial_engagement_schedule import Schedule
from editorial_engagement_store import read_latest_breakdowns, read_series
from editorial_engagement_targets import published_targets
from editorial_engagement_worker import Plan, Worker

LOGGER = logging.getLogger("instagram-central")

_ACCOUNT = re.compile(r"[0-9]{1,32}")


class Runtime:
    def __init__(self, *, accounts, store, credential, queries, open_db, start,
                 interval=900, recent_limit=12, recent_days=30, make_reader=reader,
                 wall=time.time, monotonic=time.monotonic):
        if (type(start) is not int or start < 0 or
                type(recent_limit) is not int or not 1 <= recent_limit <= 100 or
                type(recent_days) is not int or not 1 <= recent_days <= 90):
            raise ValueError("Invalid Insights runtime settings")
        self.accounts, self.store, self.credential = accounts, store, credential
        self.queries, self.open_db, self.start = queries, open_db, start
        self.recent_limit, self.recent_seconds = recent_limit, recent_days * 86400
        self.make_reader, self.wall = make_reader, wall
        self.refresh = Refresh(interval=interval, wall=wall, monotonic=monotonic)
        self.worker = Worker(self.refresh, open_db, self._resolve, wall=wall)
        self.schedule = Schedule(self.worker, self.refresh, self._periodic,
                                 wall=wall, monotonic=monotonic)

    def _registry(self):
        # Resolver receives business/ID pairs only from the server account registry.
        registry, ambiguous = {}, set()
        for business, account in self.accounts():
            if not isinstance(account, str) or not _ACCOUNT.fullmatch(account):
                continue
            if account in registry and registry[account] != business:
                ambiguous.add(account)
            registry[account] = business
        return {account: business for account, business in registry.items()
                if account not in ambiguous}

    def _posted(self, business, account, **selectors):
        now = int(self.wall())
        if now < self.start:
            return ()
        return published_targets(self.store(business), account, start=self.start,
                                 now=now, **selectors)

    def _credential(self, business, account):
        cred = self.credential(business, account)
        if (not isinstance(cred, dict) or
                cred.get("purpose") != "instagram_insights" or
                cred.get("business_id") != business or cred.get("account_id") != account or
                cred.get("mode") not in ("instagram", "facebook") or
                not cred.get("version") or not cred.get("access_token")):
            return None
        return cred

    def _periodic(self):
        if self.wall() <= self.start:
            return
        cutoff = int(self.wall()) - self.recent_seconds
        for account, business in self._registry().items():
            if not self._credential(business, account):
                continue
            yield account, None
            rows = [row for row in self._posted(business, account)
                    if row.published_at >= cutoff and
                    (row.format != "story" or row.published_at > self.wall() - 86400)]
            # Dedupe overlapping local records without requesting a remote ID twice.
            for remote in list(dict.fromkeys(row.remote_id for row in rows))[:self.recent_limit]:
                yield account, remote

    def _resolve(self, target):
        account, remote = target
        business = self._registry().get(account)
        if business is None or self.wall() <= self.start:
            # Diagnostic only: target identity, never credentials.
            LOGGER.info("INSIGHTS_RESOLVE none reason=%s target=%s",
                        "no_business" if business is None else "before_start", target)
            return None
        cred = self._credential(business, account)
        if not cred:
            LOGGER.info("INSIGHTS_RESOLVE none reason=no_credential target=%s", target)
            return None
        posts = self._posted(business, account, remote_id=remote) if remote else ()
        if remote and not posts:
            LOGGER.info("INSIGHTS_RESOLVE none reason=no_posts target=%s", target)
            return None
        post = posts[0] if posts else None
        queries = tuple(self.queries(account, post))
        if not queries:
            LOGGER.info("INSIGHTS_RESOLVE none reason=no_queries target=%s", target)
            return None
        ids = {remote} if remote else {account}
        get = self.make_reader(cred["mode"], cred["version"], cred["access_token"], ids)
        return Plan(account, queries, frozenset({remote} if remote else ()), self.start, get)

    def _target(self, business, account, post_id):
        # The HTTP boundary must separately authorize this business for the viewer.
        if self._registry().get(account) != business:
            raise ValueError("Insights account unavailable")
        if post_id is None:
            return account, None
        posts = self._posted(business, account, post_id=post_id)
        if not posts:
            raise ValueError("Insights post unavailable")
        return account, posts[0].remote_id

    def choices(self, business, account):
        self._target(business, account, None)
        return self._posted(business, account)

    def request(self, business, account, post_id, *, reason):
        target = self._target(business, account, post_id)
        if not self._credential(business, account):
            return "not_configured"
        result = self.schedule.request(target, reason=reason)
        if reason == "manual" and target[1] is not None:
            # A click on a post also refreshes its own account, not other posts.
            # Request the selected post first; the scheduler dedupes each target.
            self.schedule.request((account, None), reason=reason)
        return result

    def status(self, business, account, post_id=None):
        target = self._target(business, account, post_id)
        return {**self.worker.status(target),
                "configured": self._credential(business, account) is not None}

    def selected_post(self, business, account, post_id):
        """The verified published post for the panel card, or None."""
        account, remote = self._target(business, account, post_id)
        if not remote:
            return None
        posts = self._posted(business, account, remote_id=remote)
        return posts[0] if posts else None

    def breakdowns(self, business, account, post_id, metric, period, dimension,
                   *, start, end):
        """Latest {bucket: value} for one breakdown dimension."""
        account, remote = self._target(business, account, post_id)
        with closing(self.open_db()) as db:
            return read_latest_breakdowns(db, account, "media" if remote else "account",
                                          remote or account, metric, period, dimension,
                                          start=start, end=end)

    def series(self, business, account, post_id, metric, period, *, start, end, breakdown=None):
        account, remote = self._target(business, account, post_id)
        with closing(self.open_db()) as db:
            return read_series(db, account, "media" if remote else "account",
                               remote or account, metric, period,
                               start=start, end=end, breakdown=breakdown)
