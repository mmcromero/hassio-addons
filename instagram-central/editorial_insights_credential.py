"""Account-bound, encrypted write-only Insights credential setting."""
import html
import re
from urllib.parse import parse_qs

import account_management
import account_registry
import oauth_meta
import panel_login

PATH = "/panel/insights/credential"
MAX_BODY = 12288
_TOKEN = re.compile(r"[A-Za-z0-9_.~+/=-]{16,4096}")


def action(business):
    return "insights:credential:" + business


def _folder(data_root, business):
    folder = account_registry.credential_root(data_root, business).absolute() / "insights"
    if any(p.is_symlink() for p in (folder, *folder.parents)):
        raise oauth_meta.OAuthError("Invalid Insights credential directory")
    return folder


_VERSION = re.compile(r"v[1-9][0-9]{0,2}\.[0-9]{1,2}")
_MODES = ("instagram", "facebook")


def save(data_root, business, account, token, *, mode, version):
    if (not account_registry.valid_meta_id(account) or not isinstance(token, str)
            or not _TOKEN.fullmatch(token) or mode not in _MODES
            or not isinstance(version, str) or not _VERSION.fullmatch(version)):
        raise ValueError("Invalid Insights credential")
    oauth_meta.store_token(_folder(data_root, business), {
        "purpose": "instagram_insights", "business_id": business,
        "account_id": account, "access_token": token, "mode": mode, "version": version,
    })


def load(data_root, business, account):
    if not account_registry.valid_meta_id(account):
        return None
    cred = oauth_meta.load_token(_folder(data_root, business))
    if (not cred or cred.get("purpose") != "instagram_insights" or
            cred.get("business_id") != business or cred.get("account_id") != account or
            cred.get("mode") not in _MODES or not isinstance(cred.get("version"), str) or
            not _VERSION.fullmatch(cred["version"])):
        return None
    return cred


def render(business, csrf, *, saved, result=""):
    endpoint = html.escape(account_management.prefix(business) + PATH, quote=True)
    notice = {"saved": '<p role="status">Credencial salva. A leitura ainda precisa ser validada.</p>',
              "invalid": '<p role="alert">Credencial não salva. Confira o valor ou tente novamente.</p>'}.get(result, "")
    state = "Credencial cadastrada." if saved else "Nenhuma credencial cadastrada."
    return (f'<section aria-label="Credencial de Insights"><h2>Credencial de Insights</h2>'
            f'<p>{state} Usada apenas para ler métricas desta conta; não altera a publicação.</p>{notice}'
            f'<form method="post" action="{endpoint}">'
            f'<input name="csrf" type="hidden" value="{html.escape(csrf, quote=True)}">'
            '<label>Tipo de conexão <select name="mode" required>'
            '<option value="">Selecione</option><option value="instagram">Login do Instagram</option>'
            '<option value="facebook">Login do Facebook</option></select></label> '
            '<label>Versão da API <input name="version" inputmode="text" '
            'pattern="v[1-9][0-9]{0,2}\\.[0-9]{1,2}" maxlength="7" required></label> '
            '<label>Token da Meta <input type="password" name="token" minlength="16" maxlength="4096" '
            'autocomplete="new-password" required></label> '
            '<button type="submit">Salvar credencial</button></form></section>')


def form(body):
    if not isinstance(body, bytes) or len(body) > MAX_BODY:
        return None
    try:
        fields = parse_qs(body.decode("ascii"), strict_parsing=True, errors="strict",
                          keep_blank_values=True, max_num_fields=4)
    except (UnicodeError, ValueError):
        return None
    if set(fields) != {"csrf", "token", "mode", "version"} or any(len(v) != 1 for v in fields.values()):
        return None
    return tuple(fields[key][0] for key in ("csrf", "token", "mode", "version"))


def handle(handler, data_root, authorized):
    try:
        cfg = handler.request_configuration()
    except account_registry.RegistryError:
        return handler.respond(503, {"error": "account context unavailable"})
    if not authorized(handler.headers, cfg) or not handler.central_origin(cfg, write=True):
        return handler.respond(403, {"error": "access denied"})
    if handler.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        return handler.respond(415, {"error": "invalid content type"})
    if handler.headers.get("Transfer-Encoding") or len(handler.headers.get_all("Content-Length", [])) != 1:
        return handler.respond(400, {"error": "invalid length"})
    try:
        size = int(handler.headers["Content-Length"])
    except ValueError:
        return handler.respond(400, {"error": "invalid length"})
    if not 0 < size <= MAX_BODY:
        return handler.respond(413, {"error": "size not allowed"})
    fields = form(handler.rfile.read(size))
    business = handler.request_business()
    if fields is None or not panel_login.admin_csrf_valid(
            handler.headers.get("Cookie", ""), cfg.get("panel_password"),
            action(business), fields[0]):
        return handler.respond(403, {"error": "invalid form"})
    try:
        save(data_root, business, cfg.get("instagram_account_id"), fields[1],
             mode=fields[2], version=fields[3])
        result = "saved"
    except (ValueError, oauth_meta.OAuthError, OSError):
        result = "invalid"
    handler.send_response(303)
    handler.send_header("Location", account_management.prefix(business)
                        + "/panel?view=settings&insights_result=" + result)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Content-Length", "0")
    handler.end_headers()
