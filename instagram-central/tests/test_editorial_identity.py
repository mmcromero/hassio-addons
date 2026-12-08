import sqlite3
import tempfile
import unittest
from pathlib import Path

import editorial_identity as ids
from editorial_access import Action


class EditorialIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = "demo-passphrase-for-tests-only"
        cls.verifier = ids.prepare_password(cls.password)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "editorial.sqlite"
        with ids.transaction(self.db, write=True) as conn:
            ids.prepare(conn)
            conn.executemany("INSERT INTO editorial_space VALUES(?,?)",
                             [("umdoislab", "UmDoisLab"), ("tudoe3d", "Tudo é 3D")])
            self.owner = ids.bootstrap_owner(conn, "marco", self.verifier)
            self.owner_session = ids.issue_verified_session(conn, ids.login_record(conn, "marco"))
            self.partner = ids.create_user(conn, self.owner_session, "partner", self.verifier)
            self.partner_session = ids.issue_verified_session(conn, ids.login_record(conn, "partner"))

    def test_verifier_and_expiration(self):
        with ids.transaction(self.db) as conn:
            record = ids.login_record(conn, "partner")
            self.assertTrue(ids.verify_password(self.password, record))
            self.assertFalse(ids.verify_password("another-long-password", record))
            self.assertFalse(ids.verify_password(self.password, None))
            self.assertNotIn(self.password, record[1])
            self.assertIsNone(ids.session_user(conn, self.partner_session, now=2**40))

    def test_scope_updates_are_independent_and_global_is_explicit(self):
        with ids.transaction(self.db, write=True) as conn:
            ids.replace_grants(conn,self.owner_session,self.partner,"umdoislab",[Action.VIEW])
            ids.replace_grants(conn,self.owner_session,self.partner,"tudoe3d",[Action.VIEW,Action.PUBLISH])
            self.assertIsNotNone(ids.authorized_actor(conn,Action.VIEW,"umdoislab",session=self.partner_session))
            self.assertIsNone(ids.authorized_actor(conn,Action.PUBLISH,"umdoislab",session=self.partner_session))
            self.assertIsNotNone(ids.authorized_actor(conn,Action.PUBLISH,"tudoe3d",session=self.partner_session))
            ids.replace_grants(conn,self.owner_session,self.partner,"tudoe3d",[])
            self.assertIsNone(ids.authorized_actor(conn,Action.VIEW,"tudoe3d",session=self.partner_session))
            self.assertIsNotNone(ids.authorized_actor(conn,Action.VIEW,"umdoislab",session=self.partner_session))
            ids.replace_grants(conn,self.owner_session,self.partner,None,[Action.VIEW])
            self.assertIsNotNone(ids.authorized_actor(conn,Action.VIEW,"tudoe3d",session=self.partner_session))
            ids.replace_grants(conn,self.owner_session,self.partner,None,[])
            self.assertIsNone(ids.authorized_actor(conn,Action.VIEW,"tudoe3d",session=self.partner_session))

    def test_only_active_owner_session_controls_access(self):
        with ids.transaction(self.db, write=True) as conn:
            with self.assertRaises(PermissionError):
                ids.create_user(conn, self.partner_session, "forbidden", self.verifier)
            with self.assertRaises(PermissionError):
                ids.bootstrap_owner(conn, "other", self.verifier)
            _, token = ids.issue_agent(conn, self.owner_session, self.owner)
            with self.assertRaises(PermissionError):
                ids.create_user(conn, token, "forbidden", self.verifier)

    def test_agent_switch_is_live_and_rotation_blocks_old_key(self):
        with ids.transaction(self.db, write=True) as conn:
            ids.replace_grants(conn, self.owner_session, self.partner, "tudoe3d",
                               [Action.APPROVE, Action.PUBLISH])
            agent, token = ids.issue_agent(conn, self.owner_session, self.partner)
            for action in (Action.APPROVE, Action.PUBLISH):
                self.assertIsNone(ids.authorized_actor(conn, action, "tudoe3d", agent_token=token))
            ids.set_agent_publication(conn, self.owner_session, agent, True)
            for action in (Action.APPROVE, Action.PUBLISH):
                self.assertEqual(ids.authorized_actor(conn, action, "tudoe3d", agent_token=token)[1].id, agent)
                self.assertIsNone(ids.authorized_actor(conn, action, "umdoislab", agent_token=token))
            ids.set_agent_publication(conn, self.owner_session, agent, False)
            self.assertIsNone(ids.authorized_actor(conn, Action.PUBLISH, "tudoe3d", agent_token=token))
            ids.issue_agent(conn, self.owner_session, self.partner)
            self.assertIsNone(ids.actor_for(conn, agent_token=token))

    def test_revocation_keeps_history_and_invalidates_both_methods(self):
        with ids.transaction(self.db, write=True) as conn:
            agent_id, token = ids.issue_agent(conn, self.owner_session, self.partner)
            self.assertIsNone(ids.actor_for(conn, session=self.partner_session, agent_token=token))
            ids.revoke_user(conn, self.owner_session, self.partner)
            self.assertIsNone(ids.actor_for(conn, agent_token=token))
            self.assertIsNone(ids.actor_for(conn, session=self.partner_session))
            self.assertIsNone(ids.login_record(conn, "partner"))
            self.assertEqual(conn.execute(
                "SELECT enabled FROM editorial_agent WHERE id=?", (agent_id,)).fetchone(), (0,))
            events = conn.execute("SELECT event FROM editorial_access_audit").fetchall()
            self.assertIn(("user_revoked",), events)
            self.assertIn(("user_created",), events)

    def test_mutation_and_audit_roll_back_together(self):
        with self.assertRaises(RuntimeError):
            with ids.transaction(self.db, write=True) as conn:
                ids.create_user(conn, self.owner_session, "not-saved", self.verifier)
                raise RuntimeError("rollback")
        with ids.transaction(self.db) as conn:
            self.assertIsNone(ids.login_record(conn, "not-saved"))
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM editorial_access_audit").fetchone(), (2,))


if __name__ == "__main__":
    unittest.main()
