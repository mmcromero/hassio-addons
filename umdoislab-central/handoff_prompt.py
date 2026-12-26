"""Aviso de passagem para atendimento humano no WhatsApp (decisão do Marco, 26/12/2026).

Quando o próprio cliente pede uma pessoa, a resposta confirma o pedido em vez
de soar como falha. Falhas técnicas e conversas vagas continuam com o aviso
padrão da conta. Sem rede, sem estado e sem dados pessoais.
"""
import instagram_transition

REQUESTED = "Beleza! Vou chamar o Marco pra falar com você. Assim que possível ele te responde."
CORE_PREFIX = "Nucleo: "
CORE_REQUESTED = CORE_PREFIX + "customer_requested_human"


def choose(subject, summary, last_message):
    """Texto específico para o handoff, ou None para manter o aviso padrão."""
    if instagram_transition.matches(last_message):
        return instagram_transition.PROMPT
    summary = summary if isinstance(summary, str) else ""
    if summary.startswith(CORE_PREFIX):
        # Registro do núcleo: só o pedido do cliente é confirmado; falhas mantêm o padrão.
        return REQUESTED if summary == CORE_REQUESTED else None
    # Pedido explícito reconhecido pelo adaptador ou "sim" a uma oferta de atendimento.
    if subject == "atendimento" or summary.startswith("Cliente confirmou atendimento humano"):
        return REQUESTED
    return None
