import tempfile
import unittest
from pathlib import Path

import editorial_collaboration as store
import editorial_identity as ids
from editorial_access import Action


class EditorialCollaborationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verifier = ids.prepare_password("editorial-for-tests-only")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "editorial.sqlite"
        with ids.transaction(self.db, write=True) as conn:
            ids.prepare(conn)
            store.prepare(conn)
            conn.executemany("INSERT INTO editorial_space VALUES(?,?)", [("a","Brand A"),("b","Brand B")])
            ids.bootstrap_owner(conn, "owner", self.verifier)
            self.owner = ids.issue_verified_session(conn, ids.login_record(conn,"owner"))
            self.partner_id = ids.create_user(conn,self.owner,"partner",self.verifier)
            self.partner = ids.issue_verified_session(conn,ids.login_record(conn,"partner"))
            ids.replace_grants(conn,self.owner,self.partner_id,"b",
                               [Action.VIEW,Action.CREATE,Action.EDIT,Action.DELETE,Action.APPROVE])
        self.media = [{"id":"test-media","sha256":"1"*64}]

    def test_scope_is_checked_for_list_lookup_and_foreign_parent(self):
        with ids.transaction(self.db, write=True) as conn:
            a = store.create_record(conn,"a","roadmap","Plan A",{},session=self.owner)
            p = store.create_piece(conn,"a",a,"feed",self.media,"caption",None,session=self.owner)
            with self.assertRaises(PermissionError):
                store.list_records(conn,"a","roadmap",session=self.partner)
            with self.assertRaises(PermissionError):
                store.get_piece(conn,"a",p,session=self.partner)
            with self.assertRaises(LookupError):
                store.get_piece(conn,"b",p,session=self.partner)
            with self.assertRaises(LookupError):
                store.create_piece(conn,"b",a,"feed",self.media,"caption",None,session=self.partner)

    def test_review_and_exact_version_then_edit_invalidates(self):
        with ids.transaction(self.db, write=True) as conn:
            b = store.create_record(conn,"b","roadmap","Plan B",{},session=self.partner)
            p = store.create_piece(conn,"b",b,"story",self.media,"caption",None,session=self.partner)
            d = store.get_piece(conn,"b",p,session=self.partner)["digest"]
            with self.assertRaises(LookupError):
                store.approve_piece(conn,"b",p,1,d,session=self.partner)
            store.submit_piece(conn,"b",p,1,session=self.partner)
            with self.assertRaises(LookupError):
                store.approve_piece(conn,"b",p,1,"0"*64,session=self.partner)
            store.approve_piece(conn,"b",p,1,d,session=self.partner)
            self.assertIsNotNone(store.get_piece(conn,"b",p,session=self.partner)["approval"])
            self.assertEqual(store.revise_piece(conn,"b",p,1,"story",self.media,"caption",
                                               "2026-12-17T18:30:00-03:00",session=self.partner),2)
            head = store.get_piece(conn,"b",p,session=self.partner)
            self.assertEqual(head["state"],"production")
            self.assertIsNone(head["approval"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM collaboration_approval").fetchone(),(1,))

    def test_agent_switch_gates_approval_and_distinguishes_the_actor(self):
        with ids.transaction(self.db, write=True) as conn:
            b = store.create_record(conn,"b","roadmap","Plan B",{},session=self.partner)
            p = store.create_piece(conn,"b",b,"reel",self.media,"caption",None,session=self.partner)
            store.submit_piece(conn,"b",p,1,session=self.partner)
            d = store.get_piece(conn,"b",p,session=self.partner)["digest"]
            agent_id,token = ids.issue_agent(conn,self.owner,self.partner_id)
            with self.assertRaises(PermissionError):
                store.approve_piece(conn,"b",p,1,d,agent_token=token)
            ids.set_agent_publication(conn,self.owner,agent_id,True)
            store.approve_piece(conn,"b",p,1,d,agent_token=token)
            self.assertEqual(store.get_piece(conn,"b",p,session=self.partner)["approval"][:2],
                             (self.partner_id,agent_id))

    def test_edit_and_delete_are_audited_and_check_version(self):
        with ids.transaction(self.db, write=True) as conn:
            d = store.create_record(conn,"b","decision","Decision",{"reason":"initial"},session=self.partner)
            self.assertEqual(store.edit_record(conn,"b",d,1,"Decision",{"reason":"changed"},session=self.partner),2)
            with self.assertRaises(LookupError):
                store.delete_record(conn,"b",d,1,session=self.partner)
            store.delete_record(conn,"b",d,2,session=self.partner)
            self.assertEqual(store.list_records(conn,"b","decision",session=self.partner),[])
            self.assertEqual(conn.execute("SELECT event FROM editorial_access_audit WHERE target_id=? ORDER BY id",
                                          (d,)).fetchall(),
                             [("record_created",),("record_edited",),("record_deleted",)])

    def test_relationships_are_typed_local_and_idempotent(self):
        with ids.transaction(self.db, write=True) as conn:
            other = store.create_record(conn,"a","roadmap","Hidden",{},session=self.owner)
            road = store.create_record(conn,"b","roadmap","Plan",{},session=self.partner)
            campaign = store.create_record(conn,"b","campaign","Launch",{},session=self.partner)
            decision = store.create_record(conn,"b","decision","Keep theme",{},session=self.partner)
            with self.assertRaises(LookupError):
                store.link_records(conn,"b",campaign,other,session=self.partner)
            with self.assertRaises(ValueError):
                store.link_records(conn,"b",road,campaign,session=self.partner)
            self.assertTrue(store.link_records(conn,"b",campaign,road,session=self.partner))
            self.assertFalse(store.link_records(conn,"b",campaign,road,session=self.partner))
            self.assertTrue(store.link_records(conn,"b",decision,campaign,session=self.partner))
            self.assertEqual(store.list_record_links(conn,"b",campaign,session=self.partner)[0]["id"],road)
            store.delete_record(conn,"b",road,1,session=self.partner)
            self.assertEqual(store.list_record_links(conn,"b",campaign,session=self.partner),[])

if __name__ == "__main__":
    unittest.main()
