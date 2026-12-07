"""Exercise actual rendered owner-panel JavaScript in Node, without real keys."""
import json
import re
import subprocess
import threading
import urllib.request
from owner_panel import CENTRAL_IDENTITY_SCRIPT, https_panel_url, make_server

BASE = "/api/hassio_ingress/test-session"
HTTPS_URL = "https://ha.example.test:8443/app/45c28620_openbao"
assert https_panel_url(HTTPS_URL) == HTTPS_URL
for unsafe in (
    "http://ha.example.test/app/45c28620_openbao",
    "https://ha.example.test:99999/app/45c28620_openbao",
    "https://ha.example.test:0/app/45c28620_openbao",
    "https://ha.example.test@app.example.test/app/45c28620_openbao",
    "https://ha.example.test/api/hassio_ingress/test-session",
    "https://ha.example.test/app/45c28620_openbao?next=outside",
    'https://ha.example.test/app/45c28620_openbao" onclick="bad',
    "javascript:alert(1)", "", None,
):
    assert https_panel_url(unsafe) == ""

class Recovery:
    def state(self):
        return {"phase": "INITIALIZED_SEALED", "initialized": True, "sealed": True}
class Gate:
    def preflight(self):
        return None

server = make_server(Recovery(), True, peer="127.0.0.1", gate=Gate(), bind=("127.0.0.1", 0),
                     owner_https_url=HTTPS_URL)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/", headers={"X-Ingress-Path": BASE})
    with urllib.request.urlopen(req, timeout=5) as r:
        page = r.read().decode()
        policy = r.headers["Content-Security-Policy"]
    match = re.search(r'<script nonce="([^"]+)">(.*?)</script>', page, re.S)
    assert match and ("script-src 'nonce-" + match[1] + "'") in policy
    assert re.search(r'<button id="submit" data-action="unseal" disabled>', page)
    assert 'id="cofre"' in page and '<h2>Cofre bloqueado</h2>' in page
    assert 'id="kanban"' not in page and 'piloto #21' not in page.lower()
    assert 'class="checked-at"' in page
    assert '[hidden]{display:none!important}' in page
    assert '<a class="https-link" href="' + HTTPS_URL + '" target="_blank" rel="noopener noreferrer">' in page
    secure_markup = page.split('<div id="secure-panel" hidden>', 1)
    assert len(secure_markup) == 2
    assert 'type="file"' not in secure_markup[0] and 'id="submit"' not in secure_markup[0]
    assert 'type="file"' in secure_markup[1]

    harness = r"""
const vm=require("node:vm"), assert=require("node:assert/strict");
const code=JSON.parse(require("node:fs").readFileSync(0,"utf8"));
const script=new vm.Script(code);
(async()=>{
 for(const [secureContext, protocol] of [[true,"https:"],[false,"http:"],[true,"http:"],[false,"https:"]]){
  const secure=secureContext && protocol==="https:";
  const file={size:128}, out={textContent:""}, button={disabled:true,dataset:{action:"unseal"}}, key={files:[file]};
  const panel={hidden:true}, notice={hidden:false}, refresh={hidden:true};
  const nodes={result:out,submit:button,key,"secure-panel":panel,"https-notice":notice,"state-refresh":refresh};
  let requests=0;
  script.runInNewContext({document:{getElementById:id=>nodes[id]||null},
    window:{isSecureContext:secureContext},location:{protocol},
    fetch:async(url,opts)=>{
      requests++;
      assert.equal(url,"/api/hassio_ingress/test-session/unseal");
      assert.equal(opts.body,file);
      assert.equal(opts.credentials,"same-origin");
      assert.equal(opts.headers["Content-Type"],"application/octet-stream");
      assert.match(opts.headers["X-Owner-CSRF"],/^[A-Za-z0-9_-]{43}$/);
      return {text:async()=>"ok"};
    }});
  assert.equal(button.disabled,!secure);
  assert.equal(panel.hidden,!secure);
  assert.equal(notice.hidden,secure);
  assert.equal(refresh.hidden,!secure);
  if(secure){await button.onclick();assert.equal(requests,1);assert.equal(out.textContent,"ok");}
  else{assert.equal(requests,0);assert.equal(button.onclick,undefined);}
 }
 const label={textContent:""}, out={textContent:""}, button={disabled:true,dataset:{action:"unseal"}};
 const key={files:[{size:128}],value:"private.asc"}, saved=new Map();
 const nodes={result:out,submit:button,key,"last-unseal":label};
 let refreshes=0;
 const make=()=>({document:{getElementById:id=>nodes[id]||null},
  sessionStorage:{getItem:id=>saved.get(id)||null,setItem:(id,v)=>saved.set(id,v)},
  window:{isSecureContext:true,location:{reload:()=>refreshes++}},location:{protocol:"https:"},
  fetch:async()=>({ok:true,headers:{get:()=>"UNSEALED_ONLY"},text:async()=>"Desbloqueio confirmado."})});
 script.runInNewContext(make());
 await button.onclick();
 assert.equal(refreshes,1);
 assert.equal(key.value,"");
 assert.equal(saved.size,1);
 assert.deepEqual(Object.keys(JSON.parse([...saved.values()][0])).sort(),["at","code"]);
 script.runInNewContext(make());
 assert.match(label.textContent,/Última tentativa de desbloqueio: Desbloqueio confirmado/);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    subprocess.run(["node","-e",harness], input=json.dumps(match[2]), text=True, check=True, timeout=15)
finally:
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
print("OWNER_PANEL_RENDERED_JS=PASS", flush=True)

# The owner-only credential administration ceremony must remain available even
# when the separate synthetic pilot gate is blocked by an accepted swap warning.
class BootstrapCompleteRecovery:
    def state(self):
        return {"phase": "BOOTSTRAP_COMPLETE", "initialized": True, "sealed": False}

    def readiness(self, active=False):
        return None


class StrictBlockedGate:
    def __init__(self):
        self.allowed_calls = 0
        self.preflight_calls = 0

    def allowed(self):
        self.allowed_calls += 1
        return False

    def preflight(self):
        self.preflight_calls += 1
        raise ValueError("MEMORY_PREFLIGHT_BLOCKED")


class PendingProfiles:
    def ready(self):
        return False


class FakeProfileAdmin:
    def __init__(self):
        self.profiles = PendingProfiles()

    def owns(self, principal):
        return False


class FakeCeremony:
    def __init__(self):
        self.profiles = PendingProfiles()
        self.prepared = None

    def preflight(self):
        return {"state": "SWAP_DETECTED", "swap_bytes": 4096,
                "bao_swap_bytes": 2048, "incident_recorded": True}

    def prepare(self, raw, principal):
        self.prepared = (raw, principal)


strict_gate = StrictBlockedGate()
ceremony = FakeCeremony()
admin_server = make_server(
    BootstrapCompleteRecovery(), True, peer="127.0.0.1", gate=strict_gate,
    profile_admin=FakeProfileAdmin(), ceremony=ceremony, bind=("127.0.0.1", 0)
)
admin_thread = threading.Thread(target=admin_server.serve_forever, daemon=True)
admin_thread.start()
try:
    principal = "a" * 32
    headers = {"X-Ingress-Path": BASE, "X-Remote-User-Id": principal}
    req = urllib.request.Request(f"http://127.0.0.1:{admin_server.server_port}/", headers=headers)
    with urllib.request.urlopen(req, timeout=5) as response:
        page = response.read().decode()
    assert "Para habilitar o cadastro na Central de Credenciais" in page
    assert "Habilitar cadastro na Central" in page
    assert "O sistema está usando swap" in page
    assert "Piloto aguarda autorização" not in page
    assert 'data-action="prepare-external-administration"' in page
    assert page.count('data-action="prepare-external-administration"') == 1
    assert page.count('id="submit"') == 1
    assert 'data-action="authorize"' not in page
    assert '<h2>Cofre desbloqueado</h2>' in page
    assert 'href="#central"' in page
    assert 'piloto #21' not in page.lower()
    script_match = re.search(r'<script nonce="([^"]+)">(.*?)</script>', page, re.S)
    assert script_match
    csrf_match = re.search(r'const csrf=(".*?");', script_match[2])
    assert csrf_match
    csrf = json.loads(csrf_match[1])
    origin = f"https://127.0.0.1:{admin_server.server_port}"
    post_headers = {
        **headers, "Origin": origin, "Content-Type": "application/octet-stream",
        "X-Owner-CSRF": csrf
    }
    post = urllib.request.Request(
        f"http://127.0.0.1:{admin_server.server_port}{BASE}/prepare-external-administration",
        data=b"synthetic-recovery-file", headers=post_headers, method="POST"
    )
    with urllib.request.urlopen(post, timeout=5) as response:
        result = response.read().decode()
        assert response.status == 200
    assert "Administracao preparada" in result
    assert ceremony.prepared == (b"synthetic-recovery-file", principal)
    assert strict_gate.allowed_calls == 0 and strict_gate.preflight_calls == 0
finally:
    admin_server.shutdown()
    admin_server.server_close()
    admin_thread.join(timeout=5)
print("OWNER_ADMIN_PANEL_INDEPENDENT_OF_PILOT=PASS", flush=True)

# Central mTLS pairing UI: successful save advances automatically; the server
# certificate copy button remains usable after the registration form disappears.
central_harness = r"""
const vm=require("node:vm"), assert=require("node:assert/strict");
const source=JSON.parse(require("node:fs").readFileSync(0,"utf8"));
async function run({formPresent,responseOk=true}){
 const handlers={}, out={textContent:""}, button={disabled:true}, copyButton={};
 let reloads=0, copied="";
 const form=formPresent?{
  querySelector:()=>button,
  addEventListener:(name,fn)=>{handlers[name]=fn;}
 }:null;
 copyButton.addEventListener=(name,fn)=>{handlers.copy=fn;};
 const field={value:"PUBLIC SERVER CERTIFICATE"};
 const nodes={
  "central-identity-form":form,
  "copy-openbao-server-cert":copyButton,
  "openbao-server-certificate":field
 };
 const context={
  document:{getElementById:id=>nodes[id]||null},
  window:{isSecureContext:true,location:{reload:()=>{reloads++;}}},
  location:{protocol:"https:"},
  csrf:"owner-csrf",base:"/ingress",out,
  FormData:class{get(name){assert.equal(name,"certificate");return "PUBLIC CENTRAL CERTIFICATE";}},
  fetch:async(url,options)=>{
   assert.equal(url,"/ingress/central-identity");
   assert.equal(options.credentials,"same-origin");
   assert.equal(JSON.parse(options.body).certificate,"PUBLIC CENTRAL CERTIFICATE");
   return {ok:responseOk,text:async()=>responseOk?"Identidade da Central cadastrada e validada.":"Certificado recusado."};
  },
  navigator:{clipboard:{writeText:async(value)=>{copied=value;}}}
 };
 new vm.Script(source).runInNewContext(context);
 if(formPresent){
  assert.equal(button.disabled,false);
  await handlers.submit({preventDefault:()=>{}});
  assert.equal(reloads,responseOk?1:0);
  assert.equal(button.disabled,false);
  if(!responseOk)assert.match(out.textContent,/Certificado recusado/);
 }
 assert.equal(typeof handlers.copy,"function");
 await handlers.copy();
 assert.equal(copied,"PUBLIC SERVER CERTIFICATE");
}
(async()=>{
 await run({formPresent:true,responseOk:true});
 await run({formPresent:true,responseOk:false});
 await run({formPresent:false});
})().catch(error=>{console.error(error);process.exitCode=1});
"""
subprocess.run(
    ["node", "-e", central_harness],
    input=json.dumps(CENTRAL_IDENTITY_SCRIPT),
    text=True, check=True, timeout=15
)
print("CENTRAL_IDENTITY_PAIRING_UI=PASS", flush=True)
