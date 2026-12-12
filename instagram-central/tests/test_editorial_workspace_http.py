import http.client
from email.message import Message
from io import BytesIO
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.parse import urlencode
from unittest.mock import Mock, patch
import json
import server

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

        cfg = {"public_base_url":ORIGIN,"panel_password":LEGACY,"instagram_account_id":"123456789012345"}
        for name,value in {
            "settings":lambda: cfg, "DATA_DIR":Path(tmp.name), "DB_PATH":self.path,
            "multi_store":resolver,"editorial_store_for_business":resolver,
        }.items():
            override = patch.object(server,name,value)
            override.start()
            self.addCleanup(override.stop)

        class Handler(server.Handler):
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
            headers=dict(r.getheaders())
            headers["auth_cookie"]=next((val.split(";",1)[0] for key,val in r.getheaders()
                if key.lower()=="set-cookie" and val.split(";",1)[0].split("=",1)[-1]),"")
            return r.status,headers,r.read().decode(errors='replace')
        finally:
            c.close()

    def new_owner(self):
        self.assertEqual(self.call(cookie=self.old_cookie)[0],200)

    def login(self,user="admin"):
        status,headers,_ = self.call("POST",path="/auth/login",
            fields={"username":user,"password":LEGACY if user=="admin" else INDIVIDUAL})
        self.assertEqual(status,303)
        if user=="admin":
            self.assertEqual(self.call(cookie=headers["auth_cookie"])[0],200)
        # Select the nonempty cookie from the response (the alternate is cleared).
        return headers["auth_cookie"]

    def test_requires_configured_https_origin_without_touching_legacy(self):
        self.assertEqual(self.call(override={"X-Forwarded-Proto":"http"})[0],421)
        self.assertEqual(self.call(override={"Host":"different.example.test"})[0],421)
        status, _, body = self.call("POST", fields={"action": "login", "note": "a" * 20000},
                                     override={"Origin": "https://other.example.test"})
        self.assertEqual(status, 403)
        self.assertIn("Acesso não permitido", body)
        self.assertIn("Um só acesso",self.call(path="/panel")[2])

    def test_rejected_origin_drains_body_before_reply_without_dispatch(self):
        form = b"action=login"
        handler = Mock(path=entry.PATH, headers=Message(), rfile=BytesIO(form))
        handler.headers["Host"] = "workspace.example.test"
        handler.headers["Origin"] = "https://other.example.test"
        handler.headers["Content-Length"] = str(len(form))
        handler.transport_https.return_value = True
        handler.connection.gettimeout.return_value = None
        service = Mock()

        def respond(status, *_):
            self.assertEqual(status, 403)
            self.assertEqual(handler.rfile.tell(), len(form))

        handler.respond.side_effect = respond
        self.assertTrue(entry.handle(handler, "POST", service, {"public_base_url": ORIGIN}))
        handler.respond.assert_called_once()
        self.assertEqual(service.mock_calls, [])
        handler.connection.settimeout.assert_called()
        self.assertEqual(handler.connection.settimeout.call_args.args, (None,))

    def test_first_owner_visit_reuses_verified_existing_accounts_without_setup(self):
        with ids.transaction(self.path,write=True) as conn:
            conn.execute("DELETE FROM editorial_space")
            second=account_registry.provision(conn,"tudoe3d","Tudo é 3D")
            account_registry.bind_verified(conn,second,"98765432109876","tudoe3d")
            pending=account_registry.provision(conn,"pendente","Sem verificação")
        self.new_owner()
        self.new_owner()
        with ids.transaction(self.path) as conn:
            bindings=dict(conn.execute("SELECT business_id,space_id FROM editorial_space_account"))
            self.assertEqual(bindings,{"umdoislab":"umdoislab",second:second})
            self.assertNotIn(pending,bindings)

    def test_same_owner_login_and_same_session_in_both_areas(self):
        status,headers,_ = self.call()
        self.assertEqual(status,303)
        self.assertTrue(headers["Location"].startswith("/panel?return_to="))
        old = self.call(cookie=self.old_cookie)[2]
        self.assertNotIn("Primeiro acesso",old)
        self.assertIn("Campanhas",old)
        fresh=self.login()
        self.assertIn("Campanhas",self.call(cookie=fresh)[2])
        self.assertEqual(self.call(path="/editorial/",cookie=fresh)[0],200)
        self.assertIn("Planejamento e colaboração",self.call(path="/editorial/",cookie=fresh)[2])
        self.assertEqual(self.call("POST",path="/auth/logout",cookie=fresh)[0],303)
        self.assertEqual(self.call(cookie=fresh)[0],303)
        self.assertEqual(self.call(path="/editorial/api/state",cookie=fresh)[0],403)

    def test_collaborator_same_session_for_planning_and_scoped_editorial(self):
        self.new_owner()
        owner=self.old_cookie.split("=")[1]
        with ids.transaction(self.path,write=True) as conn:
            user=ids.create_user(conn,owner,"partner",ids.prepare_password(INDIVIDUAL))
            ids.replace_grants(conn,owner,user,"beta",[Action.VIEW,Action.CREATE])
            ids.replace_grants(conn,owner,user,"alpha",[Action.VIEW,Action.PUBLISH])
            conn.execute("INSERT INTO editorial_space_account VALUES(?,?)",(account_registry.PRIMARY_BUSINESS,"beta"))
        cookie=self.login("partner")
        self.assertEqual(self.call(cookie=cookie)[0],200)
        status,_,body=self.call(path="/editorial/",cookie=cookie)
        self.assertEqual(status,200)
        self.assertIn('data-editorial-member="true"',body)
        self.assertEqual(self.call(path="/editorial/api/state",cookie=cookie)[0],200)
        self.assertEqual(self.call(path="/accounts/outro/editorial/api/state",cookie=cookie)[0],403)
        self.assertEqual(self.call(path="/accounts",cookie=cookie)[0],403)
        self.assertEqual(self.call(path="/panel/workspace?view=admin",cookie=cookie)[0],403)
        self.assertEqual(self.call("POST",path="/editorial/api/drafts",cookie=cookie,fields={})[0],403)
        token=cookie.split("=")[1]
        with ids.transaction(self.path) as conn:
            self.assertIsNotNone(ids.authorized_actor(conn,Action.PUBLISH,"alpha",session=token))
            self.assertIsNone(ids.authorized_actor(conn,Action.PUBLISH,"beta",session=token))
        self.assertEqual(self.call("POST",path="/auth/logout",cookie=cookie)[0],303)
        self.assertEqual(self.call(cookie=cookie)[0],303)
        self.assertEqual(self.call(path="/editorial/api/state",cookie=cookie)[0],403)

    def test_workspace_logout_closes_both_areas(self):
        self.new_owner()
        token=self.old_cookie.split("=")[1]
        status,_,_=self.call("POST",cookie=self.old_cookie,
              fields={"action":"logout","csrf":ws.csrf_token(token,"logout")})
        self.assertEqual(status,303)
        self.assertEqual(self.call(cookie=self.old_cookie)[0],303)
        self.assertEqual(self.call(path="/editorial/api/state",cookie=self.old_cookie)[0],403)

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
