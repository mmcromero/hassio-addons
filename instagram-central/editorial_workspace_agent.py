"""Authenticated agent operations for the shared editorial workspace."""
import json
import re

from editorial_access import Action
import editorial_collaboration as plans
import editorial_identity as ids
from editorial_core import EditorialError
from editorial_workspace_pieces import verify_revision_media
import editorial_workspace_publication as publication

PATH = "/editorial/api/workspace"
KEY = re.compile(r"cew1\.([A-Za-z0-9_-]{43})\Z")
_MAX_BODY = 73728
_KINDS = {"listar_itens_roadmap":"roadmap","criar_item_roadmap":"roadmap","atualizar_item_roadmap":"roadmap",
          "listar_campanhas":"campaign","criar_campanha":"campaign","atualizar_campanha":"campaign",
          "listar_decisoes":"decision","registrar_decisao":"decision"}


def _allowed(conn, token, space, action):
    match = ids.authorized_actor(conn,action,space,agent_token=token)
    if match is None or match[1] is None:
        raise PermissionError("agent access denied")
    return match


def _shape(args, required=(), optional=()):
    if not isinstance(args,dict) or not set(required)<=set(args) or set(args)-set(required)-set(optional):
        raise ValueError("invalid operation arguments")


def _item_text(value, size=240):
    if not isinstance(value,str) or not value.strip() or len(value)>size:
        raise ValueError("invalid text field")
    return value


def dispatch(path,resolver,token,name,args,publisher=None):
    if not isinstance(name,str) or not isinstance(args,dict):
        raise ValueError("invalid workspace operation")
    if name == "publicar_peca":
        if publisher is None:
            raise ValueError("publishing unavailable")
        _shape(args,("space","id","revision","digest"))
        return publication.enqueue(path,resolver,publisher,_item_text(args["space"],40),
                                   _item_text(args["id"],40),args["revision"],args["digest"],agent_token=token)
    write = name.startswith(("criar_","atualizar_","registrar_","aprovar_","submeter_"))
    with ids.transaction(path,write=write) as conn:
        actor = ids.actor_for(conn,agent_token=token)
        if not actor or actor[1] is None:
            raise PermissionError("agent access denied")
        if name in ("consultar_conexao","listar_espacos"):
            _shape(args)
            if name=="consultar_conexao":
                return {"connected":True,"scope":"editorial_workspace"}
            return {"spaces":[{"id":s,"name":label} for s,label in conn.execute(
                "SELECT id,name FROM editorial_space ORDER BY name COLLATE NOCASE,id"
            ) if ids.authorized_actor(conn,Action.VIEW,s,agent_token=token)]}
        space=_item_text(args.get("space"),40)
        if name=="consultar_espaco":
            _shape(args,("space",))
            _allowed(conn,token,space,Action.VIEW)
            row=conn.execute("SELECT name FROM editorial_space WHERE id=?",(space,)).fetchone()
            return {"id":space,"name":row[0]}
        if name in _KINDS:
            kind=_KINDS[name]
            if name.startswith("listar_"):
                _shape(args,("space",),("period","offset"))
                period=args.get("period","")
                offset=args.get("offset",0)
                if not isinstance(period,str) or (period and not re.fullmatch(r"[0-9]{4}-[0-9]{2}",period)):
                    raise ValueError("period must be YYYY-MM")
                if type(offset) is not int or offset<0:
                    raise ValueError("invalid offset")
                rows=plans.list_records(conn,space,kind,agent_token=token)
                if period:
                    rows=[r for r in rows if str(r["content"].get("date","")).startswith(period)]
                page=[]
                budget=0
                for row in rows[offset:offset+25]:
                    size=len(json.dumps(row,ensure_ascii=False).encode("utf-8"))
                    if page and budget+size>250000:
                        break
                    page.append(row)
                    budget+=size
                end=offset+len(page)
                return {"items":page,"nextOffset":end if len(rows)>end else None}
            if name.startswith("atualizar_"):
                _shape(args,("space","id","version","title","content"))
                version=args["version"]
                if type(version) is not int or version<1:
                    raise ValueError("invalid version")
                record=_item_text(args["id"],40)
                old=plans.record_detail(conn,space,record,agent_token=token)
                if old["kind"]!=kind:
                    raise LookupError("record unavailable")
                new=plans.edit_record(conn,space,record,version,_item_text(args["title"]),args["content"],agent_token=token)
                return {"id":record,"version":new}
            _shape(args,("space","title","content"))
            return {"id":plans.create_record(conn,space,kind,_item_text(args["title"]),args["content"],agent_token=token),
                    "version":1}
        if name=="consultar_peca":
            _shape(args,("space","id"))
            piece=_item_text(args["id"],40)
            result=plans.get_piece(conn,space,piece,agent_token=token)
            if publisher is not None:
                result["publication"]=publication.receipt(path,resolver,space,piece,agent_token=token)
            return result
        if name in ("aprovar_peca","submeter_peca"):
            required=("space","id","revision","digest") if name=="aprovar_peca" else ("space","id","revision")
            _shape(args,required)
            action=Action.APPROVE if name=="aprovar_peca" else Action.EDIT
            _allowed(conn,token,space,action)
            piece=_item_text(args["id"],40)
            rev=args["revision"]
            if type(rev) is not int or rev<1:
                raise ValueError("invalid revision")
            current=plans.get_piece(conn,space,piece,agent_token=token)
            if current["revision"]!=rev:
                raise LookupError("piece changed")
            verify_revision_media(conn,resolver,space,current)
            if name=="aprovar_peca":
                plans.approve_piece(conn,space,piece,rev,args["digest"],agent_token=token)
                return {"id":piece,"revision":rev,"state":"approved"}
            plans.submit_piece(conn,space,piece,rev,agent_token=token)
            return {"id":piece,"revision":rev,"state":"review"}
        raise ValueError("unsupported workspace operation")


def handle(handler,path,resolver,publisher=None):
    auth=handler.headers.get_all("Authorization",[])
    match=KEY.fullmatch(auth[0][7:]) if len(auth)==1 and auth[0].startswith("Bearer ") else None
    if not match:
        return handler.respond(403,{"error":"unauthorized workspace agent"})
    lengths=handler.headers.get_all("Content-Length",[])
    try:
        if (len(lengths)!=1 or handler.headers.get("Transfer-Encoding")
                or handler.headers.get_content_type()!="application/json"):
            raise ValueError("invalid request headers")
        length=int(lengths[0])
        if not 0<length<=_MAX_BODY:
            raise ValueError("invalid body length")
        raw=handler.rfile.read(length)
        if len(raw)!=length:
            raise ValueError("incomplete body")
        request=json.loads(raw)
        _shape(request,("name","args"))
        result=dispatch(path,resolver,match[1],request["name"],request["args"],publisher)
    except PermissionError:
        return handler.respond(403,{"error":"unauthorized workspace agent or action"})
    except (ValueError,LookupError,TypeError,RecursionError,EditorialError):
        return handler.respond(400,{"error":"invalid workspace operation or revision"})
    return handler.respond(200,result)
