"""Owner ceremony through the administrative Home Assistant Ingress."""
import html
import json
import os
import re
import secrets
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from owner_recovery import OwnerRecovery, RecoveryError
from owner_identity import prepare
from owner_pilot_gate import OwnerPilotGate
from owner_admin_preflight import OwnerAdminPreflight
from provision import check
from runtime import Client, Failure
from external_intake import render as render_external, SCRIPT as EXTERNAL_SCRIPT
from central_identity import register_central_client_certificate, render_central_identity_panel
from external_profiles import ExternalProfiles
from direct_risk_gate import DirectRiskGate

ROOT = Path("/data/openbao")
MESSAGES = {
    "NOT_PREPARED": "Prepare o arquivo de recuperação.",
    "DOWNLOAD_PENDING": "Confirme o recebimento selecionando o arquivo que salvou. Se o download foi interrompido, gere outro arquivo.",
    "RECOVERY_PREPARED": "O material de recuperação está preparado. O cofre ainda não foi inicializado.",
    "INIT_PREPARED": "A preparação foi gravada antes do envio. O pedido pode ser retomado com o mesmo arquivo.",
    "OPERATION_IN_PROGRESS": "Uma operação do cofre está em andamento. Consulte o estado atualizado após a resposta.",
    "INIT_UNCONFIRMED": "Inicialização não confirmada. Preserve o arquivo e o armazenamento e siga o procedimento de diagnóstico.",
    "INIT_INTERRUPTED": "A resposta de inicialização foi interrompida. Consulte o estado atualizado antes de agir.",
    "INITIALIZED_SEALED": "Selecione o arquivo de recuperação original (.asc) e clique em Desbloquear cofre.",
    "INITIALIZED_UNSEALED": "Nenhuma ação necessária para o cofre.",
    "BOOTSTRAP_PARTIAL": "O cofre está aberto, mas a configuração de algumas integrações não terminou.",
    "BOOTSTRAP_COMPLETE": "Nenhuma ação necessária para o cofre.",
    "PILOT_AUTHORIZED": "Nenhuma ação necessária para o cofre.",
    "RECOVERY_REQUIRED": "Cofre inicializado sem envelope de custódia acessível. Preserve os dados e o arquivo original.",
    "CUSTODY_UNAVAILABLE": "O envelope de custódia não pôde ser validado com este arquivo. Preserve os dados e siga o procedimento de recuperação.",
    "DOWNLOAD_NOT_AVAILABLE": "A geração de arquivo está indisponível neste estado.",
    "DOWNLOAD_NOT_CONFIRMED": "Confirme o arquivo recebido antes de continuar.",
    "RECOVERY_FILE_INVALID": "O arquivo selecionado não é válido. Selecione o arquivo de recuperação original (.asc).",
    "RECOVERY_IDENTITY_MISMATCH": "Esse arquivo é de outro cofre. Selecione o arquivo original deste cofre.",
    "STORAGE_UNAVAILABLE": "Não foi possível consultar o armazenamento do cofre.",
    "RAFT_LEADER_UNAVAILABLE": "O OpenBao ainda não está pronto para responder. Aguarde alguns segundos e atualize o estado.",
    "UNSEAL_INCOMPLETE": "Não foi possível confirmar o desbloqueio. Atualize o estado antes de tentar novamente.",
    "UNSEAL_NOT_AVAILABLE": "Desbloqueio indisponível neste estado. Preserve o arquivo e consulte a recuperação.",
    "UNSEALED_ONLY": "Desbloqueio confirmado.",
    "LOCAL_AUTO_UNSEAL_MIGRATED": "Migração concluída. O cofre agora está configurado para abrir sozinho.",
    "BOOTSTRAP_IDENTITY_MISMATCH": "As identidades de serviço divergiram. Preserve os recibos e siga o procedimento de recuperação.",
    "ROOT_RETIRED_WITHOUT_RECEIPT": "O token inicial foi recusado e falta o recibo de configuração. É necessária reconciliação administrativa.",
    "BOOTSTRAP_ROOT_ACTIVE": "A revogação do token inicial está pendente. Consulte o estado e retome a configuração.",
    "MEMORY_PREFLIGHT_BLOCKED": "Esta operação está indisponível porque a verificação de memória não passou. Atualize o estado antes de tentar de novo.",
    "APPROVAL_PENDING": "Configuração inicial concluída. Atualize o estado do cofre.",
    "OWNER_ADMIN_PENDING": "Para habilitar o cadastro na Central de Credenciais, prepare a administração usando o arquivo de recuperação original.",
    "OWNER_ADMIN_PREFLIGHT_BLOCKED": "A preparação da administração manual está temporariamente indisponível porque não foi possível validar uma amostra recente do monitor de memória.",
    "OWNER_ADMIN_SWAP_WARNING": "O sistema está usando swap. Isso não impede o cadastro manual pelo proprietário.",
    "OPERATION_UNCONFIRMED": "A operação foi interrompida. Consulte o estado antes de continuar.",
    "EXTERNAL_GENERATION_UNCONFIRMED": "A geração da autoridade externa não foi confirmada. Siga a reconciliação antes de tentar novamente.",
    "EXTERNAL_AUTHORITY_UNCONFIRMED": "A autoridade temporária precisa de reconciliação. O consumo de credenciais permanece desabilitado.",
}


PHASE_VIEW = {
    "NOT_PREPARED": ("Cofre ainda não configurado", "info"),
    "DOWNLOAD_PENDING": ("Confirme o arquivo salvo", "info"),
    "RECOVERY_PREPARED": ("Cofre pronto para inicializar", "info"),
    "INIT_PREPARED": ("Inicialização pendente", "warning"),
    "INIT_UNCONFIRMED": ("Inicialização não confirmada", "warning"),
    "INIT_INTERRUPTED": ("Inicialização interrompida", "warning"),
    "INITIALIZED_SEALED": ("Cofre bloqueado", "warning"),
    "OPERATION_IN_PROGRESS": ("Operação em andamento", "info"),
    "RECOVERY_REQUIRED": ("Cofre precisa de recuperação", "warning"),
    "INITIALIZED_UNSEALED": ("Cofre desbloqueado", "ready"),
    "BOOTSTRAP_PARTIAL": ("Cofre desbloqueado", "ready"),
    "BOOTSTRAP_COMPLETE": ("Cofre desbloqueado", "ready"),
    "PILOT_AUTHORIZED": ("Cofre desbloqueado", "ready"),
}
UNSEAL_RESULTS = {code: MESSAGES[code] for code in (
    "UNSEALED_ONLY", "LOCAL_AUTO_UNSEAL_MIGRATED", "RECOVERY_FILE_INVALID", "RECOVERY_IDENTITY_MISMATCH", "CUSTODY_UNAVAILABLE",
    "STORAGE_UNAVAILABLE", "RAFT_LEADER_UNAVAILABLE", "UNSEAL_INCOMPLETE", "UNSEAL_NOT_AVAILABLE",
    "RECOVERY_REQUIRED", "INIT_UNCONFIRMED", "OPERATION_UNCONFIRMED",
)}
UNSEAL_RESULTS.update({
    "REFUSED": "Solicitação recusada. Abra o painel pelo Home Assistant com HTTPS e atualize o estado.",
    "CONNECTION_INTERRUPTED": "Conexão interrompida. Atualize o estado antes de repetir.",
})
STATUS_ICON = ('<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
               'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" focusable="false">'
               '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/></svg>')

OWNER_STYLE = """
:root{color-scheme:light dark;--bg:#f4f6fa;--surface:#fff;--text:#172338;--muted:#475975;
--border:#cbd5e1;--accent:#1d4ed8;--button:#1d4ed8;--soft:#eef4ff;--ready:#07634b;--ready-bg:#eaf8f1;
--warn:#85470e;--warn-bg:#fff4de;--radius:16px;--shadow:0 8px 28px #192a4510}
@media(prefers-color-scheme:dark){:root{--bg:#111827;--surface:#182338;--text:#edf2fb;--muted:#b7c6dd;
--border:#4b5c75;--accent:#adc6ff;--button:#2455cb;--soft:#23365a;--ready:#91e6c1;--ready-bg:#143c34;
--warn:#ffd29a;--warn-bg:#49311c;--shadow:none}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:1rem/1.5 system-ui,sans-serif}
.shell{max-width:66rem;margin:auto;padding:clamp(1rem,4vw,2.75rem)}
.mast{display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:1rem;margin-bottom:1.25rem}
h1,h2,h3,p{margin:0}h1{font-size:clamp(1.6rem,4vw,2.15rem);line-height:1.18;letter-spacing:-.035em}
h2{font-size:1.25rem;line-height:1.28}h3{font-size:1rem;line-height:1.35}
.eyebrow{font-size:.73rem;font-weight:750;letter-spacing:.1em;color:var(--muted);margin-bottom:.35rem}
.subtitle{color:var(--muted);margin-top:.4rem}
a{color:var(--accent);text-underline-offset:.22em}
a:focus-visible,button:focus-visible,input:focus-visible,textarea:focus-visible,summary:focus-visible{
outline:3px solid var(--accent);outline-offset:3px}
.refresh,.nav a{display:inline-flex;align-items:center;min-height:44px;text-decoration:none;font-weight:650}
.refresh{border:1px solid var(--border);background:var(--surface);border-radius:10px;padding:.5rem .85rem}
.nav{position:sticky;top:0;z-index:2;display:flex;gap:.25rem;flex-wrap:wrap;background:var(--surface);
border:1px solid var(--border);border-radius:12px;padding:.3rem;margin-bottom:1rem}
.nav a{padding:.45rem .75rem;border-radius:8px;color:var(--muted);font-size:.91rem}
.nav a:hover,.nav a[aria-current=location],.nav a.active{color:var(--accent);background:var(--soft)}
.pane{display:none;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
box-shadow:var(--shadow);padding:clamp(.9rem,4vw,1.55rem);overflow-wrap:anywhere;scroll-margin-top:8rem}
#cofre,.pane:target{display:grid;gap:1rem}
main:has(.pane:target) #cofre:not(:target){display:none}
.vault-status{display:flex;align-items:flex-start;gap:.9rem;border-radius:12px;padding:1rem;background:var(--soft)}
.vault-status p:last-child{margin-top:.4rem}
.vault-status.ready{background:var(--ready-bg)} .vault-status.ready .status-mark{color:var(--ready)}
.vault-status.warning{background:var(--warn-bg)} .vault-status.warning .status-mark{color:var(--warn)}
.status-mark{display:grid;flex:0 0 44px;height:44px;place-items:center;border:1px solid currentColor;border-radius:11px;color:var(--accent)}
.notice{background:var(--soft);color:var(--text);border-radius:10px;padding:.75rem 1rem}
.notice:empty{display:none} main>.notice{margin-bottom:1rem}
[hidden]{display:none!important}
.https-notice{display:grid;justify-items:start;gap:.75rem;padding:clamp(1.2rem,4vw,2rem);border:1px solid var(--border);border-radius:14px;background:var(--surface)}
.https-notice h2,.https-notice p{margin:0}
.https-notice .https-link{display:inline-flex;align-items:center;min-height:44px;padding:.6rem 1rem;border-radius:8px;background:#234fec;color:white;font-weight:700;text-decoration:none}
.https-notice .https-link:focus-visible{outline:3px solid currentColor;outline-offset:-5px}
.checked{color:var(--muted);font-size:.82rem;margin-top:.6rem}
.file-step,form,.central-identity{display:grid;gap:.8rem;min-width:0}
label{display:grid;gap:.35rem;font-weight:600}
input:not([type=hidden]),textarea{display:block;min-width:0;max-width:100%;width:100%;min-height:44px;
border-radius:8px;padding:.55rem .65rem;border:1px solid var(--border);background:var(--surface);color:var(--text);font:inherit}
textarea{resize:vertical} input[type=file]::file-selector-button{margin-right:.55rem}
button{justify-self:start;min-height:44px;font:inherit;font-weight:650;border:1px solid transparent;border-radius:9px;
padding:.5rem .9rem;background:var(--button);color:#fff;cursor:pointer}
button:hover:not(:disabled){filter:brightness(.9)} button:disabled{opacity:.63;cursor:not-allowed}
details{border:1px solid var(--border);border-radius:11px;padding:0 .85rem}
details[open]{padding-bottom:.85rem}
details>*+*{margin-top:.6rem}
summary{font-weight:650;cursor:pointer;padding:.7rem 0;color:var(--accent);min-height:44px}
.status-row{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.7rem;border:1px solid var(--border);
border-radius:11px;padding:.75rem .9rem}.status-row small{color:var(--muted);display:block}
.status-row button{background:var(--surface);color:var(--accent);border-color:var(--border)}
#kanban-inventory-binding h3,#kanban-inventory-binding p,#kanban-inventory-binding button{grid-column:1/-1}
@media(min-width:42rem){#kanban-inventory-binding{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""

NAV_SCRIPT = """
if(typeof window.addEventListener==="function"){
  const links=[...document.querySelectorAll(".nav a")];
  const refresh=document.getElementById("state-refresh");
  const refreshBase=refresh?.getAttribute("href");
  const sync=()=>{
    const hash=links.find(link=>link.hash===location.hash)?.hash||"#cofre";
    for(const link of links){
      if(link.hash===hash)link.setAttribute("aria-current","location");
      else link.removeAttribute("aria-current");
    }
    if(refreshBase)refresh.setAttribute("href",refreshBase+hash);
  };
  refresh?.addEventListener("click",event=>{
    if(event.button===0&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey){
      event.preventDefault();
      const next=new URL(refresh.href);
      if(next.hash!==location.hash)history.replaceState(null,"",next.href);
      window.location.reload();
    }
  });
  const checked=document.querySelector(".checked-at");
  if(checked) checked.textContent=new Intl.DateTimeFormat("pt-BR",{hour:"2-digit",minute:"2-digit",timeZoneName:"short"}).format(new Date(checked.dateTime));
  const setup=document.querySelector(".vault-configuration");
  if(setup){
    const setupKey="openbao:configuration-open";
    try{ setup.open=sessionStorage.getItem(setupKey)==="true"; }catch{}
    setup.addEventListener("toggle",()=>{try{sessionStorage.setItem(setupKey,String(setup.open));}catch{}});
  }
  window.addEventListener("hashchange",sync);
  sync();
}
"""


PROFILE_FORM = '''<form id="external-registration" autocomplete="off">
<h2>Preparar perfil de credencial técnica</h2>
<label>Serviço <input name="service" maxlength="80" required></label>
<label>Consumidor <input name="consumer" maxlength="80" required></label>
<label>Identificador da credencial <input name="credential" maxlength="80" required></label>
<label>Nome de exibição <input name="label" maxlength="120" required></label>
<label>Finalidade <input name="purpose" maxlength="120" required></label>
<label>Audiência <input name="audience" maxlength="80" required></label>
<label>Escopos separados por vírgula <input name="scope" maxlength="648" required></label>
<label>SHA-256 do certificado público do consumidor <input name="fingerprint" pattern="[a-f0-9]{64}" required></label>
<label>Validade informada pelo emissor ou pelo proprietário <input name="expiry" type="datetime-local" required></label>
<button type="submit" disabled>Preparar perfil</button>
</form>'''

KANBAN_BINDING_FORM = '''<form id="kanban-inventory-binding" autocomplete="off">
<h3>Vincular credenciais já salvas</h3>
<p>Preencha os dois IDs da Central de Credenciais, as validades e a impressão digital do certificado público do Kanban. Não cole os tokens. A autorização de leitura é uma etapa separada.</p>
<label>ID do token de leitura de repositórios <input name="repository_read" pattern="[a-f0-9]{32}" required></label>
<label>Validade do token de leitura de repositórios <input name="repository_expiry" type="datetime-local" required></label>
<label>ID do token de GitHub Projects <input name="projects" pattern="[a-f0-9]{32}" required></label>
<label>Validade do token de GitHub Projects <input name="projects_expiry" type="datetime-local" required></label>
<label>SHA-256 do certificado público do Kanban <input name="fingerprint" pattern="[a-f0-9]{64}" required></label>
<button type="submit" disabled>Preparar vínculo sem autorizar</button>
</form>'''

def render_kanban_bindings(profiles):
    rows = ['<h2>Autorizações de leitura do Kanban</h2>']
    for row in profiles.list(kanban_only=True):
        if row["state"] not in ("stored", "authorized", "suspended", "expired"):
            continue
        profile = html.escape(row["id"], quote=True)
        label = html.escape(row["label"])
        label_state = {"stored":"Aguarda autorização", "authorized":"Leitura autorizada",
                       "suspended":"Suspenso", "expired":"Expirado"}[row["state"]]
        rows.append(f'<div class="status-row"><div><strong>{label}</strong><small>{label_state}</small></div>')
        action = {"stored":("authorize","Autorizar leitura"), "authorized":("suspend","Suspender leitura")}.get(row["state"])
        if action:
            value, button = action
            rows.append(f'<button type="button" data-kanban-action="{value}" data-profile="{profile}" disabled>{button}</button>')
        rows.append("</div>")
    if len(rows) == 1:
        rows.append("<p>Nenhuma autorização de leitura disponível. Use o vínculo abaixo para preparar uma.</p>")
    return "".join(rows)


CENTRAL_IDENTITY_SCRIPT = '''
if(window.isSecureContext && location.protocol==="https:"){
 const centralForm=document.getElementById("central-identity-form");
 if(centralForm && csrf){
  const button=centralForm.querySelector("button");
  button.disabled=false;
  centralForm.addEventListener("submit",async event=>{
   event.preventDefault();
   const certificate=String(new FormData(centralForm).get("certificate")||"");
   button.disabled=true;
   try{
    const response=await fetch(base+"/central-identity",{method:"POST",credentials:"same-origin",
     redirect:"error",cache:"no-store",headers:{"Content-Type":"application/json","X-Owner-CSRF":csrf},
     body:JSON.stringify({certificate})});
    const message=await response.text();
    if(response.ok){
     out.textContent=message;
     window.location.reload();
     return;
    }
    out.textContent=message||"O certificado não foi aceito. Confira a mensagem e o estado antes de tentar novamente.";
   }catch{
    out.textContent="A resposta foi interrompida. Atualize o estado antes de repetir; a identidade pode já ter sido salva.";
   }finally{button.disabled=false;}
  });
 }
 const copyServer=document.getElementById("copy-openbao-server-cert");
 if(copyServer)copyServer.addEventListener("click",async()=>{
  const field=document.getElementById("openbao-server-certificate");
  try{await navigator.clipboard.writeText(field.value);out.textContent="Certificado público do OpenBao copiado.";}
  catch{field.focus();field.select();out.textContent="Selecione e copie o certificado público do OpenBao.";}
 });
}
'''

PROFILE_SCRIPT = '''
if (window.isSecureContext && location.protocol === "https:" && csrf) {
 const registration = document.getElementById("external-registration");
 const submitProfile = async (payload) => {
   for (const button of document.querySelectorAll("button")) button.disabled = true;
   try {
     const response = await fetch(base + "/external-admin", {method:"POST",credentials:"same-origin",
       redirect:"error",cache:"no-store",headers:{"Content-Type":"application/json","X-Owner-CSRF":csrf},
       body:JSON.stringify(payload)});
     out.textContent = response.ok ? "Operação confirmada. Consulte o estado atualizado." :
       "Operação não confirmada. Consulte o estado antes de repetir.";
     if (response.ok && ["prepare_kanban_inventory_pair", "kanban_inventory_authorization"].includes(payload.operation)) {
       window.location.reload();
     }
   } catch { out.textContent = "Conexão interrompida. Consulte o estado atualizado."; }
 };
 if (registration) {
   registration.querySelector("button").disabled = false;
   registration.addEventListener("submit", event => {
     event.preventDefault();
     const contract = Object.fromEntries(new FormData(registration));
     contract.expires_at = Math.floor(Date.parse(contract.expiry) / 1000);
     delete contract.expiry;
     contract.scope = contract.scope.split(",").map(value => value.trim()).sort();
     submitProfile({operation:"register",contract});
   });
 }
 const binding = document.getElementById("kanban-inventory-binding");
 if (binding) {
   binding.querySelector("button").disabled = false;
   binding.addEventListener("submit", event => {
     event.preventDefault();
     const fields = new FormData(binding);
     const slot = (name, expiry) => ({profile:String(fields.get(name)),
       expires_at:Math.floor(Date.parse(String(fields.get(expiry))) / 1000)});
     submitProfile({operation:"prepare_kanban_inventory_pair",binding:{
       fingerprint:String(fields.get("fingerprint")),
       repository_read:slot("repository_read","repository_expiry"),
       projects:slot("projects","projects_expiry")
     }});
   });
 }
 for (const button of document.querySelectorAll("[data-kanban-action]")) {
   button.disabled = false;
   button.addEventListener("click", () => submitProfile({operation:"kanban_inventory_authorization",
     action:button.dataset.kanbanAction,profile:button.dataset.profile}));
 }
 for (const button of document.querySelectorAll("[data-external-action]")) {
   button.disabled = false;
   button.addEventListener("click", () => submitProfile({operation:button.dataset.externalAction,profile:button.dataset.profile}));
 }
}
'''


def https_panel_url(value):
    # Only an explicit deployment option may supply the destination; never
    # derive it from Host, forwarding headers, Ingress tokens or query strings.
    if not isinstance(value, str) or not re.fullmatch(
        r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/app/[A-Za-z0-9_-]+", value
    ):
        return ""
    try:
        parsed = urlsplit(value)
        if not parsed.hostname or parsed.port == 0:
            return ""
    except ValueError:
        return ""
    return value


def make_server(recovery, configured, peer="172.30.32.2", gate=None, *, bind=("0.0.0.0", 8099),
                intake=None, profile_admin=None, ceremony=None, credential_admin_directory=None, vault_only=False, owner_https_url=""):
    nonces = {}
    lock = threading.Lock()
    external = profile_admin if profile_admin is not None else intake
    secure_panel = https_panel_url(owner_https_url)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, status, data, kind="text/plain; charset=utf-8", extra=None):
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def route(self):
            check(self.client_address[0] == peer)
            base = self.headers.get("X-Ingress-Path", "").rstrip("/")
            check(re.fullmatch(r"/api/hassio_ingress/[A-Za-z0-9._~=-]{1,512}", base))
            url = urlsplit(self.path)
            check(not url.query and not url.fragment)
            path = url.path[len(base):] if url.path.startswith(base + "/") else url.path
            routes = ("/", "/generate", "/regenerate", "/confirm", "/activate", "/unseal", "/authorize", "/external-intake", "/external-admin", "/central-identity")
            check(path in routes or (path == "/prepare-external-administration" and ceremony is not None
                                     and not ceremony.profiles.ready()))
            return base, path

        def principal(self):
            headers = self.headers.get_all("X-Remote-User-Id", [])
            return headers[0] if len(headers) == 1 and re.fullmatch(r"[a-f0-9]{32}", headers[0]) else None

        def protected_external_post(self):
            origins = self.headers.get_all("Origin", [])
            hosts = self.headers.get_all("Host", [])
            check(len(origins) == len(hosts) == 1)
            origin = urlsplit(origins[0])
            check(origin.scheme == "https" and origin.netloc == hosts[0] and origin.hostname and
                  not (origin.path or origin.query or origin.fragment or origin.username or origin.password))
            principal = self.principal()
            check(principal is not None)
            return principal

        def csrf(self, base):
            now = time.monotonic()
            for key, value in list(nonces.items()):
                if value[1] <= now:
                    nonces.pop(key)
            if len(nonces) >= 32:
                nonces.pop(next(iter(nonces)))
            token = secrets.token_urlsafe(32)
            nonces[token] = (base, now + 600)
            return token

        def accept(self, base, token):
            value = nonces.pop(token, None)
            check(value and value[0] == base and value[1] > time.monotonic())

        def report(self, status, code):
            print("OWNER_RECOVERY_SETUP=" + code, flush=True)
            self.reply(status, MESSAGES[code].encode(), extra={"X-Owner-State": code})

        def do_GET(self):
            try:
                base, path = self.route()
                check(path == "/")
            except ValueError:
                return self.reply(403, b"Painel indisponivel.")
            memory_ok = True
            csrf = ""
            seal_migration = auto_unseal = False
            principal = self.principal()
            # The product panel remains vault-first even on a new or repaired
            # installation. Vault setup stays available below, not as legacy
            # consumer tabs. The off switch is retained for technical recovery.
            cofre_only = bool(vault_only)
            admin_setup_candidate = ceremony is not None and principal is not None and not ceremony.profiles.ready()
            admin_setup_pending = False
            admin_preflight = None
            admin_preflight_ok = False
            if lock.acquire(blocking=False):
                try:
                    try:
                        state = recovery.state()
                        phase = state["phase"]
                        seal_migration = state.get("seal_migration") is True
                        auto_unseal = state.get("auto_unseal") is True
                        if state["initialized"] and not state["sealed"]:
                            recovery.readiness(active=True)
                    except (OSError, ValueError, Failure) as exc:
                        phase = str(exc) if isinstance(exc, RecoveryError) else "STORAGE_UNAVAILABLE"
                    if admin_setup_candidate:
                        try:
                            # This proportional preflight accepts a recorded swap warning
                            # for manual owner intake; it does not authorize pilot #21.
                            candidate = ceremony.preflight()
                            if isinstance(candidate, dict) and candidate.get("state") in ("NO_SWAP_OBSERVED", "SWAP_DETECTED"):
                                admin_preflight = candidate
                                admin_preflight_ok = True
                                admin_setup_pending = True
                        except (OSError, ValueError, Failure):
                            admin_preflight_ok = False
                    # The synthetic consumer pilot has its own strict risk gate.
                    # While a valid owner-only setup is pending, do not let that
                    # separate gate hide or mutate this ceremony.
                    if (phase == "BOOTSTRAP_COMPLETE" and gate is not None and
                            not admin_setup_pending and gate.allowed()):
                        phase = "PILOT_AUTHORIZED"
                    if not admin_setup_pending and gate is not None:
                        try:
                            gate.preflight()
                        except RecoveryError:
                            memory_ok = False
                    csrf = self.csrf(base)
                finally:
                    lock.release()
            else:
                phase = "OPERATION_IN_PROGRESS"
            nonce = secrets.token_urlsafe(24)
            b = html.escape(base, quote=True)
            vault, kanban, central, advanced = [], [], [], []
            if not configured:
                vault.append("<p>O serviço ainda está sendo configurado. Aguarde e atualize o estado.</p>")
            action = None
            download = None
            if configured:
                if phase == "NOT_PREPARED":
                    download = ("generate", "Gerar arquivo de recuperação")
                elif phase == "DOWNLOAD_PENDING":
                    download = ("regenerate", "Gerar outro arquivo")
                    action = ("confirm", "Confirmar arquivo salvo")
                elif phase in ("RECOVERY_PREPARED", "INIT_PREPARED") and memory_ok:
                    action = ("activate", "Inicializar cofre")
                elif phase in ("RECOVERY_PREPARED", "INIT_PREPARED"):
                    vault.append("<p>" + MESSAGES["MEMORY_PREFLIGHT_BLOCKED"] + "</p>")
                elif phase == "INITIALIZED_SEALED":
                    if seal_migration:
                        vault.append("<p>Use o arquivo original uma última vez para ativar o desbloqueio automático.</p>")
                    action = ("unseal", "Ativar desbloqueio automático" if seal_migration else "Desbloquear cofre")
                if auto_unseal:
                    vault.append("<p>Desbloqueio automático ativo. O cofre abre sozinho ao iniciar.</p>")
            if download:
                route, label = download
                vault.append(f'<form id="download" method="post" action="{b}/{route}">'
                             f'<input type="hidden" name="csrf" value="{csrf}">'
                             f'<button disabled>{label}</button></form>')
            if admin_setup_candidate and phase in ("BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED"):
                if admin_preflight_ok:
                    central.append("<h3>Preparar a conexão com a Central</h3><p>" + MESSAGES["OWNER_ADMIN_PENDING"] + "</p>")
                    if admin_preflight.get("state") == "SWAP_DETECTED":
                        central.append("<p class='notice'>" + MESSAGES["OWNER_ADMIN_SWAP_WARNING"] + "</p>")
                    action = ("prepare-external-administration", "Habilitar cadastro na Central")
                else:
                    central.append("<p>" + MESSAGES["OWNER_ADMIN_PREFLIGHT_BLOCKED"] + "</p>")
            if action:
                route, label = action
                destination = central if route == "prepare-external-administration" else vault
                destination.append('<div class="file-step">'
                                   '<label for="key">Arquivo de recuperação (.asc)</label>'
                                   '<input id="key" type="file" accept=".asc">'
                                   f'<button id="submit" data-action="{route}" disabled>{label}</button></div>')
            owner = profile_admin is not None and profile_admin.owns(principal)
            identity_phase = phase in ("INITIALIZED_SEALED", "INITIALIZED_UNSEALED",
                                       "BOOTSTRAP_PARTIAL", "BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED")
            show_central_identity = bool(configured and csrf and owner and identity_phase
                                         and credential_admin_directory is not None)
            active = configured and csrf and memory_ok and phase in ("BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED")
            show_external = not cofre_only and external is not None and active and (profile_admin is None or owner)
            show_kanban_binding = bool(not cofre_only and configured and csrf and owner and
                                       phase in ("BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED") and
                                       getattr(profile_admin, "kanban_preflight", None) is not None)
            if show_external:
                try:
                    advanced.append(render_external(external, base, csrf, administrative=owner))
                    if owner:
                        advanced.append('<details><summary>Preparar perfil técnico</summary>' + PROFILE_FORM + '</details>')
                        if not show_kanban_binding:
                            kanban.append('<details><summary>Preparar vínculo de leitura</summary>' + KANBAN_BINDING_FORM + '</details>')
                except (OSError, ValueError):
                    advanced.append("<p>Credenciais externas indisponíveis. Atualize o estado antes de tentar novamente.</p>")
            elif not cofre_only and configured and csrf and phase in ("BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED") and not memory_ok and (owner or profile_admin is None) and external is not None:
                advanced.append("<p>As credenciais externas estão indisponíveis: a verificação de memória não passou. Isso não bloqueia o cofre.</p>")
            if show_kanban_binding:
                try:
                    sample = profile_admin.kanban_memory_preflight()
                    kanban.append(render_kanban_bindings(profile_admin))
                    if sample.get("state") == "SWAP_DETECTED":
                        kanban.append("<details><summary>Ver aviso de memória</summary>"
                                      "<p>O sistema está usando swap. A leitura do Kanban em modo pessoal continua disponível, "
                                      "mas credenciais em memória ainda podem ir para o disco.</p></details>")
                    kanban.append('<details><summary>Preparar vínculo de leitura</summary>' + KANBAN_BINDING_FORM + '</details>')
                except (OSError, ValueError, Failure):
                    kanban.append("<p>Não foi possível consultar as autorizações do Kanban. Atualize o estado antes de tentar novamente.</p>")
            if show_central_identity:
                try:
                    central.append(render_central_identity_panel(credential_admin_directory))
                except (OSError, ValueError):
                    central.append("<p>O certificado público do OpenBao não está disponível. Atualize o estado antes de continuar.</p>")
            elif (configured and csrf and profile_admin is not None and credential_admin_directory is not None
                  and identity_phase):
                central.append("<p>Use a conta do Home Assistant que configurou o cofre para gerenciar esta conexão.</p>")
            if not cofre_only and owner and not kanban:
                kanban.append("<p>O vínculo do Kanban não está disponível neste estado. Consulte a aba Cofre antes de continuar.</p>")
            script = """
                const out=document.getElementById("result");
                const form=document.getElementById("download");
                const button=document.getElementById("submit");
                const base=__OWNER_BASE_JSON__;
                const csrf=__OWNER_CSRF_JSON__;
                const known=__OWNER_RESULT_MESSAGES__;
                const resultKey="openbao:ultimo-desbloqueio:v1";
                try {
                  const last=JSON.parse(sessionStorage.getItem(resultKey));
                  if(last && Object.hasOwn(known,last.code) && Date.now()-last.at>=0 && Date.now()-last.at<600000){
                    const box=document.getElementById("last-unseal");
                    if(box) box.textContent="Última tentativa de desbloqueio: "+known[last.code];
                  }
                } catch {}
                if(window.isSecureContext && location.protocol==="https:"){
                  const secureContent=document.getElementById("secure-panel");
                  const secureNotice=document.getElementById("https-notice");
                  const refresh=document.getElementById("state-refresh");
                  if(secureContent) secureContent.hidden=false;
                  if(secureNotice) secureNotice.hidden=true;
                  if(refresh) refresh.hidden=false;
                  if(form) form.querySelector("button").disabled=false;
                  if(button){
                    button.disabled=false;
                    button.onclick=async()=>{
                      const file=document.getElementById("key").files[0];
                      if(!file || file.size>65536){out.textContent="Selecione o arquivo salvo (até 64 KiB).";return}
                      button.disabled=true;
                      out.textContent="Processando o arquivo. Aguarde…";
                      if(form) form.querySelector("button").disabled=true;
                      try{
                        const response=await fetch(base+"/"+button.dataset.action,{
                          method:"POST",credentials:"same-origin",body:file,
                          headers:{"Content-Type":"application/octet-stream","X-Owner-CSRF":csrf}});
                        out.textContent=await response.text();
                        if(button.dataset.action==="unseal"){
                          const code=response.headers?.get("X-Owner-State")||(response.status===403?"REFUSED":"OPERATION_UNCONFIRMED");
                          try {
                            if(Object.hasOwn(known,code)) sessionStorage.setItem(resultKey,JSON.stringify({code,at:Date.now()}));
                            if(response.ok && ["UNSEALED_ONLY","LOCAL_AUTO_UNSEAL_MIGRATED"].includes(code)){
                              document.getElementById("key").value="";
                              window.location.reload();
                            }
                          } catch {
                            if(response.ok && ["UNSEALED_ONLY","LOCAL_AUTO_UNSEAL_MIGRATED"].includes(code)) out.textContent+=" Atualize o estado para ver a confirmação no painel.";
                          }
                        }
                      }catch{
                        out.textContent="Conexão interrompida. Atualize o estado antes de repetir.";
                        if(button.dataset.action==="unseal"){
                          try { sessionStorage.setItem(resultKey,JSON.stringify({code:"CONNECTION_INTERRUPTED",at:Date.now()})); } catch {}
                        }
                      }
                    };
                  }
                }
            """.replace("__OWNER_BASE_JSON__", json.dumps(base)).replace("__OWNER_CSRF_JSON__", json.dumps(csrf)).replace(
                "__OWNER_RESULT_MESSAGES__", json.dumps(UNSEAL_RESULTS))
            script += NAV_SCRIPT
            if show_external:
                script += EXTERNAL_SCRIPT
                if owner:
                    script += PROFILE_SCRIPT
            elif show_kanban_binding:
                script += PROFILE_SCRIPT
            if show_central_identity:
                script += CENTRAL_IDENTITY_SCRIPT
            label, tone = PHASE_VIEW.get(phase, ("Cofre indisponível", "warning"))
            display_message = MESSAGES.get(phase, MESSAGES["STORAGE_UNAVAILABLE"])
            now = datetime.now(timezone.utc)
            checked = (f'<p class="checked">Consultado às <time class="checked-at" datetime="{now.isoformat()}">'
                       f'{now:%H:%M} UTC</time></p>' if phase != "OPERATION_IN_PROGRESS" else "")
            status = (f'<div class="vault-status {tone}"><div class="status-mark" aria-hidden="true">{STATUS_ICON}</div>'
                      f'<div><p class="eyebrow">ESTADO DO COFRE</p><h2>{label}</h2>'
                      f'<p>{display_message}</p>{checked}</div></div>')
            if cofre_only and central:
                vault.append('<details class="vault-configuration"><summary>Configuração do cofre</summary>'
                             '<p>Use esta área para conectar ou recuperar a Central. Cadastros e acessos dos aplicativos '
                             'são gerenciados na Central de Credenciais.</p>' + "".join(central) + "</details>")
            subtitle = ("Consulte o estado, desbloqueie ou configure o cofre." if cofre_only
                        else "Gerencie o cofre e as conexões dos aplicativos.")
            sections = [("cofre", "Cofre", status + '<p id="last-unseal" class="notice"></p>' + "".join(vault))]
            if kanban and not cofre_only:
                sections.append(("kanban", "Kanban", "".join(kanban)))
            if central and not cofre_only:
                sections.append(("central", "Central de Credenciais", "".join(central)))
            if advanced and not cofre_only:
                sections.append(("avancado", "Avançado", "".join(advanced)))
            nav = "".join(f'<a href="#{key}">{name}</a>' for key, name, _ in sections)
            panes = "".join(f'<section class="pane" id="{key}" tabindex="-1" aria-label="{name}">{content}</section>'
                            for key, name, content in sections)
            secure_link = (
                f'<a class="https-link" href="{html.escape(secure_panel, quote=True)}" '
                'target="_top" rel="noreferrer">Abrir OpenBao por HTTPS</a>'
                if secure_panel else
                '<p>Use o endereço HTTPS configurado no Home Assistant e abra o aplicativo OpenBao.</p>'
            )
            https_notice = (
                '<section id="https-notice" class="https-notice" aria-labelledby="https-title">'
                '<p class="eyebrow">CONEXÃO SEGURA</p>'
                '<h2 id="https-title">Abra o cofre por HTTPS</h2>'
                '<p>Por HTTP, o formulário fica oculto para proteger o arquivo de recuperação. '
                'Abra o endereço seguro para continuar.</p>' + secure_link +
                '<noscript><p>O desbloqueio também precisa de JavaScript ativo no navegador.</p></noscript>'
                '</section>'
            )
            data = ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    f'<title>Cofre · OpenBao</title><style>{OWNER_STYLE}</style></head><body>'
                    '<div class="shell"><header class="mast"><div><p class="eyebrow">FÁBRICA DE IDEIAS</p>'
                    f'<h1>Cofre OpenBao</h1><p class="subtitle">{subtitle}</p></div>'
                    f'<a class="refresh" id="state-refresh" href="{b}/" hidden>Atualizar estado</a></header>' + https_notice +
                    '<div id="secure-panel" hidden>' +
                    (f'<nav class="nav" aria-label="Seções do cofre">{nav}</nav>' if len(sections)>1 else "") +
                    f'<main><p id="result" class="notice" role="status"></p>{panes}</main></div></div>'
                    f'<script nonce="{nonce}">{script}</script></body></html>').encode()
            self.reply(200, data, "text/html; charset=utf-8", {
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                f"script-src 'nonce-{nonce}'; connect-src 'self'; form-action 'self'; frame-ancestors 'self'"
            })

        def do_POST(self):
            try:
                base, path = self.route()
                check(configured and path != "/")
                sizes = self.headers.get_all("Content-Length", [])
                check(len(sizes) == 1 and "Transfer-Encoding" not in self.headers)
                size = int(sizes[0])
                check(0 < size <= 65536)
                self.connection.settimeout(15)
                raw = self.rfile.read(size)
                check(len(raw) == size)
            except (OSError, ValueError):
                return self.reply(403, b"Solicitacao recusada.")
            try:
                with lock:
                    if path in ("/generate", "/regenerate"):
                        check(self.headers.get_content_type() == "application/x-www-form-urlencoded")
                        fields = parse_qs(raw.decode("ascii"), strict_parsing=True, max_num_fields=1)
                        check(set(fields) == {"csrf"} and len(fields["csrf"]) == 1)
                        self.accept(base, fields["csrf"][0])
                        result = recovery.generate(replace=path == "/regenerate")
                        return self.reply(200, result, "application/octet-stream", {
                            "Content-Disposition": 'attachment; filename="openbao-recuperacao.asc"'
                        })
                    if path == "/central-identity":
                        check(profile_admin is not None and credential_admin_directory is not None
                              and self.headers.get_content_type() == "application/json")
                        principal = self.protected_external_post()
                        check(profile_admin.owns(principal))
                        self.accept(base, self.headers.get("X-Owner-CSRF", ""))
                        check(recovery.state()["phase"] in ("INITIALIZED_SEALED", "INITIALIZED_UNSEALED",
                                                            "BOOTSTRAP_PARTIAL", "BOOTSTRAP_COMPLETE",
                                                            "PILOT_AUTHORIZED"))
                        payload = json.loads(raw)
                        check(isinstance(payload, dict) and set(payload) == {"certificate"})
                        try:
                            register_central_client_certificate(credential_admin_directory, payload["certificate"])
                        except ValueError as error:
                            if str(error) == "CENTRAL_IDENTITY_ALREADY_REGISTERED":
                                return self.reply(409, b"Ja existe uma identidade cadastrada. O certificado existente foi preservado.")
                            return self.reply(400, b"Certificado recusado. Use o certificado publico gerado pela Central.")
                        except Exception:
                            return self.reply(500, b"Nao foi possivel salvar a identidade. Consulte o estado antes de repetir.")
                        return self.reply(200, b"Identidade da Central cadastrada e validada.")
                    if path in ("/external-intake", "/external-admin"):
                        check(external is not None and self.headers.get_content_type() == "application/json")
                        if profile_admin is not None:
                            check(profile_admin.owns(self.protected_external_post()))
                        self.accept(base, self.headers.get("X-Owner-CSRF", ""))
                        check(recovery.state()["phase"] == "BOOTSTRAP_COMPLETE")
                        recovery.readiness(active=True)
                        payload = json.loads(raw)
                        try:
                            check(isinstance(payload, dict))
                            special = (path == "/external-admin" and profile_admin is not None
                                       and getattr(profile_admin, "kanban_preflight", None) is not None
                                       and payload.get("operation") in ("prepare_kanban_inventory_pair",
                                                                        "kanban_inventory_authorization"))
                            if not special and gate is not None:
                                gate.preflight()
                            if path == "/external-intake":
                                check(set(payload) == {"profile", "value"})
                                external.submit(payload["profile"], payload["value"])
                            elif profile_admin is not None and set(payload) == {"operation", "contract"} and payload["operation"] == "register":
                                profile_admin.register(payload["contract"])
                            elif (profile_admin is not None and set(payload) == {"operation", "binding"}
                                  and payload["operation"] == "prepare_kanban_inventory_pair"):
                                profile_admin.prepare_kanban_inventory_pair(payload["binding"])
                            elif special and set(payload) == {"operation", "action", "profile"} and payload["operation"] == "kanban_inventory_authorization":
                                profile_admin.authorization(payload["profile"], payload["action"], kanban_owner=True)
                            elif profile_admin is not None and set(payload) == {"operation", "profile"}:
                                profile_admin.authorization(payload["profile"], payload["operation"])
                            else:
                                check(False)
                        except Exception:
                            return self.reply(409, b"Operacao nao confirmada. Consulte o estado.")
                        return self.reply(200, b"Operacao confirmada.")
                    if path == "/prepare-external-administration":
                        check(self.headers.get_content_type() == "application/octet-stream")
                        principal = self.protected_external_post()
                        self.accept(base, self.headers.get("X-Owner-CSRF", ""))
                        ceremony.prepare(raw, principal)
                        return self.reply(200, b"Administracao preparada. Consulte o estado atualizado.")
                    if path == "/unseal":
                        check(self.headers.get_content_type() == "application/octet-stream")
                        # The recovery file is the cryptographic owner proof. Keep the
                        # authenticated HA Ingress session, same-origin and CSRF checks,
                        # but do not couple unseal to the separate mTLS namespace owner.
                        self.protected_external_post()
                        self.accept(base, self.headers.get("X-Owner-CSRF", ""))
                        return self.report(200, recovery.unseal_only(raw) or "UNSEALED_ONLY")
                    check(self.headers.get_content_type() == "application/octet-stream")
                    self.accept(base, self.headers.get("X-Owner-CSRF", ""))
                    if path == "/confirm":
                        recovery.confirm(raw)
                        return self.report(200, "RECOVERY_PREPARED")
                    if path == "/authorize":
                        check(gate is not None and recovery.state()["phase"] == "BOOTSTRAP_COMPLETE")
                        recovery.activate(raw)
                        gate.approve_from_owner_panel()
                        return self.report(200, "PILOT_AUTHORIZED")
                    recovery.activate(raw, preflight=gate.preflight if gate is not None else None)
                    return self.report(200, "APPROVAL_PENDING")
            except RecoveryError as exc:
                code = str(exc)
                status = 503 if code in ("STORAGE_UNAVAILABLE", "RAFT_LEADER_UNAVAILABLE", "MEMORY_PREFLIGHT_BLOCKED") else 409
                self.report(status, code)
            except (ValueError, KeyError):
                self.reply(403, "Solicitação recusada. Abra novamente pelo Home Assistant com HTTPS e atualize o estado antes de tentar de novo.".encode())
            except (OSError, Failure, subprocess.SubprocessError):
                self.report(503, "OPERATION_UNCONFIRMED")

    return ThreadingHTTPServer(bind, Handler)


def runtime_panel(maintenance=None):
    peers = json.loads(os.environ.get("OPENBAO_OWNER_PEERS", "{}"))
    admin, owner = prepare(ROOT, peers)
    client = Client(8200, ROOT / "tls")
    recovery = OwnerRecovery(client, owner, admin)
    print("OWNER_RECOVERY_PANEL=READY", flush=True)
    profiles = None
    ceremony = None
    gate = OwnerPilotGate(ROOT, admin)
    directory = ROOT / "external-admin"
    if maintenance is not None:
        directory.mkdir(mode=0o700, exist_ok=True)
    if os.path.lexists(directory):
        try:
            risk = DirectRiskGate(ROOT, directory)
            def can_manage():
                check(risk.allowed())
            kanban_preflight = (OwnerAdminPreflight(ROOT)
                                if os.environ.get("OPENBAO_KANBAN_PERSONAL_READ") == "true" else None)
            profiles = ExternalProfiles(client, directory, gate=can_manage, kanban_preflight=kanban_preflight)
            if maintenance is not None:
                from external_admin_recovery import NamespaceRecovery
                ceremony = NamespaceRecovery(recovery, directory, maintenance, preflight=OwnerAdminPreflight(ROOT))
        except Exception:
            print("EXTERNAL_INTAKE=CONFIGURATION_UNAVAILABLE", flush=True)
    return make_server(recovery, bool(peers), gate=gate, profile_admin=profiles, ceremony=ceremony,
                       credential_admin_directory=admin,
                       vault_only=os.environ.get("OPENBAO_OWNER_VAULT_ONLY") == "true",
                       owner_https_url=os.environ.get("OPENBAO_OWNER_HTTPS_URL", ""))


def main():
    with runtime_panel() as server:
        server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("OWNER_RECOVERY_PANEL=FAIL", flush=True)
        raise SystemExit(1) from None
