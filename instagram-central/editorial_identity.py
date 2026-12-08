"""SQLite identities and revocable credentials for editorial collaboration."""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager

from editorial_access import Action, Agent, Grant, User, may_act

_LOGIN = re.compile(r"[a-z0-9][a-z0-9_.-]{2,63}\Z")
_BEARER = re.compile(r"[A-Za-z0-9_-]{43}\Z")
_DDL = (
    """CREATE TABLE IF NOT EXISTS editorial_space (
        id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS editorial_space_account (
        business_id TEXT PRIMARY KEY NOT NULL REFERENCES instagram_accounts(business_id),
        space_id TEXT NOT NULL REFERENCES editorial_space(id))""",
    """CREATE TABLE IF NOT EXISTS editorial_person (
        id TEXT PRIMARY KEY NOT NULL, login TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL, owner INTEGER NOT NULL CHECK(owner IN (0,1)),
        active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)))""",
    "CREATE UNIQUE INDEX IF NOT EXISTS editorial_one_owner ON editorial_person(owner) WHERE owner=1",
    """CREATE TABLE IF NOT EXISTS editorial_grant (
        user_id TEXT NOT NULL REFERENCES editorial_person(id),
        scope TEXT NOT NULL, space_id TEXT REFERENCES editorial_space(id), action TEXT NOT NULL,
        CHECK((scope='global' AND space_id IS NULL) OR (scope=space_id AND space_id IS NOT NULL AND scope<>'global')),
        PRIMARY KEY(user_id, scope, action))""",
    """CREATE TABLE IF NOT EXISTS editorial_agent (
        id TEXT PRIMARY KEY NOT NULL, user_id TEXT NOT NULL REFERENCES editorial_person(id),
        credential_digest TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
        approve_and_publish INTEGER NOT NULL DEFAULT 0 CHECK(approve_and_publish IN (0,1)))""",
    "CREATE UNIQUE INDEX IF NOT EXISTS editorial_one_agent ON editorial_agent(user_id) WHERE enabled=1",
    """CREATE TABLE IF NOT EXISTS editorial_session (
        credential_digest TEXT PRIMARY KEY NOT NULL, user_id TEXT NOT NULL REFERENCES editorial_person(id),
        expires_at INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS editorial_access_audit (
        id INTEGER PRIMARY KEY, at INTEGER NOT NULL, user_id TEXT NOT NULL REFERENCES editorial_person(id),
        agent_id TEXT REFERENCES editorial_agent(id), event TEXT NOT NULL, target_id TEXT NOT NULL,
        detail TEXT NOT NULL)""",
)


@contextmanager
def transaction(database_path, *, write=False):
    conn = sqlite3.connect(database_path, timeout=10, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def prepare(conn):
    """Create the first schema; call inside an explicit write transaction."""
    for statement in _DDL:
        conn.execute(statement)


def _password_bytes(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 512:
        raise ValueError("invalid password")
    return value.encode("utf-8")


def _hash_password(value, salt=None):
    salt = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.scrypt(_password_bytes(value), salt=salt, n=32768, r=8, p=1,
                            maxmem=64 * 1024 * 1024, dklen=32)
    return "scrypt-v1:" + salt.hex() + ":" + digest.hex()


def _check_password(value, saved):
    try:
        version, salt, _ = saved.split(":")
        if version != "scrypt-v1" or len(salt) != 32:
            return False
        return hmac.compare_digest(saved, _hash_password(value, bytes.fromhex(salt)))
    except (ValueError, TypeError):
        return False


def _digest(token):
    if not isinstance(token, str) or not _BEARER.fullmatch(token):
        return None
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _id():
    return secrets.token_hex(16)


def audit(conn, user_id, agent_id, event, target_id, detail=None):
    conn.execute("""INSERT INTO editorial_access_audit (at,user_id,agent_id,event,target_id,detail)
        VALUES(?,?,?,?,?,?)""",
                 (int(time.time()), user_id, agent_id, event, target_id,
                  json.dumps(detail or {}, sort_keys=True, separators=(",", ":"))))


def bootstrap_owner(conn, login, password_hash):
    """Provision once in an owner-only local setup. Do not expose as an HTTP signup."""
    if conn.execute("SELECT 1 FROM editorial_person WHERE owner=1").fetchone():
        raise PermissionError("owner already provisioned")
    user_id = _insert_person(conn, login, password_hash, owner=True)
    audit(conn, user_id, None, "owner_provisioned", user_id)
    return user_id


def prepare_password(password):
    """Run the expensive hash before opening a write transaction."""
    return _hash_password(password)


def _insert_person(conn, login, password_hash, *, owner=False):
    if not isinstance(login, str) or not _LOGIN.fullmatch(login):
        raise ValueError("invalid login")
    if not isinstance(password_hash, str) or not re.fullmatch(r"scrypt-v1:[a-f0-9]{32}:[a-f0-9]{64}", password_hash):
        raise ValueError("invalid prepared password")
    user_id = _id()
    conn.execute("INSERT INTO editorial_person(id,login,password_hash,owner) VALUES(?,?,?,?)",
                 (user_id, login, password_hash, int(owner)))
    return user_id


def _user(conn, user_id):
    row = conn.execute("SELECT id,active,owner FROM editorial_person WHERE id=?", (user_id,)).fetchone()
    return User(row[0], bool(row[1]), bool(row[2])) if row else None


def _require_owner(conn, session_token):
    user = session_user(conn, session_token)
    if not user or not may_act(user, Action.MANAGE_ACCESS, None):
        raise PermissionError("owner session required")
    return user


def create_user(conn, owner_session, login, password_hash):
    owner = _require_owner(conn, owner_session)
    if login == 'admin':
        raise ValueError("login reservado ao proprietário")
    user_id = _insert_person(conn, login, password_hash)
    audit(conn, owner.id, None, "user_created", user_id)
    return user_id


def replace_grants(conn, owner_session, user_id, space_id, actions):
    owner = _require_owner(conn, owner_session)
    target = _user(conn, user_id)
    if not target or not target.active or target.owner:
        raise ValueError("invalid access target")
    actions = frozenset(actions)
    if any(not isinstance(a, Action) or a is Action.MANAGE_ACCESS for a in actions):
        raise ValueError("invalid grant")
    if space_id is not None and not conn.execute("SELECT 1 FROM editorial_space WHERE id=?", (space_id,)).fetchone():
        raise ValueError("unknown space")
    scope = space_id if space_id is not None else "global"
    conn.execute("DELETE FROM editorial_grant WHERE user_id=? AND scope=?", (user_id, scope))
    conn.executemany("INSERT INTO editorial_grant VALUES (?,?,?,?)",
                     [(user_id, scope, space_id, a.value) for a in actions])
    audit(conn, owner.id, None, "grants_replaced", user_id,
          {"space": space_id, "actions": sorted(a.value for a in actions)})


def issue_agent(conn, owner_session, user_id):
    owner = _require_owner(conn, owner_session)
    target = _user(conn, user_id)
    if not target or not target.active:
        raise ValueError("invalid access target")
    conn.execute("UPDATE editorial_agent SET enabled=0 WHERE user_id=? AND enabled=1", (user_id,))
    agent_id, token = _id(), secrets.token_urlsafe(32)
    conn.execute("INSERT INTO editorial_agent(id,user_id,credential_digest) VALUES(?,?,?)",
                 (agent_id, user_id, _digest(token)))
    audit(conn, owner.id, None, "agent_issued", agent_id, {"user": user_id})
    return agent_id, token


def set_agent_publication(conn, owner_session, agent_id, enabled):
    owner = _require_owner(conn, owner_session)
    if type(enabled) is not bool:
        raise ValueError("expected boolean")
    if conn.execute("""UPDATE editorial_agent SET approve_and_publish=?
            WHERE id=? AND enabled=1""", (int(enabled), agent_id)).rowcount != 1:
        raise ValueError("unknown active agent")
    audit(conn, owner.id, None, "agent_publication", agent_id, {"enabled": enabled})


def revoke_user(conn, owner_session, user_id):
    owner = _require_owner(conn, owner_session)
    if conn.execute("""UPDATE editorial_person SET active=0
           WHERE id=? AND owner=0 AND active=1""", (user_id,)).rowcount != 1:
        raise ValueError("invalid revocation target")
    conn.execute("DELETE FROM editorial_session WHERE user_id=?", (user_id,))
    conn.execute("UPDATE editorial_agent SET enabled=0 WHERE user_id=?", (user_id,))
    audit(conn, owner.id, None, "user_revoked", user_id)


def login_record(conn, login):
    if not isinstance(login, str) or not _LOGIN.fullmatch(login):
        return None
    return conn.execute("""SELECT id,password_hash FROM editorial_person
        WHERE login=? AND active=1""", (login,)).fetchone()


# Match the work for an unknown username. The value is not a usable account verifier.
_DUMMY_HASH = "scrypt-v1:" + "00" * 16 + ":" + "00" * 32


def verify_password(password, record):
    saved = record[1] if record else _DUMMY_HASH
    valid = _check_password(password, saved)
    return bool(valid and record)


def issue_verified_session(conn, record, now=None):
    """Use only after server-side password verification and rate limiting."""
    if not record or not conn.execute("""SELECT 1 FROM editorial_person
            WHERE id=? AND password_hash=? AND active=1""", record).fetchone():
        raise PermissionError("login no longer valid")
    now = int(time.time()) if now is None else now
    conn.execute("DELETE FROM editorial_session WHERE expires_at<=?", (now,))
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO editorial_session VALUES (?,?,?)", (_digest(token), record[0], now + 12 * 3600))
    return token


def end_session(conn, token):
    conn.execute("DELETE FROM editorial_session WHERE credential_digest=?", (_digest(token),))


def session_user(conn, token, now=None):
    now = int(time.time()) if now is None else now
    row = conn.execute("""SELECT u.id,u.active,u.owner FROM editorial_session s
        JOIN editorial_person u ON u.id=s.user_id
        WHERE s.credential_digest=? AND s.expires_at>? AND u.active=1""", (_digest(token), now)).fetchone()
    return User(row[0], bool(row[1]), bool(row[2])) if row else None


def actor_for(conn, *, session=None, agent_token=None):
    if (session is None) == (agent_token is None):
        return None
    if session is not None:
        user = session_user(conn, session)
        return (user, None) if user else None
    row = conn.execute("""SELECT a.id,a.user_id,a.enabled,a.approve_and_publish,u.owner
        FROM editorial_agent a JOIN editorial_person u ON u.id=a.user_id
        WHERE a.credential_digest=? AND a.enabled=1 AND u.active=1""", (_digest(agent_token),)).fetchone()
    if not row:
        return None
    return User(row[1], True, bool(row[4])), Agent(row[0], row[1], bool(row[2]), bool(row[3]))


def authorized_actor(conn, action, space_id, *, session=None, agent_token=None):
    """Resolve identity, current access and grant in the operation transaction."""
    actor = actor_for(conn, session=session, agent_token=agent_token)
    if not actor:
        return None
    if action is not Action.MANAGE_ACCESS and not conn.execute(
            "SELECT 1 FROM editorial_space WHERE id=?", (space_id,)).fetchone():
        return None
    user, agent = actor
    grants = tuple(Grant(row[0], frozenset({Action(row[1])})) for row in conn.execute(
        "SELECT space_id,action FROM editorial_grant WHERE user_id=?", (user.id,)))
    return actor if may_act(user, action, space_id, grants, agent=agent) else None

def register_workspace_agent(conn, owner_session, user_id, transport_credential):
    """Bind a Vault-managed credential without returning or logging its value."""
    owner = _require_owner(conn,owner_session)
    target = _user(conn,user_id)
    if not target or not target.active:
        raise ValueError("invalid access target")
    if not isinstance(transport_credential,str) or not transport_credential.startswith("cew1."):
        raise ValueError("invalid workspace credential")
    digest = _digest(transport_credential[5:])
    if digest is None or conn.execute("SELECT 1 FROM editorial_agent WHERE credential_digest=?",(digest,)).fetchone():
        raise ValueError("invalid or already-used workspace credential")
    conn.execute("UPDATE editorial_agent SET enabled=0 WHERE user_id=? AND enabled=1",(user_id,))
    agent_id = _id()
    conn.execute("INSERT INTO editorial_agent(id,user_id,credential_digest) VALUES(?,?,?)",(agent_id,user_id,digest))
    audit(conn,owner.id,None,"agent_registered",agent_id,{"user":user_id})
    return agent_id


def revoke_workspace_agent(conn, owner_session, agent_id):
    owner = _require_owner(conn,owner_session)
    if conn.execute("UPDATE editorial_agent SET enabled=0 WHERE id=? AND enabled=1",(agent_id,)).rowcount != 1:
        raise ValueError("unknown active agent")
    audit(conn,owner.id,None,"agent_revoked",agent_id)
