"""Rotas do agente autorizado no Instagram; loopback sintético, sem Meta, n8n ou envio."""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import urlencode

import test_http as contracts

server = contracts.server
READ = "r" * 40
WRITE = "w" * 40
TEST = "12345678"
OTHER = "22222222"


class InstagramAgentTests(unittest.TestCase):
    def setUp(self):
        self.fx = contracts.HTTPContractTests()
        self.fx.setUp()
        self.addCleanup(self.fx.tearDown)
        self.fx.config.update(agent_read_secret=READ, agent_write_secret=WRITE)
        self.meta = server.primary_meta_id(self.fx.config)
        # Nenhuma chamada externa pode acontecer nestas rotas.
        for target in ("send_text_message",):
            p = patch.object(server.instagram_connection, target, side_effect=AssertionError("envio proibido"))
            p.start(); self.addCleanup(p.stop)

    def call(self, op, body, token=None, agent="Claude", method="POST", headers=None, write=False):
        token = token if token is not None else (WRITE if write else READ)
        h = {"Authorization": "Bearer " + token, "Content-Type": "application/json", **(headers or {})}
        if agent is not None:
            h["X-Agente"] = agent
        status, _, raw = self.fx.request("/agente/v1/" + op, method, json.dumps(body) if method == "POST" else None, h)
        return status, json.loads(raw)

    def read(self, op, **body):
        return self.call(op, {"conta": "umdoislab", **body})

    def write(self, op, **body):
        return self.call(op, {"conta": "umdoislab", **body}, write=True)

    def inbound(self, sender=TEST, mid="m1", text="oi", at="2026-12-26T10:00:00+00:00", recipient=None):
        with server.database() as conn:
            conn.execute("""INSERT INTO inbound(recipient_id,sender_id,message_id,message_text,received_at,message_at)
                            VALUES(?,?,?,?,?,?)""", (recipient or self.meta, sender, mid, text, at, at))

    def handoff(self, state, sender=TEST):
        with server.database() as conn:
            conn.execute("INSERT OR REPLACE INTO handoff VALUES(?,?,?,?)", (self.meta, sender, state, "t"))

    def snapshot(self):
        with server.database() as conn:
            names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                     if not r[0].startswith(("agente_", "sqlite_"))]
            return {n: sorted(map(repr, conn.execute("SELECT * FROM " + n).fetchall())) for n in names}

    def test_operational_report_explicit_queue_and_unobserved_human(self):
        self.inbound()
        self.handoff("pending")
        before=self.snapshot()
        status,data=self.read("relatorio")
        self.assertEqual(status,200)
        self.assertEqual(data["pendentes_atuais"],1)
        self.assertNotIn("fila",data)
        self.assertIsNone(data["humano_respostas_confirmadas"])
        self.assertIsNone(data["recebidas"])
        status,data=self.read("relatorio",listar_pendencias={"tamanho":1})
        self.assertEqual(status,200)
        self.assertEqual(data["fila"][0]["contato"],TEST)
        self.assertEqual(self.call("relatorio",{"conta":"umdoislab"},token=WRITE)[0],403)
        self.assertEqual(self.call("relatorio",{"conta":"other"})[0],403)
        self.assertEqual(self.read("relatorio",listar_pendencias={"tamanho":500})[0],422)
        self.assertEqual(before,self.snapshot())

    def test_scopes_identity_and_public_proxy_fail_closed(self):
        self.assertEqual(self.read("estado", contato=TEST)[0], 200)
        self.assertEqual(self.call("estado", {"conta": "umdoislab", "contato": TEST}, token=WRITE)[0], 403)
        self.assertEqual(self.call("modo", {"conta": "umdoislab", "modo": "tests", "operacao_id": "op-000001"},
                                   token=READ)[0], 403)
        self.assertEqual(self.call("estado", {"conta": "umdoislab", "contato": TEST},
                                   token=self.fx.config["bridge_secret"])[0], 403)
        self.assertEqual(self.call("estado", {"conta": "umdoislab", "contato": TEST}, agent=None)[0], 403)
        self.assertEqual(self.call("estado", {"conta": "outra", "contato": TEST})[0], 403)
        self.assertEqual(self.call("estado", {"conta": "umdoislab", "contato": TEST},
                                   headers={"X-Forwarded-For": "1.2.3.4"})[0], 403)
        self.assertEqual(self.read("estado", contato=TEST, url="x")[0], 422)
        self.assertEqual(self.call("estado", {}, method="GET")[0], 405)
        self.fx.config["agent_read_secret"] = self.fx.config["bridge_secret"]
        self.assertEqual(self.call("estado", {"conta": "umdoislab", "contato": TEST},
                                   token=self.fx.config["bridge_secret"])[0], 403)

    def test_contact_must_be_scoped_numeric_igsid(self):
        for bad in ("@perfil", "abc", "1234", self.meta, "1" * 31, "https://instagram.com/x"):
            self.assertEqual(self.read("estado", contato=bad)[0], 422, bad)

    def test_states_policy_and_done_is_not_bot(self):
        self.assertEqual(self.read("estado", contato=TEST)[1]["estado"], "sem_conversa")
        self.inbound()
        body = self.read("estado", contato=TEST)[1]
        self.assertEqual((body["estado"], body["estado_origem"], body["autoatendimento_efetivo"]),
                         ("automatico", "bot_padrao", "permitido"))
        for state, motivo in (("pending", "human_pending"), ("human", "human_active"), ("done", "resolved_not_bot")):
            self.handoff(state)
            body = self.read("estado", contato=TEST)[1]
            self.assertEqual((body["estado_origem"], body["motivo"], body["autoatendimento_efetivo"]),
                             (state, motivo, "bloqueado"))
        self.inbound(OTHER, "m2")
        self.assertEqual(self.read("estado", contato=OTHER)[1]["motivo"], "not_in_test_list")
        with server.database() as conn:
            server.automation_policy.change_contact(conn, self.meta, TEST, "excluded", True)
        self.assertEqual(self.read("estado", contato=TEST)[1]["motivo"], "excluded")
        with server.database() as conn:
            server.automation_policy.set_mode(conn, self.meta, "all")
        body = self.read("estado", contato=OTHER)[1]
        self.assertEqual((body["politica_autoatendimento"], body["motivo"], body["envio_real_autorizado_pela_politica"]),
                         ("permitido", "allowed", True))
        self.assertFalse(body["autorizado_como_teste"])

    def test_other_account_inbound_is_invisible(self):
        self.inbound(TEST, "x1", "segredo alheio", recipient="99999999")
        self.assertEqual(self.read("estado", contato=TEST)[1]["estado"], "sem_conversa")
        self.assertEqual(self.read("resumo", contato=TEST)[1]["conversa"], "inexistente")

    def test_reads_have_no_side_effects_and_never_claim(self):
        self.inbound()
        before = self.snapshot()
        self.read("estado", contato=TEST)
        self.read("regras", contato=TEST, listar={"categoria": "teste"})
        self.read("resumo", contato=TEST)
        self.assertEqual(before, self.snapshot())
        with server.database() as conn:
            self.assertIsNone(conn.execute("SELECT claim_token FROM inbound").fetchone()[0])

    def test_summary_bounded_and_marks_inference(self):
        for i in range(14):
            self.inbound(TEST, "m%02d" % i, "fala %d" % i, "2026-12-26T10:%02d:00+00:00" % i)
        body = self.read("resumo", contato=TEST, limite=4)[1]
        self.assertEqual([f["texto"] for f in body["falas"]], ["fala %d" % i for i in range(10, 14)])
        self.assertTrue(body["falas_truncadas"])
        self.assertEqual(body["origem_resumo"], "ausente")
        self.assertEqual(self.read("resumo", contato=TEST, limite=0)[0], 422)

    def test_rules_listing(self):
        body = self.read("regras", contato=TEST, listar={"categoria": "teste", "tamanho": 5})[1]
        self.assertEqual(body["listagem"]["itens"], [TEST])
        self.assertTrue(body["contato"]["em_teste"])
        self.assertEqual(body["envio_real_em_modo_all"], "condicionado_a_politica_e_guardas")

    def test_state_change_uses_set_handoff_and_resume_closes_backlog(self):
        self.assertEqual(self.write("alterar-estado", contato=TEST, acao="assumir", operacao_id="op-0000001")[1],
                         {"erro": "sem_conversa"})
        self.inbound(); self.inbound(TEST, "m2", "segunda")
        code, body = self.write("alterar-estado", contato=TEST, acao="assumir", operacao_id="op-0000002")
        self.assertEqual((code, body["estado_anterior"], body["estado_novo"]), (200, "bot", "human"))
        self.assertEqual(self.write("alterar-estado", contato=TEST, acao="resolver", operacao_id="op-0000003",
                                    estado_esperado="pending")[0], 409)
        body = self.write("alterar-estado", contato=TEST, acao="resolver", operacao_id="op-0000004")[1]
        self.assertEqual(body["estado_novo"], "done")
        self.assertEqual(body["releitura"]["autoatendimento_efetivo"], "bloqueado")
        body = self.write("alterar-estado", contato=TEST, acao="retomar_automatico", operacao_id="op-0000005")[1]
        self.assertEqual(body["estado_novo"], "bot")
        with server.database() as conn:
            pending = conn.execute("SELECT COUNT(*) FROM inbound WHERE processed_at IS NULL").fetchone()[0]
            audit = conn.execute("SELECT actor,reason FROM handoff_audit ORDER BY id").fetchall()
            sends = conn.execute("SELECT COUNT(*) FROM automation_sends").fetchone()[0]
        self.assertEqual((pending, sends), (0, 0))
        self.assertEqual(set(audit), {("agente:Claude", "agent_action")})
        again = self.write("alterar-estado", contato=TEST, acao="retomar_automatico", operacao_id="op-0000005")[1]
        self.assertTrue(again["repetida"])
        self.assertEqual(self.write("alterar-estado", contato=TEST, acao="assumir", operacao_id="op-0000005")[1],
                         {"erro": "operacao_id_reutilizado"})

    def test_contact_delta_preserves_lists_and_exclusion_wins(self):
        with server.database() as conn:
            server.automation_policy.change_contact(conn, self.meta, "33333333", "excluded", True)
        code, body = self.write("contato", contato=OTHER, categoria="teste", operacao="adicionar", operacao_id="op-c-0001")
        self.assertEqual((code, body["alterado"]), (200, True))
        self.assertFalse(self.write("contato", contato=OTHER, categoria="teste", operacao="adicionar",
                                    operacao_id="op-c-0002")[1]["alterado"])
        self.write("contato", contato=OTHER, categoria="exclusao", operacao="adicionar", operacao_id="op-c-0003")
        self.assertEqual(self.read("estado", contato=OTHER)[1]["motivo"], "excluded")
        self.write("contato", contato=OTHER, categoria="teste", operacao="remover", operacao_id="op-c-0004")
        with server.database() as conn:
            snap = server.automation_policy.snapshot(conn, self.meta)
        self.assertEqual((snap["test"], sorted(snap["excluded"])), ([TEST], [OTHER, "33333333"]))
        self.assertEqual(self.write("contato", contato="@x", categoria="teste", operacao="adicionar",
                                    operacao_id="op-c-0005")[0], 422)

    def test_mode_change_preserves_lists_and_reports_policy_separately_from_send(self):
        code, body = self.write("modo", modo="all", modo_esperado="tests", operacao_id="op-m-0001")
        self.assertEqual((code, body["modo_novo"], body["envio_real_em_modo_all"]), (200, "all", "condicionado_a_politica_e_guardas"))
        with server.database() as conn:
            self.assertEqual(server.automation_policy.snapshot(conn, self.meta)["test"], [TEST])
            self.assertFalse(server.automation_policy.allowed_test_send(conn, self.meta, TEST))
        self.assertEqual(self.write("modo", modo="tests", modo_esperado="tests", operacao_id="op-m-0002")[0], 409)
        self.assertEqual(self.write("modo", modo="new", operacao_id="op-m-0003")[0], 422)
        self.assertEqual(self.write("modo", modo="tests", operacao_id="op-m-0004")[1]["modo_novo"], "tests")

    def test_panel_stale_full_list_save_does_not_overwrite_agent_change(self):
        _, headers, _ = self.fx.request('/auth/login', 'POST', urlencode({
            'username': 'admin', 'password': self.fx.config['panel_password']}),
            {'Content-Type': 'application/x-www-form-urlencoded'})
        cookie = headers['Set-Cookie'].split(';', 1)[0]
        csrf = server.panel_login.admin_csrf_token(cookie, self.fx.config['panel_password'], 'automation')
        _, _, page = self.fx.request('/panel?view=settings', headers={'Cookie': cookie})
        revision = page.split(b'name="revision" value="', 1)[1].split(b'"', 1)[0].decode()
        self.write("contato", contato=OTHER, categoria="teste", operacao="adicionar", operacao_id="op-p-0001")
        body = urlencode({'csrf': csrf, 'mode': 'tests', 'test_ids': TEST, 'excluded_ids': '', 'revision': revision})
        status, headers, _ = self.fx.request('/panel/automation/policy', 'POST', body,
            {'Content-Type': 'application/x-www-form-urlencoded', 'Cookie': cookie})
        self.assertEqual(status, 303)
        self.assertIn('automation_result=conflict', headers['Location'])
        with server.database() as conn:
            self.assertEqual(server.automation_policy.snapshot(conn, self.meta)["test"], sorted([TEST, OTHER]))

    def test_concurrent_writes_are_serialized(self):
        self.inbound()
        def go(i):
            acao = "assumir" if i % 2 else "aguardar"
            return self.write("alterar-estado", contato=TEST, acao=acao, operacao_id="op-k-%04d" % i)[0]
        with ThreadPoolExecutor(6) as pool:
            self.assertTrue(all(code == 200 for code in pool.map(go, range(6))))
        with server.database() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM agente_operacoes").fetchone()[0], 6)
            rows = conn.execute("SELECT old_state,new_state FROM handoff_audit ORDER BY id").fetchall()
        for previous, current in zip(rows, rows[1:]):
            self.assertEqual(previous[1], current[0])

    def test_public_proxy_never_routes_agent_paths(self):
        conf = (contracts.ROOT / "proxy" / "instagram.conf").read_text()
        self.assertNotIn("/agente", conf)
        self.assertIn("location / { return 404; }", conf)

    def test_audit_has_no_identifier_or_secret(self):
        self.inbound()
        self.write("alterar-estado", contato=TEST, acao="assumir", operacao_id="op-a-0001")
        with server.database() as conn:
            raw = repr(conn.execute("SELECT * FROM agente_auditoria").fetchall())
        for forbidden in (TEST, READ, WRITE, self.meta, "umdoislab"):
            self.assertNotIn(forbidden, raw)


    def test_durable_reservation_survives_failed_receipt_and_replay(self):
        mod = server.atendimento_agente
        deps = server.AGENT_DEPENDENCIES
        ctx = {"deps": deps, "meta": self.meta, "conta": "umdoislab", "agente": "Claude"}
        body = {"conta": "umdoislab", "operacao_id": "crash-op-001", "contato": TEST}
        effects = []
        def interrupted_after_effect():
            effects.append("applied")
            with deps.database() as conn:
                row = conn.execute("SELECT resposta FROM agente_operacoes").fetchone()
                self.assertEqual(row[0], "null")  # committed before mutation
                deps.policy.change_contact(conn, self.meta, TEST, "test", True)
            raise RuntimeError("simulated process loss after effect")
        for _ in range(2):
            with self.assertRaises(mod.Recusa) as rejected:
                mod.executar_escrita(ctx, body, "contato", interrupted_after_effect)
            self.assertEqual((rejected.exception.status, rejected.exception.codigo), (409, "resultado_incerto"))
        self.assertEqual(effects, ["applied"])
        with self.assertRaises(mod.Recusa) as rejected:
            mod.executar_escrita(ctx, {**body, "contato": OTHER}, "contato", interrupted_after_effect)
        self.assertEqual(rejected.exception.codigo, "operacao_id_reutilizado")
        self.assertEqual(effects, ["applied"])

    def test_ingress_header_rejected(self):
        self.assertEqual(self.call("estado", {"conta": "umdoislab", "contato": TEST},
                                   headers={"X-Ingress-Path": "/api/hassio_ingress/test"})[0], 403)


if __name__ == "__main__":
    unittest.main()
