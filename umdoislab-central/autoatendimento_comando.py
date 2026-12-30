"""Comando do proprietário dentro da conversa: desativar ou ativar o autoatendimento.

O texto nunca vem do webhook: é lido do registro que a Evolution autenticada
devolveu para uma mensagem enviada pela própria conta (fromMe). Mensagem de
cliente ou evento forjado não chega aqui.
"""
import json
import re
import unicodedata
import urllib.request
from urllib.parse import quote

COMANDO = re.compile(r"(desativar|ativar) auto[ -]?atendimento[.!]?")


def interpretar(texto):
    """'desativar', 'ativar' ou None. Só vale quando a mensagem inteira é o comando."""
    if not isinstance(texto, str) or len(texto) > 60:
        return None
    limpo = unicodedata.normalize("NFD", texto)
    limpo = "".join(c for c in limpo if not unicodedata.combining(c)).lower()
    achado = COMANDO.fullmatch(" ".join(limpo.split()))
    return achado.group(1) if achado else None


def texto_da_mensagem(registro):
    mensagem = registro.get("message") if isinstance(registro, dict) else None
    if isinstance(mensagem, dict) and isinstance(mensagem.get("ephemeralMessage"), dict):
        mensagem = mensagem["ephemeralMessage"].get("message")  # Conversa com mensagens temporárias.
    if not isinstance(mensagem, dict):
        return None
    if isinstance(mensagem.get("conversation"), str):
        return mensagem["conversation"]
    estendida = mensagem.get("extendedTextMessage")
    return estendida.get("text") if isinstance(estendida, dict) else None


def apagar_mensagem(registro, *, base_url, instance, api_key, timeout=8, opener=None):
    """Apaga para todos somente a mensagem do comando já verificada. Falha não desfaz a regra."""
    chave = registro.get("key") if isinstance(registro, dict) else None
    if (not isinstance(chave, dict) or chave.get("fromMe") is not True
            or not isinstance(chave.get("id"), str) or not isinstance(chave.get("remoteJid"), str)
            or not api_key or not base_url.startswith(("http://", "https://"))):
        return False
    corpo = json.dumps({"id": chave["id"], "remoteJid": chave["remoteJid"], "fromMe": True}).encode()
    pedido = urllib.request.Request(
        base_url.rstrip("/") + "/chat/deleteMessageForEveryone/" + quote(instance, safe=""), data=corpo,
        headers={"Content-Type": "application/json", "apikey": api_key}, method="DELETE")
    try:
        with (opener or urllib.request.urlopen)(pedido, timeout=timeout) as resposta:
            return 200 <= resposta.status < 300
    except (OSError, ValueError, RuntimeError):
        return False
