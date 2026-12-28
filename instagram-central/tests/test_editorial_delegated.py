"""Synthetic real TLS delegated Central; actual SQLite import/stage/receipt domain."""
import hashlib,http.client,io,json,os,ssl,subprocess,tempfile,threading,unittest
from pathlib import Path
from PIL import Image
import editorial_connections as acl
import editorial_core as core
import editorial_import as incoming
import editorial_multi_api as multi
from editorial_delegated import handler_for,policy
from delegated_tls import PrivateServer,start,stop

def openssl(root,*args):
    subprocess.run(["openssl",*args],cwd=root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def fixture_tls(root):
    openssl(root,"req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN=fixture CA","-keyout","ca.key","-out","ca.pem")
    for name,ext in (("server","subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth"),("bridge","extendedKeyUsage=clientAuth"),("other","extendedKeyUsage=clientAuth")):
        openssl(root,"req","-new","-newkey","rsa:2048","-nodes","-subj","/CN="+name,"-keyout",name+".key","-out",name+".csr")
        (root/(name+".ext")).write_text(ext+"\n")
        openssl(root,"x509","-req","-in",name+".csr","-CA","ca.pem","-CAkey","ca.key","-CAcreateserial","-out",name+".pem","-days","2","-extfile",name+".ext")

class CentralDelegation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        accounts=[{"business_id":a,"display_name":a,"enabled":True,"instagram_account_id":str(i)} for i,a in enumerate(("shopa","shopb"),1)]
        self.connections=acl.Connections(str(self.root/"acl.db"),accounts=lambda:accounts)
        self.legacy=self.connections.create("old Dot","selected",["shopa"])
        self.revoked=self.connections.create("old Muse","selected",["shopb"])
        self.connections.revoke(self.revoked["id"])
        self.stores={a:core.EditorialStore(self.root/a) for a in ("shopa","shopb")}
        self.settings=lambda:{"public_base_url":"https://fixture.invalid"}
        self.cfg={"client_sha256":"a"*64,"common_accounts":["shopa"],"mapped_connections":{"Dot":self.legacy["id"],"Muse":self.revoked["id"]}}
        self.policy=policy(self.cfg)
        buf=io.BytesIO();Image.new("RGB",(20,20),"blue").save(buf,format="PNG");self.raw=buf.getvalue()
        self.rid="synthetic_req_001"
    def test_policy_and_preserved_legacy_grant(self):
        with self.assertRaises(ValueError):policy({**self.cfg,"mapped_connections":{"Dot":self.legacy["id"],"Claude":self.legacy["id"]}})
        with self.connections.authorize_delegated("Dot",*self.policy) as (row,accounts):
            self.assertEqual(row["id"],self.legacy["id"]);self.assertEqual([a["id"] for a in accounts],["shopa"])
        with self.connections.authorize_delegated("Claude",*self.policy) as (row,accounts):
            self.assertEqual(row["id"],"universal-delegated-v1:Claude");self.assertEqual(row["drive_root"],"");self.assertEqual([a["id"] for a in accounts],["shopa"])
        with self.assertRaises(acl.Denied):
            with self.connections.authorize_delegated("Muse",*self.policy):pass
        self.assertEqual(len(self.connections.list()),2) # no new per-actor token rows
    def test_tls_and_real_actor_account_receipts(self):
        fixture_tls(self.root)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.verify_mode=ssl.CERT_REQUIRED
        ctx.load_verify_locations(cafile=str(self.root/"ca.pem"));ctx.load_cert_chain(self.root/"server.pem",self.root/"server.key")
        pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert((self.root/"bridge.pem").read_text())).hexdigest()
        handler=handler_for(lambda:self.connections,self.settings,self.stores.__getitem__,*self.policy)
        try:srv=PrivateServer(("127.0.0.1",0),handler,ctx,pin,"")
        except OSError:
            if os.getenv("EDITORIAL_REQUIRE_TLS_FIXTURE")=="1":raise
            self.skipTest("local TLS socket unavailable")
        port=srv.server_port;srv.host=f"127.0.0.1:{port}";pair=start(srv);self.addCleanup(stop,pair)
        def call(actor,action,data=None,account=None,cert="bridge",extra=None):
            sslctx=ssl.create_default_context(cafile=str(self.root/"ca.pem"))
            if cert:sslctx.load_cert_chain(self.root/(cert+".pem"),self.root/(cert+".key"))
            c=http.client.HTTPSConnection("127.0.0.1",port,context=sslctx,timeout=4)
            headers={"X-Universal-Actor":actor,"X-Editorial-Action":"import_"+action,"Content-Type":"application/json"}
            if account:headers["X-Editorial-Account"]=account
            headers.update(extra or {})
            if action=="upload":headers.update({"Content-Type":"image/png","X-Import-Id":self.rid,"X-Media-Index":"0"})
            try:
                c.request("POST","/editorial/api/"+("media" if action=="upload" else "drafts"),self.raw if action=="upload" else json.dumps(data or {}),headers)
                response=c.getresponse();return response.status,json.loads(response.read())
            finally:c.close()
        for cert in (None,"other"):
            with self.assertRaises(OSError):call("Dot","accounts",cert=cert)
        self.assertEqual(call("Unknown","accounts")[0],403)
        self.assertEqual(call("Dot","accounts",extra={"Authorization":"Bearer fixture"})[0],403)
        self.assertEqual(call("Muse","accounts")[0],403) # revoked mapped grant never falls back
        self.assertEqual(call("Claude","resolve",{"destination":"shopb"})[0],403)
        self.assertEqual(call("Claude","drive_validate",{},"shopa")[0],403)
        self.assertEqual(call("Claude","publish",{},"shopa")[0],403)
        digest=hashlib.sha256(json.dumps({"format":"story","caption":"fixture","files":[{"sha256":hashlib.sha256(self.raw).hexdigest(),"mime":"image/png"}]},sort_keys=True).encode()).hexdigest()
        def commit(actor):
            status,stage=call(actor,"upload",account="shopa");self.assertEqual(status,201,stage)
            payload={"schemaVersion":1,"requestId":self.rid,"transferApproved":True,"format":"story","caption":"fixture","mediaIds":[stage["id"]],"contentDigest":digest}
            status,first=call(actor,"commit",payload,"shopa");self.assertEqual(status,200,first)
            self.assertFalse(first["published"]);self.assertFalse(first["publicationAuthorized"])
            self.assertEqual(call(actor,"commit",payload,"shopa")[1]["id"],first["id"])
            self.assertIn(call(actor,"commit",{**payload,"caption":"changed"},"shopa")[0],(409,422))
            return first
        first=commit("Dot")
        self.assertFalse(call("Claude","receipt",{"requestId":self.rid},"shopa")[1]["found"])
        second=commit("Claude");third=commit("Antigravity")
        self.assertEqual(len({first["id"],second["id"],third["id"]}),3)
        self.assertEqual(call("Dot","receipt",{"requestId":self.rid},"shopa")[1]["id"],first["id"])
        self.assertEqual(call("Claude","receipt",{"requestId":self.rid},"shopa")[1]["id"],second["id"])
        self.assertEqual(call("Claude","receipt",{"requestId":self.rid},"shopb")[0],403)
        # Exact mapped legacy connection receipt remains readable through the
        # native domain, with the existing key ID and request hash.
        with self.connections.authorize(self.legacy["token"]) as (row,_):
            result=incoming.receipt(self.stores["shopa"],{"id":"multi:"+row["id"],"can_publish":0},multi.scoped_id(row,self.rid))
            self.assertEqual(result["id"],first["id"])
        self.connections.revoke(self.legacy["id"])
        self.assertEqual(call("Dot","receipt",{"requestId":self.rid},"shopa")[0],403)
        self.assertEqual(len(self.stores["shopa"].snapshot()["posts"]),3)
if __name__=="__main__":unittest.main()

