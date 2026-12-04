import tempfile,unittest
from pathlib import Path
from credential_lifecycle import Contract
from portal_grants import PortalGrants
from provision import Request,prepare_issue

TARGETS=[
 {"contract_id":"kanban-direct-21","project_id":"poc-kanban-mcp-001","actor":"homologacao-17",
  "repository":"mmcromero/poc-kanban-mcp-001","repository_id":"R_kgDOWD-y9Q","audience":"portal-governanca",
  "endpoint":"/internal/kanban-mcp","operations":["discover","get_board","get_card","verify"],"ttl":300},
 {"contract_id":"kanban-g6-isolated","project_id":"poc-kanban-mcp-g6-002","actor":"homologacao-g6-17",
  "repository":"mmcromero/poc-kanban-mcp-g6-002","repository_id":"R_kgDOWGHK8w","audience":"kanban-g6-isolated",
  "endpoint":"/internal/kanban-mcp","operations":["discover","get_board","get_card","verify","ensure_board"],"ttl":300},
]
class PortalGrantsTests(unittest.TestCase):
 def test_targets_isolated_and_revoke_independently(self):
  with tempfile.TemporaryDirectory() as tmp:
   grants=PortalGrants(Path(tmp),None,lambda _meta:True,consumer="portal-direct",targets=TARGETS);delivery=object()
   with self.assertRaises(ValueError):grants.contract(delivery)
   contracts={t["contract_id"]:grants.contract(delivery,target_id=t["contract_id"]) for t in TARGETS};issued={}
   for cid,contract in contracts.items():
    meta,token=prepare_issue(contract.request,contract_hash=contract.binding());issued[cid]=(meta,token);grants.publish(meta)
   self.assertEqual(len(grants.read_active()),2)
   self.assertEqual([g["repository"] for g in grants.read_active("kanban-direct-21")],["mmcromero/poc-kanban-mcp-001"])
   self.assertEqual([g["repository"] for g in grants.read_active("kanban-g6-isolated")],["mmcromero/poc-kanban-mcp-g6-002"])
   stored=grants.path.read_text()
   for meta,token in issued.values():self.assertNotIn(token,stored);self.assertIn(meta["token_hash"],stored)
   self.assertTrue(grants.deny(issued["kanban-g6-isolated"][0]))
   self.assertEqual(grants.read_active("kanban-g6-isolated"),[])
   self.assertEqual(len(grants.read_active("kanban-direct-21")),1)
   with self.assertRaises(ValueError):grants.publish(dict(issued["kanban-g6-isolated"][0],contract_hash="f"*64))
 def test_legacy_binding_unchanged(self):
  with tempfile.TemporaryDirectory() as tmp:
   delivery=object();grants=PortalGrants(Path(tmp),"poc-kanban-mcp-001",lambda _meta:True,consumer="portal-direct")
   self.assertEqual(grants._scope(),{"actor":"homologacao-17","projectId":"poc-kanban-mcp-001",
    "repository":"mmcromero/poc-kanban-mcp-001","repositoryId":"R_kgDOWD-y9Q",
    "operations":["discover","get_board","get_card","verify"]})
   actual=grants.contract(delivery,120)
   expected=Contract(Request("portal-kanban-mcp","portal-direct","portal-governanca",120),grants,delivery,
    "kanban-direct-21",("homologacao-17","poc-kanban-mcp-001","mmcromero/poc-kanban-mcp-001","R_kgDOWD-y9Q",
    "/internal/kanban-mcp","discover","get_board","get_card","verify"))
   self.assertEqual(actual.binding(),expected.binding())
 def test_legacy_constructor_remains_pinned_to_pilot_project(self):
  with tempfile.TemporaryDirectory() as tmp:
   with self.assertRaises(ValueError):
    PortalGrants(Path(tmp),"wrong",lambda _meta:True,consumer="portal-direct")

 def test_legacy_n8n_fixture_project_remains_pinned(self):
  with tempfile.TemporaryDirectory() as tmp:
   PortalGrants(Path(tmp),"fixture-21",lambda _meta:True,consumer="n8n")
   with self.assertRaises(ValueError):
    PortalGrants(Path(tmp),"wrong",lambda _meta:True,consumer="n8n")

 def test_invalid_targets_rejected(self):
  with tempfile.TemporaryDirectory() as tmp:
   with self.assertRaises(ValueError):PortalGrants(Path(tmp),None,lambda _meta:True,consumer="portal-direct",targets=[dict(TARGETS[0],repository_id="wrong/node")])
   with self.assertRaises(ValueError):PortalGrants(Path(tmp),None,lambda _meta:True,consumer="portal-direct",targets=[TARGETS[0],dict(TARGETS[0],contract_id="duplicate-id")])
if __name__=="__main__":unittest.main()
