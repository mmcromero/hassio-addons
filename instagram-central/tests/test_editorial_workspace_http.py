import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.parse import urlencode

import account_registry
from editorial_access import Action
from editorial_core import EditorialStore
import editorial_collaboration as plans
import editorial_identity as ids
import editorial_workspace as ws
import editorial_workspace_publication as publication
import editorial_workspace_http as entry
import panel_login

ORIGIN = "https://workspace.example.test"
LEGACY = "fixture-legacy-htp-password"
INDIVIDUAL = "fixture-owner-htp-password"


class WorkspaceHttpTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"db.sqlite"
        with ids.transaction(self.path,write=True) as conn:
            account_registry.prepare(conn)
            account_registry.ensure_primary(conn, '123456789012345')
            ids.prepare(conn)
            plans.prepare(conn)
            publication.prepare(conn)
            conn.executemany("INSERT INTO editorial_space VALUES(?,?)",[("alpha","Alpha"),("beta","Beta")])
            self.old_cookie = "ig_panel_session=" + panel_login.create_session(conn,LEGACY)
        workspace = ws.Workspace(self.path)
        library = EditorialStore(Path(tmp.name)/"actual-media")
        self.asset = library.add_media(b"\x89PNG\r\n\x1a\nfixture","png")
        def resolver(business):
            if business != account_registry.PRIMARY_BUSINESS:
                raise LookupError("unexpected account")
            return library;

        class Handler(BaseHTTPRequestHandler):
            def transport_https(self):
                return self.headers.get("X-Forwarded-Proto") == "https"

            def respond(self,status,body,content_type,**kwargs):
                raw = body if isinstance(body,bytes) else body.encode()
                self.send_response(status)
                self.send_header("Content-Type",content_type)
                self.send_header("Content-Length",str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if not entry.handle(self,"GET",workspace,{"public_base_url":ORIGIN,"panel_password":LEGACY},resolver):
                    self.respond(404,"legacy unaffected","text/plain")

            def do_POST(self):
                if not entry.handle(self,"POST",workspace,{"public_base_url":ORIGIN,"panel_password":LEGACY},resolver):
                    self.respond(404,"legacy unaffected","text/plain")

            def log_message(self,*args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
        thread = threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self,method="GET",path=entry.PATH,fields=None,cookie="",override=None):
        h = {"Host":"workspace.example.test","X-Forwarded-Proto":"https","Cookie":cookie}
        body = None
        if method == "POST":
            h.update({"Origin":ORIGIN,"Content-Type":"application/x-www-form-urlencoded"})
            body = urlencode(fields or {})
        h.update(override or {})
        c = http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
        try:
            c.request(method,path,body,h)
            r = c.getresponse()
            return r.status,dict(r.getheaders()),r.read().decode(errors='replace')
        finally:
            c.close()

    def new_owner(self):
        csrf = panel_login.admin_csrf_token(self.old_cookie,LEGACY,"workspace:owner_setup")
        form = {"action":"setup","username":"marco","password":INDIVIDUAL,"csrf":csrf}
        self.assertEqual(self.call("POST",fields=form,cookie=self.old_cookie)[0],303)

    def login(self,user="marco"):
        status,headers,_ = self.call("POST",fields={"action":"login","username":user,"password":INDIVIDUAL})
        self.assertEqual(status,303)
        self.assertIn("Secure; SameSite=Strict",headers["Set-Cookie"])
        return headers["Set-Cookie"].split(";",1)[0]

    def test_requires_configured_https_origin_without_touching_legacy(self):
        self.assertEqual(self.call(override={"X-Forwarded-Proto":"http"})[0],421)
        self.assertEqual(self.call(override={"Host":"different.example.test"})[0],421)
        self.assertEqual(self.call("POST",fields={"action":"login"},override={"Origin":"https://other.example.test"})[0],403)
        self.assertIn("legacy unaffected",self.call(path="/panel")[2])

    def test_owner_setup_login_is_one_time_and_legacy_cookie_does_not_grant_workspace(self):
        self.assertIn("Primeiro acesso",self.call(cookie=self.old_cookie)[2])
        self.new_owner()
        old = self.call(cookie=self.old_cookie)[2]
        self.assertNotIn("Primeiro acesso",old)
        self.assertNotIn("Campanhas",old)
        self.assertIn("Campanhas",self.call(cookie=self.login())[2])

    def test_partner_scopes_and_plan_submission(self):
        self.new_owner()
        owner = self.login().split("=",1)[1]
        with ids.transaction(self.path,write=True) as conn:
            user = ids.create_user(conn,owner,"partner",ids.prepare_password(INDIVIDUAL))
            ids.replace_grants(conn,owner,user,"beta",[Action.VIEW,Action.CREATE])
        cookie = self.login("partner")
        token = cookie.split("=",1)[1]
        self.assertNotIn("Alpha",self.call(cookie=cookie)[2])
        self.assertEqual(self.call(path=entry.PATH+"?space=alpha",cookie=cookie)[0],403)
        p = {"action":"add","space":"beta","kind":"roadmap","title":"<fixture>","description":"Plano",
             "csrf":ws.csrf_token(token,"add:beta:roadmap")}
        self.assertEqual(self.call("POST",fields=p,cookie=cookie)[0],303)
        page = self.call(path=entry.PATH+"?space=beta&kind=roadmap",cookie=cookie)[2]
        self.assertIn("&lt;fixture&gt;",page)
        self.assertNotIn("<fixture>",page)

    def test_only_owner_can_manage_access_and_revocation_is_immediate(self):
        self.new_owner()
        owner_cookie = self.login()
        owner = owner_cookie.split("=",1)[1]
        create = {"action":"admin_user","username":"partner","password":INDIVIDUAL,
                  "scope":"beta","grant_view":"1","csrf":ws.csrf_token(owner,"admin:user")}
        self.assertEqual(self.call("POST",fields=create,cookie=owner_cookie)[0],303)
        self.assertIn("partner",self.call(path=entry.PATH+"?view=admin",cookie=owner_cookie)[2])
        partner = self.login("partner")
        self.assertEqual(self.call(path=entry.PATH+"?view=admin",cookie=partner)[0],403)
        with ids.transaction(self.path) as conn:
            uid = ids.login_record(conn,"partner")[0]
        revoke = {"action":"admin_revoke","user":uid,"csrf":ws.csrf_token(owner,"admin:revoke:"+uid)}
        self.assertEqual(self.call("POST",fields=revoke,cookie=owner_cookie)[0],303)
        self.assertNotIn("Beta",self.call(cookie=partner)[2])

    def test_owner_can_create_space_and_bind_existing_account_only_once(self):
        self.new_owner()
        owner_cookie = self.login()
        owner = owner_cookie.split("=",1)[1]
        create = {"action":"admin_space","name":"Third Brand","slug":"third","csrf":ws.csrf_token(owner,"admin:space")}
        self.assertEqual(self.call("POST",fields=create,cookie=owner_cookie)[0],303)
        bind = {"action":"admin_bind","space":"third","business":account_registry.PRIMARY_BUSINESS,
                "csrf":ws.csrf_token(owner,"admin:account")}
        self.assertEqual(self.call("POST",fields=bind,cookie=owner_cookie)[0],303)
        self.assertEqual(self.call("POST",fields={**bind,"space":"beta"},cookie=owner_cookie)[0],400)
        with ids.transaction(self.path) as conn:
            self.assertEqual(conn.execute("SELECT space_id FROM editorial_space_account").fetchall(),[("third",)])

    def test_plan_edit_history_stale_version_and_soft_delete_over_http(self):
        self.new_owner()
        cookie = self.login()
        token = cookie.split("=",1)[1]
        with ids.transaction(self.path,write=True) as conn:
            target = plans.create_record(conn,"beta","roadmap","Original",
                                         {"description":"Antes","unchanged":"preserve"},session=token)
        edit = {"action":"edit","space":"beta","kind":"roadmap","record":target,"version":"1",
                "title":"Revisado","description":"Depois","detail_goal":"Objetivo preservado","csrf":ws.csrf_token(token,"edit:beta:"+target)}
        self.assertEqual(self.call("POST",fields=edit,cookie=cookie)[0],303)
        self.assertEqual(self.call("POST",fields=edit,cookie=cookie)[0],400)
        with ids.transaction(self.path) as conn:
            self.assertEqual(plans.record_detail(conn,"beta",target,session=token)["content"]["unchanged"],"preserve")
        delete = {"action":"delete","space":"beta","kind":"roadmap","record":target,"version":"2",
                  "csrf":ws.csrf_token(token,"delete:beta:"+target)}
        self.assertEqual(self.call("POST",fields=delete,cookie=cookie)[0],303)
        page = self.call(path=entry.PATH+"?space=beta&kind=roadmap&record="+target,cookie=cookie)[2]
        for marker in ("Versão 1","Original","Versão 2","Revisado","Versão 3","excluído","Objetivo preservado"):
            self.assertIn(marker,page)
        self.assertNotIn("Revisado",self.call(path=entry.PATH+"?space=beta",cookie=cookie)[2])

    def test_preview_review_and_approval_follow_space_and_exact_media_over_http(self):
        self.new_owner()
        cookie = self.login()
        token = cookie.split("=",1)[1]
        business=account_registry.PRIMARY_BUSINESS
        with ids.transaction(self.path,write=True) as conn:
            conn.execute("INSERT INTO editorial_space_account VALUES(?,?)",(business,"beta"))
            road=plans.create_record(conn,"beta","roadmap","Lançamento",{},session=token)
        prefix=entry.PATH+"?"
        page=self.call(path=prefix+urlencode({"view":"pieces","space":"beta","business":business,"road":road}),cookie=cookie)
        self.assertEqual(page[0],200)
        self.assertIn(self.asset,page[2])
        asset = {"asset":self.asset,"space":"beta","business":business}
        self.assertEqual(self.call(path=prefix+urlencode(asset),cookie=cookie)[1]["Content-Type"],"image/png")
        self.assertEqual(self.call(path=prefix+urlencode({**asset,"space":"alpha"}),cookie=cookie)[0],400)
        f={"action":"piece_create","target":road,"space":"beta","business":business,"format":"feed",
           "media":self.asset,"caption":"Legenda revisão","at":"","csrf":ws.csrf_token(token,"piece:create:beta:"+road)}
        status,headers,_=self.call("POST",fields=f,cookie=cookie)
        self.assertEqual(status,303)
        location=headers["Location"]
        item=location.split("piece=")[1]
        self.assertIn("Enviar para revisão",self.call(path=location,cookie=cookie)[2])
        ref={"target":item,"space":"beta","business":business,"revision":"1"}
        self.assertEqual(self.call("POST",fields={**ref,"action":"piece_submit",
            "csrf":ws.csrf_token(token,"piece:submit:beta:"+item)},cookie=cookie)[0],303)
        with ids.transaction(self.path) as conn:
            digest=plans.get_piece(conn,"beta",item,session=token)["digest"]
        self.assertEqual(self.call("POST",fields={**ref,"action":"piece_approve","digest":digest,
            "csrf":ws.csrf_token(token,"piece:approve:beta:"+item)},cookie=cookie)[0],303)
        self.assertIn("Aprovado",self.call(path=location,cookie=cookie)[2])

    def test_owner_binds_agent_without_echo_and_switches_then_revokes(self):
        self.new_owner()
        cookie=self.login()
        token=cookie.split("=",1)[1]
        credential="cew1."+("A"*43)
        with ids.transaction(self.path) as conn:
            owner=ids.session_user(conn,token).id
        status,headers,body=self.call("POST",fields={"action":"admin_agent","user":owner,
            "credential":credential,"csrf":ws.csrf_token(token,"admin:agent:"+owner)},cookie=cookie)
        self.assertEqual(status,303)
        self.assertNotIn(credential,body)
        page=self.call(path=headers["Location"],cookie=cookie)[2]
        self.assertIn("desligadas",page);self.assertNotIn(credential,page)
        with ids.transaction(self.path) as conn:
            agent=ids.actor_for(conn,agent_token=credential[5:])[1]
            self.assertFalse(agent.approve_and_publish)
        self.assertEqual(self.call("POST",fields={"action":"admin_agent_publication","agent":agent.id,"enabled":"1",
            "csrf":ws.csrf_token(token,"admin:agent-publication:"+agent.id)},cookie=cookie)[0],303)
        with ids.transaction(self.path) as conn:
            self.assertTrue(ids.actor_for(conn,agent_token=credential[5:])[1].approve_and_publish)
        self.assertEqual(self.call("POST",fields={"action":"admin_agent_revoke","agent":agent.id,
            "csrf":ws.csrf_token(token,"admin:agent-revoke:"+agent.id)},cookie=cookie)[0],303)
        with ids.transaction(self.path) as conn:
            self.assertIsNone(ids.actor_for(conn,agent_token=credential[5:]))
