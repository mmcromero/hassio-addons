"""HTTP entry point for the collaborative workspace; never exposes legacy routes."""
import html
from urllib.parse import parse_qs, urlencode, urlsplit

import editorial_workspace as workspace
import editorial_workspace_admin as admin
import editorial_workspace_pieces as pieces
import editorial_workspace_piece_ui as piece_ui
from editorial_core import EditorialError
import editorial_workspace_publication as publication
import origin_configuration
import panel_login

PATH = "/panel/workspace"
_LABELS = {"roadmap":"Roadmap", "campaign":"Campanhas", "decision":"Decisões", "identity":"Identidade"}
_MAX_FORM = 73728


def _escape(value):
    return html.escape(str(value), quote=True)


def _url(**fields):
    return PATH + ("?" + urlencode(fields) if fields else "")


def _field(name, value):
    return f'<input type="hidden" name="{_escape(name)}" value="{_escape(value)}">'


def _form(action, body):
    return f'<form method="post" action="{PATH}">{_field("action", action)}{body}</form>'


def _page(title, body):
    return ("<!doctype html><html lang='pt-BR'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<style>body{margin:0;background:#151a23;color:#eef2f7;font:16px/1.55 system-ui,sans-serif}"
            "main{max-width:68rem;margin:auto;padding:clamp(1rem,3vw,2.5rem)}h1{line-height:1.2}"
            "nav,fieldset,details,form{margin:0.8rem 0;padding:.85rem;border:1px solid #465166;border-radius:.65rem}"
            "nav{display:flex;gap:.85rem;flex-wrap:wrap}a{color:#abd3ff}label{display:block;margin:.35rem 0}"
            "button,input,select,textarea{max-width:100%;font:inherit;color:inherit;background:#222b3a;border:1px solid #8490a5;"
            "border-radius:.45rem;padding:.45rem .6rem;box-sizing:border-box}"
            "button{min-height:44px;cursor:pointer}textarea{width:100%;min-height:5rem;display:block}"
            "img,video{max-width:100%;height:auto;vertical-align:middle}summary{cursor:pointer}"
            "input[type=checkbox]{accent-color:#f3a85b}fieldset{min-width:0}p{overflow-wrap:anywhere}</style>"
            f"<title>{_escape(title)} | Central Editorial</title><main><h1>{_escape(title)}</h1>"
            f"{body}</main></html>")


def _form_data(handler):
    headers = handler.headers
    lengths = headers.get_all("Content-Length", [])
    if (headers.get("Transfer-Encoding") or len(lengths) != 1
            or headers.get("Content-Type", "").split(";")[0].strip().lower()
            != "application/x-www-form-urlencoded"):
        raise ValueError("invalid form")
    size = int(lengths[0])
    if not 0 < size <= _MAX_FORM:
        raise ValueError("invalid form size")
    raw = handler.rfile.read(size)
    if len(raw) != size:
        raise ValueError("truncated form")
    values = parse_qs(raw.decode("utf-8"), strict_parsing=True,
                      keep_blank_values=True, max_num_fields=36, errors="strict")
    if any(len(parts) != 1 for key,parts in values.items() if key!="media"):
        raise ValueError("multiple form values")
    return {key:(parts if key=="media" else parts[0]) for key,parts in values.items()}


def _redirect(handler, target, cookie=None):
    handler.send_response(303)
    handler.send_header("Location", target)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", "0")
    if cookie is not None:
        handler.send_header("Set-Cookie", cookie)
    handler.end_headers()


def _login_fields():
    return ('<label>Usuário <input name="username" autocomplete="username" required maxlength="64"></label>'
            '<label>Senha <input type="password" name="password" autocomplete="current-password" '
            'required maxlength="512"></label><button type="submit">Entrar</button>')


def _login_page(handler, service, cfg, status=200, notice=""):
    body = (f"<p>{_escape(notice)}</p>" if notice else "") + _form("login", _login_fields())
    if service.can_setup_owner(handler.headers, cfg.get("panel_password")):
        token = panel_login.admin_csrf_token(handler.headers.get("Cookie",""), cfg.get("panel_password"),
                                             "workspace:owner_setup")
        body += ("<h2>Primeiro acesso do proprietário</h2><p>Crie o login individual do painel editorial.</p>"
                 + _form("setup", _field("csrf",token)
                         + '<label>Usuário <input name="username" autocomplete="username" required maxlength="64"></label>'
                         + '<label>Senha nova <input type="password" name="password" autocomplete="new-password" '
                         + 'minlength="12" maxlength="512" required></label><button>Criar login</button>'))
    return handler.respond(status, _page("Planejamento editorial",body), "text/html")


_PERM_LABEL = {"view":"Ver", "create":"Criar", "edit":"Editar", "delete":"Excluir",
               "approve":"Aprovar", "publish":"Publicar"}


def _scope(spaces, current=None):
    return '<label>Escopo <select name="scope">' + "".join(
        f'<option value="{_escape(value)}"' + (" selected" if current==value else "") +
        f'>{_escape(label)}</option>' for value,label in [("", "Todos os espaços"), *spaces]
    ) + "</select></label>"


def _grants(actions=()):
    return "<fieldset><legend>Permissões</legend>" + "".join(
        f'<label><input type="checkbox" name="grant_{key}" value="1"' +
        (" checked" if key in actions else "") + f'> {_escape(label)}</label>'
        for key,label in _PERM_LABEL.items()
    ) + "</fieldset>"


def _take_grants(data):
    result = []
    for key in _PERM_LABEL:
        x = data.pop("grant_"+key,None)
        if x is not None:
            if x != "1":
                raise ValueError("invalid permission field")
            result.append(key)
    return ",".join(result)


def _admin_page(handler, service, token):
    ctx = admin.get(service.path,token)
    body = f"<p><a href='{PATH}'>Voltar ao planejamento</a></p>"
    body += "<h2>Espaços</h2>" + _form("admin_space",_field("csrf",workspace.csrf_token(token,"admin:space"))
                + '<label>Nome <input name="name" required maxlength="120"></label>'
                + '<label>Identificador <input name="slug" required maxlength="40" pattern="[a-z][a-z0-9_-]{1,39}"></label>'
                + '<button type="submit">Criar espaço</button>')
    if ctx["spaces"]:
        for business,label,current in ctx["accounts"]:
            body += "<p>" + _escape(label) + (" está vinculada." if current else " não está vinculada.") + "</p>"
            if not current:
                body += _form("admin_bind",_field("csrf",workspace.csrf_token(token,"admin:account"))
                             +_field("business",business)
                             +'<label>Espaço <select name="space">' + "".join(
                                 f'<option value="{_escape(space)}">{_escape(name)}</option>'
                                 for space,name in ctx["spaces"]) +
                             '</select></label><button type="submit">Vincular conta</button>')
    body += "<h2>Usuários</h2>" + _form("admin_user",_field("csrf",workspace.csrf_token(token,"admin:user"))
              + '<label>Usuário <input name="username" required maxlength="64"></label>'
              + '<label>Senha inicial <input type="password" name="password" autocomplete="new-password" minlength="12" maxlength="512" required></label>'
              + _scope(ctx["spaces"])+_grants()+'<button type="submit">Criar usuário</button>')
    for row in ctx["users"]:
        uid = row["id"]
        body += "<h3>" + _escape(row["login"]) + "</h3>"
        if not row["active"]:
            body += "<p>Acesso revogado</p>"
            continue
        body += _form("admin_permissions",_field("csrf",workspace.csrf_token(token,"admin:grants:"+uid))
                     +_field("user",uid)+_scope(ctx["spaces"],row["scope"] or "")+_grants(row["actions"])
                     +'<button type="submit">Salvar permissões</button>')
        body += _form("admin_revoke",_field("csrf",workspace.csrf_token(token,"admin:revoke:"+uid))
                     +_field("user",uid)+'<button type="submit">Revogar acesso</button>')
    body += "<h2>Agentes editoriais</h2><p>Use uma credencial aleatória criada no cofre (prefixo cew1.); o valor não é exibido nem guardado no painel.</p>"
    for target,label in [(ctx["owner"],"Seu agente"),*((u["id"],u["login"]) for u in ctx["users"] if u["active"])]:
        body += _form("admin_agent",_field("csrf",workspace.csrf_token(token,"admin:agent:"+target))
                     +_field("user",target)+f'<label>Credencial de {_escape(label)} '
                     +'<input type="password" name="credential" autocomplete="new-password" required maxlength="48"></label>'
                     +'<button type="submit">Vincular ou substituir agente</button>')
    for agent in ctx["agents"]:
        ag=agent["id"]; active=agent["publication"]
        body += "<p>Agente de "+_escape(agent["login"])+": aprovação e publicação "+("ligadas" if active else "desligadas")+".</p>"
        body += _form("admin_agent_publication",_field("csrf",workspace.csrf_token(token,"admin:agent-publication:"+ag))
                     +_field("agent",ag)+_field("enabled","0" if active else "1")
                     +('<button>Desligar autorização</button>' if active else '<button>Autorizar aprovação e publicação</button>'))
        body += _form("admin_agent_revoke",_field("csrf",workspace.csrf_token(token,"admin:agent-revoke:"+ag))
                     +_field("agent",ag)+'<button>Revogar agente</button>')
    return handler.respond(200,_page("Gerenciar espaços e acessos",body),"text/html")

# Inputs vary by editorial document; labels are shared between list and forms.
_PLAN_FIELDS = {
    "roadmap":{"date":"Data prevista","time":"Horário","format":"Formato","goal":"Objetivo","responsible":"Responsável"},
    "campaign":{"goal":"Objetivo","audience":"Público","deliverables":"Peças previstas","success":"Critério de sucesso",
                "period":"Período","status":"Status"},
    "decision":{"reason":"Motivo","decision_date":"Data da decisão"},
    "identity":{"voice":"Tom de voz","guidelines":"Regras e referências","phrases":"Frases da marca"},
}


def _extra_fields(kind, value=None):
    current = (value or {})
    return "".join(f'<label>{_escape(label)} <input maxlength="500" name="detail_{key}" '
                   f'value="{_escape(current.get(key,""))}"></label>'
                   for key,label in _PLAN_FIELDS[kind].items())


def _collect_details(kind, data):
    if kind not in _PLAN_FIELDS:
        raise ValueError("invalid document type")
    result = {}
    for key in _PLAN_FIELDS[kind]:
        raw=data.pop("detail_"+key,None)
        if raw is not None:
            if not isinstance(raw,str) or len(raw)>500:
                raise ValueError("invalid document field")
            result[key]=raw.strip()
    return result


def _record_metadata(kind, record):
    return "".join(f"<dt>{_escape(label)}</dt><dd>{_escape(record[key])}</dd>"
                   for key,label in _PLAN_FIELDS[kind].items() if record.get(key))

def _show(handler, service, cfg, route, token, resolver):
    try:
        ctx = service.context(token)
    except PermissionError:
        return _login_page(handler, service, cfg)
    args = parse_qs(route.query, max_num_fields=5, keep_blank_values=True)
    if any(len(v)!=1 for v in args.values()):
        raise ValueError("multiple query values")
    fields = {k:v[0] for k,v in args.items()}
    if set(fields)=={"asset","business","space"} and resolver:
        raw,mime=pieces.read_asset(service.path,resolver,token,fields["space"],fields["business"],fields["asset"])
        return handler.respond(200,raw,mime,csp="default-src 'none'")
    if fields.get("view")=="pieces" and resolver:
        if set(fields)-{"view","space","business","piece","road"} or "space" not in fields:
            raise ValueError("invalid pieces selection")
        body=piece_ui.render(service,resolver,token,fields["space"],fields.get("business",""),
                            fields.get("piece",""),fields.get("road",""))
        return handler.respond(200,_page("Peças editoriais",body),"text/html",
                               csp="default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; media-src 'self'; form-action 'self'; base-uri 'none'; object-src 'none'")
    if route.query == "view=admin":
        return _admin_page(handler,service,token)
    query = parse_qs(route.query, max_num_fields=3, keep_blank_values=True)
    if set(query) - {"space","kind","record"} or any(len(v) != 1 for v in query.values()):
        raise ValueError("invalid filter")
    spaces = ctx["spaces"]
    selected = query.get("space",[spaces[0]["id"] if spaces else ""])[0]
    kind = query.get("kind",["roadmap"])[0]
    if kind not in _LABELS:
        raise ValueError("invalid plan type")
    if selected and selected not in {s["id"] for s in spaces}:
        raise PermissionError("space unavailable")
    body = _form("logout", _field("csrf",workspace.csrf_token(token,"logout"))
                 + '<button type="submit">Sair</button>')
    if ctx["owner"]:
        body += f"<p><a href='{PATH}?view=admin'>Gerenciar espaços e acessos</a></p>"
    if not selected:
        return handler.respond(200,_page("Planejamento editorial",body+"<p>Nenhum espaço disponível.</p>"),"text/html")
    body += "<nav aria-label='Espaços'>" + " ".join(
        f"<a href='{_escape(_url(space=s['id'],kind=kind))}'>{_escape(s['name'])}</a>"
        for s in spaces
    ) + "</nav><nav aria-label='Planejamento'>" + " ".join(
        f"<a href='{_escape(_url(space=selected,kind=k))}'>{_LABELS[k]}</a>" for k in _LABELS
    ) + "</nav>"
    if resolver:
        body += f"<p><a href='{_escape(_url(view='pieces',space=selected))}'>Peças e revisão</a></p>"
    record_id = query.get("record",[""])[0]
    if record_id:
        body += "<h2>Histórico do item</h2><ol>"
        for version in service.plan_history(token,selected,record_id):
            actor = (version["user"] or "não registrado") + (" (agente)" if version["agent"] else "")
            action = " · excluído" if version["deleted"] else ""
            body += (f"<li>Versão {version['version']} · {_escape(actor + action)}: "
                     f"<strong>{_escape(version['title'])}</strong>"
                     f"<p>{_escape(version['content'].get('description',''))}</p>"
                     + "<dl>" + _record_metadata(kind,version["content"]) + "</dl></li>")
        body += f"</ol><a href='{_escape(_url(space=selected,kind=kind))}'>Voltar à lista</a>"
        return handler.respond(200,_page("Histórico editorial",body),"text/html")
    controls = service.record_controls(token,selected)
    related_kinds = {"campaign":("roadmap",),"decision":("roadmap","campaign")}.get(kind,())
    targets = [(k,x) for k in related_kinds for x in service.list_plan(token,selected,k)] if controls["edit"] else []
    body += "<h2>" + _LABELS[kind] + "</h2><ul>"
    for record in service.list_plan(token,selected,kind):
        description = record["content"].get("description","")
        body += f"<li><strong>{_escape(record['title'])}</strong><p>{_escape(description)}</p>"
        body += "<dl>"+_record_metadata(kind,record["content"])+"</dl>"
        body += f"<a href='{_escape(_url(space=selected,kind=kind,record=record['id']))}'>Histórico</a>"
        target = _field("space",selected)+_field("kind",kind)+_field("record",record["id"])+_field("version",record["version"])
        if controls["edit"]:
            body += "<details><summary>Editar item</summary>" + _form("edit",target
                  +_field("csrf",workspace.csrf_token(token,"edit:"+selected+":"+record["id"]))
                  +f'<label>Título <input name="title" value="{_escape(record["title"])}" required maxlength="240"></label>'
                  +f'<label>Descrição <textarea name="description" maxlength="4000">{_escape(description)}</textarea></label>'
                  +_extra_fields(kind,record["content"])
                  +'<button type="submit">Salvar edição</button>') + "</details>"
        if related_kinds:
            current_links=service.plan_relations(token,selected,record["id"])
            if current_links:
                body += "<p>Vinculado a: "+", ".join(_escape(link["title"]) for link in current_links)+"</p>"
            if targets:
                body += _form("link",_field("space",selected)+_field("kind",kind)+_field("record",record["id"])
                              +_field("csrf",workspace.csrf_token(token,"link:"+selected+":"+record["id"]))
                              +'<label>Relacionar com <select name="target">'+"".join(
                                  f'<option value="{_escape(item["id"])}">{_escape(_LABELS[k]+": "+item["title"])}</option>'
                                  for k,item in targets)+'</select></label><button type="submit">Vincular</button>')
        if controls["delete"]:
            body += "<details><summary>Excluir item</summary>" + _form("delete",target
                  +_field("csrf",workspace.csrf_token(token,"delete:"+selected+":"+record["id"]))
                  +'<p>O histórico será preservado.</p><button type="submit">Confirmar exclusão</button>') + "</details>"
        body += "</li>"
    body += "</ul>"
    if service.can_create(token, selected):
        body += _form("add",_field("space",selected)+_field("kind",kind)
                      +_field("csrf",workspace.csrf_token(token,"add:"+selected+":"+kind))
                      +'<label>Título <input name="title" maxlength="240" required></label>'
                      +'<label>Descrição <textarea name="description" maxlength="4000"></textarea></label>'
                      +_extra_fields(kind)
                      +'<button type="submit">Adicionar</button>')
    return handler.respond(200,_page("Planejamento editorial",body),"text/html")


def _write(handler, service, cfg, token, resolver, publisher):
    data = _form_data(handler)
    action = data.get("action","")
    if action=="piece_publish" and resolver and publisher:
        if set(data)!={"action","space","target","revision","digest","csrf"}:
            raise ValueError("invalid publication form")
        space,piece=data["space"],data["target"]
        workspace.check_csrf(token,"piece:publish:"+space+":"+piece,data["csrf"])
        publication.enqueue(service.path,resolver,publisher,space,piece,int(data["revision"]),data["digest"],session=token)
        return _redirect(handler,_url(view="pieces",space=space,piece=piece))
    if action.startswith("piece_") and resolver:
        return _redirect(handler,piece_ui.write(service,resolver,token,data))
    data.pop("action",None)
    details = _collect_details(data.get("kind",""),data) if action in ("add","edit") else {}
    if action in ("login","setup"):
        expected = {"username","password"} | ({"csrf"} if action == "setup" else set())
        if set(data) != expected:
            raise ValueError("invalid login fields")
        if action == "setup":
            service.setup_owner(handler.headers,cfg.get("panel_password"),
                                data["username"],data["password"],data["csrf"])
            return _redirect(handler,PATH)
        try:
            key = handler.headers.get("X-Real-IP") or handler.client_address[0]
            token = service.login(data["username"],data["password"],key)
        except PermissionError:
            return _login_page(handler,service,cfg,401,"Não foi possível entrar. Revise os dados ou tente mais tarde.")
        return _redirect(handler,PATH,workspace.session_cookie(token))
    if action == "logout" and set(data) == {"csrf"}:
        service.logout(token,data["csrf"])
        return _redirect(handler,PATH,workspace.session_cookie())
    if action == "add" and set(data) == {"space","kind","title","description","csrf"}:
        if len(data["description"]) > 4000:
            raise ValueError("invalid description")
        service.add_plan(token,data["space"],data["kind"],data["title"],
                         {"description":data["description"],**details},data["csrf"])
        return _redirect(handler,_url(space=data["space"],kind=data["kind"]))
    if action in ("edit","delete"):
        expected = {"space","kind","record","version","csrf"} | ({"title","description"} if action=="edit" else set())
        if set(data)!=expected or data["kind"] not in _LABELS:
            raise ValueError("invalid record form")
        version = int(data["version"])
        if version <= 0:
            raise ValueError("invalid version")
        if action == "edit":
            if len(data["description"]) > 4000:
                raise ValueError("invalid description")
            service.patch_plan_description(token,data["space"],data["record"],version,
                                           data["title"],data["description"],data["csrf"],kind=data["kind"],details=details)
            return _redirect(handler,_url(space=data["space"],kind=data["kind"]))
        service.remove_plan(token,data["space"],data["record"],version,data["csrf"])
        return _redirect(handler,_url(space=data["space"],kind=data["kind"],record=data["record"]))
    if action == "link" and set(data)=={"space","kind","record","target","csrf"}:
        if data["kind"] not in ("decision","campaign"):
            raise ValueError("invalid link form")
        service.link_plan(token,data["space"],data["record"],data["target"],data["csrf"])
        return _redirect(handler,_url(space=data["space"],kind=data["kind"]))
    if action.startswith("admin_"):
        if action == "admin_space" and set(data) == {"csrf","slug","name"}:
            admin.add_space(service.path,token,data["csrf"],data["slug"],data["name"])
        elif action == "admin_bind" and set(data) == {"csrf","space","business"}:
            admin.bind_account(service.path,token,data["csrf"],data["space"],data["business"],"")
        elif action == "admin_revoke" and set(data) == {"csrf","user"}:
            admin.revoke(service.path,token,data["csrf"],data["user"])
        elif action == "admin_agent" and set(data)=={"csrf","user","credential"}:
            admin.register_agent(service.path,token,data["csrf"],data["user"],data["credential"])
        elif action == "admin_agent_publication" and set(data)=={"csrf","agent","enabled"} and data["enabled"] in ("0","1"):
            admin.set_agent_active_publication(service.path,token,data["csrf"],data["agent"],data["enabled"]=="1")
        elif action == "admin_agent_revoke" and set(data)=={"csrf","agent"}:
            admin.revoke_agent(service.path,token,data["csrf"],data["agent"])
        elif action in ("admin_user","admin_permissions"):
            actions = _take_grants(data)
            if action == "admin_user" and set(data) == {"csrf","username","password","scope"}:
                admin.add_user(service.path,token,data["csrf"],data["username"],data["password"],data["scope"],actions)
            elif action == "admin_permissions" and set(data) == {"csrf","user","scope"}:
                admin.set_permissions(service.path,token,data["csrf"],data["user"],data["scope"],actions)
            else:
                raise ValueError("invalid access form")
        else:
            raise ValueError("unsupported admin action")
        return _redirect(handler,PATH+"?view=admin")
    raise ValueError("unsupported workspace action")


def handle(handler, method, service, cfg, resolver=None, publisher=None):
    route = urlsplit(handler.path)
    if route.path != PATH:
        return False
    try:
        origin = origin_configuration.public_origin(cfg)
        if not origin or not handler.transport_https() or handler.headers.get("Host","").lower() != urlsplit(origin).netloc.lower():
            handler.respond(421,_page("Endereço incorreto","<p>Abra o endereço HTTPS da Central Editorial.</p>"),"text/html")
        elif method == "POST" and handler.headers.get_all("Origin",[]) != [origin]:
            raise PermissionError("invalid workspace origin")
        elif method == "GET":
            _show(handler,service,cfg,route,workspace.session_token(handler.headers),resolver)
        elif method == "POST" and not route.query:
            _write(handler,service,cfg,workspace.session_token(handler.headers),resolver,publisher)
        else:
            raise ValueError("unsupported workspace request")
    except PermissionError:
        handler.respond(403,_page("Acesso não permitido","<p>Confira sua sessão e o espaço selecionado.</p>"),"text/html")
    except (ValueError, LookupError, UnicodeError, EditorialError):
        handler.respond(400,_page("Dados inválidos","<p>Revise os campos e tente novamente.</p>"),"text/html")
    return True
