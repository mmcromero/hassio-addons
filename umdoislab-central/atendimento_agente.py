"""Atendimento por agente autorizado (MCP Universal), sem Ingress nem ponte do n8n.

Escopos separados: leitura usa ``agent_read_secret`` e escrita usa
``agent_write_secret``. Sem segredo configurado, o escopo fica desligado.
Nenhuma rota envia mensagem, cria atendimento, chama a Evolution, dispara IA
ou reprocessa eventos antigos. Escritas reutilizam as mesmas funções do painel,
sob a mesma trava da conta, e afetam só entradas futuras.
"""
from dataclasses import dataclass
from typing import Callable
import hashlib
import atendimento_relatorio
import hmac
import json
import re

PREFIX = "/agente/v1/"
READ_SECRET = "agent_read_secret"
WRITE_SECRET = "agent_write_secret"
LEITURAS = frozenset(("estado", "regras", "resumo", "relatorio"))
ESCRITAS = frozenset(("alterar-estado", "contato", "modo"))
MAX_CORPO = 4096
MAX_FALAS = 12
MAX_PAGINA = 50
NOME_AGENTE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
OPERACAO = re.compile(r"^[A-Za-z0-9_-]{8,100}$")
CONTA = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
ESTADOS = {"none": "sem_conversa", "pending": "aguardando_humano",
           "human": "humano", "done": "resolvido"}
ACOES = {"assumir": "assume", "aguardar": "reopen", "resolver": "resolve",
         "retomar_automatico": "resolve"}
CATEGORIAS = {"teste": "test", "exclusao": "excluded"}
MODOS = ("tests", "new", "all")


@dataclass(frozen=True)
class Dependencies:
    """Funções canônicas da Central, injetadas para não duplicar regra."""
    connect: Callable
    routing_decision: Callable
    contact_policy: Callable
    get_policy: Callable
    canonical_number: Callable
    valid_sender: Callable
    update_contacts: Callable
    remove_contact_rule: Callable
    set_policy_mode: Callable
    baseline_missing: type
    apply_conversation_action: Callable
    now: Callable


class Recusa(Exception):
    def __init__(self, status, codigo):
        super().__init__(codigo)
        self.status = status
        self.codigo = codigo


def segredo(account, chave):
    """Segredo de agente só vale se forte e diferente de toda outra credencial."""
    valor = account.config.get(chave)
    if not isinstance(valor, str) or len(valor) < 32 or not valor.isascii():
        return None
    outras = ("bridge_secret", "evolution_webhook_secret", "evolution_api_key",
              READ_SECRET if chave == WRITE_SECRET else WRITE_SECRET)
    if any(account.config.get(k) == valor for k in outras):
        return None
    return valor


def autenticado(account, cabecalho, chave):
    valor = segredo(account, chave)
    return (valor is not None and isinstance(cabecalho, str) and cabecalho.isascii() and
            hmac.compare_digest(cabecalho.encode(), ("Bearer " + valor).encode()))


def ler_corpo(handler):
    try:
        tamanho = int(handler.headers.get("Content-Length", "0"))
    except (TypeError, ValueError):
        return None
    if not 0 < tamanho <= MAX_CORPO:
        return None
    try:
        dados = json.loads(handler.rfile.read(tamanho))
    except (ValueError, UnicodeError):
        return None
    return dados if isinstance(dados, dict) else None


def campos(dados, obrigatorios, opcionais=()):
    chaves = set(dados)
    if not set(obrigatorios) <= chaves or not chaves <= set(obrigatorios) | set(opcionais):
        raise Recusa(422, "campos_invalidos")


def contato_valido(dados, deps):
    bruto = dados.get("contato")
    if not isinstance(bruto, str) or not 10 <= len(bruto) <= 40:
        raise Recusa(422, "contato_invalido")
    numero = deps.canonical_number(bruto)
    if numero is None or not deps.valid_sender(numero):
        # Grupos, @lid, status e textos livres falham fechados.
        raise Recusa(422, "contato_invalido")
    return numero


def operacao_valida(dados):
    valor = dados.get("operacao_id")
    if not isinstance(valor, str) or not OPERACAO.fullmatch(valor):
        raise Recusa(422, "operacao_id_invalido")
    return valor


def garantir_tabelas(db):
    db.execute("""CREATE TABLE IF NOT EXISTS agente_operacoes(
        operacao_ref TEXT PRIMARY KEY, agente TEXT NOT NULL, acao TEXT NOT NULL,
        pedido_hash TEXT NOT NULL, resposta TEXT NOT NULL, criado_em TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS agente_auditoria(
        id INTEGER PRIMARY KEY AUTOINCREMENT, criado_em TEXT NOT NULL,
        agente TEXT NOT NULL, acao TEXT NOT NULL, conta_ref TEXT NOT NULL,
        resultado TEXT NOT NULL)""")


def auditar(db, deps, agente, acao, conta, resultado):
    # Sem telefone, texto, token ou JID: só a conta opaca e o resultado.
    referencia = hashlib.sha256(conta.encode()).hexdigest()[:16]
    db.execute("""INSERT INTO agente_auditoria(criado_em,agente,acao,conta_ref,resultado)
                  VALUES(?,?,?,?,?)""", (deps.now(), agente, acao, referencia, resultado))


def estado_atual(account, contato, deps):
    """Consulta autoritativa; mesma decisão usada antes de qualquer envio automático."""
    with account.lock:
        decisao = deps.routing_decision(account.instance, contato, account)
        if decisao is None:
            raise Recusa(422, "conta_ou_contato_incompativel")
        with deps.connect(account) as db:
            politica = deps.contact_policy(db, contato)
            modo = deps.get_policy(db)["mode"]
    origem = decisao["state"]
    return {
        "canal": "whatsapp", "conta": account.account_id,
        "estado": ESTADOS.get(origem, "desconhecido"), "estado_origem": origem,
        "choice_state": decisao["choiceState"],
        "precisa_escolha_cliente": decisao["needsCustomerChoice"] is True,
        "modo_conta": modo,
        "politica_autoatendimento": "permitido" if politica["allowed"] is True else "bloqueado",
        "motivo_politica": politica["reason"],
        "autoatendimento_efetivo": "permitido" if decisao["allowAutoReply"] is True else "bloqueado",
        "motivo": decisao["reason"],
        "as_of": deps.now(), "consulta": "estado_atual",
    }


def consultar_estado(account, dados, deps, agente):
    campos(dados, ("conta", "contato"))
    return estado_atual(account, contato_valido(dados, deps), deps)


def consultar_regras(account, dados, deps, agente):
    campos(dados, ("conta",), ("contato", "listar"))
    contato = contato_valido(dados, deps) if "contato" in dados else None
    listar = dados.get("listar")
    if listar is not None:
        if (not isinstance(listar, dict) or set(listar) - {"categoria", "pagina", "tamanho"} or
                listar.get("categoria") not in CATEGORIAS):
            raise Recusa(422, "listagem_invalida")
        pagina, tamanho = listar.get("pagina", 1), listar.get("tamanho", 20)
        if (type(pagina) is not int or type(tamanho) is not int or
                not 1 <= pagina <= 1000 or not 1 <= tamanho <= MAX_PAGINA):
            raise Recusa(422, "listagem_invalida")
    legado = str(account.config.get("auto_test_sender") or "")
    with account.lock, deps.connect(account) as db:
        politica = deps.get_policy(db)
        contagem = {c: db.execute("SELECT COUNT(*) FROM contact_rules WHERE category=?",
                                  (c,)).fetchone()[0] for c in ("test", "excluded")}
        conhecidos = db.execute("SELECT COUNT(*) FROM known_contacts").fetchone()[0]
        resultado = {
            "canal": "whatsapp", "conta": account.account_id, "modo": politica["mode"],
            "baseline": {"pronta": politica["baseline_ready"], "contagem": politica["baseline_count"],
                         "registrada_em": politica["baseline_at"] or None},
            "contagens": {"teste": contagem["test"], "exclusao": contagem["excluded"],
                          "contatos_conhecidos": conhecidos},
            "remetente_legado_configurado": deps.valid_sender(legado),
            "saude": {"banco": "ok",
                      "envio_evolution_configurado": bool(account.config.get("evolution_api_key")),
                      "escrita_agente_configurada": segredo(account, WRITE_SECRET) is not None},
        }
        if contato is not None:
            regras = {r[0] for r in db.execute(
                "SELECT category FROM contact_rules WHERE sender_id=?", (contato,))}
            efeito = deps.contact_policy(db, contato)
            resultado["contato"] = {
                "em_teste": "test" in regras, "excluido": "excluded" in regras,
                "remetente_legado": contato == legado,
                "conhecido": db.execute("SELECT 1 FROM known_contacts WHERE sender_id=?",
                                        (contato,)).fetchone() is not None,
                "politica": "permitido" if efeito["allowed"] is True else "bloqueado",
                "motivo_politica": efeito["reason"]}
        if listar is not None:
            categoria = CATEGORIAS[listar["categoria"]]
            pagina, tamanho = listar.get("pagina", 1), listar.get("tamanho", 20)
            itens = [r[0] for r in db.execute(
                """SELECT sender_id FROM contact_rules WHERE category=?
                   ORDER BY sender_id LIMIT ? OFFSET ?""", (categoria, tamanho, (pagina - 1) * tamanho))]
            resultado["listagem"] = {"categoria": listar["categoria"], "pagina": pagina,
                                     "tamanho": tamanho, "total": contagem[categoria], "itens": itens}
    resultado["as_of"] = deps.now()
    return resultado


def consultar_resumo(account, dados, deps, agente):
    campos(dados, ("conta", "contato"), ("limite",))
    contato = contato_valido(dados, deps)
    limite = dados.get("limite", MAX_FALAS)
    if type(limite) is not int or not 1 <= limite <= MAX_FALAS:
        raise Recusa(422, "limite_invalido")
    with account.lock, deps.connect(account) as db:
        linha = db.execute("""SELECT status,subject,summary,last_message,updated_at,created_at,
                              last_reply,last_reply_at FROM conversations WHERE sender_id=?""",
                           (contato,)).fetchone()
        falas = db.execute("""SELECT role,text,created_at FROM conversation_turns WHERE sender_id=?
                              ORDER BY created_at DESC, rowid DESC LIMIT ?""",
                           (contato, limite + 1)).fetchall()
    base = {"canal": "whatsapp", "conta": account.account_id, "as_of": deps.now(),
            "consulta": "resumo_conversa"}
    if linha is None:
        return {**base, "conversa": "inexistente", "falas": [],
                "observacoes": ["A Central não tem conversa registrada para este contato."]}
    truncado = len(falas) > limite
    falas = list(reversed(falas[:limite]))

    def corte(texto, maximo):
        texto = str(texto or "")
        return texto[:maximo], len(texto) > maximo
    resumo, _ = corte(linha["summary"], 800)
    ultima, ultima_cortada = corte(linha["last_message"], 500)
    resposta, resposta_cortada = corte(linha["last_reply"], 500)
    return {
        **base, "conversa": "existente",
        "estado": ESTADOS.get(linha["status"], "desconhecido"), "estado_origem": linha["status"],
        "assunto": str(linha["subject"] or "")[:200] or None,
        "resumo_registrado": resumo or None,
        "origem_resumo": "registrado_pela_automacao" if resumo else "ausente",
        "ultima_mensagem_cliente": ultima or None, "ultima_mensagem_cortada": ultima_cortada,
        "ultima_resposta_painel": resposta or None, "ultima_resposta_cortada": resposta_cortada,
        "ultima_resposta_painel_em": linha["last_reply_at"],
        "criada_em": linha["created_at"], "atualizada_em": linha["updated_at"],
        "falas": [{"autor": "cliente" if f["role"] == "client" else "automacao",
                   "texto": str(f["text"])[:600], "texto_cortado": len(str(f["text"])) > 600,
                   "em": f["created_at"]} for f in falas],
        "falas_truncadas": truncado, "limite": limite,
        "observacoes": [
            "Somente dados guardados pela Central para esta conversa; nada é buscado fora dela.",
            "Falas da automação e do cliente; respostas manuais aparecem só como a última resposta do painel.",
            "O resumo registrado foi gravado pela automação; não é inferência desta consulta."],
    }


def executar_escrita(account, dados, deps, agente, acao, aplicar):
    """Reserva durável antes de mutar; replay incerto nunca reaplica."""
    operacao = operacao_valida(dados)
    referencia = hashlib.sha256((agente + "\x00" + operacao).encode()).hexdigest()
    pedido = hashlib.sha256(json.dumps(dados, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with account.lock:
        with deps.connect(account) as db:
            db.execute("BEGIN IMMEDIATE")
            garantir_tabelas(db)
            anterior = db.execute("""SELECT acao,pedido_hash,resposta FROM agente_operacoes
                                     WHERE operacao_ref=?""", (referencia,)).fetchone()
            if anterior is not None:
                if anterior["acao"] != acao or anterior["pedido_hash"] != pedido:
                    raise Recusa(409, "operacao_id_reutilizado")
                salvo = json.loads(anterior["resposta"])
                if salvo is None:
                    raise Recusa(409, "resultado_incerto")
                return {**salvo, "repetida": True}
            db.execute("""INSERT INTO agente_operacoes(operacao_ref,agente,acao,pedido_hash,resposta,criado_em)
                          VALUES(?,?,?,?,?,?)""", (referencia, agente, acao, pedido, "null", deps.now()))
            auditar(db, deps, agente, acao, account.account_id, "reservada")
        # Reservation is committed before invoking the existing panel operation.
        # If apply/receipt fails, keep it: never blindly replay effects or revoke new claims.
        try:
            resultado = aplicar()
            with deps.connect(account) as db:
                cursor = db.execute("""UPDATE agente_operacoes SET resposta=?
                                    WHERE operacao_ref=? AND resposta='null'""",
                                    (json.dumps(resultado, ensure_ascii=False), referencia))
                if cursor.rowcount != 1:
                    raise RuntimeError("recibo_divergente")
                auditar(db, deps, agente, acao, account.account_id, "aplicada")
        except Recusa:
            raise
        except Exception:
            raise Recusa(409, "resultado_incerto") from None
    return {**resultado, "repetida": False}


def alterar_estado(account, dados, deps, agente):
    campos(dados, ("conta", "contato", "acao", "operacao_id"), ("estado_esperado",))
    contato = contato_valido(dados, deps)
    acao = dados.get("acao")
    if acao not in ACOES:
        raise Recusa(422, "acao_invalida")
    esperado = dados.get("estado_esperado")
    if esperado is not None and esperado not in ("pending", "human", "done"):
        raise Recusa(422, "estado_esperado_invalido")

    def aplicar():
        with deps.connect(account) as db:
            linha = db.execute("SELECT status FROM conversations WHERE sender_id=?", (contato,)).fetchone()
            if linha is None:
                raise Recusa(404, "sem_conversa")
            if esperado is not None and linha["status"] != esperado:
                raise Recusa(409, "estado_divergente")
            anterior = linha["status"]
            deps.apply_conversation_action(db, contato, ACOES[acao])
        depois = estado_atual(account, contato, deps)
        resposta = {"canal": "whatsapp", "conta": account.account_id, "acao": acao,
                    "estado_anterior": anterior, "estado_novo": depois["estado_origem"],
                    "releitura": depois, "as_of": depois["as_of"]}
        if acao == "retomar_automatico":
            resposta["observacao"] = ("No WhatsApp, voltar ao automático é resolver a conversa. "
                                      "O robô só responde a uma mensagem nova se a política do contato permitir.")
        return resposta
    return executar_escrita(account, dados, deps, agente, "alterar_estado", aplicar)


def gerenciar_contato(account, dados, deps, agente):
    campos(dados, ("conta", "contato", "categoria", "operacao", "operacao_id"))
    contato = contato_valido(dados, deps)
    categoria = CATEGORIAS.get(dados.get("categoria"))
    operacao = dados.get("operacao")
    if categoria is None or operacao not in ("adicionar", "remover"):
        raise Recusa(422, "categoria_ou_operacao_invalida")

    def presente(db):
        return db.execute("SELECT 1 FROM contact_rules WHERE sender_id=? AND category=?",
                          (contato, categoria)).fetchone() is not None

    def aplicar():
        with deps.connect(account) as db:
            antes = presente(db)
        if operacao == "adicionar":
            if deps.update_contacts(categoria, [contato], account) != [contato]:
                raise Recusa(422, "contato_invalido")
        else:
            with deps.connect(account) as db:
                deps.remove_contact_rule(db, contato, categoria)
        with deps.connect(account) as db:
            depois = presente(db)
            efeito = deps.contact_policy(db, contato)
        return {"canal": "whatsapp", "conta": account.account_id,
                "categoria": dados["categoria"], "operacao": operacao,
                "estava_na_lista": antes, "esta_na_lista": depois, "alterado": antes != depois,
                "politica_contato": "permitido" if efeito["allowed"] is True else "bloqueado",
                "motivo_politica": efeito["reason"], "as_of": deps.now()}
    return executar_escrita(account, dados, deps, agente, "gerenciar_contato", aplicar)


def alterar_modo(account, dados, deps, agente):
    campos(dados, ("conta", "modo", "operacao_id"), ("modo_esperado",))
    modo = dados.get("modo")
    esperado = dados.get("modo_esperado")
    if modo not in MODOS or (esperado is not None and esperado not in MODOS):
        raise Recusa(422, "modo_invalido")

    def aplicar():
        with deps.connect(account) as db:
            anterior = deps.get_policy(db)["mode"]
            if esperado is not None and anterior != esperado:
                raise Recusa(409, "modo_divergente")
            try:
                deps.set_policy_mode(db, modo)
            except deps.baseline_missing:
                raise Recusa(409, "baseline_ausente") from None
            atual = deps.get_policy(db)["mode"]
        resposta = {"canal": "whatsapp", "conta": account.account_id,
                    "modo_anterior": anterior, "modo_novo": atual,
                    "autorizacoes_temporarias_revogadas": True, "as_of": deps.now()}
        if atual != "tests":
            resposta["observacao"] = (
                "A política da Central foi alterada. A resposta de uma mensagem futura depende da "
                "decisão autoritativa de elegibilidade, guardas de envio e núcleo; esta ação não envia mensagens.")
        return resposta
    return executar_escrita(account, dados, deps, agente, "alterar_modo", aplicar)


def consultar_relatorio(account, dados, deps, agente):
    campos(dados, ("conta",), ("listar_pendencias",))
    listar = dados.get("listar_pendencias")
    if "listar_pendencias" in dados and (not isinstance(listar,dict) or set(listar)-{"pagina","tamanho"}):
        raise Recusa(422,"listagem_invalida")
    page,size = (listar.get("pagina",1),listar.get("tamanho",25)) if listar is not None else (1,25)
    if type(page) is not int or type(size) is not int or not 1<=page<=1000 or not 1<=size<=MAX_PAGINA:
        raise Recusa(422,"listagem_invalida")
    stamp=deps.now()
    with account.lock, deps.connect(account) as db:
        report=atendimento_relatorio.report(db,stamp,listar is not None,page,size)
    return dict(report,canal="whatsapp",conta=account.account_id,as_of=stamp)


ROTAS = {"estado": consultar_estado, "regras": consultar_regras, "resumo": consultar_resumo,
         "relatorio": consultar_relatorio,
         "alterar-estado": alterar_estado, "contato": gerenciar_contato, "modo": alterar_modo}


def handle(handler, method, registry, deps):
    responder = handler.respond
    operacao = handler.path[len(PREFIX):]
    if operacao not in ROTAS:
        return responder(404, {"erro": "nao_encontrado"})
    if method != "POST":
        return responder(405, {"erro": "metodo_nao_permitido"})
    # Same internal-only contract as Instagram: no Ingress/reverse proxy entry.
    if any(handler.headers.get(h) for h in ("X-Forwarded-For", "X-Real-IP", "X-Forwarded-Proto", "Forwarded", "X-Ingress-Path")):
        return responder(403, {"erro": "acesso_negado"})
    agente = handler.headers.get("X-Agente", "")
    if not isinstance(agente, str) or not NOME_AGENTE.fullmatch(agente):
        return responder(403, {"erro": "acesso_negado"})
    dados = ler_corpo(handler)
    conta = dados.get("conta") if isinstance(dados, dict) else None
    account = registry.resolve(account_id=conta) if isinstance(conta, str) and CONTA.fullmatch(conta) else None
    chave = WRITE_SECRET if operacao in ESCRITAS else READ_SECRET
    # Conta ausente/desconhecida e credencial inválida têm a mesma resposta.
    if account is None or not autenticado(account, handler.headers.get("Authorization", ""), chave):
        return responder(403, {"erro": "acesso_negado"})
    try:
        return responder(200, ROTAS[operacao](account, dados, deps, agente))
    except Recusa as recusa:
        if operacao in ESCRITAS:
            try:
                with account.lock, deps.connect(account) as db:
                    garantir_tabelas(db)
                    auditar(db, deps, agente, operacao, account.account_id, "recusada:" + recusa.codigo)
            except Exception:
                pass
        return responder(recusa.status, {"erro": recusa.codigo})
