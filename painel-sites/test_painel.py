import json, os, tempfile, threading, time, unittest, urllib.error, urllib.request
from datetime import timedelta
from http.server import ThreadingHTTPServer
from unittest import mock
import fontes, painel

HOJE = fontes.agora().strftime("%Y-%m-%d")


class Soma(unittest.TestCase):
    def grupo(self, marca, hora, visitas, paginas):
        return {"count": paginas, "sum": {"visits": visitas}, "dimensions": {"siteTag": marca, "datetimeHour": hora}}

    def test_dia_de_sao_paulo_e_um_medidor_so(self):
        conta = {"horas": [self.grupo("novo1", "2027-01-02T02:00:00Z", 2, 3), self.grupo("novo1", "2027-01-02T03:00:00Z", 1, 1), self.grupo("velho", "2027-01-02T03:00:00Z", 50, 90)],
                 "recente": [self.grupo("novo1", "", 1, 1), self.grupo("velho", "", 9, 9)]}
        r = fontes.somar_medidor(conta, "novo")
        self.assertEqual(r["dias"], {"2027-01-01": {"visitas": 2, "paginas": 3}, "2027-01-02": {"visitas": 1, "paginas": 1}})
        self.assertEqual((r["agora"], r["medidores"]), (1, 2))
        self.assertEqual(fontes.somar_medidor(conta, "")["agora"], 9)

    def test_sem_visita_nenhuma(self):
        self.assertEqual(fontes.somar_medidor({"horas": [], "recente": []}, "x"), {"dias": {}, "medidores": 0, "agora": 0})

    def test_medidor_so_pede_a_semana_exata(self):
        c, pedidos = fontes.Cloudflare(None), []
        c.conta = lambda d: "conta"
        c._grafo = lambda consulta, v: pedidos.append(v) or {"accounts": [{"horas": [], "recente": []}]}
        semana = (fontes.agora() - timedelta(days=6)).strftime("%Y-%m-%d")
        self.assertEqual(c.medidor("x.com", 62)["desde"], semana)
        self.assertEqual(c.medidor("x.com", 1)["desde"], HOJE)

    def test_estimativa_antiga_sai_uma_vez_so(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, "p.db")
            g = painel.Guarda(caminho)
            for f in ("medidor_artesao", "loja"):
                g.deu_certo(f, [HOJE], {"dias": {HOJE: {"visitas": 10}}}, 1)
            with g.db:
                g.db.execute("PRAGMA user_version=0")
            g.db.close()
            g = painel.Guarda(caminho)
            self.assertEqual((g.tudo("medidor_artesao", "")[0], len(g.tudo("loja", "")[0])), ({}, 1))
            g.deu_certo("medidor_artesao", [HOJE], {"dias": {HOJE: {"visitas": 3}}}, 2)
            g.db.close()
            g = painel.Guarda(caminho)
            self.assertEqual(g.tudo("medidor_artesao", "")[0][HOJE], {"visitas": 3})
            g.db.close()

    def test_troca_de_contador_nao_mistura(self):
        with tempfile.TemporaryDirectory() as pasta:
            p, _ = painel.montar(pasta, {})
            dias, n = painel.dias_ate_hoje(4), {"visitas": 99, "paginas": 120}
            p.guarda.deu_certo("entrada_cartao", dias[:3], {"dias": {d: n for d in dias[:3]}}, 1)
            f = p.fontes["medidor_cartao"]
            sites = [{**s, "troca": {**s["troca"], "dia": dias[1]}} if s.get("troca") else s for s in painel.SITES]
            with mock.patch.object(painel, "SITES", sites):
                f.ler = lambda _: {"dias": {}, "agora": 0}
                p.uma_leitura(f)
                self.assertIsNone(p.dados()["fontes"]["medidor_cartao"]["primeiro"])  # sem visita medida ainda: a tela mostra traço, não zero
                f.ler = lambda _: {"dias": {dias[2]: {"visitas": 8, "paginas": 8}}, "agora": 0}
                p.uma_leitura(f)
                d = p.dados()
                f.ler = mock.Mock(side_effect=fontes.Falha("sem resposta do serviço"))
                p.uma_leitura(f)
                self.assertEqual(p.dados()["fontes"]["medidor_cartao"]["estado"], "falhou")
            self.assertEqual(d["antigas"], {"entrada_cartao": {dias[0]: n, dias[1]: n}})
            self.assertNotIn("entrada_cartao", d["fontes"])
            self.assertEqual((d["fontes"]["medidor_cartao"]["primeiro"], d["fontes"]["medidor_cartao"]["dias"][dias[1]]), (dias[2], {}))
            p.guarda.db.close()

    def test_vendas_do_cartao(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.executescript("""CREATE TABLE orders(id,payment_status,total_cents);CREATE TABLE payments(order_id,mode,approved_at);
          CREATE TABLE renewals(state,mode,approved_at,price_cents);
          INSERT INTO orders VALUES(1,'PAID',12000),(2,'REFUNDED',12000),(3,'WAIVED_BY_COUPON',0),(4,'PAID',500),(5,'REJECTED',500),(6,'PAID',12000);
          INSERT INTO payments VALUES(1,'live',1798776000000),(2,'live',1798776000000),(4,'test',1798776000000),(5,'live',NULL),(6,'live',1798768800000);
          INSERT INTO renewals VALUES('PAID','live',1798776000000,9000),('REFUNDED','live',1798776000000,9000);""")
        # 1798768800 = 01/01/2027 02:00 UTC, ainda 31/12 em São Paulo
        self.assertEqual(db.execute(fontes.VENDAS_CARTAO, (0, 0)).fetchall(), [("2026-12-31", 1, 12000), ("2027-01-01", 2, 21000)])


class Leituras(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.resposta = {"dias": {HOJE: {"visitas": 7, "paginas": 9}}, "agora": 2}
        def ler(n):
            if isinstance(self.resposta, Exception):
                raise self.resposta
            return self.resposta
        self.f = painel.Fonte("loja", "Teste", "conta", 100, ler)
        self.p = painel.Painel(painel.Guarda(os.path.join(self.pasta.name, "p.db")), [self.f])

    def tearDown(self):
        self.p.guarda.db.close(); self.pasta.cleanup()

    def test_falha_nunca_vira_zero_nem_numero_atual(self):
        self.assertEqual(self.p.dados()["fontes"]["loja"]["estado"], "lendo")
        self.assertEqual(self.p.uma_leitura(self.f), 100)
        d = self.p.dados()["fontes"]["loja"]
        self.assertEqual((d["estado"], d["agora"], d["dias"][HOJE]["visitas"], d["primeiro"]), ("ok", 2, 7, HOJE))
        self.resposta = fontes.Falha("sem resposta do serviço")
        self.p.uma_leitura(self.f)
        d = self.p.dados()["fontes"]["loja"]
        self.assertEqual((d["estado"], d["agora"], d["dias"][HOJE]["visitas"], d["erro"]), ("falhou", None, 7, "sem resposta do serviço"))
        self.assertTrue(d["ok_em"] and d["erro_em"])
        self.resposta = KeyError("x")
        self.p.uma_leitura(self.f)
        self.assertEqual(self.p.dados()["fontes"]["loja"]["estado"], "falhou")
        self.resposta = {"dias": {}, "agora": 0}
        self.p.uma_leitura(self.f)
        d = self.p.dados()["fontes"]["loja"]
        self.assertEqual((d["estado"], d["dias"][HOJE]), ("ok", {}))

    def test_leitura_parada_aparece(self):
        self.p.uma_leitura(self.f)
        with mock.patch.object(painel.time, "time", lambda: time.monotonic() * 0 + self.p.guarda.tudo("loja", "")[2]["ok_em"] + 9999):
            self.assertEqual(self.p.dados()["fontes"]["loja"]["estado"], "parado")

    def test_sem_credencial(self):
        self.resposta = fontes.SemCredencial("falta ligar")
        self.assertEqual(self.p.uma_leitura(self.f), 60)
        self.assertEqual(self.p.dados()["fontes"]["loja"]["estado"], "falta")


class Chaves(unittest.TestCase):
    def test_chave_errada_nao_substitui_a_boa(self):
        with tempfile.TemporaryDirectory() as d:
            c = fontes.Chaves(d); c.guardar("cloudflare", "a" * 40)
            n = fontes.Cloudflare(c)
            with mock.patch.object(fontes, "pedir", return_value=(403, b"{}")), self.assertRaises(fontes.Falha):
                n.ligar("b" * 40, "x")
            self.assertEqual(c.ler("cloudflare"), "a" * 40)
            self.assertEqual(os.stat(os.path.join(d, "chaves", "cloudflare")).st_mode & 0o777, 0o600)

    def test_google_assina_e_le(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            pem = subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"], capture_output=True, check=True).stdout.decode()
            c = fontes.Chaves(d); c.guardar("google.json", json.dumps({"private_key": pem, "client_email": "robo@exemplo"}))
            vistos = []
            def falso(host, metodo, caminho, corpo=None, cab=None, espera=0):
                vistos.append(caminho)
                if host.startswith("oauth2"):
                    self.assertIn("assertion=", corpo); return 200, b'{"access_token":"t","expires_in":3600}'
                if "Realtime" in caminho:
                    return 200, b'{"rows":[{"metricValues":[{"value":"3"}]}]}'
                return 200, b'{"rows":[{"dimensionValues":[{"value":"20270101"}],"metricValues":[{"value":"5"},{"value":"8"}]}]}'
            with mock.patch.object(fontes, "pedir", falso):
                g = fontes.Google(c, "1")
                self.assertEqual(g.ler(2), {"dias": {"2027-01-01": {"visitas": 5, "paginas": 8}}, "agora": 3})
            self.assertEqual(len([v for v in vistos if v == "/token"]), 1)


class Servidor(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        p, loja = painel.montar(self.pasta.name, {})
        self.assertEqual(len(loja.preparar()), 64)
        painel.Tela.painel = p
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), painel.Tela)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def tearDown(self):
        self.s.shutdown(); self.s.server_close(); painel.Tela.painel.guarda.db.close(); self.pasta.cleanup()

    def pedir(self, caminho, corpo=None, **cab):
        r = urllib.request.Request(f"http://127.0.0.1:{self.s.server_port}{caminho}", corpo, {k.replace("_", "-"): v for k, v in cab.items()})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r) as x:
                return x.status, x.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_so_administrador_pelo_home_assistant(self):
        self.assertEqual(self.pedir("/saude")[0], 200)
        self.assertEqual(self.pedir("/")[0], 403)
        self.assertEqual(self.pedir("/", X_Remote_User_Groups="system-admin")[0], 403)
        with mock.patch.object(painel, "PORTEIRO", "127.0.0.1"):
            self.assertEqual(self.pedir("/", X_Remote_User_Groups="system-users")[0], 403)
            base = {"X_Remote_User_Groups": "system-admin", "X_Ingress_Path": "/api/hassio_ingress/abc"}
            for c in ("/", "/app.js", "/estilo.css", "/icone.png", "/api/hassio_ingress/abc/app.js"):
                self.assertEqual(self.pedir(c, **base)[0], 200, c)
            self.assertEqual(self.pedir("/../painel.py", **base)[0], 404)
            d = json.loads(self.pedir("/api/dados", **base)[1])
            self.assertEqual(len(d["sites"]), 4); self.assertEqual(len(d["dias"]), painel.HISTORICO)
            for s in d["sites"]:
                for k in ("visitas", "vendas", "extra"):
                    if s.get(k): self.assertIn(s[k], d["fontes"])
                if s.get("troca"): self.assertIn(s["troca"]["fonte"], d["antigas"])
            self.assertEqual(self.pedir("/api/ligar", b'{"cloudflare":"x"}', Content_Type="application/json", Sec_Fetch_Site="cross-site", **base)[0], 400)
            self.assertEqual(self.pedir("/api/ligar", b'{"cloudflare":"x"}', Content_Type="application/json", **base)[0], 422)


if __name__ == "__main__":
    unittest.main()
