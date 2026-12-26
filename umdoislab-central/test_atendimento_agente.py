"""Rotas do agente autorizado: escopos, equivalência com o painel, isolamento e ausência de envio."""
import http.client
import io
import json
import threading
import unittest
from dataclasses import replace
from http.server import ThreadingHTTPServer

import test_accounts
from accounts import AccountRegistry

SENDER = test_accounts.SENDER
OTHER = "5511888888888@s.whatsapp.net"
THIRD = "5511777777777@s.whatsapp.net"
READ = "r" * 40
WRITE = "w" * 40


class AgentRouteTests(unittest.TestCase):
    def setUp(self):
        self.fx = test_accounts.MultiAccountTests()
        self.fx.setUp()
        self.addCleanup(self.fx.tearDown)
        self.mod = self.fx.mod
        cfg = dict(self.fx.a.config, agent_read_secret=READ, agent_write_secret=WRITE,
                   auto_test_sender="CONTATO_TESTE_NAO_CONFIGURADO")
        self.a = replace(self.fx.a, config=cfg)
        cfg_b = dict(self.fx.b.config, agent_read_secret="x" * 40, agent_write_secret="y" * 40)
        self.b = replace(self.fx.b, config=cfg_b)
        self.mod.ACCOUNTS = AccountRegistry([self.a, self.b])

    # Helpers -------------------------------------------------------------
    def call(self, op, body, token=None, agent="Claude", method="POST", scope="read"):
        handler = self.mod.Handler.__new__(self.mod.Handler)
        raw = json.dumps(body).encode()
        handler.path = "/agente/v1/" + op
        secret = token if token is not None else (WRITE if scope == "write" else READ)
        handler.headers = {"Authorization": "Bearer " + secret, "Content-Length": str(len(raw))}
        if agent is not None:
            handler.headers["X-Agente"] = agent
        handler.rfile = io.BytesIO(raw)
        handler.ingress = lambda: False
        handler.respond = lambda code, data: (code, data)
        return handler.do_GET() if method == "GET" else handler.do_POST()

    def read(self, op, **body):
        return self.call(op, {"conta": "acct_001", **body})

    def write(self, op, **body):
        return self.call(op, {"conta": "acct_001", **body}, scope="write")

    def conversation(self, sender=SENDER, status="pending", choice="idle", account=None):
        account = account or self.a
        with self.mod.connect(account) as db:
            db.execute("""INSERT INTO conversations(sender_id,status,choice_state,summary,subject,
                          last_message,updated_at,created_at) VALUES(?,?,?,?,?,?,?,?)
                          ON CONFLICT(sender_id) DO UPDATE SET status=excluded.status,
                          choice_state=excluded.choice_state""",
                       (sender, status, choice, "Cliente quer saber do frete", "frete",
                        "Quanto fica o frete?", "2026-12-26T10:00:00+00:00", "2026-12-26T09:00:00+00:00"))

    def rules(self, sender, category, account=None):
        with self.mod.connect(account or self.a) as db:
            db.execute("INSERT OR IGNORE INTO contact_rules VALUES(?,?)", (sender, category))

    def mode(self, value, account=None, baseline=False):
        with self.mod.connect(account or self.a) as db:
            db.execute("INSERT INTO policy_settings VALUES('mode',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (value,))
            if baseline:
                db.execute("INSERT INTO policy_settings VALUES('baseline_ready','1') ON CONFLICT(key) DO UPDATE SET value='1'")

    def snapshot(self, account=None):
        with self.mod.connect(account or self.a) as db:
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                      if not r[0].startswith("agente_")]
            return {t: sorted(map(tuple, db.execute("SELECT * FROM " + t).fetchall())) for t in tables}

    # Autenticação e escopos ----------------------------------------------
    def test_operational_report_explicit_queue_and_read_scope(self):
        self.conversation()
        before=self.snapshot()
        status,data=self.read("relatorio")
        self.assertEqual(status,200)
        self.assertEqual(data["pendentes_atuais"],1)
        self.assertNotIn("fila",data)
        self.assertNotIn(SENDER,json.dumps(data))
        self.assertNotIn("Quanto fica",json.dumps(data))
        status,data=self.read("relatorio",listar_pendencias={"tamanho":1})
        self.assertEqual(status,200)
        self.assertEqual(data["fila"][0]["contato"],SENDER)
        self.assertNotIn("Quanto fica",json.dumps(data))
        self.assertEqual(self.call("relatorio",{"conta":"acct_001"},token=WRITE)[0],403)
        self.assertEqual(self.call("relatorio",{"conta":self.b.account_id})[0],403)
        self.assertEqual(self.read("relatorio",listar_pendencias={"tamanho":500})[0],422)
        self.assertEqual(before,self.snapshot())

    def test_scopes_and_identity_fail_closed(self):
        self.assertEqual(self.read("estado", contato=SENDER)[0], 200)
        self.assertEqual(self.call("estado", {"conta": "acct_001", "contato": SENDER}, token=WRITE)[0], 403)
        self.assertEqual(self.call("modo", {"conta": "acct_001", "modo": "tests", "operacao_id": "op-000001"},
                                   token=READ)[0], 403)
        self.assertEqual(self.call("estado", {"conta": "acct_001", "contato": SENDER}, agent=None)[0], 403)
        self.assertEqual(self.call("estado", {"conta": "acct_001", "contato": SENDER}, agent="../x")[0], 403)
        self.assertEqual(self.call("estado", {"conta": "acct_001", "contato": SENDER},
                                   token=self.a.config["bridge_secret"])[0], 403)
        self.assertEqual(self.call("estado", {"conta": "nao_existe", "contato": SENDER})[0], 403)
        self.assertEqual(self.call("estado", {"conta": "synthetic_b", "contato": SENDER})[0], 403)
        self.assertEqual(self.read("estado", contato=SENDER, url="http://x")[0], 422)
        self.assertEqual(self.call("estado", {}, method="GET")[0], 405)
        self.assertEqual(self.call("desconhecida", {"conta": "acct_001"})[0], 404)

    def test_missing_or_reused_secret_disables_scope(self):
        for cfg in ({"agent_read_secret": ""}, {"agent_read_secret": self.a.config["bridge_secret"]},
                    {"agent_read_secret": WRITE}):
            account = replace(self.a, config=dict(self.a.config, **cfg))
            self.mod.ACCOUNTS = AccountRegistry([account, self.b])
            token = cfg["agent_read_secret"] or READ
            self.assertEqual(self.call("estado", {"conta": "acct_001", "contato": SENDER}, token=token)[0], 403)

    # Consulta de estado ---------------------------------------------------
    def test_state_matches_routing_decision_in_every_case(self):
        cases = [
            ("tests", None, None, False), ("tests", "pending", "idle", True), ("tests", "pending", "opted_in", True),
            ("tests", "human", "idle", True), ("tests", "done", "idle", True), ("tests", "done", "idle", False),
            ("all", "pending", "origin_review", False), ("new", None, None, False),
        ]
        for index, (mode, status, choice, in_test) in enumerate(cases):
            sender = "55119%08d@s.whatsapp.net" % index
            self.mode(mode)
            if status:
                self.conversation(sender, status, choice)
            if in_test:
                self.rules(sender, "test")
            expected = self.mod.routing_decision("umdoislab", sender, self.a)
            code, body = self.read("estado", contato=sender[:-15])
            self.assertEqual(code, 200)
            self.assertEqual(body["estado_origem"], expected["state"])
            self.assertEqual(body["autoatendimento_efetivo"] == "permitido", expected["allowAutoReply"])
            self.assertEqual(body["motivo"], expected["reason"])
            self.assertNotIn(sender[:-15], json.dumps(body))

    def test_exclusion_new_mode_and_known_contacts(self):
        self.rules(SENDER, "test"); self.rules(SENDER, "excluded")
        self.assertEqual(self.read("estado", contato=SENDER)[1]["motivo_politica"], "excluded")
        self.mode("new")
        self.assertEqual(self.read("estado", contato=OTHER)[1]["motivo_politica"], "baseline_unavailable")
        self.mode("new", baseline=True)
        with self.mod.connect(self.a) as db:
            db.execute("INSERT INTO known_contacts VALUES(?)", (OTHER,))
        self.assertEqual(self.read("estado", contato=OTHER)[1]["motivo_politica"], "known_contact")
        self.assertEqual(self.read("estado", contato=THIRD)[1]["politica_autoatendimento"], "permitido")

    def test_invalid_contacts_and_account_isolation(self):
        for bad in ("123@g.us", "123456789012@lid", "status@broadcast", "abc", "5511999999999@g.us"):
            self.assertEqual(self.read("estado", contato=bad)[0], 422, bad)
        self.conversation(SENDER, "human", account=self.b)
        self.assertEqual(self.read("estado", contato=SENDER)[1]["estado"], "sem_conversa")

    def test_reads_do_not_change_anything_or_touch_network(self):
        self.conversation(); self.rules(SENDER, "test")
        before = self.snapshot()
        self.read("estado", contato=SENDER)
        self.read("regras", contato=SENDER, listar={"categoria": "teste"})
        self.read("resumo", contato=SENDER)
        self.assertEqual(before, self.snapshot())

    # Regras ----------------------------------------------------------------
    def test_rules_counts_contact_and_bounded_listing(self):
        for i in range(25):
            self.rules("55118%08d@s.whatsapp.net" % i, "test")
        self.rules(SENDER, "excluded")
        code, body = self.read("regras", contato=SENDER, listar={"categoria": "teste", "pagina": 2, "tamanho": 10})
        self.assertEqual(code, 200)
        self.assertEqual(body["contagens"], {"teste": 25, "exclusao": 1, "contatos_conhecidos": 0})
        self.assertTrue(body["contato"]["excluido"])
        self.assertEqual(body["contato"]["politica"], "bloqueado")
        self.assertEqual(len(body["listagem"]["itens"]), 10)
        self.assertNotIn("listagem", self.read("regras")[1])
        self.assertEqual(self.read("regras", listar={"categoria": "teste", "tamanho": 500})[0], 422)
        self.assertFalse(body["remetente_legado_configurado"])
        self.assertTrue(body["saude"]["escrita_agente_configurada"])

    # Resumo ----------------------------------------------------------------
    def test_summary_is_bounded_ordered_and_scoped(self):
        self.conversation()
        with self.mod.connect(self.a) as db:
            for i in range(15):
                db.execute("INSERT INTO conversation_turns VALUES(?,?,?,?,?)",
                           (SENDER, "m%02d" % i, "client" if i % 2 else "assistant", "fala %d" % i,
                            "2026-12-26T10:%02d:00+00:00" % i))
            db.execute("INSERT INTO conversation_turns VALUES(?,?,?,?,?)",
                       (OTHER, "x", "client", "segredo de outro contato", "2026-12-26T11:00:00+00:00"))
        code, body = self.read("resumo", contato=SENDER, limite=5)
        self.assertEqual(code, 200)
        self.assertEqual([f["texto"] for f in body["falas"]], ["fala %d" % i for i in range(10, 15)])
        self.assertTrue(body["falas_truncadas"])
        self.assertEqual(body["origem_resumo"], "registrado_pela_automacao")
        self.assertNotIn("segredo de outro contato", json.dumps(body, ensure_ascii=False))
        self.assertEqual(self.read("resumo", contato=OTHER)[1]["conversa"], "inexistente")
        self.assertEqual(self.read("resumo", contato=SENDER, limite=13)[0], 422)

    # Estado da conversa ---------------------------------------------------
    def test_state_change_equals_panel_operation(self):
        for action, agent_action in (("assume", "assumir"), ("resolve", "resolver"), ("reopen", "aguardar")):
            self.conversation(SENDER, "pending", "opted_in"); self.conversation(OTHER, "pending", "opted_in")
            with self.mod.connect(self.a) as db:
                for s in (SENDER, OTHER):
                    db.execute("INSERT OR REPLACE INTO bot_guard VALUES(?,?,?,?)", (s, "x", 2, "t"))
            self.assertEqual(self.fx.http("/api/conversations/" + SENDER + "/" + action, {}, account=self.a)[0], 200)
            code, body = self.write("alterar-estado", contato=OTHER, acao=agent_action,
                                    operacao_id="op-" + agent_action)
            self.assertEqual(code, 200, body)
            with self.mod.connect(self.a) as db:
                rows = {r["sender_id"]: (r["status"], r["choice_state"], r["fallback_count"])
                        for r in db.execute("SELECT * FROM conversations")}
                guards = {r[0] for r in db.execute("SELECT sender_id FROM bot_guard")}
            self.assertEqual(rows[SENDER], rows[OTHER])
            self.assertEqual(SENDER in guards, OTHER in guards)
            self.assertEqual(body["estado_novo"], rows[OTHER][0])

    def test_state_change_guards_idempotency_and_policy(self):
        self.assertEqual(self.write("alterar-estado", contato=SENDER, acao="assumir", operacao_id="op-00001")[1],
                         {"erro": "sem_conversa"})
        self.conversation(SENDER, "human")
        self.assertEqual(self.write("alterar-estado", contato=SENDER, acao="resolver", operacao_id="op-00002",
                                    estado_esperado="pending")[0], 409)
        code, first = self.write("alterar-estado", contato=SENDER, acao="retomar_automatico", operacao_id="op-00003")
        self.assertEqual(code, 200)
        self.assertEqual(first["estado_novo"], "done")
        # Contato fora da lista de testes continua bloqueado depois de retomar.
        self.assertEqual(first["releitura"]["autoatendimento_efetivo"], "bloqueado")
        self.conversation(SENDER, "human")
        code, again = self.write("alterar-estado", contato=SENDER, acao="retomar_automatico", operacao_id="op-00003")
        self.assertTrue(again["repetida"])
        self.assertEqual(self.read("estado", contato=SENDER)[1]["estado_origem"], "human")
        self.assertEqual(self.write("alterar-estado", contato=SENDER, acao="assumir", operacao_id="op-00003")[1],
                         {"erro": "operacao_id_reutilizado"})
        self.assertEqual(self.write("alterar-estado", contato=SENDER, acao="responder", operacao_id="op-00004")[0], 422)

    def test_concurrent_agent_and_panel_actions_stay_consistent(self):
        from concurrent.futures import ThreadPoolExecutor
        self.conversation(SENDER, "pending")
        def panel():
            return self.fx.http("/api/conversations/" + SENDER + "/resolve", {}, account=self.a)[0]
        def agent(i):
            return self.write("alterar-estado", contato=SENDER, acao="assumir", operacao_id="op-conc-%03d" % i)[0]
        with ThreadPoolExecutor(8) as pool:
            results = [pool.submit(panel) for _ in range(4)] + [pool.submit(agent, i) for i in range(4)]
            self.assertTrue(all(r.result() == 200 for r in results))
        with self.mod.connect(self.a) as db:
            status = db.execute("SELECT status FROM conversations WHERE sender_id=?", (SENDER,)).fetchone()[0]
            self.assertEqual(db.execute("SELECT COUNT(*) FROM agente_operacoes").fetchone()[0], 4)
        self.assertIn(status, ("human", "done"))

    # Contatos de teste e exclusões -----------------------------------------
    def test_contact_management_is_exact_and_preserves_other_rules(self):
        self.rules(OTHER, "test"); self.rules(THIRD, "excluded"); self.rules(SENDER, "test", account=self.b)
        code, body = self.write("contato", contato="+55 (11) 99999-9999", categoria="teste",
                                operacao="adicionar", operacao_id="op-add-1")
        self.assertEqual(code, 200, body)
        self.assertTrue(body["alterado"])
        self.assertEqual(self.write("contato", contato=SENDER, categoria="teste", operacao="adicionar",
                                    operacao_id="op-add-2")[1]["alterado"], False)
        self.write("contato", contato=SENDER, categoria="exclusao", operacao="adicionar", operacao_id="op-exc-1")
        self.assertEqual(self.read("estado", contato=SENDER)[1]["motivo_politica"], "excluded")
        self.write("contato", contato=SENDER, categoria="teste", operacao="remover", operacao_id="op-rem-1")
        with self.mod.connect(self.a) as db:
            rules = sorted(map(tuple, db.execute("SELECT * FROM contact_rules")))
        self.assertEqual(rules, sorted([(OTHER, "test"), (THIRD, "excluded"), (SENDER, "excluded")]))
        with self.mod.connect(self.b) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM contact_rules").fetchone()[0], 1)
        for bad in ("123@g.us", "1@lid", ""):
            self.assertEqual(self.write("contato", contato=bad, categoria="teste", operacao="adicionar",
                                        operacao_id="op-bad-1")[0], 422)
        self.assertEqual(self.write("contato", contato=SENDER, categoria="todos", operacao="adicionar",
                                    operacao_id="op-bad-2")[0], 422)

    # Modo -----------------------------------------------------------------
    def test_mode_changes_follow_panel_rules(self):
        self.assertEqual(self.write("modo", modo="new", operacao_id="op-mode-1")[1], {"erro": "baseline_ausente"})
        self.assertEqual(self.read("regras")[1]["modo"], "tests")
        code, body = self.write("modo", modo="all", modo_esperado="tests", operacao_id="op-mode-2")
        self.assertEqual((code, body["modo_anterior"], body["modo_novo"]), (200, "tests", "all"))
        self.assertIn("observacao", body)
        self.assertEqual(self.write("modo", modo="tests", modo_esperado="new", operacao_id="op-mode-3")[0], 409)
        self.assertEqual(self.write("modo", modo="tests", operacao_id="op-mode-4")[1]["modo_novo"], "tests")
        with self.mod.connect(self.b) as db:
            self.assertEqual(self.mod.get_policy(db)["mode"], "tests")

    def test_audit_has_no_contact_or_secret(self):
        self.conversation()
        self.write("alterar-estado", contato=SENDER, acao="assumir", operacao_id="op-audit-1")
        self.write("contato", contato="1@lid", categoria="teste", operacao="adicionar", operacao_id="op-audit-2")
        with self.mod.connect(self.a) as db:
            rows = [tuple(r) for r in db.execute("SELECT agente,acao,conta_ref,resultado FROM agente_auditoria")]
        self.assertEqual([r[3] for r in rows], ["reservada", "aplicada", "recusada:contato_invalido"])
        raw = json.dumps(rows)
        for forbidden in ("5511999999999", READ, WRITE, "acct_001"):
            self.assertNotIn(forbidden, raw)

    # HTTP real ------------------------------------------------------------
    def test_real_http_route_without_ingress(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), self.mod.Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("POST", "/agente/v1/estado", json.dumps({"conta": "acct_001", "contato": SENDER}),
                         {"Authorization": "Bearer " + READ, "X-Agente": "Dot", "Content-Type": "application/json"})
            res = conn.getresponse()
            self.assertEqual(res.status, 200)
            self.assertEqual(json.loads(res.read())["estado"], "sem_conversa")
            conn.close()
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("POST", "/accounts/acct_001/agente/v1/estado", json.dumps({"conta": "acct_001"}),
                         {"Authorization": "Bearer " + READ, "X-Agente": "Dot"})
            self.assertIn(conn.getresponse().status, (403, 404))
            conn.close()
        finally:
            server.shutdown(); server.server_close(); worker.join(timeout=5)


    def test_durable_reservation_survives_failed_receipt_and_replay(self):
        mod = self.mod.atendimento_agente
        deps = self.mod.AGENT_DEPENDENCIES
        body = {"conta": "acct_001", "operacao_id": "crash-op-001", "contato": SENDER}
        effects = []
        def interrupted_after_effect():
            effects.append("applied")
            with deps.connect(self.a) as db:
                row = db.execute("SELECT resposta FROM agente_operacoes").fetchone()
                self.assertEqual(row[0], "null")  # committed before mutation
                db.execute("INSERT OR IGNORE INTO contact_rules VALUES(?,?)", (SENDER, "test"))
            raise RuntimeError("simulated process loss after effect")
        for _ in range(2):
            with self.assertRaises(mod.Recusa) as rejected:
                mod.executar_escrita(self.a, body, deps, "Claude", "contato", interrupted_after_effect)
            self.assertEqual((rejected.exception.status, rejected.exception.codigo), (409, "resultado_incerto"))
        self.assertEqual(effects, ["applied"])
        with self.assertRaises(mod.Recusa) as rejected:
            mod.executar_escrita(self.a, {**body, "contato": OTHER}, deps, "Claude", "contato", interrupted_after_effect)
        self.assertEqual(rejected.exception.codigo, "operacao_id_reutilizado")
        self.assertEqual(effects, ["applied"])

    def test_wa_proxy_and_ingress_rejected(self):
        mod = self.mod.atendimento_agente
        for header in ("X-Forwarded-For", "X-Ingress-Path"):
            handler = self.mod.Handler.__new__(self.mod.Handler)
            handler.path = "/agente/v1/estado"
            raw = json.dumps({"conta": "acct_001", "contato": SENDER}).encode()
            handler.headers = {"Authorization": "Bearer " + READ, "Content-Length": str(len(raw)),
                               "X-Agente": "Claude", header: "proxy"}
            handler.rfile = io.BytesIO(raw)
            handler.respond = lambda code, data: (code, data)
            self.assertEqual(mod.handle(handler, "POST", self.mod.ACCOUNTS, self.mod.AGENT_DEPENDENCIES),
                             (403, {"erro": "acesso_negado"}))


if __name__ == "__main__":
    unittest.main()
