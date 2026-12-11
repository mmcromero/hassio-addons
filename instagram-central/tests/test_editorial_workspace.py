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
        return self.service.browser_token(self.old_cookie,self.old)

    def test_owner_session_requires_current_password_and_preserves_identity(self):
        self.assertIsNone(self.service.browser_token(self.old_cookie,self.old+"rotated"))
        owner = self.setup_login()
        self.assertTrue(self.service.context(owner)["owner"])
        self.assertEqual({s["id"] for s in self.service.context(owner)["spaces"]},{"one","two"})
        self.assertEqual(self.setup_login(),owner)
        with ids.transaction(self.path) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM editorial_person WHERE owner=1").fetchone()[0],1)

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

    def test_owner_identity_cannot_be_promoted_by_using_the_collaborator_cookie(self):
        token = self.setup_login()
        fake = {"Cookie":ui.COOKIE+"="+token}
        self.assertIsNone(self.service.browser_token(fake,self.old))
        self.assertIsNone(self.service.collaborator(fake))
        self.assertIsNone(self.service.browser_token(self.old_cookie,self.old+"rotated"))
        self.assertIn("Path=/; HttpOnly; Secure; SameSite=Strict", ui.session_cookie(token))
