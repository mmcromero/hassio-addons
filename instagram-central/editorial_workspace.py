"""Controller for the browser-only editorial workspace.

HTTP adapters must enforce same-origin and HTTPS on writes before invoking
this module. Legacy credentials are only accepted during first-owner setup.
"""
from dataclasses import dataclass
import hashlib
import hmac
from http.cookies import CookieError, SimpleCookie

import editorial_access as access
import editorial_collaboration as plans
import editorial_identity as ids
import editorial_provision
import panel_login

COOKIE = "ig_editorial_workspace"


def session_token(headers):
    try:
        jar = SimpleCookie(headers.get("Cookie", ""))
        return jar[COOKIE].value if COOKIE in jar else None
    except (AttributeError, CookieError, TypeError, ValueError):
        return None


def session_cookie(token=None):
    if token is None:
        return COOKIE + "=; Max-Age=0; Path=/panel; HttpOnly; Secure; SameSite=Strict"
    if ids._digest(token) is None:
        raise ValueError("invalid workspace session")
    return f"{COOKIE}={token}; Max-Age=43200; Path=/panel; HttpOnly; Secure; SameSite=Strict"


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
            record = ids.login_record(conn, username)
        if not ids.verify_password(password, record):
            panel_login.failed_attempt(bucket)
            raise PermissionError("invalid workspace login")
        with ids.transaction(self.path, write=True) as conn:
            token = ids.issue_verified_session(conn, record)
        panel_login.successful_attempt(bucket)
        return token

    def logout(self, token, presented_csrf):
        check_csrf(token, "logout", presented_csrf)
        with ids.transaction(self.path, write=True) as conn:
            ids.end_session(conn, token)

    def can_setup_owner(self, headers, legacy_password):
        with ids.transaction(self.path) as conn:
            if conn.execute("SELECT 1 FROM editorial_person WHERE owner=1").fetchone():
                return False
            return panel_login.valid_session(conn,headers.get("Cookie",""),legacy_password)

    def can_create(self, token, space):
        with ids.transaction(self.path) as conn:
            return ids.authorized_actor(conn,access.Action.CREATE,space,session=token) is not None

    def setup_owner(self, headers, legacy_password, username, password, presented_csrf):
        legacy_cookie = headers.get("Cookie", "")
        if not panel_login.admin_csrf_valid(legacy_cookie, legacy_password,
                                           "workspace:owner_setup", presented_csrf):
            raise PermissionError("existing owner action required")
        return editorial_provision.provision_owner(self.path, legacy_cookie, legacy_password,
                                                    username, password)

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

    def link_plan(self, token, space, source, target, presented_csrf):
        check_csrf(token,"link:"+space+":"+source,presented_csrf)
        with ids.transaction(self.path,write=True) as conn:
            return plans.link_records(conn,space,source,target,session=token)
