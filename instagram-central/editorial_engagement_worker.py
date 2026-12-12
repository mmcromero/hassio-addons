"""Worker-side orchestration; no application startup or HTTP routes here."""
from dataclasses import dataclass
from contextlib import closing
import logging
import time

from editorial_engagement_collect import collect
from editorial_engagement_feed import prepare_feed
from editorial_engagement_store import prepare

LOGGER = logging.getLogger("instagram-central")


@dataclass(frozen=True)
class Plan:
    account: str
    queries: tuple
    authorized_media: frozenset[str]
    start: int
    get: object


class Worker:
    """The host supplies a database factory and an account-authorized plan."""

    def __init__(self, refresh, open_db, resolve_plan, *, wall=time.time):
        self.refresh = refresh
        self.open_db = open_db
        self.resolve_plan = resolve_plan
        self.wall = wall

    def initialize(self):
        with closing(self.open_db()) as db, db:
            self._prepare(db)

    @staticmethod
    def _prepare(db):
        prepare(db)
        prepare_feed(db)
        db.execute("""CREATE TABLE IF NOT EXISTS engagement_checks (
            account_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            checked_at INTEGER NOT NULL,
            PRIMARY KEY(account_id, target_id)
        ) WITHOUT ROWID""")

    def status(self, target):
        result = self.refresh.status(target)
        if result["lastSuccessfulCheck"] is not None:
            return result
        with closing(self.open_db()) as db:
            row = db.execute("""SELECT checked_at FROM engagement_checks
                WHERE account_id = ? AND target_id = ?""",
                (target[0], target[1] or "")).fetchone()
        if row:
            result["lastSuccessfulCheck"] = row[0]
            if result["state"] == "initial":
                result["state"] = "ready"
        return result

    def step(self):
        job = self.refresh.claim()
        if job is None:
            return False
        success, partial, retry_after = False, False, 0
        try:
            plan = self.resolve_plan(job.target)
            account, media = job.target
            if not isinstance(plan, Plan) or plan.account != account:
                # Diagnostic only: target identity, never credentials.
                LOGGER.info("INSIGHTS_WORKER resolve_none target=%s", job.target)
                return True
            if media is None:
                if any(q.scope != "account" for q in plan.queries):
                    LOGGER.info("INSIGHTS_WORKER bad_plan scope target=%s", job.target)
                    return True
            elif any(q.scope != "media" or q.entity_id != media for q in plan.queries):
                LOGGER.info("INSIGHTS_WORKER bad_plan media target=%s", job.target)
                return True
            now = int(self.wall())
            with closing(self.open_db()) as db:
                with db:
                    result = collect(db, account, queries=plan.queries,
                                     authorized_media=plan.authorized_media,
                                     start=plan.start, slot=now, get=plan.get)
                    retry_after = result.retry_after
                    if result.succeeded:
                        db.execute("""INSERT INTO engagement_checks
                            (account_id,target_id,checked_at) VALUES (?,?,?)
                            ON CONFLICT(account_id,target_id) DO UPDATE
                            SET checked_at = excluded.checked_at""",
                            (account, media or "", now))
                success = bool(result.succeeded)
                partial = success and bool(result.failed)
                # Diagnostic only: counts, never payloads.
                LOGGER.info("INSIGHTS_WORKER collect target=%s tried=%s passed=%s failed=%s skipped=%s samples=%s",
                            job.target, result.attempted, result.succeeded,
                            result.failed, result.skipped, result.samples)
        except Exception as exc:
            # Diagnostic only: exception type. Never serialize a provider
            # transport exception (it may contain a token or raw URL).
            LOGGER.info("INSIGHTS_WORKER step err=%s", type(exc).__name__)
            return True
        finally:
            self.refresh.finish(job, success=success, partial=partial, retry_after=retry_after)
        return True
