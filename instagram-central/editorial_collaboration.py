"""Persistent shared editorial planning and exact-version workflow.

Use a write transaction from editorial_identity for mutations; the HTTP and MCP
adapters should pass only bearer values already extracted by their own guards.
External publication is intentionally not performed by this store.
"""
import hashlib
import json
import time
import uuid
from datetime import datetime

from editorial_access import Action
from editorial_identity import audit, authorized_actor

_DDL = (
    """CREATE TABLE IF NOT EXISTS collaboration_record (
        space_id TEXT NOT NULL REFERENCES editorial_space(id), id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('roadmap','campaign','decision','identity')),
        title TEXT NOT NULL, content_json TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
        deleted INTEGER NOT NULL DEFAULT 0 CHECK(deleted IN (0,1)), PRIMARY KEY(space_id,id))""",
    """CREATE TABLE IF NOT EXISTS collaboration_piece (
        space_id TEXT NOT NULL REFERENCES editorial_space(id), id TEXT NOT NULL, roadmap_id TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL CHECK(state IN ('production','review','approved')),
        PRIMARY KEY(space_id,id),
        FOREIGN KEY(space_id,roadmap_id) REFERENCES collaboration_record(space_id,id))""",
    """CREATE TABLE IF NOT EXISTS collaboration_piece_revision (
        space_id TEXT NOT NULL, piece_id TEXT NOT NULL, revision INTEGER NOT NULL,
        content_json TEXT NOT NULL, digest TEXT NOT NULL,
        PRIMARY KEY(space_id,piece_id,revision),
        FOREIGN KEY(space_id,piece_id) REFERENCES collaboration_piece(space_id,id))""",
    """CREATE TABLE IF NOT EXISTS collaboration_approval (
        space_id TEXT NOT NULL, piece_id TEXT NOT NULL, revision INTEGER NOT NULL,
        digest TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES editorial_person(id),
        agent_id TEXT REFERENCES editorial_agent(id), at INTEGER NOT NULL,
        PRIMARY KEY(space_id,piece_id,revision),
        FOREIGN KEY(space_id,piece_id,revision) REFERENCES collaboration_piece_revision(space_id,piece_id,revision))""",
)
_LINK_TYPES = frozenset((("campaign", "roadmap"), ("decision", "roadmap"), ("decision", "campaign")))
_KINDS = frozenset(("roadmap","campaign","decision","identity"))
_FORMATS = frozenset(("feed","carousel","story","reel"))


def prepare(conn):
    for statement in _DDL:
        conn.execute(statement)
    conn.execute("""CREATE TABLE IF NOT EXISTS collaboration_record_version (
        space_id TEXT NOT NULL, record_id TEXT NOT NULL, version INTEGER NOT NULL,
        title TEXT NOT NULL, content_json TEXT NOT NULL, deleted INTEGER NOT NULL,
        PRIMARY KEY(space_id,record_id,version),
        FOREIGN KEY(space_id,record_id) REFERENCES collaboration_record(space_id,id))""")
    conn.execute("""INSERT INTO collaboration_record_version
        SELECT space_id,id,version,title,content_json,deleted FROM collaboration_record
        WHERE true ON CONFLICT(space_id,record_id,version) DO NOTHING""")
    conn.execute("""CREATE TABLE IF NOT EXISTS collaboration_record_link (
        space_id TEXT NOT NULL, source_id TEXT NOT NULL, target_id TEXT NOT NULL,
        PRIMARY KEY(space_id,source_id,target_id),
        FOREIGN KEY(space_id,source_id) REFERENCES collaboration_record(space_id,id),
        FOREIGN KEY(space_id,target_id) REFERENCES collaboration_record(space_id,id))""")


def _actor(conn, action, space, credentials):
    actor = authorized_actor(conn, action, space, **credentials)
    if not actor:
        raise PermissionError("editorial action denied")
    return actor


def _event(conn, actor, event, target, **detail):
    user, agent = actor
    audit(conn, user.id, agent.id if agent else None, event, target, detail)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False)


def _document(kind, title, content):
    if kind not in _KINDS or not isinstance(title, str) or not title.strip() or len(title) > 240:
        raise ValueError("invalid document")
    if not isinstance(content, dict):
        raise ValueError("expected object")
    data = _json(content)
    if len(data.encode("utf-8")) > 65536:
        raise ValueError("document too large")
    return data


def list_records(conn, space, kind, **credentials):
    _actor(conn, Action.VIEW, space, credentials)
    if kind not in _KINDS:
        raise ValueError("unknown record kind")
    return [{"id": row[0], "title": row[1], "content": json.loads(row[2]), "version": row[3]}
            for row in conn.execute("""SELECT id,title,content_json,version FROM collaboration_record
                WHERE space_id=? AND kind=? AND deleted=0 ORDER BY id""", (space,kind))]


def create_record(conn, space, kind, title, content, **credentials):
    actor = _actor(conn, Action.CREATE, space, credentials)
    data = _document(kind, title, content)
    target = uuid.uuid4().hex
    conn.execute("""INSERT INTO collaboration_record(space_id,id,kind,title,content_json)
        VALUES(?,?,?,?,?)""", (space,target,kind,title,data))
    _snapshot_record(conn,space,target)
    _event(conn, actor, "record_created", target, space=space, kind=kind, version=1)
    return target


def edit_record(conn, space, record, version, title, content, **credentials):
    actor = _actor(conn, Action.EDIT, space, credentials)
    old = conn.execute("""SELECT kind FROM collaboration_record
        WHERE space_id=? AND id=? AND version=? AND deleted=0""", (space,record,version)).fetchone()
    if not old:
        raise LookupError("record unavailable or changed")
    data = _document(old[0], title, content)
    conn.execute("""UPDATE collaboration_record SET title=?,content_json=?,version=version+1
        WHERE space_id=? AND id=?""", (title,data,space,record))
    _snapshot_record(conn,space,record)
    _event(conn, actor, "record_edited", record, space=space, version=version+1)
    return version+1


def delete_record(conn, space, record, version, **credentials):
    actor = _actor(conn, Action.DELETE, space, credentials)
    result = conn.execute("""UPDATE collaboration_record SET deleted=1,version=version+1
        WHERE space_id=? AND id=? AND version=? AND deleted=0""", (space,record,version))
    if result.rowcount != 1:
        raise LookupError("record unavailable or changed")
    _snapshot_record(conn,space,record)
    _event(conn, actor, "record_deleted", record, space=space, version=version+1)


def _revision_content(format, media, caption, scheduled_for):
    if format not in _FORMATS or not isinstance(caption,str) or len(caption)>2200:
        raise ValueError("invalid piece")
    # Immutable references from the existing media storage: {id, sha256}.
    if not isinstance(media,(list,tuple)) or not 1 <= len(media) <= 20:
        raise ValueError("invalid media")
    for entry in media:
        if (not isinstance(entry, dict) or set(entry)!={"id","sha256"}
                or not isinstance(entry["id"],str) or not 1 <= len(entry["id"]) <= 240
                or not isinstance(entry["sha256"],str) or len(entry["sha256"]) != 64
                or any(ch not in "0123456789abcdef" for ch in entry["sha256"])):
            raise ValueError("invalid media reference")
    if scheduled_for is not None:
        if not isinstance(scheduled_for,str) or len(scheduled_for)>40:
            raise ValueError("invalid schedule")
        if datetime.fromisoformat(scheduled_for).utcoffset() is None:
            raise ValueError("schedule needs time zone")
    content = _json({"format":format,"media":media,"caption":caption,"scheduled_for":scheduled_for})
    return content, hashlib.sha256(content.encode("utf-8")).hexdigest()


def create_piece(conn, space, roadmap, format, media, caption, scheduled_for, **credentials):
    actor = _actor(conn, Action.CREATE, space, credentials)
    if not conn.execute("""SELECT 1 FROM collaboration_record WHERE space_id=? AND id=?
        AND kind='roadmap' AND deleted=0""", (space,roadmap)).fetchone():
        raise LookupError("roadmap item unavailable")
    body, digest = _revision_content(format,media,caption,scheduled_for)
    piece = uuid.uuid4().hex
    conn.execute("INSERT INTO collaboration_piece VALUES(?,?,?,1,'production')", (space,piece,roadmap))
    conn.execute("INSERT INTO collaboration_piece_revision VALUES(?,?,1,?,?)", (space,piece,body,digest))
    _event(conn, actor, "piece_created", piece, space=space, revision=1, digest=digest)
    return piece


def _current(conn, space, piece):
    row = conn.execute("""SELECT p.revision,p.state,r.digest,r.content_json,p.roadmap_id
        FROM collaboration_piece p JOIN collaboration_piece_revision r
        ON r.space_id=p.space_id AND r.piece_id=p.id AND r.revision=p.revision
        WHERE p.space_id=? AND p.id=?""", (space,piece)).fetchone()
    if not row:
        raise LookupError("piece unavailable")
    return row


def get_piece(conn, space, piece, **credentials):
    _actor(conn, Action.VIEW, space, credentials)
    rev,state,digest,data,roadmap = _current(conn,space,piece)
    approval = conn.execute("""SELECT user_id,agent_id,at FROM collaboration_approval
        WHERE space_id=? AND piece_id=? AND revision=? AND digest=?""", (space,piece,rev,digest)).fetchone()
    return {"id":piece,"roadmap":roadmap,"revision":rev,"state":state,"digest":digest,
            "content":json.loads(data),"approval":approval}


def revise_piece(conn, space, piece, expected_revision, format, media, caption, scheduled_for, **credentials):
    actor = _actor(conn, Action.EDIT, space, credentials)
    rev,_,old_digest,_,_ = _current(conn,space,piece)
    if rev != expected_revision:
        raise LookupError("piece changed")
    body,digest = _revision_content(format,media,caption,scheduled_for)
    if digest == old_digest:
        return rev
    rev += 1
    conn.execute("INSERT INTO collaboration_piece_revision VALUES(?,?,?,?,?)", (space,piece,rev,body,digest))
    conn.execute("""UPDATE collaboration_piece SET revision=?,state='production' WHERE space_id=? AND id=?""",
                 (rev,space,piece))
    _event(conn, actor, "piece_revised", piece, space=space, revision=rev, digest=digest)
    return rev


def submit_piece(conn, space, piece, revision, **credentials):
    actor = _actor(conn, Action.EDIT, space, credentials)
    current,state,digest,_,_ = _current(conn,space,piece)
    if current != revision or state != "production":
        raise LookupError("piece not in production at that revision")
    conn.execute("UPDATE collaboration_piece SET state='review' WHERE space_id=? AND id=?", (space,piece))
    _event(conn, actor, "piece_submitted", piece, space=space, revision=revision, digest=digest)


def approve_piece(conn, space, piece, revision, digest, **credentials):
    actor = _actor(conn, Action.APPROVE, space, credentials)
    current,state,current_digest,_,_ = _current(conn,space,piece)
    if current != revision or state != "review" or digest != current_digest:
        raise LookupError("piece not in review at that exact revision")
    user,agent = actor
    conn.execute("INSERT INTO collaboration_approval VALUES(?,?,?,?,?,?,?)",
                 (space,piece,revision,digest,user.id,agent.id if agent else None,int(time.time())))
    conn.execute("UPDATE collaboration_piece SET state='approved' WHERE space_id=? AND id=?", (space,piece))
    _event(conn, actor, "piece_approved", piece, space=space, revision=revision, digest=digest)


def link_records(conn, space, source, target, *, session=None, agent_token=None):
    """Link a campaign to a roadmap item or a decision to its context."""
    actor = _actor(conn, Action.EDIT, space, {"session": session, "agent_token": agent_token})
    records = dict(conn.execute("""SELECT id,kind FROM collaboration_record
        WHERE space_id=? AND id IN (?,?) AND deleted=0""", (space, source, target)))
    if source not in records or target not in records:
        raise LookupError("records unavailable in this space")
    if (records[source], records[target]) not in _LINK_TYPES:
        raise ValueError("unsupported editorial relationship")
    inserted = conn.execute("""INSERT INTO collaboration_record_link(space_id,source_id,target_id)
        VALUES (?,?,?) ON CONFLICT(space_id,source_id,target_id) DO NOTHING""",
                            (space, source, target)).rowcount
    if inserted:
        _event(conn, actor, "records_linked", source, space=space, related=target)
    return bool(inserted)


def list_record_links(conn, space, source, **credentials):
    _actor(conn, Action.VIEW, space, credentials)
    if not conn.execute("""SELECT 1 FROM collaboration_record
        WHERE space_id=? AND id=? AND deleted=0""", (space, source)).fetchone():
        raise LookupError("record unavailable")
    return [{"id": row[0], "kind": row[1], "title": row[2]} for row in conn.execute(
        """SELECT r.id,r.kind,r.title FROM collaboration_record_link link
        JOIN collaboration_record r ON r.space_id=link.space_id AND r.id=link.target_id
        WHERE link.space_id=? AND link.source_id=? AND r.deleted=0 ORDER BY r.id""",
        (space, source))]

def _snapshot_record(conn, space, target):
    conn.execute("""INSERT INTO collaboration_record_version(space_id,record_id,version,title,content_json,deleted)
        SELECT space_id,id,version,title,content_json,deleted FROM collaboration_record
        WHERE space_id=? AND id=?""", (space,target))


def record_history(conn, space, record, **credentials):
    _actor(conn, Action.VIEW, space, credentials)
    if not conn.execute("SELECT 1 FROM collaboration_record WHERE space_id=? AND id=?",(space,record)).fetchone():
        raise LookupError("record unavailable")
    rows = conn.execute("""SELECT r.version,r.title,r.content_json,r.deleted,a.at,u.login,a.agent_id
        FROM collaboration_record_version r
        LEFT JOIN editorial_access_audit a ON a.target_id=r.record_id
            AND a.event IN ('record_created','record_edited','record_deleted')
            AND json_extract(a.detail,'$.space')=r.space_id
            AND json_extract(a.detail,'$.version')=r.version
        LEFT JOIN editorial_person u ON u.id=a.user_id
        WHERE r.space_id=? AND r.record_id=? ORDER BY r.version DESC LIMIT 100""",
        (space,record)).fetchall()
    return [{"version":row[0],"title":row[1],"content":json.loads(row[2]),
             "deleted":bool(row[3]),"at":row[4],"user":row[5],"agent":row[6]} for row in rows]


def record_detail(conn, space, record, **credentials):
    _actor(conn, Action.VIEW, space, credentials)
    row = conn.execute("""SELECT kind,title,content_json,version,deleted
        FROM collaboration_record WHERE space_id=? AND id=?""",(space,record)).fetchone()
    if not row:
        raise LookupError("record unavailable")
    return {"kind":row[0],"title":row[1],"content":json.loads(row[2]),"version":row[3],"deleted":bool(row[4])}
