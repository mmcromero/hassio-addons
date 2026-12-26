"""Atendimento por agente autorizado (MCP Universal), sem painel, CSRF ou ponte do n8n.

Escopos separados: ``agent_read_secret`` (leitura) e ``agent_write_secret``
(escrita). Sem segredo próprio, o escopo fica desligado. Somente a conta
principal; o contato é o IGSID numérico escopado da conta. Nenhuma rota cria
claim, envia mensagem, chama a Meta ou o n8n, dispara IA ou recria respostas.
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
IGSID = re.compile(r"^[0-9]{5,30}$")
ESTADOS = {"bot": "automatico", "pending": "aguardando_humano", "human": "humano", "done": "resolvido"}
ACOES = {"assumir": "human", "aguardar": "pending", "resolver": "done", "retomar_automatico": "bot"}
CATEGORIAS = {"teste": "test", "exclusao": "excluded"}
MODOS = ("tests", "all")
OUTRAS_CREDENCIAIS = ("bridge_secret", "meta_app_secret", "meta_verify_token", "panel_password",
                      "insights_feed_api_key")


@dataclass(frozen=True)
class Dependencies:
    database: Callable
    lock: object
    settings: Callable
    primary_meta_id: Callable
    set_handoff: Callable
    within_messaging_window: Callable
    policy: object
    now: Callable


class Recusa(Exception):
    def __init__(self, status, codigo):
        super().__init__(codigo)
        self.status = status
        self.codigo = codigo


def segredo(cfg, chave):
    valor = cfg.get(chave)
    if not isinstance(valor, str) or len(valor) < 32 or not valor.isascii():
        return None
    outra = READ_SECRET if chave == WRITE_SECRET else WRITE_SECRET
    if any(cfg.get(k) == valor for k in (*OUTRAS_CREDENCIAIS, outra)):
        return None
    return valor


def autenticado(cfg, cabecalho, chave):
    valor = segredo(cfg, chave)
    return (valor is not None and isinstance(cabecalho, str) and cabecalho.isascii() and
            hmac.compare_digest(cabecalho.encode(), ("Bearer " + valor).encode()))


def ler_corpo(handler):
    try:
        tamanho = int(handler.headers.get("Content-Length", "0"))
    except (TypeError, ValueError):
        return None
    if not 0 < tamanho <= MAX_CORPO or handler.headers.get("Transfer-Encoding"):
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


def contato_valido(dados, conta_meta):
    valor = dados.get("contato")
    # Só IGSID escopado numérico. Nunca @usuario, nome, URL ou ID da própria conta.
    if not isinstance(valor, str) or not IGSID.fullmatch(valor) or valor == conta_meta:
        raise Recusa(422, "contato_invalido")
    return valor


def garantir_tabelas(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS agente_operacoes(
        operacao_ref TEXT PRIMARY KEY, agente TEXT NOT NULL, acao TEXT NOT NULL,
        pedido_hash TEXT NOT NULL, resposta TEXT NOT NULL, criado_em TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS agente_auditoria(
        id INTEGER PRIMARY KEY AUTOINCREMENT, criado_em TEXT NOT NULL,
        agente TEXT NOT NULL, acao TEXT NOT NULL, conta_ref TEXT NOT NULL,
        resultado TEXT NOT NULL)""")


def auditar(conn, deps, agente, acao, conta, resultado):
    referencia = hashlib.sha256(conta.encode()).hexdigest()[:16]
    conn.execute("""INSERT INTO agente_auditoria(criado_em,agente,acao,conta_ref,resultado)
                    VALUES(?,?,?,?,?)""", (deps.now(), agente, acao, referencia, resultado))


def estado_atual(conn, deps, conta, meta, contato):
    p = deps.policy
    linha = conn.execute("SELECT state,updated_at FROM handoff WHERE recipient_id=? AND sender_id=?",
                         (meta, contato)).fetchone()
    ultima = conn.execute("""SELECT MAX(message_at) FROM inbound WHERE recipient_id=? AND sender_id=?
                             AND source='webhook'""", (meta, contato)).fetchone()[0]
    existe = linha is not None or conn.execute(
        "SELECT 1 FROM inbound WHERE recipient_id=? AND sender_id=? LIMIT 1", (meta, contato)).fetchone() is not None
    regra = p.snapshot(conn, meta)
    permitido = p.allowed(conn, meta, contato)
    envio_teste = p.allowed_test_send(conn, meta, contato)
    origem = linha[0] if linha else "bot"
    if not permitido:
        motivo = "excluded" if contato in regra["excluded"] else "not_in_test_list"
    elif origem == "human":
        motivo = "human_active"
    elif origem == "pending":
        motivo = "human_pending"
    elif origem == "done":
        motivo = "resolved_not_bot"
    else:
        motivo = "allowed"
    return {
        "canal": "instagram", "conta": conta,
        "estado": ESTADOS[origem] if existe else "sem_conversa",
        "estado_origem": origem if linha else ("bot_padrao" if existe else "sem_ficha"),
        "estado_atualizado_em": linha[1] if linha else None,
        "modo_conta": regra["mode"],
        "politica_autoatendimento": "permitido" if permitido else "bloqueado",
        "envio_real_autorizado_pela_politica": permitido,
        "autorizado_como_teste": envio_teste,
        "autoatendimento_efetivo": "permitido" if motivo == "allowed" else "bloqueado",
        "motivo": motivo,
        "ultima_mensagem_em": ultima,
        "janela_24h_aberta": bool(ultima) and deps.within_messaging_window(ultima),
        "as_of": deps.now(), "consulta": "estado_atual",
        "observacao": ("Aptidão para a próxima mensagem nova. O envio de uma mensagem específica "
                       "ainda exige claim, assinatura do webhook e janela de 24 horas."),
    }


def consultar_estado(ctx, dados):
    campos(dados, ("conta", "contato"))
    contato = contato_valido(dados, ctx["meta"])
    with ctx["deps"].database() as conn:
        return estado_atual(conn, ctx["deps"], ctx["conta"], ctx["meta"], contato)


def consultar_regras(ctx, dados):
    campos(dados, ("conta",), ("contato", "listar"))
    deps, meta = ctx["deps"], ctx["meta"]
    contato = contato_valido(dados, meta) if "contato" in dados else None
    listar = dados.get("listar")
    if listar is not None:
        if (not isinstance(listar, dict) or set(listar) - {"categoria", "pagina", "tamanho"} or
                listar.get("categoria") not in CATEGORIAS):
            raise Recusa(422, "listagem_invalida")
        pagina, tamanho = listar.get("pagina", 1), listar.get("tamanho", 20)
        if (type(pagina) is not int or type(tamanho) is not int or
                not 1 <= pagina <= 1000 or not 1 <= tamanho <= MAX_PAGINA):
            raise Recusa(422, "listagem_invalida")
    cfg = deps.settings()
    with deps.database() as conn:
        regra = deps.policy.snapshot(conn, meta)
        resultado = {
            "canal": "instagram", "conta": ctx["conta"], "modo": regra["mode"],
            "revisao": regra["updatedAt"],
            "contagens": {"teste": len(regra["test"]), "exclusao": len(regra["excluded"])},
            "saude": {"banco": "ok", "recebimento_ativo": cfg.get("ingress_enabled") is True,
                      "ponte_n8n_configurada": isinstance(cfg.get("bridge_secret"), str) and len(cfg["bridge_secret"]) >= 32,
                      "escrita_agente_configurada": segredo(cfg, WRITE_SECRET) is not None},
            "envio_real_em_modo_all": "condicionado_a_politica_e_guardas",
        }
        if contato is not None:
            resultado["contato"] = {
                "em_teste": contato in regra["test"], "excluido": contato in regra["excluded"],
                "politica": "permitido" if deps.policy.allowed(conn, meta, contato) else "bloqueado",
                "envio_real_autorizado_pela_politica": deps.policy.allowed(conn, meta, contato),
                "autorizado_como_teste": deps.policy.allowed_test_send(conn, meta, contato)}
    if listar is not None:
        lista = regra[CATEGORIAS[listar["categoria"]]]
        inicio = (pagina - 1) * tamanho
        resultado["listagem"] = {"categoria": listar["categoria"], "pagina": pagina, "tamanho": tamanho,
                                 "total": len(lista), "itens": lista[inicio:inicio + tamanho]}
    resultado["as_of"] = deps.now()
    return resultado


def consultar_resumo(ctx, dados):
    campos(dados, ("conta", "contato"), ("limite",))
    deps, meta = ctx["deps"], ctx["meta"]
    contato = contato_valido(dados, meta)
    limite = dados.get("limite", MAX_FALAS)
    if type(limite) is not int or not 1 <= limite <= MAX_FALAS:
        raise Recusa(422, "limite_invalido")
    with deps.database() as conn:
        estado = estado_atual(conn, deps, ctx["conta"], meta, contato)
        entrada = conn.execute("""SELECT message_text,COALESCE(message_at,received_at),rowid FROM inbound
            WHERE recipient_id=? AND sender_id=? AND message_text<>''
            ORDER BY COALESCE(message_at,received_at) DESC,rowid DESC LIMIT ?""",
            (meta, contato, limite + 1)).fetchall()
        saida = conn.execute("""SELECT reply_text,updated_at FROM automation_sends
            WHERE recipient_id=? AND sender_id=? AND status='sent'
              AND reply_text IS NOT NULL AND reply_text<>''
            ORDER BY updated_at DESC LIMIT ?""", (meta, contato, limite + 1)).fetchall()
        historico = conn.execute("""SELECT old_state,new_state,changed_at,actor FROM handoff_audit
            WHERE recipient_id=? AND sender_id=? ORDER BY id DESC LIMIT 5""", (meta, contato)).fetchall()
    falas = ([{"autor": "cliente", "texto": r[0], "em": r[1]} for r in entrada] +
             [{"autor": "automacao", "texto": r[0], "em": r[1]} for r in saida])
    falas.sort(key=lambda f: str(f["em"]))
    truncado = len(falas) > limite
    falas = falas[-limite:]
    base = {"canal": "instagram", "conta": ctx["conta"], "as_of": deps.now(), "consulta": "resumo_conversa",
            "estado": estado["estado"], "estado_origem": estado["estado_origem"]}
    if estado["estado"] == "sem_conversa":
        return {**base, "conversa": "inexistente", "falas": [],
                "observacoes": ["A Central não tem mensagens registradas deste contato nesta conta."]}
    return {
        **base, "conversa": "existente",
        "falas": [{"autor": f["autor"], "texto": str(f["texto"])[:600],
                   "texto_cortado": len(str(f["texto"])) > 600, "em": f["em"]} for f in falas],
        "falas_truncadas": truncado, "limite": limite,
        "mudancas_de_estado": [{"de": r[0], "para": r[1], "em": r[2], "por": str(r[3])[:80]}
                               for r in reversed(historico)],
        "resumo_registrado": None, "origem_resumo": "ausente",
        "observacoes": [
            "Somente mensagens recebidas e respostas automáticas enviadas que a Central guardou; nada é buscado na Meta.",
            "Respostas manuais feitas fora da Central não aparecem.",
            "A Central do Instagram não grava resumo; qualquer resumo feito a partir destas falas é inferência da IA."],
    }


def executar_escrita(ctx, dados, acao, aplicar):
    """Reserva durável antes de mutar; replay incerto nunca reaplica."""
    deps, agente = ctx["deps"], ctx["agente"]
    operacao = dados.get("operacao_id")
    if not isinstance(operacao, str) or not OPERACAO.fullmatch(operacao):
        raise Recusa(422, "operacao_id_invalido")
    referencia = hashlib.sha256((agente + "\x00" + operacao).encode()).hexdigest()
    pedido = hashlib.sha256(json.dumps(dados, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with deps.lock:
        with deps.database() as conn:
            conn.execute("BEGIN IMMEDIATE")
            garantir_tabelas(conn)
            anterior = conn.execute("""SELECT acao,pedido_hash,resposta FROM agente_operacoes
                                       WHERE operacao_ref=?""", (referencia,)).fetchone()
            if anterior is not None:
                if anterior[0] != acao or anterior[1] != pedido:
                    raise Recusa(409, "operacao_id_reutilizado")
                salvo = json.loads(anterior[2])
                if salvo is None:
                    raise Recusa(409, "resultado_incerto")
                return {**salvo, "repetida": True}
            conn.execute("""INSERT INTO agente_operacoes(operacao_ref,agente,acao,pedido_hash,resposta,criado_em)
                            VALUES(?,?,?,?,?,?)""", (referencia, agente, acao, pedido, "null", deps.now()))
            auditar(conn, deps, agente, acao, ctx["conta"], "reservada")
        # Reservation is committed before invoking the existing panel operation.
        # A crash between effects and receipt must require inspection, not replay.
        try:
            resultado = aplicar()
            with deps.database() as conn:
                cursor = conn.execute("""UPDATE agente_operacoes SET resposta=?
                                     WHERE operacao_ref=? AND resposta='null'""",
                                      (json.dumps(resultado, ensure_ascii=False), referencia))
                if cursor.rowcount != 1:
                    raise RuntimeError("recibo_divergente")
                auditar(conn, deps, agente, acao, ctx["conta"], "aplicada")
        except Recusa:
            raise
        except Exception:
            raise Recusa(409, "resultado_incerto") from None
    return {**resultado, "repetida": False}


def alterar_estado(ctx, dados):
    campos(dados, ("conta", "contato", "acao", "operacao_id"), ("estado_esperado",))
    deps, meta, conta = ctx["deps"], ctx["meta"], ctx["conta"]
    contato = contato_valido(dados, meta)
    acao = dados.get("acao")
    if acao not in ACOES:
        raise Recusa(422, "acao_invalida")
    esperado = dados.get("estado_esperado")
    if esperado is not None and esperado not in ESTADOS:
        raise Recusa(422, "estado_esperado_invalido")

    def aplicar():
        with deps.database() as conn:
            antes = estado_atual(conn, deps, conta, meta, contato)
        if antes["estado"] == "sem_conversa":
            raise Recusa(404, "sem_conversa")
        origem = antes["estado_origem"] if antes["estado_origem"] in ESTADOS else "bot"
        if esperado is not None and origem != esperado:
            raise Recusa(409, "estado_divergente")
        # Mesma função do painel, com identidade real do agente na auditoria.
        if not deps.set_handoff({"accountId": meta, "senderId": contato, "state": ACOES[acao]},
                                actor="agente:" + ctx["agente"], reason="agent_action"):
            raise Recusa(409, "estado_nao_alterado")
        with deps.database() as conn:
            depois = estado_atual(conn, deps, conta, meta, contato)
        resposta = {"canal": "instagram", "conta": conta, "acao": acao, "estado_anterior": origem,
                    "estado_novo": depois["estado_origem"], "releitura": depois, "as_of": depois["as_of"]}
        if acao == "retomar_automatico":
            resposta["observacao"] = ("Fila antiga encerrada sem reenvio; o robô responde só a mensagens novas "
                                      "e somente se a política permitir.")
        if acao == "resolver":
            resposta["observacao"] = "Resolvido não liga o robô; use retomar_automatico para isso."
        return resposta
    return executar_escrita(ctx, dados, "alterar_estado", aplicar)


def gerenciar_contato(ctx, dados):
    campos(dados, ("conta", "contato", "categoria", "operacao", "operacao_id"))
    deps, meta = ctx["deps"], ctx["meta"]
    contato = contato_valido(dados, meta)
    categoria = CATEGORIAS.get(dados.get("categoria"))
    operacao = dados.get("operacao")
    if categoria is None or operacao not in ("adicionar", "remover"):
        raise Recusa(422, "categoria_ou_operacao_invalida")

    def aplicar():
        try:
            with deps.database() as conn:
                conn.execute("BEGIN IMMEDIATE")
                antes = deps.policy.change_contact(conn, meta, contato, categoria, operacao == "adicionar")
                conn.execute("DELETE FROM human_offers WHERE recipient_id=? AND sender_id=?", (meta, contato))
                regra = deps.policy.snapshot(conn, meta)
                permitido = deps.policy.allowed(conn, meta, contato)
        except deps.policy.PolicyError:
            raise Recusa(422, "contato_invalido") from None
        depois = contato in regra[categoria]
        return {"canal": "instagram", "conta": ctx["conta"], "categoria": dados["categoria"],
                "operacao": operacao, "estava_na_lista": antes, "esta_na_lista": depois,
                "alterado": antes != depois, "politica_contato": "permitido" if permitido else "bloqueado",
                "revisao": regra["updatedAt"], "as_of": deps.now()}
    return executar_escrita(ctx, dados, "gerenciar_contato", aplicar)


def alterar_modo(ctx, dados):
    campos(dados, ("conta", "modo", "operacao_id"), ("modo_esperado",))
    deps, meta = ctx["deps"], ctx["meta"]
    modo, esperado = dados.get("modo"), dados.get("modo_esperado")
    if modo not in MODOS or (esperado is not None and esperado not in MODOS):
        raise Recusa(422, "modo_invalido")

    def aplicar():
        with deps.database() as conn:
            conn.execute("BEGIN IMMEDIATE")
            atual = deps.policy.snapshot(conn, meta)["mode"]
            if esperado is not None and atual != esperado:
                raise Recusa(409, "modo_divergente")
            anterior = deps.policy.set_mode(conn, meta, modo)
            conn.execute("DELETE FROM human_offers WHERE recipient_id=?", (meta,))
            regra = deps.policy.snapshot(conn, meta)
        resposta = {"canal": "instagram", "conta": ctx["conta"], "modo_anterior": anterior,
                    "modo_novo": regra["mode"], "revisao": regra["updatedAt"], "as_of": deps.now()}
        if regra["mode"] == "all":
            resposta["envio_real_em_modo_all"] = "condicionado_a_politica_e_guardas"
            resposta["observacao"] = (
                "A política passou a admitir todos os perfis não excluídos. A resposta de uma "
                "mensagem futura depende das guardas de estado, janela, claim e envio; esta ação "
                "não envia qualquer mensagem.")
        return resposta
    return executar_escrita(ctx, dados, "alterar_modo", aplicar)


def consultar_relatorio(ctx, dados):
    campos(dados, ("conta",), ("listar_pendencias",))
    listar = dados.get("listar_pendencias")
    if "listar_pendencias" in dados and (not isinstance(listar,dict) or set(listar)-{"pagina","tamanho"}):
        raise Recusa(422,"listagem_invalida")
    page,size = (listar.get("pagina",1),listar.get("tamanho",25)) if listar is not None else (1,25)
    if type(page) is not int or type(size) is not int or not 1<=page<=1000 or not 1<=size<=MAX_PAGINA:
        raise Recusa(422,"listagem_invalida")
    deps=ctx["deps"]; stamp=deps.now()
    with deps.database() as conn:
        report=atendimento_relatorio.report(conn,ctx["meta"],stamp,listar is not None,page,size)
    return dict(report,canal="instagram",conta=ctx["conta"],as_of=stamp)


ROTAS = {"estado": consultar_estado, "regras": consultar_regras, "resumo": consultar_resumo,
         "relatorio": consultar_relatorio,
         "alterar-estado": alterar_estado, "contato": gerenciar_contato, "modo": alterar_modo}


def handle(handler, method, deps):
    responder = handler.respond
    operacao = handler.path[len(PREFIX):]
    if operacao not in ROTAS:
        return responder(404, {"erro": "nao_encontrado"})
    if method != "POST":
        return responder(405, {"erro": "metodo_nao_permitido"})
    # Rota só da rede interna: qualquer passagem pelo proxy público é recusada.
    if any(handler.headers.get(h) for h in ("X-Forwarded-For", "X-Real-IP", "X-Forwarded-Proto", "Forwarded", "X-Ingress-Path")):
        return responder(403, {"erro": "acesso_negado"})
    agente = handler.headers.get("X-Agente", "")
    cfg = deps.settings()
    chave = WRITE_SECRET if operacao in ESCRITAS else READ_SECRET
    if (not isinstance(agente, str) or not NOME_AGENTE.fullmatch(agente) or
            not autenticado(cfg, handler.headers.get("Authorization", ""), chave)):
        return responder(403, {"erro": "acesso_negado"})
    dados = ler_corpo(handler)
    conta = dados.get("conta") if isinstance(dados, dict) else None
    # Somente a conta principal: a origem não permite políticas para outras contas.
    if conta != "umdoislab":
        return responder(403, {"erro": "acesso_negado"})
    try:
        meta = deps.primary_meta_id(cfg)
    except Exception:
        return responder(503, {"erro": "conta_indisponivel"})
    if not isinstance(meta, str) or not meta:
        return responder(503, {"erro": "conta_indisponivel"})
    ctx = {"deps": deps, "conta": conta, "meta": meta, "agente": agente}
    try:
        return responder(200, ROTAS[operacao](ctx, dados))
    except Recusa as recusa:
        if operacao in ESCRITAS:
            try:
                with deps.database() as conn:
                    garantir_tabelas(conn)
                    auditar(conn, deps, agente, operacao, conta, "recusada:" + recusa.codigo)
            except Exception:
                pass
        return responder(recusa.status, {"erro": recusa.codigo})
