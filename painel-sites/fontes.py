"""Leitura das fontes. Só contagens e somas: nenhum pedido, cliente ou endereço de visitante."""
import base64, hashlib, http.client, json, os, re, ssl, subprocess, tempfile, time, urllib.parse
from datetime import datetime, timedelta, timezone

FUSO = timezone(timedelta(hours=-3))  # São Paulo, sem horário de verão
NUVEM = "api.cloudflare.com"


class Falha(Exception):
    """Mensagem curta, em português, que pode aparecer na tela."""


class SemCredencial(Falha):
    pass


def agora():
    return datetime.now(FUSO)


def iso(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def inicio_do_dia(d):
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


def dia_local(texto_utc):
    return datetime.fromisoformat(texto_utc.replace("Z", "+00:00")).astimezone(FUSO).strftime("%Y-%m-%d")


def pedir(host, metodo, caminho, corpo=None, cabecalhos=None, espera=25):
    c = http.client.HTTPSConnection(host, timeout=espera, context=ssl.create_default_context())
    try:
        c.request(metodo, caminho, corpo, {"User-Agent": "painel-dos-sites", "Accept": "application/json", **(cabecalhos or {})})
        r = c.getresponse()
        return r.status, r.read(8 << 20)
    except (OSError, http.client.HTTPException) as e:
        raise Falha("sem resposta do serviço") from e
    finally:
        c.close()


def em_json(dado, erro="resposta que não deu para entender"):
    try:
        return json.loads(dado)
    except ValueError as e:
        raise Falha(erro) from e


# ---------------------------------------------------------------- credenciais

class Chaves:
    """Autorizações de leitura, na área privada do app. Entram pela tela e nunca voltam para ela."""
    def __init__(self, pasta):
        self.pasta = os.path.join(pasta, "chaves")
        os.makedirs(self.pasta, 0o700, exist_ok=True)

    def ler(self, nome):
        try:
            with open(os.path.join(self.pasta, nome)) as f:
                return f.read()
        except FileNotFoundError:
            return None

    def guardar(self, nome, valor):
        caminho = os.path.join(self.pasta, nome)
        fd = os.open(caminho + ".novo", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(valor); f.flush(); os.fsync(f.fileno())
        os.replace(caminho + ".novo", caminho)


# ----------------------------------------------------------------- Cloudflare

class Cloudflare:
    def __init__(self, chaves):
        self.chaves, self._conta, self._zonas, self._teste = chaves, None, {}, None

    def _chave(self):
        chave = self._teste or self.chaves.ler("cloudflare")
        if not chave:
            raise SemCredencial("falta ligar a Cloudflare")
        return chave

    def ligar(self, chave, banco):
        """Confere a chave nova em todos os sites antes de guardar. Se algo falhar, nada muda."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{30,200}", chave):
            raise Falha("isso não parece uma chave da Cloudflare")
        nova = Cloudflare(self.chaves)
        nova._teste = chave
        for dominio in ("artesaodigital.com.br", "avisaqui.com.br"):
            nova.medidor(dominio, 1)
        nova.caminhos("appcartaovirtual.com.br", ["/"], 1)
        nova.vendas_cartao("appcartaovirtual.com.br", banco, 1)
        self.chaves.guardar("cloudflare", chave)
        self._conta, self._zonas = nova._conta, nova._zonas

    def _api(self, metodo, caminho, corpo=None):
        situacao, dado = pedir(NUVEM, metodo, "/client/v4" + caminho, json.dumps(corpo) if corpo is not None else None,
                               {"Authorization": "Bearer " + self._chave(), "Content-Type": "application/json"})
        if situacao in (401, 403):
            raise Falha("a Cloudflare recusou a autorização de leitura")
        if situacao == 429:
            raise Falha("a Cloudflare pediu para esperar um pouco")
        d = em_json(dado)
        if situacao != 200:
            raise Falha(f"a Cloudflare respondeu com erro {situacao}")
        return d

    def _grafo(self, consulta, variaveis):
        d = self._api("POST", "/graphql", {"query": consulta, "variables": variaveis})
        if d.get("errors"):
            print("CLOUDFLARE " + str(d["errors"][0].get("message", ""))[:200], flush=True)
            raise Falha("a Cloudflare não aceitou a consulta")
        return d["data"]["viewer"]

    def zona(self, dominio):
        if dominio not in self._zonas:
            r = self._api("GET", "/zones?name=" + urllib.parse.quote(dominio)).get("result") or []
            if not r:
                raise Falha(f"a autorização não alcança {dominio}")
            self._zonas[dominio], self._conta = r[0]["id"], r[0]["account"]["id"]
        return self._zonas[dominio]

    def conta(self, dominio):
        self.zona(dominio)
        return self._conta

    CAMPOS = "count sum{visits} dimensions{%s}"

    def medidor(self, dominio, dias, marca=""):
        """Web Analytics: navegadores de verdade, sem robôs. `marca` escolhe um medidor quando o endereço tem mais de um.

        Só a última semana sai exata; pedindo mais, a Cloudflare responde por amostra de 10%. O histórico maior é o que o painel guarda."""
        fim, dias = agora(), min(dias, 7)
        de = inicio_do_dia(fim) - timedelta(days=dias - 1)
        filtro = "{datetime_geq:$de,datetime_lt:$ate,requestHost_in:$hosts,bot:0}"
        v = self._grafo("""query($conta:string!,$de:Time!,$ate:Time!,$agora:Time!,$hosts:[string!]){viewer{accounts(filter:{accountTag:$conta}){
          horas:rumPageloadEventsAdaptiveGroups(limit:5000,filter:%s){%s}
          recente:rumPageloadEventsAdaptiveGroups(limit:50,filter:%s){%s}}}}""" % (
            filtro, self.CAMPOS % "datetimeHour siteTag", filtro.replace("$de", "$agora"), self.CAMPOS % "siteTag"),
            {"conta": self.conta(dominio), "de": iso(de), "ate": iso(fim), "agora": iso(fim - timedelta(minutes=30)),
             "hosts": [dominio, "www." + dominio]})
        r = somar_medidor(v["accounts"][0], marca)
        r["desde"] = de.strftime("%Y-%m-%d")
        return r

    def caminhos(self, dominio, caminhos, dias):
        """Visitas que a Cloudflare conta na entrada do site. Pode incluir robôs. O plano grátis só aceita um dia por consulta."""
        fim, zona, saida = agora(), self.zona(dominio), {}
        consulta = """query($zona:string!,$de:Time!,$ate:Time!,$hosts:[string!],$caminhos:[string!]){viewer{zones(filter:{zoneTag:$zona}){
          horas:httpRequestsAdaptiveGroups(limit:1000,filter:{datetime_geq:$de,datetime_lt:$ate,clientRequestHTTPHost_in:$hosts,
          clientRequestPath_in:$caminhos,requestSource:"eyeball"}){count sum{visits}}}}}"""
        def ler(de, ate):
            z = self._grafo(consulta, {"zona": zona, "de": iso(de), "ate": iso(ate), "hosts": [dominio, "www." + dominio], "caminhos": caminhos})
            g = z["zones"][0]["horas"]
            return {"visitas": sum(x["sum"]["visits"] for x in g), "paginas": sum(x["count"] for x in g)}
        hoje = inicio_do_dia(fim)
        for n in range(dias):
            de = hoje - timedelta(days=n)
            try:
                saida[de.strftime("%Y-%m-%d")] = ler(de, min(de + timedelta(days=1), fim))
            except Falha:
                if n < 2:
                    raise
                break  # passou do limite de dias que a Cloudflare guarda no plano grátis
        return {"dias": saida, "agora": ler(fim - timedelta(minutes=30), fim)["visitas"]}

    def vendas_cartao(self, dominio, banco, dias):
        """Soma por dia de aprovação. Estorno, cupom sem valor e teste ficam de fora."""
        conta = self.conta(dominio)
        r = self._api("GET", f"/accounts/{conta}/d1/database?name=" + urllib.parse.quote(banco)).get("result") or []
        ident = next((b["uuid"] for b in r if b["name"] == banco), None)
        if not ident:
            raise Falha("o banco do Cartão Virtual não apareceu")
        de = int((inicio_do_dia(agora()) - timedelta(days=dias - 1)).timestamp() * 1000)
        d = self._api("POST", f"/accounts/{conta}/d1/database/{ident}/query", {"sql": VENDAS_CARTAO, "params": [de, de]})
        linhas = d["result"][0]["results"]
        return {"dias": {x["dia"]: {"pedidos": x["pedidos"], "centavos": x["centavos"]} for x in linhas}}


VENDAS_CARTAO = """SELECT date(quando/1000,'unixepoch','-3 hours') AS dia, count(*) AS pedidos, sum(valor) AS centavos FROM (
 SELECT p.approved_at AS quando, o.total_cents AS valor FROM orders o JOIN payments p ON p.order_id=o.id
  WHERE o.payment_status='PAID' AND o.total_cents>0 AND p.mode='live' AND p.approved_at>=?
 UNION ALL
 SELECT approved_at, price_cents FROM renewals WHERE state='PAID' AND mode='live' AND approved_at>=?
) GROUP BY dia ORDER BY dia"""


def somar_medidor(conta, marca):
    """Nunca soma dois medidores do mesmo endereço: usa o indicado ou, sem indicação, o que mais contou."""
    por_marca = {}
    for g in conta["horas"]:
        d = por_marca.setdefault(g["dimensions"]["siteTag"], {}).setdefault(dia_local(g["dimensions"]["datetimeHour"]), {"visitas": 0, "paginas": 0})
        d["visitas"] += g["sum"]["visits"]; d["paginas"] += g["count"]
    escolhidas = [m for m in por_marca if marca and m.startswith(marca)] or sorted(
        por_marca, key=lambda m: -sum(x["paginas"] for x in por_marca[m].values()))
    escolhida = escolhidas[0] if escolhidas else None
    return {"dias": por_marca.get(escolhida, {}), "medidores": len(por_marca),
            "agora": sum(g["sum"]["visits"] for g in conta["recente"] if g["dimensions"]["siteTag"] == escolhida)}


# --------------------------------------------------------------------- Google

class Google:
    def __init__(self, chaves, propriedade):
        self.chaves, self.propriedade, self.passe, self.vence = chaves, propriedade, None, 0

    def _robo(self):
        valor = self.chaves.ler("google.json")
        if not valor:
            raise SemCredencial("falta ligar o Google Analytics")
        return em_json(valor, "a autorização do Google está incompleta")

    def _passe(self):
        if self.passe and time.time() < self.vence - 120:
            return self.passe
        robo, t = self._robo(), int(time.time())
        if not robo.get("private_key") or not robo.get("client_email"):
            raise Falha("a autorização do Google está incompleta")
        b = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=")
        texto = b(b'{"alg":"RS256","typ":"JWT"}') + b"." + b(json.dumps({
            "iss": robo["client_email"], "scope": "https://www.googleapis.com/auth/analytics.readonly",
            "aud": "https://oauth2.googleapis.com/token", "iat": t, "exp": t + 3600}).encode())
        with tempfile.NamedTemporaryFile("w", dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as k:
            k.write(robo["private_key"]); k.flush()
            assinatura = subprocess.run(["openssl", "dgst", "-sha256", "-sign", k.name], input=texto, capture_output=True, timeout=20)
        if assinatura.returncode:
            raise Falha("a autorização do Google está incompleta")
        situacao, dado = pedir("oauth2.googleapis.com", "POST", "/token", urllib.parse.urlencode({
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": (texto + b"." + b(assinatura.stdout)).decode()}),
            {"Content-Type": "application/x-www-form-urlencoded"})
        if situacao != 200:
            raise Falha("o Google recusou a autorização de leitura")
        d = em_json(dado)
        self.passe, self.vence = d["access_token"], time.time() + int(d.get("expires_in", 3600))
        return self.passe

    def _relatorio(self, nome, corpo):
        if not self.propriedade:
            raise SemCredencial("falta ligar o Google Analytics")
        situacao, dado = pedir("analyticsdata.googleapis.com", "POST", f"/v1beta/properties/{self.propriedade}:{nome}", json.dumps(corpo),
                               {"Authorization": "Bearer " + self._passe(), "Content-Type": "application/json"})
        if situacao in (401, 403):
            self.passe = None
            print("GOOGLE " + re.sub(r"\s+", " ", dado.decode("utf-8", "replace"))[:300], flush=True)
            raise Falha("o Google ainda não liberou a leitura")
        if situacao == 429:
            raise Falha("o Google pediu para esperar um pouco")
        if situacao != 200:
            raise Falha(f"o Google respondeu com erro {situacao}")
        return em_json(dado).get("rows") or []

    def ler(self, dias):
        linhas = self._relatorio("runReport", {"dateRanges": [{"startDate": f"{dias - 1}daysAgo", "endDate": "today"}],
                                 "dimensions": [{"name": "date"}], "metrics": [{"name": "sessions"}, {"name": "screenPageViews"}], "limit": "400"})
        agora_ = self._relatorio("runRealtimeReport", {"metrics": [{"name": "activeUsers"}]})
        dias_ = {}
        for x in linhas:
            d = x["dimensionValues"][0]["value"]
            dias_[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = {"visitas": int(x["metricValues"][0]["value"]), "paginas": int(x["metricValues"][1]["value"])}
        return {"dias": dias_, "agora": int(agora_[0]["metricValues"][0]["value"]) if agora_ else 0}


# ----------------------------------------------------------------------- loja

class Loja:
    """Resumo que a própria loja calcula. A chave nasce neste app e a loja conhece só o resumo dela."""
    def __init__(self, chaves, dominio):
        self.chaves, self.dominio = chaves, dominio

    def preparar(self):
        if not self.chaves.ler("loja"):
            self.chaves.guardar("loja", base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("="))
        return hashlib.sha256(self.chaves.ler("loja").encode()).hexdigest()

    def ler(self, dias):
        situacao, dado = pedir(self.dominio, "GET", f"/wp-json/painel-sites/v1/resumo?dias={dias}", None, {"X-Painel-Chave": self.chaves.ler("loja")}, 30)
        if situacao == 404:
            raise SemCredencial("falta ligar a leitura na loja")
        if situacao in (401, 403):
            raise Falha("a loja recusou a leitura")
        if situacao != 200:
            raise Falha(f"a loja respondeu com erro {situacao}")
        d = em_json(dado)
        if d.get("formato") != 1:
            raise Falha("a loja respondeu num formato diferente")
        return d
