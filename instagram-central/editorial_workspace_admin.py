"""Human-owner administration for the editorial workspace."""
import re

import account_registry
import editorial_access as acl
import editorial_identity as ids
from editorial_workspace import check_csrf

_SLUG = re.compile(r"[a-z][a-z0-9_-]{1,39}\Z")
_PERMISSIONS = tuple(action for action in acl.Action if action is not acl.Action.MANAGE_ACCESS)


def _owner(conn, token):
    actor = ids.authorized_actor(conn, acl.Action.MANAGE_ACCESS, None, session=token)
    if not actor:
        raise PermissionError("owner access required")
    return actor[0]


def _grant(value):
    if value in ("", None):
        return frozenset()
    items = value.split(",")
    if len(items) > len(_PERMISSIONS) or any(x not in {a.value for a in _PERMISSIONS} for x in items):
        raise ValueError("invalid access profile")
    return frozenset(acl.Action(x) for x in items)


def get(path, token):
    with ids.transaction(path) as conn:
        owner=_owner(conn, token)
        agents=[{"id":ag,"user":uid,"login":login,"publication":bool(flag)}
                 for ag,uid,login,flag in conn.execute("""SELECT a.id,a.user_id,p.login,a.approve_and_publish
                    FROM editorial_agent a JOIN editorial_person p ON p.id=a.user_id
                    WHERE a.enabled=1 AND p.active=1 ORDER BY p.login""")]
        accounts = conn.execute("""SELECT a.business_id,a.display_name,sa.space_id
            FROM instagram_accounts a LEFT JOIN editorial_space_account sa ON sa.business_id=a.business_id
            WHERE a.enabled=1 AND (a.business_id=? OR a.operational=1)
            ORDER BY a.display_name COLLATE NOCASE""", (account_registry.PRIMARY_BUSINESS,)).fetchall()
        spaces = conn.execute("SELECT id,name FROM editorial_space ORDER BY name COLLATE NOCASE").fetchall()
        user_rows = conn.execute("SELECT id,login,active FROM editorial_person WHERE owner=0 ORDER BY login").fetchall()
        grants = {}
        for user_id, scope, action in conn.execute("SELECT user_id,space_id,action FROM editorial_grant ORDER BY action"):
            grants.setdefault(user_id,{"scope":scope,"actions":[]})["actions"].append(action)
        return {"accounts":accounts,"spaces":spaces,"agents":agents,"owner":owner.id,
                "users":[{"id":uid,"login":login,"active":active,**grants.get(uid,{"scope":None,"actions":[]})}
                         for uid,login,active in user_rows]}


def add_space(path, token, csrf, slug, name):
    check_csrf(token,"admin:space",csrf)
    if not isinstance(slug,str) or not _SLUG.fullmatch(slug) or slug=="global":
        raise ValueError("invalid space identifier")
    name = name.strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("invalid space name")
    with ids.transaction(path,write=True) as conn:
        owner = _owner(conn,token)
        if conn.execute("SELECT 1 FROM editorial_space WHERE id=?",(slug,)).fetchone():
            raise ValueError("space identifier already exists")
        conn.execute("INSERT INTO editorial_space VALUES(?,?)",(slug,name))
        ids.audit(conn,owner.id,None,"space_created",slug)


def bind_account(path, token, csrf, space, business, expected_space):
    check_csrf(token,"admin:account",csrf)
    with ids.transaction(path,write=True) as conn:
        owner = _owner(conn,token)
        account_registry.operational_account(conn,business)
        if not conn.execute("SELECT 1 FROM editorial_space WHERE id=?",(space,)).fetchone():
            raise ValueError("unknown space")
        old = conn.execute("SELECT space_id FROM editorial_space_account WHERE business_id=?",(business,)).fetchone()
        old_space = old[0] if old else ""
        # Do not move account history between workspaces through this form.
        if old_space != expected_space or (old_space and old_space != space):
            raise ValueError("account already linked; a move requires separate review")
        if old_space == space:
            return
        conn.execute("INSERT INTO editorial_space_account VALUES(?,?)",(business,space))
        ids.audit(conn,owner.id,None,"account_bound",business,{"space":space})


def add_user(path, token, csrf, login, password, scope, actions):
    check_csrf(token,"admin:user",csrf)
    with ids.transaction(path) as conn:
        _owner(conn,token)
    parsed = _grant(actions)
    verifier = ids.prepare_password(password)
    with ids.transaction(path,write=True) as conn:
        _owner(conn,token)
        if ids.login_record(conn,login) or conn.execute("SELECT 1 FROM editorial_person WHERE login=?",(login,)).fetchone():
            raise ValueError("login already exists")
        user = ids.create_user(conn,token,login,verifier)
        ids.replace_grants(conn,token,user,scope or None,parsed)
        return user


def set_permissions(path, token, csrf, user, scope, actions):
    check_csrf(token,"admin:grants:"+user,csrf)
    with ids.transaction(path,write=True) as conn:
        _owner(conn,token)
        ids.replace_grants(conn,token,user,scope or None,_grant(actions))


def revoke(path, token, csrf, user):
    check_csrf(token,"admin:revoke:"+user,csrf)
    with ids.transaction(path,write=True) as conn:
        _owner(conn,token)
        ids.revoke_user(conn,token,user)

def register_agent(path, token, csrf, user, credential):
    check_csrf(token,"admin:agent:"+user,csrf)
    with ids.transaction(path,write=True) as conn:
        _owner(conn,token)
        return ids.register_workspace_agent(conn,token,user,credential)


def set_agent_active_publication(path, token, csrf, agent, enabled):
    check_csrf(token,"admin:agent-publication:"+agent,csrf)
    with ids.transaction(path,write=True) as conn:
        _owner(conn,token)
        ids.set_agent_publication(conn,token,agent,enabled)


def revoke_agent(path, token, csrf, agent):
    check_csrf(token,"admin:agent-revoke:"+agent,csrf)
    with ids.transaction(path,write=True) as conn:
        _owner(conn,token)
        ids.revoke_workspace_agent(conn,token,agent)
