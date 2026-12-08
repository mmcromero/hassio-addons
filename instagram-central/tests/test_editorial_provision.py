import tempfile
import unittest
from pathlib import Path

import account_registry
import editorial_collaboration
import editorial_identity as ids
import editorial_provision
import panel_login


class EditorialProvisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "instagram.sqlite3"
        self.old = "legacy-panel-password-test-only"
        self.new = "new-owner-password-test-only"
        with ids.transaction(self.path, write=True) as conn:
            account_registry.prepare(conn)
            account_registry.ensure_primary(conn, "123456789012345")
            token = panel_login.create_session(conn, self.old)
            panel_login.prepare(conn)
        self.cookie = "ig_panel_session=" + token
        with ids.transaction(self.path, write=True) as conn:
            ids.prepare(conn)
            editorial_collaboration.prepare(conn)
            ids.prepare(conn)
            editorial_collaboration.prepare(conn)

    def test_legacy_owner_can_create_one_distinct_owner(self):
        owner = editorial_provision.provision_owner(self.path,self.cookie,self.old,"marco",self.new)
        with ids.transaction(self.path) as conn:
            self.assertEqual(ids.login_record(conn,"marco")[0], owner)
            self.assertTrue(ids.verify_password(self.new, ids.login_record(conn,"marco")))
            self.assertTrue(panel_login.valid_session(conn,self.cookie,self.old))
            self.assertEqual(conn.execute("SELECT instagram_account_id FROM instagram_accounts WHERE business_id=?",
                                          (account_registry.PRIMARY_BUSINESS,)).fetchone(),
                             ("123456789012345",))
        with self.assertRaises(PermissionError):
            editorial_provision.provision_owner(self.path,self.cookie,self.old,"other",self.new)

    def test_rejects_missing_session_wrong_password_and_password_reuse(self):
        with self.assertRaises(PermissionError):
            editorial_provision.provision_owner(self.path,"",self.old,"marco",self.new)
        with self.assertRaises(PermissionError):
            editorial_provision.provision_owner(self.path,self.cookie,"bad-legacy", "marco",self.new)
        with self.assertRaises(ValueError):
            editorial_provision.provision_owner(self.path,self.cookie,self.old,"marco",self.old)
        with ids.transaction(self.path) as conn:
            self.assertIsNone(ids.login_record(conn, "marco"))
