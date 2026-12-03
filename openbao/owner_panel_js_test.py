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
