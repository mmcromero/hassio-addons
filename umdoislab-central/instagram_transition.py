"""Passagem do Instagram para o atendimento pessoal no WhatsApp (decisão do Marco, 26/12/2026).

No Instagram, o Pinkman oferece um link do WhatsApp com a mensagem pronta
"Vim do Instagram e gostaria de continuar meu atendimento com uma pessoa.".
Aqui a Central reconhece essa mensagem, e variações naturais, antes de
apresentação, menu ou IA, e trata como pedido real de atendimento humano.
Sem rede, sem estado e sem dados pessoais.
"""
import re
import unicodedata

PROMPT = "Recebi sua mensagem! O Marco vai te responder assim que possível."
SUBJECT = "atendimento"
SUMMARY = "Veio do Instagram e pediu atendimento com uma pessoa"

_ORIGIN = re.compile(r"\b(?:do|pelo|no|via|vim do|vindo do)\s+(?:instagram|insta|direct|ig)\b")
_PERSON = re.compile(r"\b(?:pessoa|humano|humana|atendente|atendimento|alguem|equipe|marco)\b")
_CONTINUE = re.compile(r"\bcontinuar\s+(?:o\s+|meu\s+)?atendimento\s+com\s+(?:uma\s+|alguma\s+)?pessoa\b")


def _normalize(text):
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def matches(text):
    """True somente para a transição Instagram → atendimento pessoal."""
    if not isinstance(text, str):
        return False
    normalized = _normalize(text)
    if not normalized or len(normalized) > 300:
        return False
    if _CONTINUE.search(normalized):
        return True
    return bool(_ORIGIN.search(normalized) and _PERSON.search(normalized))
