"""Rendering helpers for scoped collaboration pieces. No publication side effects."""
import html
from urllib.parse import urlencode

from editorial_access import Action
import editorial_collaboration as plans
import editorial_identity as ids
import editorial_workspace as workspace
import editorial_workspace_pieces as pieces
import editorial_workspace_publication as publication

PATH = "/panel/workspace"
FORMATS = {"feed":"Feed", "carousel":"Carrossel", "story":"Story", "reel":"Reel"}
STATE = {"production":"Em produção","review":"Em revisão","approved":"Aprovado"}


def e(value):
    return html.escape(str(value), quote=True)


def url(**fields):
    return PATH + "?" + urlencode(fields)


def hidden(name,value):
    return f'<input type="hidden" name="{e(name)}" value="{e(value)}">'


def _button_form(label, fields):
    return (f'<form method="post" action="{PATH}" class="workspace-form">'
            + "".join(hidden(k,v) for k,v in fields.items())
            + f'<div class="form-actions"><button class="btn primary" type="submit">{label}</button></div></form>')


def _preview(space,business,asset,mime):
    src = e(url(asset=asset,business=business,space=space))
    if mime=="video/mp4":
        return f"<video controls preload='none' width='180' src='{src}'></video>"
    return f"<img width='120' loading='lazy' src='{src}' alt='Mídia da biblioteca'>"


def _editor(token,space,business,road,piece,catalog):
    current = piece["content"] if piece else {}
    mode = "revise" if piece else "create"
    target = piece["id"] if piece else road["id"]
    csrf = workspace.csrf_token(token,"piece:"+mode+":"+space+":"+target)
    form = f'<form method="post" action="{PATH}" class="workspace-form">'+hidden("action","piece_"+mode)+hidden("space",space)+hidden("business",business)+hidden("target",target)+hidden("csrf",csrf)
    if piece:
        form += hidden("revision",piece["revision"])
    form += '<label>Formato <select name="format">' + "".join(
        f"<option value='{k}'" + (" selected" if current.get("format")==k else "") + f">{v}</option>" for k,v in FORMATS.items()
    ) + '</select></label>'
    form += f'<label>Legenda <textarea name="caption" maxlength="2200">{e(current.get("caption",""))}</textarea></label>'
    form += f'<label>Horário com fuso (opcional) <input name="at" placeholder="2027-01-10T18:00:00-03:00" value="{e(current.get("scheduled_for") or "")}"></label>'
    chosen = [entry["id"].split(":",1)[-1] for entry in current.get("media",[])]
    form += '<fieldset><legend>Mídias (até 20; na ordem mostrada)</legend>'
    items = {item["id"]:item for item in catalog}
    ordered = [k for k in chosen if k in items] + [k for k in items if k not in chosen]
    for i,asset in enumerate(ordered,1):
        checked = " checked" if asset in chosen else ""
        form += f'<label class="media-choice">{_preview(space,business,asset,items[asset]["type"])}<input name="media" type="checkbox" value="{e(asset)}"{checked}> Selecionar mídia {i}</label>'
    form += "</fieldset>"
    return form + '<div class="form-actions"><button class="btn primary" type="submit">Salvar peça</button></div></form>'


def render(service,resolver,token,space,business,piece_id="",road_id=""):
    with ids.transaction(service.path) as conn:
        def may(action):
            return ids.authorized_actor(conn,action,space,session=token) is not None
        if not may(Action.VIEW):
            raise PermissionError("space unavailable")
        may_create,may_edit,may_approve,may_publish = may(Action.CREATE),may(Action.EDIT),may(Action.APPROVE),may(Action.PUBLISH)
        accounts = conn.execute("""SELECT a.business_id,a.display_name FROM editorial_space_account b
            JOIN instagram_accounts a ON a.business_id=b.business_id WHERE b.space_id=? AND a.enabled=1
            ORDER BY a.display_name""",(space,)).fetchall()
        roads = plans.list_records(conn,space,"roadmap",session=token)
        items = conn.execute("SELECT id FROM collaboration_piece WHERE space_id=? ORDER BY rowid DESC LIMIT 100",(space,)).fetchall()
        snapshots = [plans.get_piece(conn,space,row[0],session=token) for row in items]
        # Direct navigation is independently scope-checked, even outside the list page.
        chosen = plans.get_piece(conn,space,piece_id,session=token) if piece_id else None
    body = "<h2>Peças e revisão</h2>"
    if not accounts:
        return body+"<p>Vincule uma conta a este espaço para usar a biblioteca.</p>"
    choices = dict(accounts)
    if chosen:
        biz = chosen["content"]["media"][0]["id"].split(":",1)[0]
        if business and business != biz:
            raise ValueError("piece account does not match selection")
        business = biz
    business = business or accounts[0][0]
    if business not in choices:
        raise LookupError("account unavailable in this space")
    body += "<nav class='workspace-tabs' aria-label='Contas da marca'>"+ " ".join(
        f"<a class='btn{' primary' if acc==business else ''}' href='{e(url(view='pieces',space=space,business=acc))}'>{e(label)}</a>" for acc,label in accounts
    )+"</nav>"
    if chosen:
        body += f"<p><a class='btn quiet' href='{e(url(view='pieces',space=space,business=business))}'>Ver todas as peças</a></p>"
        content=chosen["content"]
        state_class = {"approved":"chip approved","review":"chip awaiting-review"}.get(chosen["state"],"chip")
        body += (f'<section class="panel"><div class="timeline-meta"><span class="{state_class}">{e(STATE[chosen["state"]])}</span>'
                 f'<span class="chip">{e(FORMATS.get(content["format"],content["format"]))}</span>'
                 f'<span class="chip">revisão {chosen["revision"]}</span></div>')
        body += f"<p>{e(content['caption'])}</p><p>{e(content['scheduled_for'] or 'Sem horário definido')}</p>"
        catalog=pieces.list_catalog(service.path,resolver,token,space,business)
        by_id={entry["id"]:entry["type"] for entry in catalog}
        previews = ""
        for ref in content["media"]:
            _,asset=ref["id"].split(":",1)
            if asset in by_id:
                previews += _preview(space,business,asset,by_id[asset])
            else:
                previews+="<p>Mídia não está mais disponível.</p>"
        if previews:
            body += f'<div class="media-grid">{previews}</div>'
        base={"space":space,"business":business,"target":chosen["id"],"revision":chosen["revision"]}
        if may_edit and chosen["state"]=="production":
            body += _button_form("Enviar para revisão",{**base,"action":"piece_submit",
                "csrf":workspace.csrf_token(token,"piece:submit:"+space+":"+chosen["id"])})
        if may_approve and chosen["state"]=="review":
            body += _button_form("Aprovar esta versão",{**base,"action":"piece_approve","digest":chosen["digest"],
                "csrf":workspace.csrf_token(token,"piece:approve:"+space+":"+chosen["id"])})
        delivery=publication.receipt(service.path,resolver,space,chosen["id"],session=token)
        if delivery:
            states={"reserved":"Reserva registrada","scheduled":"Na fila","publishing":"Em publicação",
                    "published":"Publicado","failed":"Publicação bloqueada ou falhou","needs_review":"Confirmação necessária"}
            body += "<p>Publicação: "+e(states.get(delivery["state"],delivery["state"]))+"</p>"
        if may_publish and chosen["state"]=="approved" and not delivery:
            body += _button_form("Liberar publicação",{"space":space,"target":chosen["id"],"revision":chosen["revision"],
                "action":"piece_publish","digest":chosen["digest"],
                "csrf":workspace.csrf_token(token,"piece:publish:"+space+":"+chosen["id"])})
        if may_edit:
            body += "<details><summary>Editar peça e criar nova revisão</summary>"+_editor(token,space,business,None,chosen,catalog)+"</details>"
        return body + "</section>"
    body += "<div class='stack'>"
    for item in snapshots:
        if not item["content"]["media"][0]["id"].startswith(business+":"):
            continue
        label=item["content"]["caption"][:90] or "Peça sem legenda"
        state_class = {"approved":"chip approved","review":"chip awaiting-review"}.get(item["state"],"chip")
        body += (f'<article class="item"><div class="item-content"><strong>{e(label)}</strong>'
                 f'<small>{e(FORMATS.get(item["content"]["format"],item["content"]["format"]))}</small> '
                 f'<span class="{state_class}">{e(STATE[item["state"]])}</span></div>'
                 f'<div class="item-actions"><a class="btn quiet" href="{e(url(view="pieces",space=space,business=business,piece=item["id"]))}">Ver peça</a></div></article>')
    body += "</div>"
    if may_create:
        catalog = pieces.list_catalog(service.path,resolver,token,space,business)
        if not roads or not catalog:
            body += "<p>Para criar uma peça, cadastre um item no roadmap e inclua a mídia na biblioteca desta conta.</p>"
        else:
            if road_id:
                road=next((r for r in roads if r["id"]==road_id),None)
                if not road:
                    raise LookupError("roadmap item unavailable")
                body += "<h3>Nova peça: " + e(road["title"]) + "</h3>" + _editor(token,space,business,road,None,catalog)
            else:
                body += "<h3>Criar peça a partir do roadmap</h3><div class='stack'>"
                for road in roads:
                    body += (f'<article class="item"><div class="item-content"><strong>{e(road["title"])}</strong></div>'
                             f'<div class="item-actions"><a class="btn quiet" href="{e(url(view="pieces",space=space,business=business,road=road["id"]))}">Criar peça</a></div></article>')
                body += "</div>"
    return body


def write(service,resolver,token,data):
    mode=data.pop("action")
    space=data.get("space","")
    business=data.get("business","")
    target=data.get("target","")
    csrf=data.get("csrf","")
    if mode in ("piece_create","piece_revise"):
        expected={"space","business","target","csrf","format","caption","at","media"}
        expected |= {"revision"} if mode=="piece_revise" else set()
        if set(data)!=expected:
            raise ValueError("invalid piece form")
        media=data["media"] if isinstance(data["media"],list) else [data["media"]]
        args=(business,data["format"],media,data["caption"],data["at"] or None,csrf)
        if mode=="piece_create":
            target=pieces.create(service.path,resolver,token,space,target,*args)
        else:
            pieces.revise(service.path,resolver,token,space,target,int(data["revision"]),*args)
    else:
        expected={"space","business","target","csrf","revision"} | ({"digest"} if mode=="piece_approve" else set())
        if mode not in ("piece_submit","piece_approve") or set(data)!=expected:
            raise ValueError("invalid review form")
        pieces.review(service.path,resolver,token,space,target,int(data["revision"]),csrf,
                      approve_digest=data.get("digest"))
    return url(view="pieces",space=space,piece=target)
