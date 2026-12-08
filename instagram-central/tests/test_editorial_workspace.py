import tempfile
import unittest
from pathlib import Path

import editorial_access as access
import editorial_collaboration as plans
import editorial_identity as ids
import editorial_workspace as ui
import panel_login


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "workspace.db"
        self.service = ui.Workspace(self.path)
        self.old = "fixture-legacy-password-only"
        self.pin = "fixture-individual-password-only"
        with ids.transaction(self.path, write=True) as conn:
            ids.prepare(conn)
            plans.prepare(conn)
            tok = panel_login.create_session(conn, self.old)
            self.old_cookie = {"Cookie": "ig_panel_session=" + tok}
            conn.executemany("INSERT INTO editorial_space VALUES(?,?)",
                             [("one","UmDoisLab"),("two","Tudo é 3D")])

    def setup_login(self):
        csrf = panel_login.admin_csrf_token(self.old_cookie["Cookie"],self.old,"workspace:owner_setup")
        self.service.setup_owner(self.old_cookie,self.old,"marco",self.pin,csrf)
        return self.service.login("marco",self.pin,"owner-test")

    def test_first_setup_requires_legacy_csrf_not_just_cookie(self):
        with self.assertRaises(PermissionError):
            self.service.setup_owner(self.old_cookie,self.old,"marco",self.pin,"0"*64)
        owner = self.setup_login()
        self.assertTrue(self.service.context(owner)["owner"])
        self.assertEqual({s["id"] for s in self.service.context(owner)["spaces"]},{"one","two"})

    def test_partner_sees_only_granted_workspace_and_csrf_matches_action(self):
        owner = self.setup_login()
        with ids.transaction(self.path, write=True) as conn:
            partner = ids.create_user(conn,owner,"partner",ids.prepare_password(self.pin))
            ids.replace_grants(conn,owner,partner,"two",[access.Action.VIEW,access.Action.CREATE])
        token = self.service.login("partner",self.pin,"partner-test")
        self.assertEqual([s["id"] for s in self.service.context(token)["spaces"]],["two"])
        with self.assertRaises(PermissionError):
            self.service.list_plan(token,"one","roadmap")
        with self.assertRaises(PermissionError):
            self.service.add_plan(token,"two","roadmap","Plan",{},ui.csrf_token(token,"add:one:roadmap"))
        self.service.add_plan(token,"two","roadmap","Plan",{},ui.csrf_token(token,"add:two:roadmap"))
        self.assertEqual(self.service.list_plan(token,"two","roadmap")[0]["title"],"Plan")

    def test_individual_cookie_and_logout_leave_legacy_session_separate(self):
        token = self.setup_login()
        self.assertIn("; HttpOnly; Secure; SameSite=Strict", ui.session_cookie(token))
        self.assertIsNone(ui.session_token(self.old_cookie))
        self.assertEqual(ui.session_token({"Cookie":ui.COOKIE+"="+token}),token)
        self.service.logout(token,ui.csrf_token(token,"logout"))
        with self.assertRaises(PermissionError):
            self.service.context(token)
        with ids.transaction(self.path) as conn:
            self.assertTrue(panel_login.valid_session(conn,self.old_cookie["Cookie"],self.old))
