import tempfile
from pathlib import Path
import unittest

import editorial_identity as ids
import editorial_collaboration as plans
import editorial_workspace_agent as agent
from editorial_access import Action


class WorkspaceAgentTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/"editorial.sqlite"
        with ids.transaction(self.db,write=True) as conn:
            ids.prepare(conn); plans.prepare(conn)
            conn.executemany("INSERT INTO editorial_space VALUES (?,?)",[("alpha","Alpha"),("beta","Beta")])
            prepared=ids.prepare_password("sample-workspace-password")
            ids.bootstrap_owner(conn,"marco",prepared)
            self.owner=ids.issue_verified_session(conn,ids.login_record(conn,"marco"))
            self.partner=ids.create_user(conn,self.owner,"partner",prepared)
            ids.replace_grants(conn,self.owner,self.partner,"beta",[Action.VIEW,Action.CREATE,Action.EDIT])
            self.agent_id,self.key=ids.issue_agent(conn,self.owner,self.partner)

    def call(self,name,args):
        return agent.dispatch(self.db,None,self.key,name,args)

    def test_scoped_plan_roundtrip_with_distinct_audit_actor(self):
        self.assertEqual(self.call("listar_espacos",{})["spaces"],[{"id":"beta","name":"Beta"}])
        with self.assertRaises(PermissionError):
            self.call("consultar_espaco",{"space":"alpha"})
        data=self.call("criar_item_roadmap",{"space":"beta","title":"Primeiro","content":{"date":"2026-12-17"}})
        self.assertEqual(self.call("listar_itens_roadmap",{"space":"beta","period":"2026-12"})["items"][0]["id"],data["id"])
        self.assertEqual(self.call("atualizar_item_roadmap",{"space":"beta","id":data["id"],"version":1,
                             "title":"Atualizado","content":{}})["version"],2)
        with ids.transaction(self.db) as conn:
            self.assertEqual(conn.execute("SELECT user_id,agent_id FROM editorial_access_audit WHERE target_id=?",
                                          (data["id"],)).fetchall(),[(self.partner,self.agent_id)]*2)

    def test_denies_revoked_agent_and_rejects_session_as_agent(self):
        with self.assertRaises(PermissionError):
            agent.dispatch(self.db,None,self.owner,"listar_espacos",{})
        with ids.transaction(self.db,write=True) as conn:
            ids.revoke_user(conn,self.owner,self.partner)
        with self.assertRaises(PermissionError):
            self.call("listar_espacos",{})

    def test_approval_switch_denies_even_if_scope_grants_approve(self):
        with ids.transaction(self.db,write=True) as conn:
            ids.replace_grants(conn,self.owner,self.partner,"beta",[Action.VIEW,Action.APPROVE])
        with self.assertRaises(PermissionError):
            self.call("aprovar_peca",{"space":"beta","id":"sample","revision":1,"digest":"0"*64})
