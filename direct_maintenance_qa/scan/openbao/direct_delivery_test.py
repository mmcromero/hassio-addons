import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from credential_lifecycle import Lifecycle
from credential_journal import CredentialJournal
from credential_lifecycle_test import Vault
from direct_delivery import DirectDelivery
from portal_grants import PortalGrants
from provision import digest

class DirectTests(unittest.TestCase):
    def test_lifecycle_and_restart(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            journal=CredentialJournal(directory)
            vault=Vault([])
            delivery=DirectDelivery.__new__(DirectDelivery)
            store={}
            def call(operation,meta,**extra):
                lid=meta["lease_id"]
                if operation=="deliver":
                    assert digest(extra["bearer"])==meta["token_hash"]
                    store[lid]=extra["bearer"]
                    return delivery.receipt(meta)
                if operation=="inspect":
                    assert lid in store
                    return delivery.receipt(meta)
                if operation=="remove":
                    store.pop(lid,None)
                    return {"state":"consumer_absent"}
                raise AssertionError(operation)
            delivery._call=call
            deny=Mock(return_value=True)
            grants=PortalGrants(directory,"poc-kanban-mcp-001",deny,consumer="portal-direct")
            contract=grants.contract(delivery,120)
            lifecycle=Lifecycle(vault,"issuer","revoker",lambda m:"reader:"+m["lease_id"],lambda m:True,journal)
            meta=lifecycle.start(contract,"portal-direct",operation_id="a"*32)
            receipt=lifecycle.deliver(contract,"portal-direct",meta["lease_id"])
            self.assertEqual(receipt,delivery.receipt(meta))
            token=store[meta["lease_id"]]
            self.assertNotIn(token,repr(journal.read(meta["lease_id"])))
            self.assertNotIn(token,(directory/"kanban-grants.json").read_text())
            store.clear()
            self.assertEqual(lifecycle.restore_direct_consumer(contract,"portal-direct",meta["lease_id"]),receipt)
            self.assertEqual(store[meta["lease_id"]],token)
            lifecycle.revoke(contract,"portal-direct",meta["lease_id"])
            self.assertEqual(grants.read_active(),[])
            self.assertEqual(store,{})
            self.assertEqual(journal.read(meta["lease_id"])[1],"destroyed")
            with self.assertRaises(ValueError):
                lifecycle.restore_direct_consumer(contract,"portal-direct",meta["lease_id"])
    def test_mismatched_receipt_rejected(self):
        delivery=DirectDelivery.__new__(DirectDelivery)
        meta={"lease_id":"a"*32,"consumer":"portal-direct","token_hash":digest("b"*64),"expires_at":1}
        delivery._call=Mock(return_value={"credential_id":"wrong"})
        with self.assertRaises(ValueError):
            delivery.provision(meta,"b"*64)
        with self.assertRaises(ValueError):
            delivery.revoke(meta,delivery.receipt(meta),False)

if __name__=="__main__":unittest.main()
