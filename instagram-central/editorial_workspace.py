"""Controller for the browser-only editorial workspace.

HTTP adapters enforce same-origin and HTTPS before resolving browser identity.
"""
from dataclasses import dataclass
import hashlib
import hmac
from http.cookies import CookieError, SimpleCookie
import json

import account_registry
import editorial_access as access
import editorial_collaboration as plans
import editorial_identity as ids
import panel_login

COOKIE = "ig_editorial_user"


def session_token(headers):
    try:
        jar = SimpleCookie(headers.get("Cookie", ""))
        return jar[COOKIE].value if COOKIE in jar else None
    except (AttributeError, CookieError, TypeError, ValueError):
        return None


def session_cookie(token=None):
    if token is None:
        return COOKIE + "=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Strict"
    if ids._digest(token) is None:
        raise ValueError("invalid workspace session")
    return f"{COOKIE}={token}; Max-Age=43200; Path=/; HttpOnly; Secure; SameSite=Strict"


def csrf_token(session, action):
    if ids._digest(session) is None or not isinstance(action, str):
        raise PermissionError("workspace session required")
    return hmac.new(session.encode("ascii"), ("ig-editorial-panel:" + action).encode(),
                    hashlib.sha256).hexdigest()


def check_csrf(session, action, presented):
    if not isinstance(presented, str) or len(presented) != 64 or not presented.isascii():
        raise PermissionError("invalid workspace csrf")
    if not hmac.compare_digest(csrf_token(session, action), presented):
        raise PermissionError("invalid workspace csrf")


@dataclass
class Workspace:
    path: object

    def login(self, username, password, attempt_key):
        bucket = "workspace:" + attempt_key
        if not panel_login.allowed_attempt(bucket):
            raise PermissionError("workspace login unavailable")
        with ids.transaction(self.path) as conn:
            record = ids.login_record(conn, username) if conn.execute(
                "SELECT 1 FROM editorial_person WHERE login=? AND owner=0 AND active=1", (username,)
            ).fetchone() else None
        if not ids.verify_password(password, record):
            panel_login.failed_attempt(bucket)
            raise PermissionError("invalid workspace login")
        with ids.transaction(self.path, write=True) as conn:
            token = ids.issue_verified_session(conn, record)
        panel_login.successful_attempt(bucket)
        return token

    def browser_token(self, headers, owner_password):
        # A collaborator cookie never grants owner rights; validate the
        # installation-owner session independently and retain its original expiry.
        cookie = headers.get("Cookie", "")
        owner_token = panel_login.cookie_token(cookie)
        if owner_token:
            with ids.transaction(self.path) as conn:
                expiry = panel_login.session_expiry(conn, cookie, owner_password)
                if expiry and (user := ids.session_user(conn, owner_token)) and user.owner:
                    return owner_token
            if expiry:
                with ids.transaction(self.path, write=True) as conn:
                    expiry = panel_login.session_expiry(conn, cookie, owner_password)
                    if expiry:
                        row = conn.execute("SELECT id FROM editorial_person WHERE owner=1 AND active=1").fetchone()
                        # The owner verifier is the configured Central password.
                        # This marker cannot authenticate at the collaborator login.
                        owner = row[0] if row else ids.bootstrap_owner(conn, "admin", ids._DUMMY_HASH)
                        if not conn.execute("SELECT 1 FROM editorial_space").fetchone():
                            # Reuse verified existing accounts, each in its own space.
                            # Never guess groupings or modify previously linked spaces.
                            for account in account_registry.administrative_accounts(conn):
                                if not account["instagram_account_id"]:
                                    continue
                                business = account["business_id"]
                                conn.execute("INSERT INTO editorial_space VALUES(?,?)",
                                             (business,account["display_name"]))
                                conn.execute("INSERT INTO editorial_space_account VALUES(?,?)",(business,business))
                                ids.audit(conn,owner,None,"space_seeded_from_existing_account",business)
                        conn.execute("INSERT OR IGNORE INTO editorial_session VALUES(?,?,?)",
                                     (ids._digest(owner_token), owner, expiry))
                        return owner_token
        token = session_token(headers)
        with ids.transaction(self.path) as conn:
            user = ids.session_user(conn, token)
            return token if user and not user.owner else None

    def collaborator(self, headers):
        token = session_token(headers)
        if not token:
            return None
        with ids.transaction(self.path) as conn:
            user = ids.session_user(conn, token)
            return token if user and not user.owner else None

    def permits_business(self, token, business, action):
        with ids.transaction(self.path) as conn:
            row = conn.execute("SELECT space_id FROM editorial_space_account WHERE business_id=?", (business,)).fetchone()
            return bool(row and ids.authorized_actor(conn, action, row[0], session=token))

    def businesses(self, token, space=None):
        with ids.transaction(self.path) as conn:
            records = conn.execute("""SELECT a.business_id,a.display_name,b.space_id
                FROM instagram_accounts a JOIN editorial_space_account b ON b.business_id=a.business_id
                WHERE a.enabled=1 AND (a.business_id=? OR a.operational=1) ORDER BY a.display_name COLLATE NOCASE""",
                (account_registry.PRIMARY_BUSINESS,)).fetchall()
            return [(business,name) for business,name,bound in records if (space is None or bound == space)
                    and ids.authorized_actor(conn, access.Action.VIEW, bound, session=token)]

    def can_create(self, token, space):
        with ids.transaction(self.path) as conn:
            return ids.authorized_actor(conn,access.Action.CREATE,space,session=token) is not None

    def context(self, token):
        with ids.transaction(self.path) as conn:
            user = ids.session_user(conn, token)
            if not user:
                raise PermissionError("workspace login required")
            rows = conn.execute("SELECT id,name FROM editorial_space ORDER BY name COLLATE NOCASE,id").fetchall()
            spaces = [{"id":space,"name":name} for space,name in rows if
                      ids.authorized_actor(conn, access.Action.VIEW, space, session=token)]
            return {"owner":user.owner,"spaces":spaces}

    def list_plan(self, token, space, kind):
        with ids.transaction(self.path) as conn:
            return plans.list_records(conn, space, kind, session=token)

    def add_plan(self, token, space, kind, title, data, presented_csrf):
        check_csrf(token, "add:" + space + ":" + kind, presented_csrf)
        with ids.transaction(self.path, write=True) as conn:
            return plans.create_record(conn, space, kind, title, data, session=token)

    def edit_plan(self, token, space, record, version, title, data, presented_csrf):
        check_csrf(token, "edit:" + space + ":" + record, presented_csrf)
        with ids.transaction(self.path, write=True) as conn:
            return plans.edit_record(conn, space, record, version, title, data, session=token)

    def remove_plan(self, token, space, record, version, presented_csrf):
        check_csrf(token, "delete:" + space + ":" + record, presented_csrf)
        with ids.transaction(self.path, write=True) as conn:
            return plans.delete_record(conn, space, record, version, session=token)

    def plan_history(self, token, space, record):
        with ids.transaction(self.path) as conn:
            return plans.record_history(conn,space,record,session=token)

    def patch_plan_description(self, token, space, record, version, title, description, presented_csrf, *, kind=None, details=None):
        check_csrf(token, "edit:" + space + ":" + record, presented_csrf)
        with ids.transaction(self.path, write=True) as conn:
            old = plans.record_detail(conn,space,record,session=token)
            if old["deleted"] or old["version"] != version:
                raise LookupError("record unavailable or changed")
            if kind is not None and old["kind"] != kind:
                raise ValueError("wrong record kind")
            content = {**old["content"],**(details or {}),"description":description}
            return plans.edit_record(conn,space,record,version,title,content,session=token)

    def record_controls(self, token, space):
        with ids.transaction(self.path) as conn:
            return {action.value:ids.authorized_actor(conn,action,space,session=token) is not None
                    for action in (access.Action.EDIT,access.Action.DELETE)}

    def plan_relations(self, token, space, record):
        with ids.transaction(self.path) as conn:
            return plans.list_record_links(conn,space,record,session=token)

    def timeline(self, token, space):
        """Read-only timeline data for a space: campaigns, roadmap items, pieces
        and which campaigns each roadmap item belongs to.

        VIEW permission is enforced once by list_records; pieces are read in the
        same transaction under the same grant. No mutation happens here.
        """
        with ids.transaction(self.path) as conn:
            campaigns = plans.list_records(conn, space, "campaign", session=token)
            roadmaps = plans.list_records(conn, space, "roadmap", session=token)
            pieces = []
            for row in conn.execute("""SELECT p.id,p.roadmap_id,p.revision,p.state,r.content_json
                FROM collaboration_piece p JOIN collaboration_piece_revision r
                ON r.space_id=p.space_id AND r.piece_id=p.id AND r.revision=p.revision
                WHERE p.space_id=? ORDER BY p.rowid DESC LIMIT 100""", (space,)).fetchall():
                pieces.append({"id": row[0], "roadmap": row[1], "revision": row[2],
                               "state": row[3], "content": json.loads(row[4])})
            campaign_of = {}
            for campaign in campaigns:
                for target in plans.list_record_links(conn, space, campaign["id"], session=token):
                    campaign_of.setdefault(target["id"], []).append(campaign["title"])
            return {"campaigns": campaigns, "roadmaps": roadmaps, "pieces": pieces,
                    "campaign_of": campaign_of}

    def link_plan(self, token, space, source, target, presented_csrf):
        check_csrf(token,"link:"+space+":"+source,presented_csrf)
        with ids.transaction(self.path,write=True) as conn:
            return plans.link_records(conn,space,source,target,session=token)
