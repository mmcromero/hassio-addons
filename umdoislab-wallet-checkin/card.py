"""Build deterministic, unsigned Google Wallet resources for UmDoisLab.

This module does not open the network, discover credentials, create a pass, or
change Google's publishing mode. A caller with an approved credential may
supply its signing function explicitly.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from typing import Callable
from urllib.parse import urlsplit

CLASS_SUFFIX = "umdoislab_cartao_visita"
OBJECT_SUFFIX = "umdoislab_cartao_visita_publico"
SAVE_BASE = "https://pay.google.com/gp/v/save/"
SHOP = "https://umdoislab.com.br"
# Native Wallet QR: shown on the saved card, works offline.
CARD_PAGE = f"{SHOP}/cartao/"
BARCODE = {"type": "QR_CODE", "value": CARD_PAGE, "alternateText": "Escaneie para salvar o cartão"}
LINKS = (
    ("site", f"{SHOP}/", "Visitar a loja"),
    ("instagram", "https://www.instagram.com/umdoislab/", "Instagram"),
    ("contato", f"{SHOP}/perguntas-frequentes/", "Contato e dúvidas"),
)


def _issuer(issuer_id: str) -> str:
    if not isinstance(issuer_id, str) or re.fullmatch(r"[0-9]{1,32}", issuer_id) is None:
        raise ValueError("Informe o código numérico do emissor do Google Wallet.")
    return issuer_id


def _https(url: str, *, origin: bool = False) -> str:
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 or c == "\\" for c in url):
        raise ValueError("Informe uma URL HTTPS pública válida.")
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or "." not in parts.hostname
            or parts.fragment or (origin and (parts.path or parts.query))):
        raise ValueError("Informe uma URL HTTPS pública válida (origem sem caminho).")
    _ = parts.port  # also rejects invalid port numbers
    return url


def _localized(text: str) -> dict:
    return {"defaultValue": {"language": "pt-BR", "value": text}}


def build_pass(issuer_id: str, *, logo_url: str | None = None) -> tuple[dict, dict]:
    """Return fresh GenericClass and GenericObject dicts; no network access."""
    issuer = _issuer(issuer_id)
    class_id = f"{issuer}.{CLASS_SUFFIX}"
    obj = {
        "id": f"{issuer}.{OBJECT_SUFFIX}",
        "classId": class_id,
        "genericType": "GENERIC_OTHER",
        "cardTitle": _localized("UmDoisLab"),
        "subheader": _localized("Decorações funcionais"),
        "header": _localized("Cartão de visita"),
        "hexBackgroundColor": "#0d0d0d",
        "state": "ACTIVE",
        "barcode": dict(BARCODE),
        "linksModuleData": {"uris": [
            {"id": link_id, "uri": url, "description": description}
            for link_id, url, description in LINKS
        ]},
    }
    if logo_url is not None:
        obj["logo"] = {
            "sourceUri": {"uri": _https(logo_url)},
            "contentDescription": _localized("Logo da UmDoisLab"),
        }
    return {"id": class_id}, obj


def build_claims(issuer_id: str, service_account_email: str, *,
                 mode: str = "existing", logo_url: str | None = None,
                 origins: tuple[str, ...] = (SHOP,), issued_at: int | None = None) -> dict:
    """Return unsigned claims, either with object reference or explicit creation.

    Prefer 'existing' for distribution, after real Wallet initialization. The
    reference never embeds stale store locations or assets. 'create_on_save'
    intentionally includes full data; opening a *signed* link may create them.
    """
    if not isinstance(service_account_email, str) or re.fullmatch(
            r"[A-Za-z0-9_-]+@[A-Za-z0-9.-]+\.gserviceaccount\.com",
            service_account_email) is None:
        raise ValueError("Informe o e-mail da conta de serviço autorizada no Wallet.")
    cls, obj = build_pass(issuer_id, logo_url=logo_url)
    if mode == "existing":
        if logo_url is not None:
            raise ValueError("Atualize o logo no Wallet; o link de referência não edita campos.")
        payload = {"genericObjects": [{"id": obj["id"]}]}
    elif mode == "create_on_save":
        payload = {"genericClasses": [cls], "genericObjects": [obj]}
    else:
        raise ValueError("Modo de emissão desconhecido.")
    if isinstance(origins, str):
        raise ValueError("Origens devem ser fornecidas como uma lista ou tupla.")
    allowed_origins = list(dict.fromkeys(_https(url, origin=True) for url in origins))
    now = int(time.time()) if issued_at is None else issued_at
    if type(now) is not int or now <= 0:
        raise ValueError("iat deve ser um inteiro positivo.")
    return {
        "iss": service_account_email, "aud": "google", "typ": "savetowallet",
        "iat": now, "origins": allowed_origins, "payload": payload,
    }


def add_to_wallet_url(claims: dict, signer: Callable[[dict], str | bytes]) -> str:
    """Format a link from an explicitly supplied trusted signer.

    The signer must use the authorized Wallet service account's RS256 key.
    The shape check below is not signature or Google interoperability validation.
    """
    if not callable(signer):
        raise ValueError("É necessário indicar um assinador autorizado.")
    token = signer(claims)
    if isinstance(token, bytes):
        token = token.decode("ascii")
    if not isinstance(token, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token):
        raise ValueError("O assinador não retornou um JWT compacto.")
    return SAVE_BASE + token


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepara os dados sem publicar, assinar ou acessar o Google.")
    parser.add_argument("--issuer-id", required=True)
    parser.add_argument("--service-account", required=True)
    parser.add_argument("--mode", choices=("existing", "create_on_save"), default="existing")
    parser.add_argument("--logo-url")
    args = parser.parse_args()
    try:
        claims = build_claims(args.issuer_id, args.service_account,
                              mode=args.mode, logo_url=args.logo_url)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(claims, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
