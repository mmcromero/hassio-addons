"""Owner ceremony through the administrative Home Assistant Ingress."""
import html
import json
import os
import re
import secrets
import subprocess
import threading
import time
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
    "INITIALIZED_SEALED": "Cofre inicializado e selado. Use o arquivo original para desbloquear sem iniciar o piloto #21.",
    "INITIALIZED_UNSEALED": "Cofre desbloqueado. O bootstrap do piloto #21 não foi iniciado.",
    "BOOTSTRAP_PARTIAL": "Bootstrap do piloto #21 incompleto. A retomada permanece separada do desbloqueio.",
    "BOOTSTRAP_COMPLETE": "Configuração inicial concluída. O piloto aguarda autorização.",
    "PILOT_AUTHORIZED": "Piloto #21 autorizado. Emissão do lease e conexão do Kanban são verificações separadas.",
    "RECOVERY_REQUIRED": "Cofre inicializado sem envelope de custódia acessível. Preserve os dados e o arquivo original.",
    "CUSTODY_UNAVAILABLE": "O envelope de custódia não pôde ser validado com este arquivo. Preserve os dados e siga o procedimento de recuperação.",
    "DOWNLOAD_NOT_AVAILABLE": "A geração de arquivo está indisponível neste estado.",
    "DOWNLOAD_NOT_CONFIRMED": "Confirme o arquivo recebido antes de continuar.",
    "RECOVERY_FILE_INVALID": "Arquivo de recuperação inválido.",
    "RECOVERY_IDENTITY_MISMATCH": "O arquivo pertence a outra identidade de recuperação.",
    "STORAGE_UNAVAILABLE": "Não foi possível consultar o armazenamento do cofre.",
    "RAFT_LEADER_UNAVAILABLE": "O cofre está sem líder Raft ativo. Aguarde e consulte o estado.",
    "UNSEAL_INCOMPLETE": "O desbloqueio não foi concluído. Consulte o estado do cofre.",
    "UNSEAL_NOT_AVAILABLE": "Desbloqueio indisponível neste estado. Preserve o arquivo e consulte a recuperação.",
    "UNSEALED_ONLY": "Cofre desbloqueado. Nenhum bootstrap ou autorização do piloto #21 foi executado.",
    "BOOTSTRAP_IDENTITY_MISMATCH": "As identidades de serviço divergiram. Preserve os recibos e siga o procedimento de recuperação.",
    "ROOT_RETIRED_WITHOUT_RECEIPT": "O token inicial foi recusado e falta o recibo de configuração. É necessária reconciliação administrativa.",
    "BOOTSTRAP_ROOT_ACTIVE": "A revogação do token inicial está pendente. Consulte o estado e retome a configuração.",
    "MEMORY_PREFLIGHT_BLOCKED": "O piloto de consumidores #21 continua bloqueado pela política estrita de memória. O cadastro manual owner-only usa preflight proporcional: swap detectado gera aviso, mas não bloqueia se o monitor estiver atualizado.",
    "APPROVAL_PENDING": "O cofre está desbloqueado. Revise o estado para autorizar o piloto #21.",
    "OWNER_ADMIN_PENDING": "Configuração inicial concluída. Falta preparar a administração manual de credenciais; isso é independente do piloto #21.",
    "OWNER_ADMIN_PREFLIGHT_BLOCKED": "A preparação da administração manual está temporariamente indisponível porque não foi possível validar uma amostra recente do monitor de memória.",
    "OWNER_ADMIN_SWAP_WARNING": "Aviso: o monitor detectou uso de swap. O cadastro manual pelo proprietário pode prosseguir com esse risco registrado; o piloto #21 mantém seu controle de segurança separado.",
    "OPERATION_UNCONFIRMED": "A operação foi interrompida. Consulte o estado antes de continuar.",
    "EXTERNAL_GENERATION_UNCONFIRMED": "A geração da autoridade externa não foi confirmada. Siga a reconciliação antes de tentar novamente.",
    "EXTERNAL_AUTHORITY_UNCONFIRMED": "A autoridade temporária precisa de reconciliação. O consumo de credenciais permanece desabilitado.",
}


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
<h2>Preparar vínculo dos dois tokens já cadastrados para leitura da Central Kanban</h2>
<p>Use os IDs dos registros no cofre e o SHA-256 do certificado público do consumidor.
Não informe os valores secretos. Preparar não autoriza o consumo.</p>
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
        rows.append(f"<p>{label}: {label_state}</p>")
        action = {"stored":("authorize","Autorizar leitura"), "authorized":("suspend","Suspender leitura")}.get(row["state"])
        if action:
            value, button = action
            rows.append(f'<button type="button" data-kanban-action="{value}" data-profile="{profile}" disabled>{button}</button>')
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


def make_server(recovery, configured, peer="172.30.32.2", gate=None, *, bind=("0.0.0.0", 8099),
                intake=None, profile_admin=None, ceremony=None, credential_admin_directory=None):
    nonces = {}
    lock = threading.Lock()
    external = profile_admin if profile_admin is not None else intake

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
            principal = self.principal()
            admin_setup_candidate = ceremony is not None and principal is not None and not ceremony.profiles.ready()
            admin_setup_pending = False
            admin_preflight = None
            admin_preflight_ok = False
            if lock.acquire(blocking=False):
                try:
                    try:
                        state = recovery.state()
                        phase = state["phase"]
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
            forms = []
            if not configured:
                forms.append("<p>Aguardando as identidades do serviço.</p>")
            if not memory_ok:
                forms.append("<p>" + MESSAGES["MEMORY_PREFLIGHT_BLOCKED"] + "</p>")
            action = None
            download = None
            if configured:
                if phase == "NOT_PREPARED":
                    download = ("generate", "Gerar arquivo de recuperação")
                elif phase == "DOWNLOAD_PENDING":
                    download = ("regenerate", "Substituir download interrompido")
                    action = ("confirm", "Confirmar arquivo salvo")
                elif phase in ("RECOVERY_PREPARED", "INIT_PREPARED") and memory_ok:
                    action = ("activate", "Inicializar cofre")
                elif phase == "INITIALIZED_SEALED":
                    action = ("unseal", "Desbloquear cofre")
                elif phase == "INITIALIZED_UNSEALED":
                    forms.append("<p>O cofre está desbloqueado. A configuração do piloto #21 permanece separada e não será iniciada automaticamente.</p>")
                elif phase == "BOOTSTRAP_PARTIAL":
                    forms.append("<p>O cofre está desbloqueado, mas há uma configuração anterior do piloto #21 incompleta. A retomada permanece separada.</p>")
                elif (phase == "BOOTSTRAP_COMPLETE" and memory_ok and gate is not None
                      and not admin_setup_pending):
                    action = ("authorize", "Autorizar piloto #21")
            if download:
                route, label = download
                forms.append(f'<form id="download" method="post" action="{b}/{route}">'
                             f'<input type="hidden" name="csrf" value="{csrf}">'
                             f'<button disabled>{label}</button></form>')
            if action:
                route, label = action
                forms.append(f'<label for="key">Arquivo de recuperação salvo</label> '
                             f'<input id="key" type="file" accept=".asc">'
                             f'<button id="submit" data-action="{route}" disabled>{label}</button>')
            if admin_setup_pending and phase in ("BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED"):
                if admin_preflight_ok:
                    if admin_preflight.get("state") == "SWAP_DETECTED":
                        forms.append("<p>" + MESSAGES["OWNER_ADMIN_SWAP_WARNING"] + "</p>")
                    forms.append('<label for="key">Arquivo original de recuperação</label>'
                                 '<input id="key" type="file" accept=".asc">'
                                 '<button id="submit" data-action="prepare-external-administration" disabled>'
                                 'Preparar administração manual de credenciais</button>')
                else:
                    forms.append("<p>" + MESSAGES["OWNER_ADMIN_PREFLIGHT_BLOCKED"] + "</p>")
            owner = profile_admin is not None and profile_admin.owns(principal)
            identity_phase = phase in ("INITIALIZED_SEALED", "INITIALIZED_UNSEALED",
                                       "BOOTSTRAP_PARTIAL", "BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED")
            show_central_identity = bool(configured and csrf and owner and identity_phase
                                         and credential_admin_directory is not None)
            active = configured and csrf and memory_ok and phase in ("BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED")
            show_external = external is not None and active and (profile_admin is None or owner)
            show_kanban_binding = bool(configured and csrf and owner and
                                       phase in ("BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED") and
                                       getattr(profile_admin, "kanban_preflight", None) is not None)
            if show_external:
                try:
                    forms.append(render_external(external, base, csrf, administrative=owner))
                    if owner:
                        forms.append(PROFILE_FORM)
                        if not show_kanban_binding:
                            forms.append(KANBAN_BINDING_FORM)
                except (OSError, ValueError):
                    forms.append("<p>Credenciais externas indisponíveis. Consulte o estado atualizado.</p>")
            if show_kanban_binding:
                try:
                    sample = profile_admin.kanban_memory_preflight()
                    if sample.get("state") == "SWAP_DETECTED":
                        forms.append("<p>Swap detectado. No modo pessoal de leitura do Kanban, "
                                     "isso é um aviso: credenciais em memória ainda podem ir para o disco. "
                                     "As demais integrações mantêm o controle estrito.</p>")
                    forms.extend((KANBAN_BINDING_FORM, render_kanban_bindings(profile_admin)))
                except (OSError, ValueError, Failure):
                    forms.append("<p>Não foi possível confirmar a memória ou o estado do cofre.</p>")
            if show_central_identity:
                try:
                    forms.append(render_central_identity_panel(credential_admin_directory))
                except (OSError, ValueError):
                    forms.append("<p>Certificado público do servidor OpenBao indisponível. Consulte o estado atualizado.</p>")
            elif (configured and csrf and profile_admin is not None and credential_admin_directory is not None
                  and identity_phase):
                forms.append("<p>O pareamento mTLS está restrito à mesma conta do Home Assistant que preparou a administração do cofre.</p>")
            script = """
                const out=document.getElementById("result");
                const form=document.getElementById("download");
                const button=document.getElementById("submit");
                const base=__OWNER_BASE_JSON__;
                const csrf=__OWNER_CSRF_JSON__;
                if(window.isSecureContext && location.protocol==="https:"){
                  if(form) form.querySelector("button").disabled=false;
                  if(button){
                    button.disabled=false;
                    button.onclick=async()=>{
                      const file=document.getElementById("key").files[0];
                      if(!file || file.size>65536){out.textContent="Selecione o arquivo salvo (até 64 KiB).";return}
                      button.disabled=true;
                      if(form) form.querySelector("button").disabled=true;
                      try{
                        const response=await fetch(base+"/"+button.dataset.action,{
                          method:"POST",credentials:"same-origin",body:file,
                          headers:{"Content-Type":"application/octet-stream","X-Owner-CSRF":csrf}});
                        out.textContent=await response.text();
                      }catch{
                        out.textContent="Conexão interrompida. Consulte o estado atualizado.";
                      }
                    };
                  }
                }else out.textContent="Abra o Home Assistant por HTTPS.";
            """.replace("__OWNER_BASE_JSON__", json.dumps(base)).replace("__OWNER_CSRF_JSON__", json.dumps(csrf))
            if show_external:
                script += EXTERNAL_SCRIPT
                if owner:
                    script += PROFILE_SCRIPT
            elif show_kanban_binding:
                script += PROFILE_SCRIPT
            if show_central_identity:
                script += CENTRAL_IDENTITY_SCRIPT
            display_message = MESSAGES[phase]
            if admin_setup_pending and phase in ("BOOTSTRAP_COMPLETE", "PILOT_AUTHORIZED"):
                display_message = MESSAGES["OWNER_ADMIN_PENDING"] if admin_preflight_ok else MESSAGES["OWNER_ADMIN_PREFLIGHT_BLOCKED"]
            data = ('<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    '<title>OpenBao</title><style>body{font:16px system-ui;margin:24px;max-width:700px}'
                    'button,input{font:inherit;margin:8px;padding:10px}</style>'
                    '<h1>Ativação do cofre</h1><p>' + display_message + '</p>' + ''.join(forms) +
                    f'<p id="result" role="status"></p>'
                    f'<p>Atualizar o estado apenas recarrega esta tela; não remove certificados já cadastrados. '
                    f'<a href="{b}/">Atualizar estado do cofre</a></p>'
                    '<p><a target="_top" href="/hassio/ingress/45c28620_kanban_chatgpt_gateway">'
                    'Conectividade Tailscale no painel MCP Kanban</a></p>'
                    f'<script nonce="{nonce}">{script}</script></html>').encode()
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
                        recovery.unseal_only(raw)
                        return self.report(200, "UNSEALED_ONLY")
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
                self.reply(403, b"Solicitacao recusada. Consulte o estado.")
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
                       credential_admin_directory=admin)


def main():
    with runtime_panel() as server:
        server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("OWNER_RECOVERY_PANEL=FAIL", flush=True)
        raise SystemExit(1) from None
