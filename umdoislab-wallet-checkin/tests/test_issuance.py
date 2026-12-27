import tempfile
import unittest
from pathlib import Path
from issuance import IndividualIssuer, RateLimited, RESTRICTION, sign_save_link
from checkin import NotConfirmed, Rejected

OLD="123.cartao"; MODEL="123.publico"
class Reply:
    def __init__(self,status,data): self.status_code=status;self.data=data
    def json(self): return self.data

class Remote:
    class_id=OLD
    def __init__(self):
        self.session=self;self.calls=[]
        self.classes={OLD:{"id":OLD,"merchantLocations":[{"latitude":1,"longitude":2}],"messages":[{"id":"old"}]}}
        self.objects={MODEL:{"id":MODEL,"classId":OLD,"state":"ACTIVE","header":{"defaultValue":{"value":"Cartão"}},"cardTitle":{"defaultValue":{"value":"UmDoisLab"}},"messages":[{"id":"old"}],"hasUsers":True,"merchantLocations":[{"latitude":1,"longitude":2}],"linkedObjectIds":["bad"]}}
    def request(self,m,url,**kwargs):
        self.calls.append((m,url,kwargs))
        name=url.rsplit("/",1)[-1]
        if m=="GET" and name=="genericObject":
            cid=kwargs["params"]["classId"]; rows=[o for o in self.objects.values() if o["classId"]==cid]
            token=kwargs["params"].get("token"); return Reply(200,{"resources":rows[1:] if token else rows[:1],"pagination":({"nextPageToken":"two"} if not token and len(rows)>1 else {})})
        if m=="GET":
            table=self.classes if "/genericClass/" in url else self.objects
            return Reply(200,table[name]) if name in table else Reply(404,{})
        if m=="PATCH" and "/genericObject/" in url:
            self.objects[name].update(kwargs["json"]);return Reply(200,self.objects[name])
        if m=="PATCH" and "/genericClass/" in url:
            self.classes[name].update(kwargs["json"]);return Reply(200,self.classes[name])
        if m=="POST" and name=="addMessage":
            cid=url.split("/")[-2];self.classes[cid].setdefault("messages",[]).append(kwargs["json"]["message"])
            return Reply(200,self.classes[cid])
        if m=="POST":
            table=self.classes if name=="genericClass" else self.objects
            obj=kwargs["json"];ident=obj["id"]
            if ident in table:return Reply(409,{})
            table[ident]=dict(obj);return Reply(200,table[ident])
        raise AssertionError("unexpected mutation")

class IndividualTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.remote=Remote()
        self.db=Path(self.tmp.name)/"issue.db";self.now=100000
        self.service=IndividualIssuer(self.remote,MODEL,self.db,lambda i,c:"https://pay.google.com/gp/v/save/"+i,clock=lambda:self.now)
    def tearDown(self):self.tmp.cleanup()
    def test_qr_on_new_and_already_saved_cards(self):
        self.service.prepare();self.service.issue("a"*64)
        ident=next(i for i in self.remote.objects if i.startswith(self.service.prefix))
        self.assertEqual(self.remote.objects[ident]["barcode"]["value"],"https://umdoislab.com.br/cartao/")
        del self.remote.objects[ident]["barcode"]
        self.assertEqual(self.service.add_barcode(),2)
        self.assertEqual(self.remote.objects[ident]["barcode"],self.remote.objects[MODEL]["barcode"])
    def test_class_creation_legacy_untouched_and_idempotent(self):
        self.service.prepare();self.service.prepare()
        self.assertEqual(len([x for x in self.remote.calls if x[0]=="POST"]),1)
        c=self.remote.classes[self.service.class_id]
        self.assertEqual(c["multipleDevicesAndHoldersAllowedStatus"],RESTRICTION)
        self.assertEqual(c["merchantLocations"],self.remote.classes[OLD]["merchantLocations"])
        self.assertNotIn("messages",c);self.assertIn("messages",self.remote.classes[OLD])
    def test_google_legacy_restriction_response(self):
        self.service.prepare(); self.remote.classes[self.service.class_id]["multipleDevicesAndHoldersAllowedStatus"]="oneUserAllDevices"
        self.assertEqual(self.service.prepare(),self.service.class_id)
        self.assertTrue(self.service.issue("a"*64).startswith("https://pay.google.com/"))
    def test_two_browsers_and_repeat_after_restart(self):
        self.service.prepare();a=self.service.issue("a"*64);b=self.service.issue("b"*64)
        self.assertNotEqual(a,b)
        again=IndividualIssuer(self.remote,MODEL,self.db,lambda i,c:"https://pay.google.com/gp/v/save/"+i,clock=lambda:self.now)
        self.assertEqual(again.issue("a"*64),a)
        self.assertEqual(len(self.remote.objects),3)
        self.assertEqual(self.db.stat().st_mode&0o777,0o600)
        for obj in list(self.remote.objects.values())[1:]:
            self.assertNotIn("messages",obj);self.assertNotIn("hasUsers",obj)
            self.assertNotIn("merchantLocations",obj);self.assertNotIn("linkedObjectIds",obj)
            self.assertEqual(obj["classId"],self.service.class_id)
        self.assertEqual(self.service.count()["saved_objects"],0)
        self.remote.objects[a.rsplit("/",1)[-1]]["hasUsers"]=True
        self.assertEqual(self.service.count()["saved_objects"],1)
        self.remote.objects[b.rsplit("/",1)[-1]]["hasUsers"]=True
        self.assertEqual(self.service.count()["saved_objects"],2)
        self.remote.objects[a.rsplit("/",1)[-1]]["hasUsers"]=False
        self.assertEqual(self.service.count()["saved_objects"],1)
    def test_reject_unprepared_wrong_restriction_and_invalid_session(self):
        with self.assertRaises(NotConfirmed): self.service.issue("a"*64)
        self.remote.classes[self.service.class_id]={"id":self.service.class_id,"multipleDevicesAndHoldersAllowedStatus":"MULTIPLE_HOLDERS"}
        with self.assertRaises(NotConfirmed):self.service.prepare()
        self.remote.classes.clear()
        self.remote.classes[OLD]={"id":OLD}
        self.service.prepare()
        with self.assertRaises(Rejected):self.service.issue("user@email.example")
    def test_rate_limit_does_not_block_existing(self):
        self.service.prepare()
        first=self.service.issue("0"*64)
        for i in range(1,20):self.service.issue(f"{i:064x}")
        with self.assertRaises(RateLimited):self.service.issue("f"*64)
        self.assertEqual(first,self.service.issue("0"*64))
        self.now+=61; self.service.issue("f"*64)
    def test_class_locations_and_message_do_not_alter_legacy(self):
        self.service.prepare()
        self.service.replace_locations({"latitude":3,"longitude":4})
        self.assertEqual(self.remote.classes[self.service.class_id]["merchantLocations"],[{"latitude":3,"longitude":4}])
        self.assertEqual(self.remote.classes[OLD]["merchantLocations"],[{"latitude":1,"longitude":2}])
        self.service.replace_locations(None)
        entry={"message":{"id":"new","header":"Hello","body":"Test","messageType":"TEXT_AND_NOTIFY"}}
        self.service.prepare_notice([],self.now); self.service.post_notice(entry)
        self.assertTrue(self.service.posted(entry));self.assertEqual(self.remote.classes[OLD]["messages"],[{"id":"old"}])
    def test_duplicate_page_fails_closed(self):
        self.service.prepare();self.service.issue("a"*64)
        prior=self.remote.request
        def repeated(m,url,**kw):
            if m=="GET" and url.endswith("/genericObject"):
                r=prior(m,url,**{**kw,"params":{"classId":self.service.class_id}});r.data["pagination"]={"nextPageToken":"same"};return r
            return prior(m,url,**kw)
        self.remote.request=repeated
        with self.assertRaises(NotConfirmed):self.service.count()

class PublicTests(unittest.TestCase):
    def test_http_isolation_cookie_and_prefetch(self):
        from http.server import ThreadingHTTPServer
        from http.client import HTTPConnection
        from threading import Thread
        from public_issuance import handler, COOKIE
        class App:
            def __init__(self):self.seen=[]
            def issue_individual(self,s):
                self.seen.append(s);return "https://pay.google.com/gp/v/save/fixture.jwt.signature"
        app=App();server=ThreadingHTTPServer(("127.0.0.1",0),handler(app))
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        def req(path,headers={},method="GET"):
            c=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            try:
                c.request(method,path,headers=headers);r=c.getresponse();r.read();return r.status,dict(r.getheaders())
            finally:c.close()
        self.assertEqual(req("/api/state")[0],404)
        self.assertEqual(req("/api/individual",method="POST")[0],405)
        self.assertEqual(req("/wallet/emitir",{"Purpose":"prefetch"})[0],204)
        self.assertEqual(app.seen,[])
        code,h=req("/wallet/emitir");self.assertEqual(code,303)
        self.assertEqual(h["Location"],"/wallet/emitir?iniciar=1")
        self.assertEqual(app.seen,[])
        code,actual=req(h["Location"],{"Cookie":h["Set-Cookie"].split(";")[0]})
        self.assertEqual(code,303)
        self.assertEqual(actual["Location"],"https://pay.google.com/gp/v/save/fixture.jwt.signature")
        self.assertIn("Secure; HttpOnly; SameSite=Lax",h["Set-Cookie"])
        self.assertEqual(req("/wallet/emitir",{"Cookie":h["Set-Cookie"].split(";")[0]})[0],303)
        self.assertEqual(app.seen[0],app.seen[1])
        self.assertEqual(req("/wallet/emitir?redirect=evil")[0],404)

class IntegrationTests(unittest.TestCase):
    def test_private_prepare_cutover_and_dual_location(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from checkin import Checkin
        with tempfile.TemporaryDirectory() as tmp:
            remote=Remote()
            remote.replace=lambda point:remote.classes[OLD].update(merchantLocations=[] if point is None else [{"latitude":point["latitude"],"longitude":point["longitude"]}])
            state=Path(tmp)/"state.json"
            credentials=Path(tmp)/"credential"
            app=Checkin(state,remote,"google",setup=SimpleNamespace(ready=True,object_id=MODEL,path=credentials,locations_count=1),clock=lambda:100000)
            issuer=IndividualIssuer(remote,MODEL,Path(tmp)/"issued.sqlite",lambda i,c:"https://pay.google.com/gp/v/save/"+i,clock=lambda:100000)
            with patch.object(app,"_individual",return_value=issuer):
                self.assertFalse(app.individual_status()["prepared"])
                self.assertTrue(app.individual_change({"action":"prepare"})["prepared"])
                self.assertTrue(app.individual_status()["active"])
                app.change({"action":"new","name":"Local fictício","latitude":5,"longitude":6})
                self.assertEqual(remote.classes[OLD]["merchantLocations"],remote.classes[issuer.class_id]["merchantLocations"])
                # Existing installed state may still carry the obsolete flag.
                # It must not route an individual notice to the old object.
                old_state=app._read();old_state["individual_active"]=False;app._write(old_state)
                self.assertTrue(app.individual_status()["active"])
                self.assertTrue(app.view()["individual_active"])
                for key in ("a"*64,):
                    ident=app.issue_individual(key).rsplit("/",1)[-1];remote.objects[ident]["hasUsers"]=True
                self.assertEqual(app.individual_status()["saved_objects"],1)
                body={"action":"send","id":"c"*32,"category":"site","title":"Fixture","body":"Test","expires":100500,"confirmed":True}
                row=app.notice(body)["notice_history"][0]
                self.assertEqual((row["status"],row["target"]),("sent","individual"))
                self.assertEqual(remote.classes[issuer.class_id]["messages"][0]["header"],"Fixture")
                self.assertEqual(remote.objects[MODEL]["messages"],[{"id":"old"}])
                self.assertEqual(app.notice(body)["notice_remaining"],2)
                # Compatibility for the old button, no notification or count gate.
                self.assertTrue(app.individual_change({"action":"activate","confirmed":True})["active"])
                self.assertEqual(app.view()["notice_remaining"],2)

    def test_no_fallback_when_individual_class_unavailable(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from checkin import Checkin
        with tempfile.TemporaryDirectory() as tmp:
            remote=Remote(); state=Path(tmp)/"state.json"
            app=Checkin(state,remote,"google",setup=SimpleNamespace(ready=True,object_id=MODEL,path=Path(tmp)/"credential",locations_count=0),clock=lambda:100000)
            issuer=IndividualIssuer(remote,MODEL,Path(tmp)/"issued.sqlite",lambda i,c:"unused",clock=lambda:100000)
            app._write({"favorites":{},"active":None,"pending":None,"individual_prepared":True,"individual_active":False})
            # A missing or invalid individual class cannot redirect to legacy.
            with patch.object(app,"_individual",return_value=issuer):
                body={"action":"send","id":"d"*32,"category":"site","title":"Fixture","body":"Test","expires":100500,"confirmed":True}
                with self.assertRaises(NotConfirmed):app.notice(body)
            self.assertEqual([x for x in remote.calls if x[0]=="POST"],[])
            self.assertEqual(remote.objects[MODEL]["messages"],[{"id":"old"}])
            self.assertEqual(app.view()["notice_remaining"],3)

    def test_quota_follows_destination_preserves_old_receipts(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from checkin import Checkin
        with tempfile.TemporaryDirectory() as tmp:
            remote=Remote(); state=Path(tmp)/"state.json"
            app=Checkin(state,remote,"google",setup=SimpleNamespace(ready=True,object_id=MODEL,path=Path(tmp)/"credential",locations_count=0),clock=lambda:100000)
            issuer=IndividualIssuer(remote,MODEL,Path(tmp)/"issued.sqlite",lambda i,c:"unused",clock=lambda:100000)
            legacy=[{"id":"umdoislab-"+c*32,"category":"site","title":"Old","body":"Old","expires":100500,"created":99999,"status":"sent","target":"legacy"} for c in ('a','b')]
            app._write({"favorites":{},"active":None,"pending":None,"notices":legacy})
            self.assertEqual(app.view()["notice_remaining"],1)
            with patch.object(app,"_individual",return_value=issuer):
                app.individual_change({"action":"prepare"})
                self.assertEqual(app.view()["notice_remaining"],3)
                for i,c in enumerate(('c','d','e')):
                    body={"action":"send","id":c*32,"category":"site","title":"Fixture","body":"Test","expires":100500,"confirmed":True}
                    self.assertEqual(app.notice(body)["notice_remaining"],2-i)
                with self.assertRaises(Rejected):app.notice({**body,"id":"f"*32})
            self.assertEqual(app._read()["notices"][:2],legacy)
            self.assertEqual(len(app._read()["notices"]),5)
            self.assertEqual(remote.objects[MODEL]["messages"],[{"id":"old"}])
            self.assertEqual(len(remote.classes[issuer.class_id]["messages"]),3)
