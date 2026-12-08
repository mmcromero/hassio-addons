"""Bridge approved collaboration revisions into the existing publication worker."""
from datetime import datetime

from editorial_access import Action, Agent, Grant, User, may_act
import editorial_collaboration as plans
import editorial_core as core
import editorial_identity as ids
from editorial_workspace_pieces import verify_revision_media

_FIELDS=("space","piece","revision","digest","business","user","agent")


def prepare(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS collaboration_publication_target (
        space TEXT NOT NULL, piece TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL,
        business TEXT NOT NULL, user TEXT NOT NULL, agent TEXT, PRIMARY KEY(space,piece),
        FOREIGN KEY(space,piece,revision) REFERENCES collaboration_piece_revision(space_id,piece_id,revision))""")


def _target(conn,space,piece):
    row=conn.execute("""SELECT space,piece,revision,digest,business,user,agent
        FROM collaboration_publication_target WHERE space=? AND piece=?""",(space,piece)).fetchone()
    return dict(zip(_FIELDS,row)) if row else None


def _authorized_job(conn, ticket):
    user_record=conn.execute("SELECT id,active,owner FROM editorial_person WHERE id=?",(ticket["user"],)).fetchone()
    if not user_record:
        return False
    user=User(user_record[0],bool(user_record[1]),bool(user_record[2]))
    agent=None
    if ticket["agent"] is not None:
        row=conn.execute("""SELECT id,user_id,enabled,approve_and_publish FROM editorial_agent
            WHERE id=?""",(ticket["agent"],)).fetchone()
        if not row:
            return False
        agent=Agent(row[0],row[1],bool(row[2]),bool(row[3]))
    grants=tuple(Grant(r[0],frozenset({Action(r[1])})) for r in conn.execute(
          "SELECT space_id,action FROM editorial_grant WHERE user_id=?",(user.id,)))
    return may_act(user,Action.PUBLISH,ticket["space"],grants,agent=agent)


def _approved(conn,ticket):
    if not _authorized_job(conn,ticket):
        raise PermissionError("workspace publication access revoked")
    revision,state,digest,body,_=plans._current(conn,ticket["space"],ticket["piece"])
    if revision!=ticket["revision"] or state!="approved" or digest!=ticket["digest"]:
        raise LookupError("workspace approval no longer matches")
    exists=conn.execute("""SELECT 1 FROM collaboration_approval WHERE space_id=? AND piece_id=?
        AND revision=? AND digest=?""",(ticket["space"],ticket["piece"],revision,digest)).fetchone()
    if not exists:
        raise LookupError("exact approval unavailable")
    import json
    return json.loads(body)


def _media(snapshot,business):
    prefix=business+":"
    if not snapshot["media"] or any(not r["id"].startswith(prefix) for r in snapshot["media"]):
        raise LookupError("workspace account mismatch")
    return [ref["id"][len(prefix):] for ref in snapshot["media"]]


def enqueue(path,resolver,publisher,space,piece,revision,digest,*,session=None,agent_token=None):
    with ids.transaction(path,write=True) as conn:
        actor=ids.authorized_actor(conn,Action.PUBLISH,space,session=session,agent_token=agent_token)
        if not actor:
            raise PermissionError("workspace publication access denied")
        user,agent=actor
        snap=plans.get_piece(conn,space,piece,session=session,agent_token=agent_token)
        if type(revision) is not int or snap["revision"]!=revision or snap["digest"]!=digest or snap["state"]!="approved":
            raise LookupError("approve the exact current revision first")
        business,sep,_=snap["content"]["media"][0]["id"].partition(":")
        if not sep:
            raise LookupError("workspace account unavailable")
        ticket=dict(zip(_FIELDS,(space,piece,revision,digest,business,user.id,agent.id if agent else None)))
        _approved(conn,ticket)
        verify_revision_media(conn,resolver,space,snap)
        old=_target(conn,space,piece)
        if old and old!=ticket:
            raise LookupError("publication already reserved with a different revision or actor")
        if not old:
            conn.execute("INSERT INTO collaboration_publication_target VALUES(?,?,?,?,?,?,?)",
                         tuple(ticket[k] for k in _FIELDS))
            ids.audit(conn,user.id,agent.id if agent else None,"piece_publication_requested",piece,
                      {"space":space,"business":business,"revision":revision,"digest":digest})
        content=snap["content"]

    expected_media=_media(content,business)
    store=resolver(business)
    post=store.save_draft(content["format"],content["caption"],expected_media,workspace_origin=ticket)
    row=publisher._post(store,post)
    if row["state"]=="draft":
        store.approve(post,expected_version=row["version"])
        row=publisher._post(store,post)
    if row["state"]=="approved" and not row["publish_authorized"]:
        when=datetime.fromisoformat(content["scheduled_for"]) if content["scheduled_for"] else None
        publisher.queue(business,post,row["version"],when=when,workspace_origin=ticket)
        row=publisher._post(store,post)
    return {"id":piece,"revision":revision,"publicationId":post,"state":row["state"],"published":row["state"]=="published"}


def guard(path,resolver,business,ticket,post,when=None):
    """Check immutable approval and current authorization immediately before delivery."""
    if not isinstance(ticket,dict) or set(ticket)!=set(_FIELDS) or ticket["business"]!=business:
        raise core.EditorialError("Origem da publicação inválida.")
    try:
        with ids.transaction(path) as conn:
            if _target(conn,ticket["space"],ticket["piece"])!=ticket:
                raise LookupError("workspace publication not reserved")
            data=_approved(conn,ticket)
            if (_media(data,business)!=[m["media_id"] for m in post["media"]]
                    or data["caption"]!=post["caption"] or data["format"]!=post["format"]
                    or post["caption_mode"]!="general"
                    or post["revision"]!=post["approved_revision"]):
                raise LookupError("workspace content changed")
            if data["scheduled_for"] is not None:
                at=int(datetime.fromisoformat(data["scheduled_for"]).timestamp())
                if when is None or (when if type(when) is int else core._timestamp(when))!=at:
                    raise LookupError("workspace schedule changed")
            elif not post["publish_authorized"] and when is not None:
                raise LookupError("workspace immediate publication cannot be rescheduled")
            verify_revision_media(conn,resolver,ticket["space"],{"content":data})
    except (PermissionError,ValueError,LookupError) as exc:
        raise core.EditorialError("Publicação colaborativa bloqueada: autorização, mídia ou revisão não é mais válida.") from exc


def receipt(path,resolver,space,piece,*,session=None,agent_token=None):
    with ids.transaction(path) as conn:
        if not ids.authorized_actor(conn,Action.VIEW,space,session=session,agent_token=agent_token):
            raise PermissionError("workspace access denied")
        ticket=_target(conn,space,piece)
        if not ticket:
            return None
        if not conn.execute("SELECT 1 FROM editorial_space_account WHERE space_id=? AND business_id=?",
                            (space,ticket["business"])).fetchone():
            return None
    with resolver(ticket["business"])._db() as conn:
        row=conn.execute("""SELECT p.id,p.state,p.scheduled_at,p.remote_id FROM workspace_publication_origin w
            JOIN posts p ON p.id=w.post_id WHERE w.space_id=? AND w.piece_id=?""",(space,piece)).fetchone()
    if not row:
        return {"revision":ticket["revision"],"state":"reserved","published":False}
    return {"id":row[0],"revision":ticket["revision"],"state":row[1],
            "scheduledAt":row[2],"published":row[1]=="published","remoteId":row[3] if row[1]=="published" else None}
