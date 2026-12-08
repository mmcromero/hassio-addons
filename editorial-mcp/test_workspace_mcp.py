import http.client
import json
import threading
import unittest
from unittest.mock import patch

import server
import workspace_mcp


class WorkspaceToolTests(unittest.TestCase):
    def setUp(self):
        self.http=server.make_server("https://central.example.test",port=0)
        t=threading.Thread(target=self.http.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
        t.start()
        self.addCleanup(self.http.server_close);self.addCleanup(self.http.shutdown)
        self.token="cew1."+"A"*43

    def rpc(self,payload,path="/mcp"):
        c=http.client.HTTPConnection("127.0.0.1",self.http.server_port,timeout=3)
        try:
            c.request("POST",path,json.dumps(payload),
                      {"X-API-Key":self.token,"Content-Type":"application/json"})
            r=c.getresponse()
            return r.status,json.loads(r.read())
        finally:
            c.close()

    def test_workspace_lists_only_scoped_tools_on_existing_mcp_route(self):
        with patch.object(workspace_mcp,"call",return_value={"connected":True}) as bridge:
            status,body=self.rpc({"jsonrpc":"2.0","id":1,"method":"tools/list"})
            self.assertEqual(status,200)
            self.assertIn("listar_espacos",{x["name"] for x in body["result"]["tools"]})
            self.assertNotIn("enviar_para_revisao",{x["name"] for x in body["result"]["tools"]})
            bridge.assert_called_once_with(self.http.central,self.token,"consultar_conexao",{})

    def test_revoked_workspace_token_cannot_get_tools_or_use_share_api(self):
        with patch.object(workspace_mcp,"call",side_effect=workspace_mcp.WorkspaceRefused("denied")):
            self.assertEqual(self.rpc({"jsonrpc":"2.0","id":1,"method":"tools/list"})[0],403)
            self.assertEqual(self.rpc({},"/share-api/accounts")[0],403)

    def test_workspace_operations_relay_only_through_workspace_adapter(self):
        with patch.object(workspace_mcp,"call",return_value={"spaces":[]}) as bridge:
            status,body=self.rpc({"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"listar_espacos","arguments":{}}})
            self.assertEqual(status,200)
            self.assertIn("spaces",body["result"]["content"][0]["text"])
            self.assertEqual(bridge.call_args.args[2],"listar_espacos")
