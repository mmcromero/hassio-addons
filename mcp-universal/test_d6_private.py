import asyncio, copy, hashlib, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from d6_private import (KANBAN_URL,CREDENTIAL_URL,KANBAN,KANBAN_READ,CREDENTIALS,CREDENTIAL_READ,
                        KanbanClient,credential_request,namespaced_operation,validate_route,exact_catalog,content_result)
from gateway import Broker,principal
from manual_access import ManualPolicy,DEFAULTS,LEGACY_SERVICES,READ,WRITE,BLOCKED

KROUTE={"url":KANBAN_URL,"header":"mTLS","tools":sorted(KANBAN),
        "cert_file":"/private/client.pem","key_file":"/private/client-key.pem","ca_file":"/private/server.pem","ca_sha256":"a"*64}
CROUTE={"url":CREDENTIAL_URL,"header":"Authorization","tools":sorted(CREDENTIALS),"credential_file":"/private/test-key"}

def schema_tool(name,properties=None,required=()):
    return {"name":name,"inputSchema":{"type":"object","properties":properties or {},"required":list(required),"additionalProperties":False}}

class NativeModes(unittest.TestCase):
    def test_migrate_old_panel_without_enabling_new_routes(self):
        old={who:{k:v for k,v in data.items() if k in LEGACY_SERVICES} for who,data in DEFAULTS.items()}
        p=ManualPolicy(old)
        self.assertEqual(p.mode("Dot","kanban"),BLOCKED)
        self.assertEqual(p.mode("Dot","credenciais"),BLOCKED)
        opts=copy.deepcopy(DEFAULTS);opts["dot"].update(kanban=READ,credenciais=READ)
        b=Broker({"identities":{"Dot":{"sha256":"a"*64,"routes":{"kanban":KROUTE,"credenciais":CROUTE}}}},manual_policy=ManualPolicy(opts))
        t=principal.set("Dot")
        try:
            self.assertEqual(set(b.route("kanban")["tools"]),KANBAN_READ)
            self.assertEqual(set(b.route("credenciais")["tools"]),CREDENTIAL_READ)
            with self.assertRaises(PermissionError):b.route("kanban","kanban_move")
        finally:principal.reset(t)
    def test_exact_route_and_receipt(self):
        validate_route("kanban",KROUTE);validate_route("credenciais",CROUTE)
        for service,route,update in (("kanban",KROUTE,{"url":"https://example.org/mcp"}),("kanban",KROUTE,{"key_file":"relative"}),("credenciais",CROUTE,{"url":"https://example.org/mcp"})):
            with self.assertRaises(ValueError):validate_route(service,{**route,**update})
        result=content_result("credenciais",{"content":[{"type":"text","text":json.dumps({"id":"01234567-89ab-4cde-8123-456789abcdef","state":"awaiting_owner","vaultItemId":"never","secret":"never"})}],"isError":False})
        self.assertEqual(result.structuredContent,{"id":"01234567-89ab-4cde-8123-456789abcdef","state":"awaiting_owner"})
        self.assertNotIn("never",result.model_dump_json())

class KanbanRoundtrip(unittest.IsolatedAsyncioTestCase):
    async def test_session_reuse_namespace_and_no_retry_after_call(self):
        counts={"initialize":0,"tools/list":0,"tools/call":0}
        seen=[];sid="b"*64;lease="c"*32
        fail_call=False
        def server(req):
            nonlocal fail_call
            if req.url.path.endswith("/status"):
                return httpx.Response(200,json={"lease_id":lease,"expires_at":9999999999999})
            self.assertEqual(req.headers.get("x-kanban-direct-grant"),lease)
            self.assertNotIn("authorization",req.headers)
            body=json.loads(req.content);method=body["method"]
            if method in counts:counts[method]+=1
            if method=="initialize":
                return httpx.Response(200,json={"jsonrpc":"2.0","id":body["id"],"result":{"protocolVersion":"2025-11-25","serverInfo":{"name":"central-kanban"}}},headers={"Mcp-Session-Id":sid})
            self.assertEqual(req.headers["mcp-session-id"],sid)
            if method=="notifications/initialized":return httpx.Response(202)
            if method=="tools/list":result={"tools":[schema_tool("kanban_verify",{"operationId":{"type":"string"}},("operationId",)),schema_tool("kanban_move",{"operationId":{"type":"string"}},("operationId",))]}
            else:
                args=body["params"]["arguments"];seen.append(args["operationId"])
                if fail_call:return httpx.Response(503,json={"error":"fixture"})
                result={"content":[{"type":"text","text":json.dumps({"status":"confirmed","operationId":args["operationId"]})}]}
            return httpx.Response(200,json={"jsonrpc":"2.0","id":body["id"],"result":result})
        real=httpx.AsyncClient;mock=httpx.MockTransport(server)
        cli=KanbanClient()
        with patch("d6_private.kanban_tls",return_value=True),patch("d6_private.httpx.AsyncClient",side_effect=lambda **kw:real(transport=mock,**kw)):
            route={**KROUTE,"tools":["kanban_verify","kanban_move"]}
            out=await cli.request("Dot",route,None,None,lambda:None);self.assertEqual(len(out),2)
            a=await cli.request("Dot",route,"kanban_move",{"operationId":"operation-1"},lambda:None)
            self.assertEqual(a.structuredContent["operationId"],"operation-1")
            await cli.request("Muse",route,"kanban_verify",{"operationId":"operation-1"},lambda:None)
            self.assertNotEqual(seen[0],seen[1]);self.assertEqual(seen[0],namespaced_operation("Dot","operation-1"))
            self.assertEqual(counts["initialize"],2)
            fail_call=True
            with self.assertRaises(httpx.HTTPStatusError):await cli.request("Dot",route,"kanban_move",{"operationId":"operation-1"},lambda:None)
            self.assertEqual(counts["tools/call"],3)

class MetadataRoundtrip(unittest.IsolatedAsyncioTestCase):
    async def test_receipt_only_and_explicit_mode(self):
        n=0;token="z"*43
        def server(req):
            nonlocal n
            self.assertEqual(req.headers["authorization"],"Bearer "+token)
            body=json.loads(req.content);method=body["method"]
            if method=="notifications/initialized":return httpx.Response(202)
            if method=="initialize":result={"protocolVersion":"2025-11-25","serverInfo":{"name":"central-credential-metadata"}}
            elif method=="tools/list":result={"tools":[schema_tool("credential_prepare",{"name":{"type":"string"},"type":{"type":"string"}},("name","type"))]}
            else:
                n+=1;result={"content":[{"type":"text","text":json.dumps({"id":"01234567-89ab-4cde-8123-456789abcdef","state":"awaiting_owner","credential_value":"not-visible"})}]}
            return httpx.Response(200,json={"jsonrpc":"2.0","id":body["id"],"result":result})
        real=httpx.AsyncClient;mock=httpx.MockTransport(server)
        with patch("d6_private.protected_bytes",return_value=token.encode()),patch("d6_private.httpx.AsyncClient",side_effect=lambda **kw:real(transport=mock,**kw)):
            out=await credential_request("Dot",CROUTE,"credential_prepare",{"name":"Fixture","type":"api_key"},lambda:None)
            self.assertEqual(out.structuredContent,{"id":"01234567-89ab-4cde-8123-456789abcdef","state":"awaiting_owner"})
            with self.assertRaises(Exception):await credential_request("Dot",CROUTE,"credential_prepare",{"name":"Fixture","type":"api_key","password":"not-allowed"},lambda:None)
            self.assertEqual(n,1)

if __name__=="__main__":unittest.main()
