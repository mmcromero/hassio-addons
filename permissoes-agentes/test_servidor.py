import http.client, json, os, tempfile, threading, unittest
from http.server import ThreadingHTTPServer
import servidor as s


class Falsa:
    """Forja de mentira: guarda o que chegou e devolve o combinado."""
    pedidos, resposta, cai = [], (200, b"{}", {"Content-Type": "application/json", "Set-Cookie": "x"}), False
    def __init__(self, nome, porta, ip, timeout): self.destino = (nome, porta, ip)
    def request(self, metodo, caminho, corpo, cab):
        if Falsa.cai: raise ConnectionRefusedError
        Falsa.pedidos.append((self.destino, metodo, caminho, corpo, cab))
    def getresponse(self): return self
    status = property(lambda self: Falsa.resposta[0])
    def read(self, n): return Falsa.resposta[1]
    def getheader(self, k): return Falsa.resposta[2].get(k)
    def close(self): pass


ADM = {"X-Remote-User-Groups": "system-admin", "X-Ingress-Path": "/api/hassio_ingress/abc"}


class Teste(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.pasta = t.name
        with open(t.name + "/ligacao.json", "w") as f: json.dump({"nome": "forja.exemplo", "porta": 8445, "ip": "100.64.0.1"}, f)
        class T(s.Tela):
            chave, pasta, ligar = s.chave(t.name), t.name, Falsa
            def log_message(self, *a): pass
        Falsa.pedidos, Falsa.cai, Falsa.resposta = [], False, (200, b'{"a":1}', {"Content-Type": "application/json", "Set-Cookie": "x"})
        self.T = T; self.porteiro, s.PORTEIRO = s.PORTEIRO, "127.0.0.1"
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), T); threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def tearDown(self): s.PORTEIRO = self.porteiro; self.srv.shutdown(); self.srv.server_close()
    def pede(self, metodo, caminho, corpo=None, **cab):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=5)
        c.request(metodo, caminho, corpo, cab); r = c.getresponse(); d = r.read(); c.close(); return r.status, d, r
    def test_repassa_so_o_combinado_com_a_chave(self):
        e, d, r = self.pede("GET", "/api/estado", **ADM)
        self.assertEqual((e, d, r.getheader("Set-Cookie")), (200, b'{"a":1}', None))
        destino, m, caminho, corpo, cab = Falsa.pedidos[0]
        self.assertEqual((destino, m, caminho, corpo), (("forja.exemplo", 8445, "100.64.0.1"), "GET", "/api/estado", None))
        self.assertEqual(cab, {"X-Painel-Chave": self.T.chave})
        self.assertEqual(self.pede("GET", "/api/hassio_ingress/abc/api/estado", **ADM)[0], 200)
        self.assertEqual(self.pede("GET", "/api/hassio_ingress/outro/api/estado", **ADM)[0], 404)
    def test_so_administrador_pelo_home_assistant(self):
        for cab in ({}, {"X-Remote-User-Groups": "system-users"}): self.assertEqual(self.pede("GET", "/", **cab)[0], 403)
        s.PORTEIRO = "172.30.32.2"; self.assertEqual(self.pede("GET", "/", **ADM)[0], 403); self.assertEqual(Falsa.pedidos, [])
        self.assertEqual(self.pede("GET", "/saude")[0], 200)
    def test_gravacao_exige_json_da_propria_pagina(self):
        J = {"Content-Type": "application/json"}
        self.assertEqual(self.pede("POST", "/api/salvar", b"{}", **ADM, **J)[0], 200)
        self.assertEqual(self.pede("POST", "/api/salvar", b"{}", **ADM)[0], 400)
        self.assertEqual(self.pede("POST", "/api/salvar", b"{}", **ADM, **J, **{"Sec-Fetch-Site": "cross-site"})[0], 400)
        self.assertEqual(self.pede("POST", "/api/salvar", b"x" * 40000, **ADM, **J)[0], 400)
        self.assertEqual(self.pede("POST", "/api/outro", b"{}", **ADM, **J)[0], 404); self.assertEqual(len(Falsa.pedidos), 1)
    def test_forja_fora_ou_sem_reconhecer(self):
        Falsa.cai = True
        self.assertIn("continuam valendo", self.pede("GET", "/", **ADM)[1].decode()); self.assertEqual(self.pede("GET", "/api/estado", **ADM)[0], 502)
        Falsa.cai = False; Falsa.resposta = (403, b"segredo", {}); e, d, _ = self.pede("GET", "/api/estado", **ADM)
        self.assertEqual(e, 502); self.assertNotIn(b"segredo", d)
        os.unlink(self.pasta + "/ligacao.json"); self.assertEqual(self.pede("GET", "/api/estado", **ADM)[0], 502)
    def test_chave_nasce_uma_vez_e_protegida(self):
        self.assertEqual(s.chave(self.pasta), self.T.chave); self.assertEqual(os.stat(self.pasta + "/chave").st_mode & 0o777, 0o600)


if __name__ == "__main__": unittest.main()
