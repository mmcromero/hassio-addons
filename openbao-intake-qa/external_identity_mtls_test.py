"""Same-listener mTLS: Central can access owner inventory, never grants."""
import hashlib
import http.client
import json
import os
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from credential_admin import create_server
from external_profiles import ExternalProfileAdmin

OWNER = "a" * 32


def run(*args):
    subprocess.run(["openssl", *args], check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=20)


def make_certificates(root):
    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
        "-subj", "/CN=synthetic-ca", "-keyout", str(root / "ca-key.pem"),
        "-out", str(root / "ca.pem"), "-addext", "basicConstraints=critical,CA:TRUE",
        "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    for name, role in (("server", "serverAuth"), ("portal", "clientAuth"), ("unknown", "clientAuth")):
        key=root/(name+"-key.pem"); csr=root/(name+".csr"); cert=root/(name+".pem")
        ext=root/(name+".ext")
        fields=["basicConstraints=critical,CA:FALSE","keyUsage=critical,digitalSignature,keyEncipherment",
                "extendedKeyUsage="+role]
        if name=="server": fields.append("subjectAltName=DNS:localhost")
        ext.write_text("\n".join(fields)+"\n")
        run("req","-new","-newkey","rsa:2048","-nodes","-subj","/CN="+name,
            "-keyout",str(key),"-out",str(csr))
        run("x509","-req","-days","1","-in",str(csr),"-CA",str(root/"ca.pem"),
            "-CAkey",str(root/"ca-key.pem"),"-CAcreateserial","-extfile",str(ext),"-out",str(cert))
    central_key=root/"central-key.pem";central_cert=root/"central.pem"
    run("req","-x509","-newkey","rsa:2048","-nodes","-days","1","-sha256",
        "-subj","/CN=central-de-credenciais","-addext","basicConstraints=critical,CA:FALSE",
        "-addext","keyUsage=critical,digitalSignature,keyEncipherment",
        "-addext","extendedKeyUsage=clientAuth","-keyout",str(central_key),"-out",str(central_cert))


def pin(path):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(path.read_text())).hexdigest()


class Inventory:
    def list(self):
        return {"write_enabled": True, "items": []}


class Profiles:
    inventory = Inventory()
    def owns(self, principal):
        return principal == OWNER


class Admin:
    def __init__(self, portal_pin):
        self.access={portal_pin:frozenset({"fixture"})}
    def read_grants(self, fingerprint, request):
        return {"grants":[]}
    def execute(self, fingerprint, request):
        return {"ok":True}


class SameListenerIdentityTest(unittest.TestCase):
    def request(self, port, context, path, body):
        conn=http.client.HTTPSConnection("localhost",port,context=context,timeout=10)
        try:
            payload=json.dumps(body).encode()
            conn.request("POST",path,payload,{"Content-Type":"application/json"})
            response=conn.getresponse()
            return response.status,response.read()
        finally:
            conn.close()

    def context(self, root, cert, key):
        ctx=ssl.create_default_context(cafile=str(root/"ca.pem"))
        ctx.load_cert_chain(str(cert),str(key))
        return ctx

    def test_central_is_added_to_same_listener_without_grant_access(self):
        with tempfile.TemporaryDirectory(prefix="central-mtls-") as folder:
            root=Path(folder);os.chmod(root,0o700)
            make_certificates(root)
            central_trust=root/"central-client.pem"
            portal_pin=pin(root/"portal.pem")
            def portal_tls_context():
                context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=str(root / "ca.pem"))
                context.load_cert_chain(root / "server.pem", root / "server-key.pem")
                context.verify_mode = ssl.CERT_REQUIRED
                return context
            profile_admin=ExternalProfileAdmin(Profiles(),portal_pin,additional_certificate=central_trust)
            server=create_server(("127.0.0.1",0),portal_tls_context(),Admin(portal_pin),profile_admin=profile_admin,
                                 extra_client_ca_file=central_trust, context_factory=portal_tls_context)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                port=server.server_address[1]
                portal=self.context(root,root/"portal.pem",root/"portal-key.pem")
                central=self.context(root,root/"central.pem",root/"central-key.pem")
                unknown=self.context(root,root/"unknown.pem",root/"unknown-key.pem")
                inventory={"operation":"inventory_list","principal":OWNER}
                self.assertEqual(self.request(port,portal,"/v1/external-profiles",inventory)[0],200)
                self.assertEqual(self.request(port,portal,"/v1/credential-grants",{})[0],200)
                self.assertEqual(self.request(port,portal,"/v1/credentials",{})[0],200)
                # Depending on TLS alert/TCP timing, Python can report the
                # refusal while sending the request as a connection reset.
                # Any HTTP response still fails these denial assertions.
                with self.assertRaises((ssl.SSLError, ConnectionResetError)):
                    self.request(port,central,"/v1/external-profiles",inventory)
                central_trust.write_text("Fixture: invalid public certificate")
                central_trust.chmod(0o600)
                self.assertEqual(self.request(port,portal,"/v1/credential-grants",{})[0],200)
                central_trust.write_text((root/"central.pem").read_text())
                central_trust.chmod(0o600)
                self.assertEqual(self.request(port,central,"/v1/external-profiles",inventory)[0],200)
                self.assertEqual(self.request(port,central,"/v1/credential-grants",{})[0],403)
                self.assertEqual(self.request(port,central,"/v1/credentials",{})[0],403)
                self.assertEqual(self.request(port,central,"/v1/external-profiles",{"operation":"list","principal":OWNER})[0],409)
                self.assertEqual(self.request(port,unknown,"/v1/external-profiles",inventory)[0],403)
                central_trust.write_text("Fixture: invalid update")
                self.assertEqual(self.request(port,portal,"/v1/credentials",{})[0],200)
                # Depending on TLS alert/TCP timing, Python can report the
                # refusal while sending the request as a connection reset.
                # Any HTTP response still fails these denial assertions.
                with self.assertRaises((ssl.SSLError, ConnectionResetError)):
                    self.request(port,central,"/v1/external-profiles",inventory)
                self.assertEqual(self.request(port,portal,"/v1/credentials",{})[0],200)
            finally:
                server.shutdown();server.server_close();thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
