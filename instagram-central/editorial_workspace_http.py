"""HTTP entry point for the collaborative workspace; never exposes legacy routes."""
import html
import logging
from datetime import datetime
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo

_LOGGER = logging.getLogger("instagram-central.workspace")

import account_registry
import editorial_identity as ids
import editorial_workspace as workspace
import editorial_workspace_admin as admin
import editorial_workspace_pieces as pieces
import editorial_workspace_piece_ui as piece_ui
from editorial_core import EditorialError
import editorial_workspace_publication as publication
import interface_ui
import origin_configuration

PATH = "/panel/workspace"
_LABELS = {"roadmap":"Roadmap", "campaign":"Campanhas", "decision":"Decisões", "identity":"Identidade"}
_MAX_FORM = 73728
_SP = ZoneInfo("America/Sao_Paulo")
_WEEKDAYS = ["segunda-feira","terça-feira","quarta-feira","quinta-feira","sexta-feira","sábado","domingo"]
_MONTHS = ["janeiro","fevereiro","março","abril","maio","junho","julho","agosto","setembro","outubro","novembro","dezembro"]
_EDITORIAL_CSS = None


def _escape(value):
    return html.escape(str(value), quote=True)


def _url(**fields):
    return PATH + ("?" + urlencode(fields) if fields else "")


def _field(name, value):
    return f'<input type="hidden" name="{_escape(name)}" value="{_escape(value)}">'


def _form(action, body, cls="workspace-form"):
    return (f'<form method="post" action="{PATH}" class="{cls}">'
            f'{_field("action", action)}{body}</form>')


def _editorial_css():
    """Panel stylesheet, read once. A missing file degrades to the shared
    interface-ui assets instead of breaking the page."""
    global _EDITORIAL_CSS
    if _EDITORIAL_CSS is None:
        try:
            _EDITORIAL_CSS = (Path(__file__).parent / "editorial-ui" / "editorial.css").read_text(encoding="utf-8")
        except OSError:
            _EDITORIAL_CSS = ""
    return _EDITORIAL_CSS


def _space_for_business(service, token, spaces, business):
    """Return the first viewable space bound to an Instagram account, or None."""
    if not business:
        return None
    for s in spaces:
        try:
            bound = service.businesses(token, s["id"])
        except Exception:
            continue
        if any(b[0] == business for b in bound):
            return s["id"]
    return None


def _resolve_space(service, token, spaces, space, account):
    """Return (space_id, business_id) for the workspace view.

    The panel's selected account (?account=) is the source of truth and
    wins when it maps to a viewable space; otherwise an explicit ?space=
    wins; otherwise the first viewable space. The business is the selected
    account when it maps to the space, else the first business bound to it.
    """
    if account:
        mapped = _space_for_business(service, token, spaces, account)
        if mapped:
            return mapped, account
    if space:
        if space not in {s["id"] for s in spaces}:
            raise PermissionError("space unavailable")
        bound = service.businesses(token, space)
        return space, (bound[0][0] if bound else "")
    # No account/space given: default to the primary account's space, not
    # the alphabetically-first space, so a bare /panel/workspace lands on
    # the main account (umdoislab) instead of tudoé3d.
    primary = _space_for_business(service, token, spaces,
                                  account_registry.PRIMARY_BUSINESS)
    selected = primary or (spaces[0]["id"] if spaces else "")
    if selected:
        bound = service.businesses(token, selected)
        return selected, (bound[0][0] if bound else "")
    return "", ""


def _shell(service, token, cfg, ctx, selected_space=None, business=None, view="main"):
    """Panel shell (sidebar + header) for the workspace page, scoped to the
    spaces/accounts the session can view. The owner sees every account; a
    collaborator sees only the accounts bound to spaces they can view."""
    member = not ctx["owner"]
    viewable = service.businesses(token)
    usernames = {}
    try:
        with ids.transaction(service.path) as conn:
            for account in account_registry.administrative_accounts(conn):
                usernames[account["business_id"]] = account.get("username") or account["business_id"]
    except Exception:
        pass
    navigation = [{"business_id": business, "display_name": name,
                   "username": usernames.get(business, business)}
                  for business, name in viewable]
    current = business or ""
    if not current and selected_space:
        bound = service.businesses(token, selected_space)
        if bound:
            current = bound[0][0]
    if not current:
        current = navigation[0]["business_id"] if navigation else "umdoislab"
    shell_cfg = {**cfg, "business_id": current, "navigation_accounts": navigation,
                 "editorial_member": member, "workspace_view": view}
    return (interface_ui.sidebar(shell_cfg, active="workspace"),
            interface_ui.header(shell_cfg, "Planejamento e colaboração"))


def _page(title, body, *, shell=None, eyebrow=None, intro=None):
    css = _editorial_css()
    head = ("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            f"<style>{css}</style>"
            f"<title>{_escape(title)} | Central Editorial</title></head><body>")
    heading = '<div class="heading">'
    if eyebrow:
        heading += f'<span class="eyebrow">{_escape(eyebrow)}</span>'
    heading += f"<h1>{_escape(title)}</h1>"
    if intro:
        heading += f"<p>{_escape(intro)}</p>"
    heading += "</div>"
    content = f'<div class="content">{heading}{body}</div>'
    if shell is None:
        return head + f'<main class="main">{content}</main></body></html>'
    sidebar_html, header_html = shell
    return (head + '<div class="shell">' + sidebar_html +
            '<main class="main">' + header_html + content + "</main></div></body></html>")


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


def _discard_rejected_form(handler):
    """Consume a bounded request body so closing the socket can deliver the 403."""
    lengths = handler.headers.get_all("Content-Length", [])
    if handler.headers.get("Transfer-Encoding") is not None or len(lengths) != 1:
        return
    value = lengths[0]
    if not value.isascii() or not value.isdecimal() or len(value) > len(str(_MAX_FORM)):
        return
    remaining = int(value)
    if not 0 < remaining <= _MAX_FORM:
        return
    connection = handler.connection
    previous_timeout = connection.gettimeout()
    deadline = monotonic() + 0.25
    try:
        while remaining:
            budget = deadline - monotonic()
            if budget <= 0:
                break
            connection.settimeout(budget if previous_timeout is None else min(budget, previous_timeout))
            chunk = handler.rfile.read1(min(remaining, 8192))
            if not chunk:
                break
            remaining -= len(chunk)
    except OSError:
        pass
    finally:
        connection.settimeout(previous_timeout)


def _redirect(handler, target, cookie=None):
    handler.send_response(303)
    handler.send_header("Location", target)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", "0")
    if cookie is not None:
        handler.send_header("Set-Cookie", cookie)
    handler.end_headers()


_PERM_LABEL = {"view":"Ver", "create":"Criar", "edit":"Editar", "delete":"Excluir",
               "approve":"Aprovar", "publish":"Publicar"}


def _scope(spaces, current=None):
    return '<label>Escopo <select name="scope">' + "".join(
        f'<option value="{_escape(value)}"' + (" selected" if current==value else "") +
        f'>{_escape(label)}</option>' for value,label in [*spaces, ("", "Todos os espaços (inclusive futuros)")]
    ) + "</select></label>"


def _grants(actions=()):
    return "<fieldset><legend>Permissões</legend>" + "".join(
        f'<label class="check"><input type="checkbox" name="grant_{key}" value="1"' +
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


def _admin_page(handler, service, token, shell):
    ctx = admin.get(service.path,token)
    body = f"<p><a class='btn quiet' href='{PATH}'>Voltar ao planejamento</a></p>"
    body += ('<section class="panel"><div class="panel-title"><div><h2>Espaços</h2>'
             '<p>Crie espaços por marca e vincule as contas do Instagram a cada um.</p></div></div>'
             + _form("admin_space",_field("csrf",workspace.csrf_token(token,"admin:space"))
                + '<label>Nome <input name="name" required maxlength="120"></label>'
                + '<label>Identificador <input name="slug" required maxlength="40" pattern="[a-z][a-z0-9_-]{1,39}"></label>'
                + '<div class="form-actions"><button class="btn primary" type="submit">Criar espaço</button></div>'))
    if ctx["spaces"]:
        for business,label,current in ctx["accounts"]:
            body += "<p>" + _escape(label) + (" está vinculada." if current else " não está vinculada.") + "</p>"
            if not current:
                body += _form("admin_bind",_field("csrf",workspace.csrf_token(token,"admin:account"))
                             +_field("business",business)
                             +'<label>Espaço <select name="space">' + "".join(
                                 f'<option value="{_escape(space)}">{_escape(name)}</option>'
                                 for space,name in ctx["spaces"]) +
                             '</select></label><div class="form-actions"><button class="btn" type="submit">Vincular conta</button></div>')
    body += "</section>"
    body += ('<section class="panel"><div class="panel-title"><div><h2>Usuários</h2>'
             '<p>Conceda permissões por espaço. Se escolher todos os espaços, '
             'essas permissões se somam às específicas e valem também para espaços futuros.</p></div></div>'
             + _form("admin_user",_field("csrf",workspace.csrf_token(token,"admin:user"))
              + '<label>Usuário <input name="username" required maxlength="64"></label>'
              + '<label>Senha inicial <input type="password" name="password" autocomplete="new-password" minlength="12" maxlength="512" required></label>'
              + _scope(ctx["spaces"])+_grants()+'<div class="form-actions"><button class="btn primary" type="submit">Criar usuário</button></div>'))
    for row in ctx["users"]:
        uid = row["id"]
        body += "<h3>" + _escape(row["login"]) + "</h3>"
        if not row["active"]:
            body += "<p>Acesso revogado</p>"
            continue
        for scope,label in [("", "Todos os espaços (inclusive futuros)"), *ctx["spaces"]]:
            body += "<details><summary>" + _escape(label) + "</summary>" + _form(
                "admin_permissions",_field("csrf",workspace.csrf_token(token,"admin:grants:"+uid))
                +_field("user",uid)+_field("scope",scope)+_grants(row["grants"].get(scope,[]))
                +'<div class="form-actions"><button class="btn" type="submit">Salvar permissões deste escopo</button></div>') + "</details>"
        body += _form("admin_revoke",_field("csrf",workspace.csrf_token(token,"admin:revoke:"+uid))
                     +_field("user",uid)+'<div class="form-actions"><button class="btn" type="submit">Revogar acesso</button></div>')
    body += "</section>"
    body += ('<section class="panel"><div class="panel-title"><div><h2>Agentes editoriais</h2>'
             '<p>Use uma credencial aleatória criada no cofre (prefixo cew1.); o valor não é exibido nem guardado no painel.</p></div></div>')
    for target,label in [(ctx["owner"],"Seu agente"),*((u["id"],u["login"]) for u in ctx["users"] if u["active"])]:
        body += _form("admin_agent",_field("csrf",workspace.csrf_token(token,"admin:agent:"+target))
                     +_field("user",target)+f'<label>Credencial de {_escape(label)} '
                     +'<input type="password" name="credential" autocomplete="new-password" required maxlength="48"></label>'
                     +'<div class="form-actions"><button class="btn" type="submit">Vincular ou substituir agente</button></div>')
    for agent in ctx["agents"]:
        ag=agent["id"]; active=agent["publication"]
        body += "<p>Agente de "+_escape(agent["login"])+": aprovação e publicação "+("ligadas" if active else "desligadas")+".</p>"
        body += _form("admin_agent_publication",_field("csrf",workspace.csrf_token(token,"admin:agent-publication:"+ag))
                     +_field("agent",ag)+_field("enabled","0" if active else "1")
                     +('<div class="form-actions"><button class="btn" type="submit">Desligar autorização</button></div>' if active else '<div class="form-actions"><button class="btn primary" type="submit">Autorizar aprovação e publicação</button></div>'))
        body += _form("admin_agent_revoke",_field("csrf",workspace.csrf_token(token,"admin:agent-revoke:"+ag))
                     +_field("agent",ag)+'<div class="form-actions"><button class="btn" type="submit">Revogar agente</button></div>')
    body += "</section>"
    return handler.respond(200,_page("Gerenciar espaços e acessos",body,shell=shell,eyebrow="PLANEJAMENTO"),"text/html")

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


def _parse_plan_date(value):
    """Best-effort parse of a free-text roadmap date. Returns a date or None.

    The roadmap date field accepts any text up to 500 chars, so the timeline
    only trusts AAAA-MM-DD, DD/MM/AAAA and ISO datetimes; anything else goes
    to the 'Sem data' bucket instead of breaking the view.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_plan_time(value):
    """Best-effort parse of a free-text time like '18:30'. Returns a time or None."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    return None


def _piece_when(value):
    """Validated ISO 8601 schedule of a piece, as a São Paulo datetime, or None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    return when.astimezone(_SP)


def _format_day(day):
    return f"{_WEEKDAYS[day.weekday()]}, {day.day} de {_MONTHS[day.month-1]} de {day.year}"


def _record_forms(service, token, space, kind, record, controls, targets, related_kinds):
    """History link plus edit/link/delete forms for one record. Shared by the
    timeline and the kind lists. Field names, actions and CSRF are unchanged."""
    target = _field("space",space)+_field("kind",kind)+_field("record",record["id"])+_field("version",record["version"])
    out = f"<a class='btn quiet' href='{_escape(_url(space=space,kind=kind,record=record['id']))}'>Histórico</a>"
    if controls["edit"]:
        out += "<details><summary>Editar item</summary>" + _form("edit",target
              +_field("csrf",workspace.csrf_token(token,"edit:"+space+":"+record["id"]))
              +f'<label>Título <input name="title" value="{_escape(record["title"])}" required maxlength="240"></label>'
              +f'<label>Descrição <textarea name="description" maxlength="4000">{_escape(record["content"].get("description",""))}</textarea></label>'
              +_extra_fields(kind,record["content"])
              +'<div class="form-actions"><button class="btn primary" type="submit">Salvar edição</button></div>') + "</details>"
    if related_kinds:
        current_links=service.plan_relations(token,space,record["id"])
        if current_links:
            out += "<p>Vinculado a: "+", ".join(_escape(link["title"]) for link in current_links)+"</p>"
        if targets:
            out += _form("link",_field("space",space)+_field("kind",kind)+_field("record",record["id"])
                          +_field("csrf",workspace.csrf_token(token,"link:"+space+":"+record["id"]))
                          +'<label>Relacionar com <select name="target">'+"".join(
                              f'<option value="{_escape(item["id"])}">{_escape(_LABELS[k]+": "+item["title"])}</option>'
                              for k,item in targets)+'</select></label><div class="form-actions"><button class="btn" type="submit">Vincular</button></div>')
    if controls["delete"]:
        out += "<details><summary>Excluir item</summary>" + _form("delete",target
              +_field("csrf",workspace.csrf_token(token,"delete:"+space+":"+record["id"]))
              +'<p>O histórico será preservado.</p><div class="form-actions"><button class="btn" type="submit">Confirmar exclusão</button></div>') + "</details>"
    return out


def _piece_card(service, token, space, piece, road, campaigns, controls):
    """One timeline card for a piece (a scheduled post). The piece detail view,
    linked from here, is where review, approval, publication and editing happen."""
    content = piece["content"]
    title = (road["title"] if road else (content.get("caption", "")[:90] or "Peça sem legenda"))
    when = _piece_when(content.get("scheduled_for"))
    time_text = when.strftime("%H:%M") if when else "Sem horário"
    business = ""
    media = content.get("media") or []
    if media:
        business = media[0]["id"].split(":", 1)[0]
    detail = _url(view="pieces", space=space, business=business, piece=piece["id"])
    chips = f'<span class="chip">{_escape(piece_ui.FORMATS.get(content.get("format"), content.get("format") or ""))}</span>'
    state = piece["state"]
    state_class = {"approved": "chip approved", "review": "chip awaiting-review"}.get(state, "chip")
    chips += f'<span class="{state_class}">{_escape(piece_ui.STATE[state])}</span>'
    for campaign in campaigns:
        chips += f'<span class="chip">{_escape(campaign)}</span>'
    body = ('<li class="timeline-item"><span class="timeline-dot" aria-hidden="true"></span>'
            '<article class="panel timeline-card">'
            f'<div class="timeline-meta"><span class="timeline-time">{_escape(time_text)}</span>{chips}</div>'
            f"<h3>{_escape(title)}</h3>")
    caption = content.get("caption", "")
    if caption:
        body += f"<p>{_escape(caption)}</p>"
    body += (f'<dl><dt>Revisão</dt><dd>{piece["revision"]}</dd></dl>'
             f'<div class="timeline-actions"><a class="btn primary" href="{_escape(detail)}">Ver peça</a></div>')
    if road and (controls["edit"] or controls["delete"]):
        body += _record_forms(service, token, space, "roadmap", road, controls, [], ())
    body += "</article></li>"
    return body


def _roadmap_card(service, token, space, record, campaigns, controls):
    """One timeline card for a planned roadmap item that has no piece yet."""
    content = record["content"]
    time_text = (content.get("time") or "").strip() or "Sem horário"
    chips = ""
    if content.get("format"):
        chips += f'<span class="chip">{_escape(content["format"])}</span>'
    for campaign in campaigns:
        chips += f'<span class="chip">{_escape(campaign)}</span>'
    body = ('<li class="timeline-item"><span class="timeline-dot" aria-hidden="true"></span>'
            '<article class="panel timeline-card">'
            f'<div class="timeline-meta"><span class="timeline-time">{_escape(time_text)}</span>{chips}</div>'
            f"<h3>{_escape(record['title'])}</h3>")
    description = content.get("description", "")
    if description:
        body += f"<p>{_escape(description)}</p>"
    body += "<dl>" + _record_metadata("roadmap", content) + "</dl>"
    body += _record_forms(service, token, space, "roadmap", record, controls, [], ())
    body += "</article></li>"
    return body


def _timeline(service, token, space, controls):
    """Vertical timeline for a space, centered on pieces (real ISO dates) with
    roadmap items as planned entries. Roadmap items without a parseable date,
    and pieces without a schedule, fall into the 'Sem data' bucket."""
    data = service.timeline(token, space)
    roadmaps = {record["id"]: record for record in data["roadmaps"]}
    with_pieces = {piece["roadmap"] for piece in data["pieces"]}
    dated = []   # (datetime, html)
    undated = [] # html
    for piece in data["pieces"]:
        when = _piece_when(piece["content"].get("scheduled_for"))
        card = _piece_card(service, token, space, piece, roadmaps.get(piece["roadmap"]),
                           data["campaign_of"].get(piece["roadmap"], []), controls)
        if when is None:
            undated.append(card)
        else:
            dated.append((when, card))
    for record in data["roadmaps"]:
        if record["id"] in with_pieces:
            continue
        content = record["content"]
        day = _parse_plan_date(content.get("date"))
        card = _roadmap_card(service, token, space, record,
                             data["campaign_of"].get(record["id"], []), controls)
        if day is None:
            undated.append(card)
        else:
            moment = _parse_plan_time(content.get("time"))
            when = datetime.combine(day, moment or datetime.min.time()).replace(tzinfo=_SP)
            dated.append((when, card))
    dated.sort(key=lambda item: item[0])
    total_pieces = len(data["pieces"])
    total_planned = len(data["roadmaps"]) - len(with_pieces)
    body = (f'<p class="muted">{total_pieces} peça(s) · {total_planned} item(ns) planejado(s)'
            + (f' · {len(undated)} sem data' if undated else '') + '</p>')
    body += '<div class="timeline">'
    current_day = None
    for when, card in dated:
        day = when.date()
        if day != current_day:
            if current_day is not None:
                body += "</ol></section>"
            current_day = day
            body += (f'<section class="timeline-day"><h3 class="timeline-date">{_escape(_format_day(day))}</h3>'
                     '<ol class="timeline-items">')
        body += card
    if current_day is not None:
        body += "</ol></section>"
    if undated:
        body += ('<section class="timeline-nodate"><h3>Sem data</h3>'
                 '<p>Estes itens não têm data válida e não entram na linha do tempo. '
                 'Defina a data no item para vê-lo acima.</p><ol class="timeline-items">'
                 + "".join(undated) + "</ol></section>")
    return body + "</div>"


def _record_list(service, token, space, kind, controls):
    """Restyled flat list for campaign/decision/identity items."""
    related_kinds = {"campaign":("roadmap",),"decision":("roadmap","campaign")}.get(kind,())
    targets = [(k,x) for k in related_kinds for x in service.list_plan(token,space,k)] if controls["edit"] else []
    body = "<h2>" + _LABELS[kind] + "</h2><div class='stack'>"
    for record in service.list_plan(token,space,kind):
        description = record["content"].get("description","")
        body += '<article class="panel record-card"><h3>' + _escape(record["title"]) + "</h3>"
        if description:
            body += f"<p>{_escape(description)}</p>"
        body += "<dl>" + _record_metadata(kind,record["content"]) + "</dl>"
        body += _record_forms(service, token, space, kind, record, controls, targets, related_kinds)
        body += "</article>"
    return body + "</div>"


def _add_form(token, space, kind):
    return ('<section class="panel"><h2>Adicionar item</h2>'
            + _form("add",_field("space",space)+_field("kind",kind)
                      +_field("csrf",workspace.csrf_token(token,"add:"+space+":"+kind))
                      +'<label>Título <input name="title" maxlength="240" required></label>'
                      +'<label>Descrição <textarea name="description" maxlength="4000"></textarea></label>'
                      +_extra_fields(kind)
                      +'<div class="form-actions"><button class="btn primary" type="submit">Adicionar</button></div>')
            + "</section>")


def _tabs(spaces, selected, kind):
    # Space switching happens only via the universal account picker in the
    # header; the workspace no longer renders its own space tabs.
    body = '<nav class="workspace-tabs" aria-label="Planejamento">'
    for k in _LABELS:
        active = " primary" if k == kind else ""
        body += f'<a class="btn{active}" href="{_escape(_url(space=selected,kind=k))}">{_LABELS[k]}</a>'
    return body + "</nav>"


def _show(handler, service, cfg, route, token, resolver):
    try:
        ctx = service.context(token)
    except PermissionError:
        return handler.login_redirect(handler.path)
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
        shell = _shell(service, token, cfg, ctx, fields["space"],
                       business=fields.get("business", ""), view="pieces")
        body=piece_ui.render(service,resolver,token,fields["space"],fields.get("business",""),
                            fields.get("piece",""),fields.get("road",""))
        body = f'<p><a class="btn quiet" href="{_escape(_url(space=fields["space"]))}">Voltar ao planejamento</a></p>' + body
        return handler.respond(200,_page("Peças e publicação",body,shell=shell,eyebrow="PLANEJAMENTO"),"text/html",
                               csp="default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; media-src 'self'; form-action 'self'; base-uri 'none'; object-src 'none'")
    if fields.get("view") == "admin":
        if set(fields) - {"view", "space", "account"}:
            raise ValueError("invalid admin filter")
        spaces = ctx["spaces"]
        selected, business = _resolve_space(service, token, spaces,
                                            fields.get("space", ""), fields.get("account", ""))
        shell = _shell(service, token, cfg, ctx, selected, business=business, view="admin")
        return _admin_page(handler,service,token,shell)
    if "view" in fields:
        raise ValueError("invalid view")
    if set(fields) - {"space", "kind", "record", "account"}:
        raise ValueError("invalid filter")
    spaces = ctx["spaces"]
    selected, business = _resolve_space(service, token, spaces,
                                        fields.get("space", ""), fields.get("account", ""))
    kind = fields.get("kind", "roadmap")
    if kind not in _LABELS:
        raise ValueError("invalid plan type")
    shell = _shell(service, token, cfg, ctx, selected, business=business, view="main")
    body = ""
    if ctx["owner"]:
        body += f"<p><a class='btn quiet' href='{_escape(_url(view='admin', space=selected))}'>Gerenciar espaços e acessos</a></p>"
    if not selected:
        notice = ("Nenhum espaço disponível. Para começar, associe uma conta em Gerenciar espaços e acessos."
                  if ctx["owner"] else "Nenhum espaço disponível. Peça ao proprietário acesso a uma marca.")
        return handler.respond(200,_page("Planejamento editorial",body+f"<p>{notice}</p>",shell=shell,eyebrow="PLANEJAMENTO"),"text/html")
    body += _tabs(spaces, selected, kind)
    if resolver:
        body += f"<p><a class='btn quiet' href='{_escape(_url(view='pieces',space=selected))}'>Peças e publicação</a></p>"
    record_id = fields.get("record", "")
    if record_id:
        body += "<h2>Histórico do item</h2><div class='stack'>"
        for version in service.plan_history(token,selected,record_id):
            actor = (version["user"] or "não registrado") + (" (agente)" if version["agent"] else "")
            action = " · excluído" if version["deleted"] else ""
            body += (f'<article class="panel record-card"><h3>Versão {version["version"]} · {_escape(actor + action)}</h3>'
                     f"<strong>{_escape(version['title'])}</strong>"
                     f"<p>{_escape(version['content'].get('description',''))}</p>"
                     + "<dl>" + _record_metadata(kind,version["content"]) + "</dl></article>")
        body += (f"</div><p><a class='btn quiet' href='{_escape(_url(space=selected,kind=kind))}'>Voltar à lista</a></p>")
        return handler.respond(200,_page("Histórico editorial",body,shell=shell,eyebrow="PLANEJAMENTO"),"text/html")
    controls = service.record_controls(token,selected)
    if kind == "roadmap":
        body += _timeline(service, token, selected, controls)
    else:
        body += _record_list(service, token, selected, kind, controls)
    if service.can_create(token, selected):
        body += _add_form(token, selected, kind)
    intro = ("Posts planejados por projeto, em ordem cronológica. Selecione um item para ver detalhes e editar."
             if kind == "roadmap" else None)
    return handler.respond(200,_page("Planejamento editorial",body,shell=shell,eyebrow="PLANEJAMENTO",intro=intro),"text/html")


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
    if action == "logout" and set(data) == {"csrf"}:
        workspace.check_csrf(token,"logout",data["csrf"])
        return handler.finish_panel_logout()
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
        target = PATH + "?view=admin"
        space = data.get("space", "") or (data.get("slug", "") if action == "admin_space" else "")
        if space:
            target = _url(view="admin", space=space)
        return _redirect(handler, target)
    raise ValueError("unsupported workspace action")


def handle(handler, method, service, cfg, resolver=None, publisher=None):
    route = urlsplit(handler.path)
    if route.path != PATH:
        return False
    try:
        origin = origin_configuration.public_origin(cfg)
        if not origin or not handler.transport_https() or handler.headers.get("Host","").lower() != urlsplit(origin).netloc.lower():
            handler.respond(421,_page("Endereço incorreto","<p>Abra o endereço HTTPS da Central Editorial.</p>"),"text/html")
        elif method == "POST" and handler.headers.get_all("Origin",[]) not in ([], [origin], ["null"]):
            # A missing Origin is tolerated (some reverse proxies strip it),
            # and an opaque Origin ("null") is sent by browsers for sandboxed
            # or redirected contexts. Every POST still requires a valid CSRF
            # token, which is the real protection. A present Origin that does
            # not match the configured public origin is still rejected.
            _discard_rejected_form(handler)
            raise PermissionError("invalid workspace origin")
        elif method == "GET":
            _show(handler,service,cfg,route,service.browser_token(handler.headers,cfg.get("panel_password")),resolver)
        elif method == "POST" and not route.query:
            _write(handler,service,cfg,service.browser_token(handler.headers,cfg.get("panel_password")),resolver,publisher)
        else:
            raise ValueError("unsupported workspace request")
    except PermissionError as exc:
        # Log the exact check that denied the request (origin / csrf /
        # owner / session) plus the Origin header, so a denied POST can be
        # diagnosed without guessing. No token or credential is logged.
        _LOGGER.warning("workspace denied: method=%s reason=%s origin=%s",
                        method, exc, handler.headers.get_all("Origin", []))
        handler.respond(403,_page("Acesso não permitido","<p>Confira sua sessão e o espaço selecionado.</p>"),"text/html")
    except (ValueError, LookupError, UnicodeError, EditorialError):
        handler.respond(400,_page("Dados inválidos","<p>Revise os campos e tente novamente.</p>"),"text/html")
    return True
