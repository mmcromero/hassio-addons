from pathlib import Path
import tempfile
import unittest

import account_registry
from editorial_access import Action
import editorial_collaboration as plans
from editorial_core import EditorialStore
import editorial_identity as ids
import editorial_workspace as ws
import editorial_workspace_pieces as pieces


class WorkspacePiecesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/"ig.sqlite"
        with ids.transaction(self.path,write=True) as conn:
            account_registry.prepare(conn)
            account_registry.ensure_primary(conn,"123456789012345")
            ids.prepare(conn)
            plans.prepare(conn)
            conn.executemany("INSERT INTO editorial_space VALUES(?,?)",[("alpha","Alpha"),("beta","Beta")])
            self.account = account_registry.PRIMARY_BUSINESS
            conn.execute("INSERT INTO editorial_space_account VALUES (?,?)",(self.account,"alpha"))
            verifier = ids.prepare_password("editorial-test-owner-only")
            ids.bootstrap_owner(conn,"marco",verifier)
            self.owner = ids.issue_verified_session(conn,ids.login_record(conn,"marco"))
            pid = ids.create_user(conn,self.owner,"partner",verifier)
            ids.replace_grants(conn,self.owner,pid,"beta",[Action.VIEW,Action.CREATE])
            self.partner = ids.issue_verified_session(conn,ids.login_record(conn,"partner"))
            self.road = plans.create_record(conn,"alpha","roadmap","Plan",{},session=self.owner)
        self.store = EditorialStore(self.root/"actual-media-store")
        self.image = self.store.add_media(b"\x89PNG\r\n\x1a\nfixture","png")

    def resolve(self, business):
        self.assertEqual(business,self.account)
        return self.store

    def create(self):
        return pieces.create(self.path,self.resolve,self.owner,"alpha",self.road,self.account,
                             "feed",[self.image],"caption",None,
                             ws.csrf_token(self.owner,"piece:create:alpha:"+self.road))

    def test_asset_access_requires_both_membership_and_account_binding(self):
        self.assertEqual(pieces.list_catalog(self.path,self.resolve,self.owner,"alpha",self.account)[0]["id"],self.image)
        with self.assertRaises(PermissionError):
            pieces.read_asset(self.path,self.resolve,self.partner,"alpha",self.account,self.image)
        with self.assertRaises(LookupError):
            pieces.read_asset(self.path,self.resolve,self.partner,"beta",self.account,self.image)

    def test_can_review_verified_media_and_approve_only_exact_version(self):
        piece = self.create()
        pieces.review(self.path,self.resolve,self.owner,"alpha",piece,1,ws.csrf_token(self.owner,"piece:submit:alpha:"+piece))
        with ids.transaction(self.path) as conn:
            d = plans.get_piece(conn,"alpha",piece,session=self.owner)["digest"]
        with self.assertRaises(LookupError):
            pieces.review(self.path,self.resolve,self.owner,"alpha",piece,2,
                          ws.csrf_token(self.owner,"piece:approve:alpha:"+piece),approve_digest=d)
        pieces.review(self.path,self.resolve,self.owner,"alpha",piece,1,
                      ws.csrf_token(self.owner,"piece:approve:alpha:"+piece),approve_digest=d)
        with ids.transaction(self.path) as conn:
            self.assertEqual(plans.get_piece(conn,"alpha",piece,session=self.owner)["state"],"approved")
