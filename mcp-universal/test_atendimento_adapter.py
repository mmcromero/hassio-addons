import copy, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from gateway import Broker, principal
from manual_access import ManualPolicy, DEFAULTS, READ, WRITE, BLOCKED
from atendimento_adapter import (ATENDIMENTO, ATENDIMENTO_READ, WHATSAPP_URL, INSTAGRAM_URL,
                                 validate_atendimento_route)

KEYS = {"credential_file": "r" * 43, "write_credential_file": "w" * 43,
        "instagram_credential_file": "R" * 43, "instagram_write_credential_file": "W" * 43}


class AtendimentoAdapterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.route = {"url": WHATSAPP_URL, "instagram_url": INSTAGRAM_URL, "header": "Authorization",
                      "tools": sorted(ATENDIMENTO)}
        for field, value in KEYS.items():
            p = Path(self.tmp.name) / (field + ".key"); p.write_text(value); p.chmod(0o600)
            self.route[field] = str(p)
        self.calls = []

    def broker(self, **modes):
        cfg = {"identities": {"Dot": {"sha256": "a" * 64, "routes": {"atendimento": self.route}},
                              "Claude": {"sha256": "b" * 64, "routes": {"atendimento": self.route}},
                              "Muse": {"sha256": "c" * 64, "routes": {"atendimento": self.route}}}}
        opts = copy.deepcopy(DEFAULTS)
        for agent, mode in modes.items():
            opts[agent]["atendimento"] = mode
        return Broker(cfg, manual_policy=ManualPolicy(opts))

    def handler(self, response=None, status=200):
        def handle(req):
            body = json.loads(req.content or b"null")
            self.calls.append((req.url.host, req.url.port, req.url.path, req.headers.get("authorization"),
                               req.headers.get("x-agente"), body))
            return httpx.Response(status, json=response if response is not None else {
                "canal": "instagram" if "instagram" in req.url.host else "whatsapp", "conta": body.get("conta"), "estado": "humano", "estado_origem": "human",
                "autoatendimento_efetivo": "bloqueado", "motivo": "human_active", "as_of": "t",
                "telefone": "5511999999999", "token": "segredo", "releitura": {"canal": "instagram" if "instagram" in req.url.host else "whatsapp", "conta": body.get("conta"), "estado": "humano", "x": 1}})
        return handle

    async def run_as(self, broker, agent, tool, args, handler=None):
        real = httpx.AsyncClient
        scope = principal.set(agent)
        try:
            with patch("atendimento_adapter.httpx.AsyncClient",
                       side_effect=lambda **kw: real(transport=httpx.MockTransport(handler or self.handler()), **kw)):
                return await broker.invoke("atendimento", tool, args)
        finally:
            principal.reset(scope)

    async def test_operational_report_read_only_and_no_unsolicited_queue(self):
        from atendimento_adapter import RELATORIO_CONTAGENS
        report={key:0 for key in RELATORIO_CONTAGENS}
        report.update({"canal":"whatsapp","conta":"acct_001","cobertura":"parcial",
            "humano_respostas_confirmadas":None,"fila_pagina":1,"fila_tamanho":25,"fila_total":1,
            "fila":[{"contato":"5511999999999@s.whatsapp.net","estado":"aguardando_humano","atualizado_em":"t","texto":"secret"}],
            "extra":"secret"})
        b=self.broker(claude=READ,muse=BLOCKED)
        tool="consultar_relatorio_atendimento"
        r=await self.run_as(b,"Claude",tool,{"canal":"whatsapp"},self.handler(report))
        self.assertFalse(r.isError)
        self.assertIsNone(r.structuredContent["humano_respostas_confirmadas"])
        self.assertNotIn("fila",r.structuredContent)
        self.assertNotIn("secret",r.model_dump_json())
        self.assertEqual(self.calls[-1][2],"/agente/v1/relatorio")
        self.assertEqual(self.calls[-1][3],"Bearer "+KEYS["credential_file"])
        r=await self.run_as(b,"Claude",tool,{"canal":"whatsapp","listar_pendencias":{}},self.handler(report))
        self.assertFalse(r.isError)
        self.assertEqual(r.structuredContent["fila"][0]["contato"],"5511999999999@s.whatsapp.net")
        self.assertNotIn("texto",r.structuredContent["fila"][0])
        r=await self.run_as(b,"Muse",tool,{"canal":"whatsapp"},self.handler(report))
        self.assertTrue(r.isError)

    async def test_read_mode_hides_and_denies_every_write(self):
        b = self.broker(dot=READ, claude=READ)
        scope = principal.set("Claude")
        try:
            self.assertEqual(set(b.route("atendimento")["tools"]), ATENDIMENTO_READ)
        finally:
            principal.reset(scope)
        for tool in ATENDIMENTO - ATENDIMENTO_READ:
            r = await self.run_as(b, "Claude", tool, {"canal": "whatsapp", "contato": "5511999999999",
                                                      "acao": "assumir", "operacao_id": "op-00000001"})
            self.assertTrue(r.isError, tool)
        self.assertEqual(self.calls, [])

    async def test_blocked_mode_denies_known_name(self):
        b = self.broker(muse=BLOCKED)
        r = await self.run_as(b, "Muse", "consultar_estado_conversa", {"canal": "whatsapp", "contato": "5511999999999"})
        self.assertTrue(r.isError)
        self.assertEqual(self.calls, [])

    async def test_read_uses_fixed_destination_read_key_and_projection(self):
        b = self.broker(claude=READ)
        r = await self.run_as(b, "Claude", "consultar_estado_conversa", {"canal": "whatsapp", "contato": "5511999999999"})
        self.assertFalse(r.isError)
        host, port, path, auth, agent, body = self.calls[0]
        self.assertEqual((host, port, path, auth, agent), ("45c28620-umdoislab-central", 8099, "/agente/v1/estado",
                                                           "Bearer " + KEYS["credential_file"], "Claude"))
        self.assertEqual(body, {"contato": "5511999999999", "conta": "acct_001"})
        out = r.model_dump_json()
        for leaked in ("telefone", "segredo", '"x"'):
            self.assertNotIn(leaked, out)
        self.assertNotIn("releitura", r.structuredContent)
        r = await self.run_as(self.broker(claude=WRITE), "Claude", "alterar_estado_conversa",
                              {"canal": "whatsapp", "contato": "5511999999999", "acao": "assumir", "operacao_id": "op-00000009"})
        self.assertEqual(r.structuredContent["releitura"], {"canal": "whatsapp", "conta": "acct_001", "estado": "humano"})
        self.assertNotIn("segredo", r.model_dump_json())

    async def test_instagram_and_write_select_separate_credentials(self):
        b = self.broker(dot=WRITE)
        await self.run_as(b, "Dot", "consultar_resumo_conversa", {"canal": "instagram", "contato": "12345678"})
        await self.run_as(b, "Dot", "alterar_estado_conversa", {"canal": "instagram", "contato": "12345678",
                                                               "acao": "retomar_automatico", "operacao_id": "op-00000002"})
        await self.run_as(b, "Dot", "gerenciar_contato_teste", {"canal": "whatsapp", "contato": "5511999999999",
                                                               "categoria": "teste", "operacao": "adicionar",
                                                               "operacao_id": "op-00000003"})
        self.assertEqual([(c[0], c[2], c[3][7:9]) for c in self.calls], [
            ("45c28620-umdoislab-instagram", "/agente/v1/resumo", "RR"),
            ("45c28620-umdoislab-instagram", "/agente/v1/alterar-estado", "WW"),
            ("45c28620-umdoislab-central", "/agente/v1/contato", "ww")])
        self.assertEqual(self.calls[1][5]["conta"], "umdoislab")

    async def test_same_capability_for_every_authorized_agent(self):
        b = self.broker(dot=WRITE, claude=WRITE, muse=WRITE)
        for agent in ("Dot", "Claude", "Muse"):
            r = await self.run_as(b, agent, "alterar_modo_autoatendimento",
                                  {"canal": "whatsapp", "modo": "tests", "operacao_id": "op-00000004"})
            self.assertFalse(r.isError, agent)
        self.assertEqual([c[4] for c in self.calls], ["Dot", "Claude", "Muse"])

    async def test_schema_rejects_url_path_header_and_ambiguity(self):
        b = self.broker(claude=WRITE)
        for args in ({"canal": "whatsapp", "contato": "5511999999999", "url": "http://x"},
                     {"canal": "whatsapp", "contato": "../../etc"},
                     {"canal": "telegram", "contato": "5511999999999"},
                     {"contato": "5511999999999"},
                     {"canal": "whatsapp", "contato": "5511999999999", "Authorization": "Bearer x"}):
            self.assertTrue((await self.run_as(b, "Claude", "consultar_estado_conversa", args)).isError, args)
        self.assertTrue((await self.run_as(b, "Claude", "alterar_estado_conversa",
                                           {"canal": "whatsapp", "contato": "5511999999999", "acao": "responder",
                                            "operacao_id": "op-00000005"})).isError)
        self.assertEqual(self.calls, [])

    async def test_response_account_channel_bound_and_no_unsolicited_listing(self):
        b = self.broker(claude=WRITE)
        args = {"canal": "whatsapp", "contato": "5511999999999"}
        for wrong in ({"canal": "instagram", "conta": "acct_001"}, {"canal": "whatsapp", "conta": "other"}):
            r = await self.run_as(b, "Claude", "consultar_estado_conversa", args, self.handler(wrong))
            self.assertEqual(r.structuredContent, {"erro": "origem_resposta_divergente", "canal": "whatsapp"})
        r = await self.run_as(b, "Claude", "consultar_regras_atendimento", {"canal": "whatsapp"},
            self.handler({"canal": "whatsapp", "conta": "acct_001", "listagem": {"itens": ["synthetic"]}}))
        self.assertNotIn("listagem", r.structuredContent)
        r = await self.run_as(b, "Claude", "alterar_estado_conversa",
            {**args, "acao": "assumir", "operacao_id": "op-identity"},
            self.handler({"canal": "whatsapp", "conta": "acct_001",
                          "releitura": {"canal": "instagram", "conta": "other"}}))
        self.assertEqual(r.structuredContent["erro"], "resultado_incerto")

    async def test_origin_errors_are_sanitized_and_uncertain_writes_warn(self):
        b = self.broker(claude=WRITE)
        r = await self.run_as(b, "Claude", "alterar_estado_conversa",
                              {"canal": "whatsapp", "contato": "5511999999999", "acao": "assumir", "operacao_id": "op-00000006"},
                              self.handler({"erro": "sem_conversa", "detalhe": "5511999999999"}, 404))
        self.assertTrue(r.isError)
        self.assertEqual(r.structuredContent, {"erro": "sem_conversa", "status": 404, "canal": "whatsapp"})

        def timeout(req):
            raise httpx.ReadTimeout("x", request=req)
        r = await self.run_as(b, "Claude", "alterar_estado_conversa",
                              {"canal": "whatsapp", "contato": "5511999999999", "acao": "assumir", "operacao_id": "op-00000007"},
                              timeout)
        self.assertEqual(r.structuredContent["erro"], "resultado_incerto")

        def redirect(req):
            return httpx.Response(302, headers={"location": "http://evil"}, json={"erro": "x"})
        r = await self.run_as(b, "Claude", "consultar_estado_conversa", {"canal": "whatsapp", "contato": "5511999999999"}, redirect)
        self.assertTrue(r.isError)

        def leak(req):
            return httpx.Response(200, json={"estado": KEYS["credential_file"]})
        r = await self.run_as(b, "Claude", "consultar_estado_conversa", {"canal": "whatsapp", "contato": "5511999999999"}, leak)
        self.assertTrue(r.isError)
        self.assertNotIn(KEYS["credential_file"], r.model_dump_json())

        def big(req):
            return httpx.Response(200, json={"observacao": "x" * 300000})
        self.assertTrue((await self.run_as(b, "Claude", "consultar_estado_conversa",
                                           {"canal": "whatsapp", "contato": "5511999999999"}, big)).isError)

        def html(req):
            return httpx.Response(200, text="<html>", headers={"content-type": "text/html"})
        self.assertTrue((await self.run_as(b, "Claude", "consultar_estado_conversa",
                                           {"canal": "whatsapp", "contato": "5511999999999"}, html)).isError)

    async def test_missing_credential_reports_unprovisioned(self):
        Path(self.route["instagram_write_credential_file"]).unlink()
        b = self.broker(claude=WRITE)
        r = await self.run_as(b, "Claude", "alterar_modo_autoatendimento",
                              {"canal": "instagram", "modo": "all", "operacao_id": "op-00000008"})
        self.assertEqual(r.structuredContent["erro"], "integracao_nao_provisionada")
        self.assertEqual(self.calls, [])

    async def test_mcp_discovery_and_execution_by_name(self):
        from contextlib import AsyncExitStack
        from gateway import make_app
        from test_gateway import TOKEN, DIGEST
        cfg = {"allowed_hosts": ["testserver"], "identities": {"Claude": {"sha256": DIGEST, "routes": {"atendimento": self.route}}}}
        app = make_app(cfg)
        real = httpx.AsyncClient
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(app.app.router.lifespan_context(app.app))
            c = await stack.enter_async_context(real(transport=httpx.ASGITransport(app=app), base_url="http://testserver"))
            h = {"Authorization": "Bearer " + TOKEN, "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-03-26"}

            async def call(name, args):
                r = await c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                          "params": {"name": name, "arguments": args}})
                return r.json()["result"]
            for query in ("whatsapp", "atendimento", "instagram atendimento", "atendimento.consultar_estado_conversa"):
                self.assertIn("atendimento.consultar_estado_conversa", str(await call("localizar_ferramentas", {"query": query})), query)
            self.assertNotIn("atendimento.", str(await call("localizar_ferramentas", {"query": "instagram"})))
            with patch("atendimento_adapter.httpx.AsyncClient",
                       side_effect=lambda **kw: real(transport=httpx.MockTransport(self.handler()), **kw)):
                a = await call("executar_ferramenta", {"name": "atendimento.consultar_estado_conversa",
                                                       "arguments": {"canal": "whatsapp", "contato": "5511999999999"}})
            self.assertFalse(a.get("isError"), a)
            self.assertIn("human_active", str(a))
            self.assertEqual(self.calls[0][4], "Claude")

    def test_route_validation_is_closed(self):
        validate_atendimento_route(self.route)
        for change in ({"url": "http://evil:8099"}, {"instagram_url": "https://x"}, {"header": "X-Key"},
                       {"credential_file": "relative.key"}, {"write_credential_file": self.route["credential_file"]},
                       {"extra": 1}):
            bad = {**self.route, **change}
            with self.assertRaises(ValueError):
                validate_atendimento_route(bad)

    def test_old_configuration_without_service_starts_blocked(self):
        opts = copy.deepcopy(DEFAULTS)
        for agent in opts:
            opts[agent].pop("atendimento")
        policy = ManualPolicy(opts)
        self.assertEqual(policy.mode("Dot", "atendimento"), BLOCKED)
        self.assertEqual(policy.mode("Claude", "memoria"), WRITE)
        Broker({"identities": {"Dot": {"sha256": "a" * 64, "routes": {}}}}, manual_policy=policy)


if __name__ == "__main__":
    unittest.main()
