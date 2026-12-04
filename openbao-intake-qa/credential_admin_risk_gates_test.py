import unittest
from unittest.mock import Mock
from credential_admin import CredentialAdmin
from credential_lifecycle import Contract
from provision import Request

class ClosedGate:
 def allowed(self):return False
class OpenGate:
 def allowed(self):return True
class CredentialAdminRiskGateTests(unittest.TestCase):
 def test_pilot_gate_scoped_to_contract(self):
  pilot=Contract(Request("portal-kanban-mcp","portal-direct","portal-governanca",120),None,None,"kanban-direct-21",("pilot",))
  g6=Contract(Request("portal-kanban-mcp","portal-direct","kanban-g6-isolated",120),None,None,"kanban-g6-isolated",("g6",))
  fp="a"*64;lifecycle=Mock();lifecycle.journal.enrollment.return_value={"state":"active"}
  admin=CredentialAdmin(lifecycle,{pilot.contract_id:pilot,g6.contract_id:g6},{fp:{pilot.contract_id,g6.contract_id}},lambda *_:True,
   projects={pilot.contract_id:"poc-kanban-mcp-001",g6.contract_id:"poc-kanban-mcp-g6-002"},
   grant_readers={pilot.contract_id:lambda:[{"repository":"pilot"}],g6.contract_id:lambda:[{"repository":"g6"}]},
   risk_gates={pilot.contract_id:ClosedGate(),g6.contract_id:OpenGate()})
  self.assertEqual(admin.read_grants(fp,{}),{"version":1,"grants":[{"repository":"g6"}]})
  self.assertEqual(admin.read_grants(fp,{"contract":g6.contract_id}),{"version":1,"grants":[{"repository":"g6"}]})
  self.assertEqual(admin.read_grants(fp,{"contract":pilot.contract_id}),{"version":1,"grants":[]})
  with self.assertRaises(ValueError):admin.read_grants(fp,{"contract":"not-authorized"})
  lease="b"*32;meta={"lease_id":lease,"service":"portal-kanban-mcp","consumer":"portal-direct","audience":"portal-governanca",
   "issued_at":1000,"expires_at":121000,"token_hash":"c"*64,"state":"issued","contract_hash":pilot.binding()}
  lifecycle.journal.read.return_value=(meta,"grant_published",{"lease_id":lease,"credential_id":lease[:16],"state":"direct_consumer_verified"})
  admin.execute(fp,{"operation":"revoke","contract":pilot.contract_id,"lease_id":lease})
  lifecycle.revoke.assert_called_once_with(pilot,"portal-direct",lease)
if __name__=="__main__":unittest.main()
