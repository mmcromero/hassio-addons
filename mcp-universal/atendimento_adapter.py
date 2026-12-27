"""Atendimento das Centrais WhatsApp e Instagram por rota privada fixa.

Sem proxy genérico: só dois destinos internos fixos, sete operações fechadas e
um caminho fixo por operação. Leitura e escrita usam credenciais separadas da
própria Central. O agente não escolhe host, caminho, cabeçalho ou credencial.
Escrita depende do modo leitura_escrita do painel e de pedido específico de
Marco. Nenhuma operação envia mensagem a cliente.
"""
from __future__ import annotations
import asyncio, json, re
from pathlib import Path
import httpx
from jsonschema import Draft202012Validator
from mcp import types
from d6_private import protected_bytes

WHATSAPP_URL = "http://45c28620-umdoislab-central:8099"
INSTAGRAM_URL = "http://45c28620-umdoislab-instagram:8099"
BASE = "/agente/v1/"
MAX_RESPOSTA = 256 * 1024
CHAVE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
AGENTE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
CODIGO = re.compile(r"^[a-z_:]{1,60}$")
CONTA_PRINCIPAL = {"whatsapp": "acct_001", "instagram": "umdoislab"}
ARQUIVOS = ("credential_file", "write_credential_file", "instagram_credential_file", "instagram_write_credential_file")

CANAL = {"type": "string", "enum": ["whatsapp", "instagram"],
         "description": "whatsapp ou instagram."}
CONTA = {"type": "string", "pattern": "^[a-z][a-z0-9_]{0,47}$",
         "description": "Opcional. Omitir usa a conta principal (WhatsApp acct_001, Instagram umdoislab)."}
CONTATO = {"type": "string", "minLength": 5, "maxLength": 40, "pattern": "^[+0-9 ()@.a-z-]{5,40}$",
           "description": "WhatsApp: número com DDI e DDD ou JID individual @s.whatsapp.net. Instagram: IGSID numérico escopado da conta (não @usuário)."}
OPERACAO = {"type": "string", "pattern": "^[A-Za-z0-9_-]{8,100}$",
            "description": "Identificador único escolhido pelo agente para esta alteração; repetir o mesmo é seguro e devolve o recibo."}


def esquema(props, required):
    return {"type": "object", "properties": {"canal": CANAL, "conta": CONTA, **props},
            "required": ["canal", *required], "additionalProperties": False}


SPEC = {
    "consultar_estado_conversa": ("estado", False, esquema({"contato": CONTATO}, ("contato",)),
        "Estado atual de UMA conversa no WhatsApp ou Instagram: humano, aguardando, resolvido, automático ou sem conversa; política do contato e se o autoatendimento está efetivamente liberado. Não lê mensagens nem altera nada."),
    "consultar_regras_atendimento": ("regras", False, esquema({"contato": CONTATO, "listar": {
        "type": "object", "properties": {"categoria": {"type": "string", "enum": ["teste", "exclusao"]},
        "pagina": {"type": "integer", "minimum": 1, "maximum": 1000},
        "tamanho": {"type": "integer", "minimum": 1, "maximum": 50}},
        "required": ["categoria"], "additionalProperties": False}}, ()),
        "Regras de autoatendimento da conta: modo (tests/new/all), contagens, saúde e, se informado, a situação de um contato. Lista paginada de testes ou exclusões só quando Marco pedir."),
    "consultar_resumo_conversa": ("resumo", False, esquema({"contato": CONTATO,
        "limite": {"type": "integer", "minimum": 1, "maximum": 12}}, ("contato",)),
        "Falas recentes (até 12) e resumo registrado de UMA conversa, só com dados da própria Central, quando Marco pedir. Indica truncamento, ausência e se o resumo é registrado ou inferência."),
    "consultar_relatorio_atendimento": ("relatorio", False, esquema({"listar_pendencias": {
        "type": "object", "properties": {"pagina": {"type": "integer", "minimum": 1, "maximum": 1000},
        "tamanho": {"type": "integer", "minimum": 1, "maximum": 50}}, "additionalProperties": False}}, ()),
        "Relatório das últimas 24h por canal/conta: entradas diretas observadas, auto respostas aceitas (não entrega), handoffs, respostas humanas comprovadas quando disponíveis e fila atual. Sem textos ou identificadores por padrão; listagem paginada de pendências somente por solicitação do Marco. Distinguir cobertura parcial, indisponível e período de coleta; não interpretar null como zero."),
    "alterar_estado_conversa": ("alterar-estado", True, esquema({"contato": CONTATO,
        "acao": {"type": "string", "enum": ["assumir", "aguardar", "resolver", "retomar_automatico"]},
        "estado_esperado": {"type": "string", "enum": ["bot", "pending", "human", "done"]},
        "operacao_id": OPERACAO}, ("contato", "acao", "operacao_id")),
        "ESCRITA. Muda o estado de UMA conversa como o painel faz: assumir (humano), aguardar, resolver ou retomar automático. Só mediante pedido específico de Marco com canal, contato e ação. Não envia mensagem nem responde mensagens antigas. Em resultado incerto, consulte o estado antes de repetir."),
    "gerenciar_contato_teste": ("contato", True, esquema({"contato": CONTATO,
        "categoria": {"type": "string", "enum": ["teste", "exclusao"]},
        "operacao": {"type": "string", "enum": ["adicionar", "remover"]},
        "operacao_id": OPERACAO}, ("contato", "categoria", "operacao", "operacao_id")),
        "ESCRITA. Adiciona ou remove UM contato da lista de testes ou de exclusão da conta, sem mexer nos demais. Remover de testes não remove exclusão. Só mediante pedido específico de Marco."),
    "alterar_modo_autoatendimento": ("modo", True, esquema({
        "modo": {"type": "string", "enum": ["tests", "new", "all"]},
        "modo_esperado": {"type": "string", "enum": ["tests", "new", "all"]},
        "operacao_id": OPERACAO}, ("modo", "operacao_id")),
        "ESCRITA de alto impacto. Troca o modo da conta inteira: tests (só contatos de teste), new (só contatos novos, WhatsApp, exige histórico sincronizado) ou all (todos os não excluídos). all amplia o público e exige ordem inequívoca de Marco com canal, conta e modo; 'tirar do teste' de um contato é gerenciar_contato_teste, não isto. O resultado informa se o envio real continua restrito."),
}
ATENDIMENTO = frozenset(SPEC)
ATENDIMENTO_READ = frozenset(n for n, (_, escrita, _, _) in SPEC.items() if not escrita)

ESTADO = {"canal", "conta", "estado", "estado_origem", "estado_atualizado_em", "choice_state",
          "precisa_escolha_cliente", "modo_conta", "politica_autoatendimento", "motivo_politica",
          "envio_real_autorizado_pela_politica", "autorizado_como_teste", "autoatendimento_efetivo", "motivo",
          "ultima_mensagem_em", "janela_24h_aberta", "as_of", "consulta", "observacao"}
RELATORIO_CONTAGENS = {"recebidas","recebidas_texto","recebidas_outras","auto_respostas_aceitas",
    "encaminhamentos","conversas_encaminhadas","humano_respostas_confirmadas","humano_aceitas_sem_id",
    "humano_origem_incerta","pendentes_atuais","humanas_abertas","em_revisao_origem","auto_retomado",
    "aguardando_resposta_humana"}
FILA_CAMPOS = {"contato","estado","atualizado_em"}
CAMPOS = {
    "relatorio": {"canal","conta","as_of","inicio_janela","fim_janela","cobertura_desde","cobertura",
        "escopo_entradas","observacoes","fila","fila_pagina","fila_tamanho","fila_total"} | RELATORIO_CONTAGENS,
    "estado": ESTADO,
    "regras": {"canal", "conta", "modo", "revisao", "baseline", "contagens", "remetente_legado_configurado",
               "saude", "envio_real_em_modo_all", "contato", "listagem", "as_of"},
    "resumo": {"canal", "conta", "as_of", "consulta", "conversa", "estado", "estado_origem", "assunto",
               "resumo_registrado", "origem_resumo", "ultima_mensagem_cliente", "ultima_mensagem_cortada",
               "ultima_resposta_painel", "ultima_resposta_cortada", "ultima_resposta_painel_em", "criada_em",
               "atualizada_em", "falas", "falas_truncadas", "limite", "mudancas_de_estado", "observacoes"},
    "alterar-estado": {"canal", "conta", "acao", "estado_anterior", "estado_novo", "releitura", "as_of",
                       "observacao", "repetida"},
    "contato": {"canal", "conta", "categoria", "operacao", "estava_na_lista", "esta_na_lista", "alterado",
                "politica_contato", "motivo_politica", "revisao", "as_of", "repetida"},
    "modo": {"canal", "conta", "modo_anterior", "modo_novo", "revisao", "autorizacoes_temporarias_revogadas",
             "envio_real_em_modo_all", "observacao", "as_of", "repetida"},
}
ANINHADOS = {"releitura": ESTADO,
             "baseline": {"pronta", "contagem", "registrada_em"},
             "contagens": {"teste", "exclusao", "contatos_conhecidos"},
             "saude": {"banco", "envio_evolution_configurado", "escrita_agente_configurada",
                       "recebimento_ativo", "ponte_n8n_configurada"},
             "contato": {"em_teste", "excluido", "remetente_legado", "conhecido", "politica",
                         "motivo_politica", "envio_real_autorizado_pela_politica", "autorizado_como_teste"},
             "listagem": {"categoria", "pagina", "tamanho", "total", "itens"}}
FALA = {"autor", "texto", "texto_cortado", "em"}
MUDANCA = {"de", "para", "em", "por"}


def validate_atendimento_route(route):
    esperado = {"url", "instagram_url", "header", "tools", *ARQUIVOS}
    if (set(route) != esperado or route["url"] != WHATSAPP_URL or route["instagram_url"] != INSTAGRAM_URL
            or route["header"] != "Authorization"):
        raise ValueError("Atendimento private route required")
    caminhos = [route[k] for k in ARQUIVOS]
    if any(not isinstance(c, str) or not Path(c).is_absolute() for c in caminhos) or len(set(caminhos)) != len(caminhos):
        raise ValueError("Atendimento credentials must be distinct protected files")


def atendimento_catalog(route):
    return {n: types.Tool(name=n, description=SPEC[n][3], inputSchema=SPEC[n][2],
                          annotations=types.ToolAnnotations(readOnlyHint=n in ATENDIMENTO_READ,
                                                            destructiveHint=n not in ATENDIMENTO_READ))
            for n in route["tools"] if n in ATENDIMENTO}


def escalar(v):
    return v is None or type(v) in (int, float, bool) or (isinstance(v, str) and len(v) <= 1200)


def filtrar(obj, permitidos):
    if not isinstance(obj, dict):
        raise ValueError("Atendimento response invalid")
    out = {}
    for k, v in obj.items():
        if k not in permitidos:
            continue
        if k in ANINHADOS and isinstance(v, dict):
            out[k] = filtrar(v, ANINHADOS[k])
        elif k == "falas" and isinstance(v, list) and len(v) <= 12:
            out[k] = [filtrar(f, FALA) for f in v]
        elif k == "fila" and isinstance(v,list) and len(v)<=50:
            out[k] = [filtrar(f,FILA_CAMPOS) for f in v]
        elif k == "mudancas_de_estado" and isinstance(v, list) and len(v) <= 5:
            out[k] = [filtrar(f, MUDANCA) for f in v]
        elif k in ("observacoes", "itens") and isinstance(v, list) and len(v) <= 50 and all(isinstance(x, str) and len(x) <= 300 for x in v):
            out[k] = v
        elif escalar(v):
            out[k] = v
        else:
            raise ValueError("Atendimento response field")
    return out


def resultado(dados, erro=False):
    return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(dados, ensure_ascii=False))],
                                structuredContent=dados, isError=erro)


async def atendimento_request(agent, route, tool, args, recheck):
    if tool is None:
        return atendimento_catalog(route)
    if tool not in atendimento_catalog(route):
        raise PermissionError("Atendimento operation not authorized")
    if not isinstance(agent, str) or not AGENTE.fullmatch(agent):
        raise PermissionError("Atendimento identity invalid")
    caminho, escrita, forma, _ = SPEC[tool]
    a = dict(args or {})
    Draft202012Validator(forma).validate(a)
    canal = a.pop("canal")
    a["conta"] = a.get("conta") or CONTA_PRINCIPAL[canal]
    arquivo = {("whatsapp", False): "credential_file", ("whatsapp", True): "write_credential_file",
               ("instagram", False): "instagram_credential_file", ("instagram", True): "instagram_write_credential_file"}[(canal, escrita)]
    try:
        chave = protected_bytes(route[arquivo], 200).decode("ascii").rstrip("\n")
    except (OSError, ValueError, UnicodeError):
        return resultado({"erro": "integracao_nao_provisionada", "canal": canal}, True)
    if not CHAVE.fullmatch(chave):
        raise ValueError("Atendimento service key invalid")
    destino = (WHATSAPP_URL if canal == "whatsapp" else INSTAGRAM_URL) + BASE + caminho
    recheck()
    try:
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(20, connect=5)) as client:
            async with asyncio.timeout(25):
                async with client.stream("POST", destino, json=a, headers={
                        "Authorization": "Bearer " + chave, "X-Agente": agent, "Accept": "application/json"}) as r:
                    tipo = r.headers.get("content-type", "").split(";")[0].strip().lower()
                    bruto = bytearray()
                    async for parte in r.aiter_bytes():
                        if len(bruto) + len(parte) > MAX_RESPOSTA:
                            raise ValueError("Atendimento response too large")
                        bruto.extend(parte)
                    status = r.status_code
    except (httpx.HTTPError, TimeoutError):
        erro = {"erro": "origem_indisponivel" if not escrita else "resultado_incerto", "canal": canal}
        if escrita:
            erro["orientacao"] = "Consulte o estado antes de repetir; repetir com o mesmo operacao_id não reaplica; se o recibo estiver incerto, não use novo ID sem conferir."
        return resultado(erro, True)
    if chave.encode() in bruto:
        raise ValueError("Atendimento private response blocked")
    if tipo != "application/json":
        raise ValueError("Atendimento non-JSON response")
    dados = json.loads(bytes(bruto))
    if status != 200:
        codigo = dados.get("erro") if isinstance(dados, dict) else None
        return resultado({"erro": codigo if isinstance(codigo, str) and CODIGO.fullmatch(codigo) else "recusado_pela_origem",
                          "status": status, "canal": canal}, True)
    # A successful result must be tied to the requested channel/account,
    # not just an arbitrary JSON shape returned by a misrouted service.
    if (not isinstance(dados, dict) or dados.get("canal") != canal
            or dados.get("conta") != a["conta"]):
        return resultado({"erro": "origem_resposta_divergente", "canal": canal}, True)
    if caminho == "alterar-estado" and "releitura" in dados:
        leitura = dados["releitura"]
        if (not isinstance(leitura, dict) or leitura.get("canal") != canal
                or leitura.get("conta") != a["conta"]):
            return resultado({"erro": "resultado_incerto", "canal": canal,
                              "orientacao": "Consulte o estado antes de um novo pedido."}, True)
    # Listing is optional; no contact data by default. The report is read-only.
    if caminho == "relatorio":
        if (not RELATORIO_CONTAGENS <= set(dados) or
                any(dados[k] is not None and (type(dados[k]) is not int or dados[k]<0) for k in RELATORIO_CONTAGENS) or
                dados.get("cobertura") not in ("nao_disponivel","parcial","janela_de_coleta")):
            raise ValueError("Atendimento invalid operational metrics")
        if "listar_pendencias" not in a:
            dados={k:v for k,v in dados.items() if k not in ("fila","fila_pagina","fila_tamanho","fila_total")}
        else:
            pagina=a["listar_pendencias"].get("pagina",1); tamanho=a["listar_pendencias"].get("tamanho",25)
            if (dados.get("fila_pagina")!=pagina or dados.get("fila_tamanho")!=tamanho or
                    type(dados.get("fila_total")) is not int or dados["fila_total"]<0 or
                    not isinstance(dados.get("fila"),list) or len(dados["fila"])>tamanho):
                raise ValueError("Atendimento invalid report queue")
            contato_expr = r"[0-9]{10,15}@s\.whatsapp\.net" if canal=="whatsapp" else r"[0-9]{5,30}"
            for row in dados["fila"]:
                if (not isinstance(row,dict) or not isinstance(row.get("contato"),str) or
                        not re.fullmatch(contato_expr,row["contato"]) or
                        row.get("estado") not in ("aguardando_humano","humano","em_revisao_origem","auto_retomado")):
                    raise ValueError("Atendimento invalid report contact")
    # Listing is optional and must have been expressly requested.
    if caminho == "regras" and "listar" not in a:
        dados = {k: v for k, v in dados.items() if k != "listagem"}
    return resultado(filtrar(dados, CAMPOS[caminho]))
