"""Painel dos Sites: lê cada fonte sozinho, guarda o histórico por dia e mostra numa tela só.

Nenhuma IA alimenta nada aqui. Cada fonte tem a própria leitura, a hora da última que deu certo
e a falha atual, para a tela nunca mostrar número velho como se fosse de agora.
"""
import json, os, sqlite3, threading, time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import fontes

PORTEIRO = "172.30.32.2"  # único endereço por onde o Home Assistant entrega a tela
AQUI = os.path.dirname(os.path.abspath(__file__))
HISTORICO = 62  # dias lidos por vez; cobre 30 dias e os 30 anteriores
ARQUIVOS = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            "/estilo.css": ("estilo.css", "text/css; charset=utf-8"), "/icone.png": ("icone.png", "image/png")}

SITES = [
    {"id": "umdoislab", "nome": "UmDoisLab", "dominio": "umdoislab.com.br", "visitas": "loja_visitas", "extra": "google", "vendas": "loja"},
    {"id": "artesao", "nome": "Artesão Digital", "dominio": "artesaodigital.com.br", "visitas": "medidor_artesao", "vendas": None},
    {"id": "avisaqui", "nome": "Avisaqui", "dominio": "avisaqui.com.br", "visitas": "medidor_avisaqui", "vendas": None},
    {"id": "cartao", "nome": "Cartão Virtual", "dominio": "appcartaovirtual.com.br", "visitas": "medidor_cartao", "vendas": "vendas_cartao",
     "troca": {"dia": "2027-01-01", "fonte": "entrada_cartao"}},  # até esse dia a contagem era outra; fica guardada e nunca entra na soma
]
NUVEM = ("medidor_artesao", "medidor_avisaqui", "medidor_cartao", "vendas_cartao")
BANCO = "cartoes-wallet-comercial"


class Fonte:
    """Uma leitura que se repete. `ler(dias)` devolve {"dias": {dia: números}, "agora": n}."""
    def __init__(self, nome, titulo, conta, intervalo, ler, curto=HISTORICO):
        self.nome, self.titulo, self.conta, self.intervalo, self.ler, self.curto = nome, titulo, conta, intervalo, ler, curto
        self.acorda, self.completa_em, self.lendo = threading.Event(), 0, False


class Guarda:
    def __init__(self, caminho):
        self.trava = threading.Lock()
        self.db = sqlite3.connect(caminho, check_same_thread=False)
        self.db.executescript("""PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS dias(fonte TEXT, dia TEXT, numeros TEXT NOT NULL, PRIMARY KEY(fonte,dia));
          CREATE TABLE IF NOT EXISTS leituras(fonte TEXT PRIMARY KEY, ok_em INTEGER, agora INTEGER, erro TEXT, erro_em INTEGER, falta INTEGER NOT NULL DEFAULT 0);""")
        if self.db.execute("PRAGMA user_version").fetchone()[0] < 1:  # até a 0.1.1 os medidores guardaram estimativas por amostra
            with self.db:
                self.db.execute("DELETE FROM dias WHERE fonte LIKE 'medidor_%'")
                self.db.execute("PRAGMA user_version=1")

    def deu_certo(self, fonte, janela, resultado, quando):
        with self.trava, self.db:
            for dia in janela:
                self.db.execute("INSERT INTO dias VALUES(?,?,?) ON CONFLICT DO UPDATE SET numeros=excluded.numeros",
                                (fonte, dia, json.dumps(resultado["dias"].get(dia) or {})))
            self.db.execute("""INSERT INTO leituras VALUES(?,?,?,NULL,NULL,0) ON CONFLICT DO UPDATE SET
              ok_em=excluded.ok_em,agora=excluded.agora,erro=NULL,erro_em=NULL,falta=0""", (fonte, quando, resultado.get("agora")))

    def deu_errado(self, fonte, erro, falta, quando):
        with self.trava, self.db:
            self.db.execute("""INSERT INTO leituras VALUES(?,NULL,NULL,?,?,?) ON CONFLICT DO UPDATE SET
              erro=excluded.erro,erro_em=coalesce(leituras.erro_em,excluded.erro_em),falta=excluded.falta""", (fonte, erro, quando, int(falta)))

    def tudo(self, fonte, desde):
        with self.trava:
            dias = {d: json.loads(n) for d, n in self.db.execute("SELECT dia,numeros FROM dias WHERE fonte=? AND dia>=? ORDER BY dia", (fonte, desde))}
            primeiro = self.db.execute("SELECT min(dia) FROM dias WHERE fonte=? AND numeros<>'{}'", (fonte,)).fetchone()[0]
            r = self.db.execute("SELECT ok_em,agora,erro,erro_em,falta FROM leituras WHERE fonte=?", (fonte,)).fetchone()
        return dias, primeiro, dict(zip(("ok_em", "agora", "erro", "erro_em", "falta"), r or (None,) * 5))


def dias_ate_hoje(n):
    hoje = fontes.agora()
    return [(hoje - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n - 1, -1, -1)]


class Painel:
    def __init__(self, guarda, lista, nuvem=None, metas=(), mes=""):
        self.guarda, self.fontes, self.nuvem, self.metas, self.mes = guarda, {f.nome: f for f in lista}, nuvem, list(metas), mes

    def uma_leitura(self, f):
        """Lê, guarda e devolve quantos segundos esperar."""
        t = int(time.time())
        completa = t - f.completa_em > 21600
        n = HISTORICO if completa else f.curto
        f.lendo = True
        try:
            r = f.ler(n)
            janela = [d for d in dias_ate_hoje(n) if d >= r.get("desde", "")]
            self.guarda.deu_certo(f.nome, janela, r, int(time.time()))
            if completa:
                f.completa_em = t
            return f.intervalo
        except fontes.Falha as e:
            self.guarda.deu_errado(f.nome, str(e), isinstance(e, fontes.SemCredencial), t)
            return 60 if isinstance(e, fontes.SemCredencial) else max(60, f.intervalo)
        except Exception as e:
            print(f"LEITURA {f.nome} {type(e).__name__}: {str(e)[:200]}", flush=True)
            self.guarda.deu_errado(f.nome, "resposta que não deu para entender", False, t)
            return max(300, f.intervalo)
        finally:
            f.lendo = False

    def repetir(self, f):
        while True:
            espera = self.uma_leitura(f)
            f.acorda.clear()
            f.acorda.wait(espera)

    def comecar(self):
        for f in self.fontes.values():
            threading.Thread(target=self.repetir, args=(f,), daemon=True, name=f.nome).start()

    def atualizar(self, espera=40):
        """Botão Atualizar: lê tudo agora e só responde quando terminar."""
        t = int(time.time())
        for f in self.fontes.values():
            f.acorda.set()
        while time.time() - t < espera:
            time.sleep(.3)
            e = [self.guarda.tudo(n, "9")[2] for n in self.fontes]
            if all((x["ok_em"] or 0) >= t or x["erro"] for x in e) and not any(f.lendo or f.acorda.is_set() for f in self.fontes.values()):
                return

    def dados(self):
        t, dias = int(time.time()), dias_ate_hoje(HISTORICO)
        saida = {}
        for f in self.fontes.values():
            guardados, primeiro, e = self.guarda.tudo(f.nome, dias[0])
            if e["falta"] and not e["ok_em"]:
                estado = "falta"
            elif e["erro"]:
                estado = "falhou"
            elif not e["ok_em"]:
                estado = "lendo"
            else:
                estado = "ok" if t - e["ok_em"] < f.intervalo * 3 + 120 else "parado"
            saida[f.nome] = {"titulo": f.titulo, "conta": f.conta, "estado": estado, "ok_em": e["ok_em"], "erro": e["erro"], "erro_em": e["erro_em"],
                             "agora": e["agora"] if estado == "ok" else None, "primeiro": primeiro, "dias": guardados}
        antigas = {s["troca"]["fonte"]: {d: n for d, n in self.guarda.tudo(s["troca"]["fonte"], dias[0])[0].items() if n and d <= s["troca"]["dia"]}
                   for s in SITES if s.get("troca")}
        return {"hora": t, "hoje": dias[-1], "dias": dias, "sites": SITES, "fontes": saida, "antigas": antigas, "ligar_cloudflare": any(saida[n]["estado"] == "falta" or (saida[n]["erro"] or "").startswith("a Cloudflare recusou") for n in NUVEM if n in saida),
                "metas": self.metas if self.mes and dias[-1].startswith(self.mes) else []}


def montar(pasta, opcoes):
    chaves = fontes.Chaves(pasta)
    nuvem = fontes.Cloudflare(chaves)
    google = fontes.Google(chaves, opcoes.get("propriedade_google") or "")
    loja = fontes.Loja(chaves, "umdoislab.com.br")

    def da_loja(parte):
        def ler(dias):
            d = loja.ler(dias)
            if d.get(parte) is None:
                raise fontes.Falha("a loja não informou as visitas")
            return {"dias": d[parte]}
        return ler
    lista = [
        Fonte("loja_visitas", "Estatísticas da loja", "Pessoas diferentes que abriram a loja no dia, contadas pelo Jetpack, aceitando ou não os cookies. Nos períodos é a soma dos dias, então quem volta em outro dia conta de novo.", 300, da_loja("visitas")),
        Fonte("google", "Google Analytics", "Visitas de quem aceitou os cookies da loja. É sempre menor que o total.", 120, google.ler),
        Fonte("loja", "Pedidos da loja", "Pedidos pagos no site e valor dos produtos, sem frete e já sem estornos. Venda fora do site não entra.", 180, da_loja("vendas")),
        Fonte("medidor_artesao", "Medidor da Cloudflare", "Visitas vindas de fora do site, sem robôs. Quem abre várias páginas seguidas conta uma visita.", 120, lambda n: nuvem.medidor("artesaodigital.com.br", n), 2),
        Fonte("medidor_avisaqui", "Medidor da Cloudflare", "Visitas vindas de fora do site, sem robôs. Quem abre várias páginas seguidas conta uma visita.", 120, lambda n: nuvem.medidor("avisaqui.com.br", n, "2059b2f8"), 2),
        Fonte("medidor_cartao", "Medidor da Cloudflare", "Visitas à página inicial vindas de fora do site, sem robôs. A página de compra não entra. Começou na manhã de 01/01/2027; antes, a contagem era outra e podia incluir robôs.", 120, lambda n: nuvem.medidor("appcartaovirtual.com.br", n, "6f7872f7"), 2),
        Fonte("vendas_cartao", "Pagamentos do Cartão Virtual", "Cartões e renovações com pagamento aprovado, valor cheio, antes da taxa do Mercado Pago. Estorno e cupom sem valor não entram.", 300, lambda n: nuvem.vendas_cartao("appcartaovirtual.com.br", BANCO, n)),
    ]
    metas = [m for m in (
        {"nome": "Loja UmDoisLab", "centavos": int(opcoes.get("meta_loja") or 0) * 100, "fontes": ["loja"], "nota": ""},
        {"nome": "Produtos digitais", "centavos": int(opcoes.get("meta_digitais") or 0) * 100, "fontes": ["vendas_cartao"],
         "nota": "Por enquanto só soma o Cartão Virtual. Artesão Digital e Avisaqui ainda não informam vendas."}) if m["centavos"]]
    return Painel(Guarda(os.path.join(pasta, "painel.db")), lista, nuvem, metas, opcoes.get("meta_mes") or ""), loja


class Tela(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version, timeout, painel = "tela", "", "HTTP/1.1", 60, None

    def log_message(self, *a):
        pass

    def responde(self, codigo, corpo, tipo="application/json; charset=utf-8"):
        self.send_response(codigo)
        for k, v in {"Content-Type": tipo, "Content-Length": str(len(corpo)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "Referrer-Policy": "no-referrer", "Content-Security-Policy":
                     "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def erro(self, codigo, texto):
        self.close_connection = True
        self.responde(codigo, json.dumps({"erro": texto}, ensure_ascii=False).encode())

    def administrador(self):
        grupos = ",".join(self.headers.get_all("X-Remote-User-Groups") or [])
        return self.client_address[0] == PORTEIRO and "system-admin" in {g.strip() for g in grupos.split(",")}

    def atende(self, metodo):
        caminho = self.path.split("?")[0]
        if metodo == "GET" and caminho == "/saude":
            return self.responde(200, b"ok", "text/plain")
        if not self.administrador():
            return self.erro(403, "Só o administrador do Home Assistant abre esta tela.")
        base = self.headers.get("X-Ingress-Path", "").rstrip("/")  # o prefixo da sessão pode vir ou não
        if base and caminho.startswith(base + "/"):
            caminho = caminho[len(base):]
        if metodo == "GET" and caminho in ARQUIVOS:
            nome, tipo = ARQUIVOS[caminho]
            with open(os.path.join(AQUI, "tela", nome), "rb") as f:
                return self.responde(200, f.read(), tipo)
        if metodo == "POST" and caminho in ("/api/atualizar", "/api/ligar"):
            tamanho = self.headers.get("Content-Length") or "0"
            if (self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin" or not tamanho.isdigit() or int(tamanho) > 1024
                    or self.headers.get("Content-Type", "").split(";")[0] != "application/json"):
                return self.erro(400, "Pedido inválido.")
            corpo = self.rfile.read(int(tamanho))
            if caminho == "/api/ligar":
                try:
                    valor = json.loads(corpo)["cloudflare"]
                    self.painel.nuvem.ligar(str(valor).strip(), BANCO)
                except fontes.Falha as e:
                    return self.erro(422, f"Não liguei: {e}.")
                except (ValueError, KeyError, TypeError, IndexError):
                    return self.erro(422, "Não liguei: a resposta da Cloudflare veio incompleta.")
            self.painel.atualizar()
        elif (metodo, caminho) != ("GET", "/api/dados"):
            return self.erro(404, "Não existe.")
        self.responde(200, json.dumps(self.painel.dados(), ensure_ascii=False).encode())

    def do_GET(self): self.atende("GET")
    def do_POST(self): self.atende("POST")


class Servidor(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, pedido, endereco):
        """Quem fecha a conexão antes da resposta não é falha e não enche o registro."""
        import sys
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(pedido, endereco)


def main():
    pasta = "/data"
    with open(os.path.join(pasta, "options.json")) as f:
        opcoes = json.load(f)
    painel, loja = montar(pasta, opcoes)
    print("LOJA_RESUMO=" + loja.preparar(), flush=True)
    Tela.painel = painel
    painel.comecar()
    s = Servidor(("0.0.0.0", 8099), Tela)
    print("PAINEL=PRONTO", flush=True)
    s.serve_forever()


if __name__ == "__main__":
    main()
