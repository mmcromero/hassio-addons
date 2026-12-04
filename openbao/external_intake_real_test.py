"""Real disposable OpenBao and owner Ingress handler, no production secrets."""
import http.client
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading
from pathlib import Path

from external_credential_store import ExternalProfile, ExternalCredentialStore
from external_intake import Intake, configure_identity, identity, profile_id, public_key
from owner_panel import make_server
from runtime import Client, configure, init, start, stop, tls, unseal

os.umask(0o077)


class Owner:
    def state(self):
        return {"phase": "BOOTSTRAP_COMPLETE", "initialized": True, "sealed": False}
    def readiness(self, *, active):
        assert active


def qualify(root):
    ca = root / "tls"
    tls(ca)
    cfg = configure(root / "storage", ca, 18553)
    client = Client(18553, ca)
    process = start(cfg, client)
    panel = None
    worker = None
    try:
        authority, shares = init(client)
        unseal(client, shares)
        directory = root / "intake"
        directory.mkdir()
        profiles = [ExternalProfile("sample-service", "sample-consumer", x) for x in ("positive", "negative")]
        rows = []
        keys = {}
        values = {p.path: "synthetic-" + secrets.token_hex(24) for p in profiles}
        for p in profiles:
            pid = profile_id(p)
            rows.append({"service":p.service,"consumer":p.consumer,"credential":p.credential,"label":p.credential})
            for role in ("intake","consumer"):
                key = directory / (pid+"-"+role+".pem")
                subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",str(key)],
                               check=True,timeout=15,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                keys[(pid,role)] = key
                pub = public_key(key)
                configure_identity(client,authority,p,role,pub)
                configure_identity(client,authority,p,role,pub)
        (directory/"profiles.json").write_text(json.dumps({"version":1,"profiles":rows}))
        intake = Intake(client,directory)
        client.put("auth/token/revoke-self",authority,{})
        client.request("sys/mounts",authority,expected=(403,))
        panel = make_server(Owner(),True,peer="127.0.0.1",bind=("127.0.0.1",0),intake=intake)
        worker = threading.Thread(target=panel.serve_forever,daemon=True);worker.start()
        base = "/api/hassio_ingress/fixture"
        def call(method,path,body=None,csrf=None,authorized=True):
            headers = {"X-Ingress-Path":base} if authorized else {}
            if body is not None:
                headers.update({"Content-Type":"application/json","X-Owner-CSRF":csrf or ""})
            conn=http.client.HTTPConnection("127.0.0.1",panel.server_port,timeout=15)
            try:
                conn.request(method,path,body,headers)
                response=conn.getresponse()
                return response.status,response.read().decode("utf-8")
            finally:
                conn.close()
        assert call("GET","/",authorized=False)[0]==403
        assert call("POST","/external-intake",'{}',"wrong")[0]==403
        assert [r["state"] for r in intake.list()]==["empty","empty"]
        for p in profiles:
            status,html=call("GET","/")
            assert status==200 and "Credenciais externas" in html
            nonce=re.search(r'const\s+csrf="([A-Za-z0-9_-]+)"',html).group(1)
            request=json.dumps({"profile":profile_id(p),"value":values[p.path]})
            status,body=call("POST","/external-intake",request,nonce)
            assert status==200 and values[p.path] not in body
            assert call("POST","/external-intake",request,nonce)[0]==403
            with identity(client,p,"consumer",keys[(profile_id(p),"consumer")]) as reader:
                assert ExternalCredentialStore(client,p).read_for_consumer(reader)==values[p.path]
                other=next(x for x in profiles if x!=p)
                client.request(other.path,reader,expected=(403,))
                client.put(p.path,reader,{"options":{"cas":1},"data":{"value":"denied"}},expected=(403,))
            with identity(client,p,"intake",keys[(profile_id(p),"intake")]) as writer:
                client.request(p.path,writer,expected=(403,))
                client.put(p.path,writer,{"options":{"cas":1},"data":{"value":"denied"}},expected=(403,))
                client.put(other.path,writer,{"options":{"cas":0},"data":{"value":"denied"}},expected=(403,))
            client.request(p.path,reader,expected=(403,))
        status,html=call("GET","/")
        assert status==200 and "Guardada" in html and 'data-external-profile=' not in html
        assert [r["state"] for r in intake.list()]==["stored","stored"]
        for p in profiles:
            assert values[p.path] not in html
            assert values[p.path] not in (root/"audit.jsonl").read_text()
        print("EXTERNAL_INTAKE_REAL_OPENBAO=PASS",flush=True)
    finally:
        if panel:
            panel.shutdown();panel.server_close();worker.join(5)
        stop(process)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="external-intake-") as tmp:
        qualify(Path(tmp))
