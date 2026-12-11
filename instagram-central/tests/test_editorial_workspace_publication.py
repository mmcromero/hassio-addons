from datetime import datetime,timezone
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from PIL import Image
import account_registry
from editorial_access import Action
import editorial_collaboration as plans
from editorial_core import EditorialError, EditorialStore
import editorial_identity as ids
from editorial_publishing import PublisherHub
import editorial_workspace_publication as bridge


class SimulatedMeta:
    def __init__(self):
        self.creates=0
        self.publishes=0
    def check_limit(self): pass
    def create(self, fields):
        self.creates+=1
        return "19000000000000001"
    def status(self, container): return "FINISHED"
    def publish(self, container):
        self.publishes+=1
        return "18000000000000001"
    def permalink(self, remote): return "https://www.instagram.com/p/simulated/"


class WorkspacePublicationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name); self.path=self.root/"central.sqlite"
        self.account=account_registry.PRIMARY_BUSINESS
        self.number="17841400000000001"
        self.store=EditorialStore(self.root/"account")
        image=BytesIO();Image.new("RGB",(640,800),"red").save(image,"PNG")
        self.image=self.store.add_media(image.getvalue(),"png")
        import hashlib
        self.refs=[{"id":self.account+":"+self.image,"sha256":hashlib.sha256(image.getvalue()).hexdigest()}]
        with ids.transaction(self.path,write=True) as conn:
            account_registry.prepare(conn); account_registry.ensure_primary(conn,self.number)
            ids.prepare(conn); plans.prepare(conn);bridge.prepare(conn)
            conn.execute("INSERT INTO editorial_space VALUES('alpha','Alpha')")
            conn.execute("INSERT INTO editorial_space_account VALUES(?,?)",(self.account,"alpha"))
            verifier=ids.prepare_password("synthetic-editorial-only")
            own=ids.bootstrap_owner(conn,"marco",verifier)
            self.owner=ids.issue_verified_session(conn,ids.login_record(conn,"marco"))
            self.aid,self.token=ids.issue_agent(conn,self.owner,own)
            road=plans.create_record(conn,"alpha","roadmap","Roteiro",{},session=self.owner)
            self.piece=plans.create_piece(conn,"alpha",road,"feed",self.refs,"Legenda",None,session=self.owner)
            plans.submit_piece(conn,"alpha",self.piece,1,session=self.owner)
            self.digest=plans.get_piece(conn,"alpha",self.piece,session=self.owner)["digest"]
            plans.approve_piece(conn,"alpha",self.piece,1,self.digest,session=self.owner)
        self.now=1800000000
        self.fake=SimulatedMeta()
        cfg={"business_id":self.account,"instagram_account_id":self.number,"instagram_expected_username":"umdoislab",
             "meta_app_id":"17830000000000000","meta_graph_version":"v27.0","meta_app_secret":"fixture-secret"}
        credential={"business_id":self.account,"account_id":self.number,"username":"umdoislab","verified_at":1,
                    "access_token":"fixture-only-token"}
        self.hub=PublisherHub(lambda _:cfg,lambda _:credential,lambda _:self.store,lambda:[self.account],
                              type("Delivery",(),{"issue":lambda *_:"https://example.test/fake"})(),
                              api_factory=lambda *_:self.fake,checker=lambda *_,**kwargs:{"origin":"https://example.test","stories":True},clock=lambda:self.now,
                              workspace_guard=lambda business,ticket,post,when:
                                  bridge.guard(self.path,lambda _:self.store,business,ticket,post,when))

    def flag(self,value):
        with ids.transaction(self.path,write=True) as conn:
            ids.set_agent_publication(conn,self.owner,self.aid,value)

    def enqueue(self,**credential):
        return bridge.enqueue(self.path,lambda _:self.store,self.hub,"alpha",self.piece,1,self.digest,**credential)

    def test_human_can_enqueue_once_and_only_worker_publishes(self):
        receipt=self.enqueue(session=self.owner)
        second=self.enqueue(session=self.owner)
        self.assertEqual(receipt["publicationId"],second["publicationId"])
        self.assertFalse(receipt["published"]);self.assertEqual(self.fake.publishes,0)
        for _ in range(8):
            self.hub.step(self.account);self.now+=6
        self.assertEqual(self.fake.publishes,1)
        self.assertTrue(self.enqueue(session=self.owner)["published"])
        receipt=bridge.receipt(self.path,lambda _:self.store,"alpha",self.piece,session=self.owner)
        self.assertEqual(receipt["id"],second["publicationId"])
        self.assertEqual(receipt["state"],"published")

    def test_off_denies_and_switch_off_before_dispatch_prevents_meta_effect(self):
        with self.assertRaises(PermissionError):
            self.enqueue(agent_token=self.token)
        self.flag(True)
        post=self.enqueue(agent_token=self.token)["publicationId"]
        for _ in range(3):
            self.hub.step(self.account);self.now+=6
        self.flag(False)
        self.hub.step(self.account)
        self.assertEqual(self.fake.publishes,0)
        self.assertEqual(self.hub._post(self.store,post)["state"],"failed")

    def test_revised_workspace_blocks_worker_and_legacy_queue_cannot_bypass(self):
        post=self.enqueue(session=self.owner)["publicationId"]
        with self.assertRaises(EditorialError):
            self.hub.queue(self.account,post,self.hub._post(self.store,post)["version"])
        with ids.transaction(self.path,write=True) as conn:
            plans.revise_piece(conn,"alpha",self.piece,1,"feed",self.refs,"Alterada",None,session=self.owner)
        self.hub.step(self.account)
        self.assertEqual(self.fake.creates,0);self.assertEqual(self.fake.publishes,0)

    def test_workspace_scheduling_waits_for_approved_time(self):
        at=datetime.fromtimestamp(self.now+120,timezone.utc).isoformat()
        with ids.transaction(self.path,write=True) as conn:
            plans.revise_piece(conn,"alpha",self.piece,1,"feed",self.refs,"Legenda",at,session=self.owner)
            plans.submit_piece(conn,"alpha",self.piece,2,session=self.owner)
            digest=plans.get_piece(conn,"alpha",self.piece,session=self.owner)["digest"]
            plans.approve_piece(conn,"alpha",self.piece,2,digest,session=self.owner)
        item=bridge.enqueue(self.path,lambda _:self.store,self.hub,"alpha",self.piece,2,digest,session=self.owner)
        self.assertEqual(item["state"],"scheduled")
        self.assertFalse(self.hub.step(self.account))
        self.now+=120
        for _ in range(8):
            self.hub.step(self.account);self.now+=6
        self.assertEqual(self.fake.publishes,1)
