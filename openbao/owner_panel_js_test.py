"""Exercise actual rendered owner-panel JavaScript in Node, without real keys."""
import json
import re
import subprocess
import threading
import urllib.request
from owner_panel import make_server

BASE = "/api/hassio_ingress/test-session"
class Recovery:
    def state(self):
        return {"phase": "INITIALIZED_SEALED", "initialized": True, "sealed": True}
class Gate:
    def preflight(self):
        return None

server = make_server(Recovery(), True, peer="127.0.0.1", gate=Gate(), bind=("127.0.0.1", 0))
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/", headers={"X-Ingress-Path": BASE})
    with urllib.request.urlopen(req, timeout=5) as r:
        page = r.read().decode()
        policy = r.headers["Content-Security-Policy"]
    match = re.search(r'<script nonce="([^"]+)">(.*?)</script>', page, re.S)
    assert match and ("script-src 'nonce-" + match[1] + "'") in policy
    assert re.search(r'<button id="submit" data-action="activate" disabled>', page)
    harness = r"""
const vm=require("node:vm"), assert=require("node:assert/strict");
const code=JSON.parse(require("node:fs").readFileSync(0,"utf8"));
const script=new vm.Script(code);
(async()=>{
 for(const secure of [true,false]){
  const file={size:128}, out={textContent:""}, button={disabled:true,dataset:{action:"activate"}}, key={files:[file]};
  const nodes={result:out,submit:button,key};
  let requests=0;
  script.runInNewContext({document:{getElementById:id=>nodes[id]||null},
    window:{isSecureContext:secure},location:{protocol:secure?"https:":"http:"},
    fetch:async(url,opts)=>{
      requests++;
      assert.equal(url,"/api/hassio_ingress/test-session/activate");
      assert.equal(opts.body,file);
      assert.equal(opts.credentials,"same-origin");
      assert.equal(opts.headers["Content-Type"],"application/octet-stream");
      assert.match(opts.headers["X-Owner-CSRF"],/^[A-Za-z0-9_-]{43}$/);
      return {text:async()=>"ok"};
    }});
  assert.equal(button.disabled,!secure);
  if(secure){await button.onclick();assert.equal(requests,1);assert.equal(out.textContent,"ok");}
  else{assert.equal(requests,0);assert.match(out.textContent,/HTTPS/);}
 }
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
    assert "Falta preparar a administração manual de credenciais" in page
    assert "Preparar administração manual de credenciais" in page
    assert "Aviso: o monitor detectou uso de swap" in page
    assert "Piloto aguarda autorização" not in page
    assert 'data-action="prepare-external-administration"' in page
    assert page.count('data-action="prepare-external-administration"') == 1
    assert page.count('id="submit"') == 1
    assert 'data-action="authorize"' not in page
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
