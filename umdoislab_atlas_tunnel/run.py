"""Launch just the UmDoisLab tunnel; never access the installed HA integration."""
import json
import os
from pathlib import Path
import re
import sys

BINARY = "/usr/local/lib/umdoislab-atlas/tunnel-client"
OPTIONS = Path("/data/options.json")
ENDPOINT = "https://umdoislab.com.br/wp-json/awfah_mcp/mcp"
USER_AGENT = "UmDoisLab-Integration-Diagnostic/1.0"


class InvalidOptions(ValueError):
    pass


def build_launch(options: dict) -> tuple[list[str], dict[str, str]]:
    if not isinstance(options, dict):
        raise InvalidOptions("Formato da configuração inválido.")
    tunnel_id = options.get("tunnel_id")
    if not isinstance(tunnel_id, str) or not re.fullmatch(r"tunnel_(?:[a-z0-9]{4}_)?[a-z0-9]{32}", tunnel_id):
        raise InvalidOptions("ID do túnel ausente ou inválido.")
    secrets = {}
    for field in ("runtime_api_key", "atlas_token"):
        value = options.get(field)
        if not isinstance(value, str) or not re.fullmatch(r"[!-~]{1,4096}", value):
            raise InvalidOptions(f"Preencha {field} sem espaços nem prefixo Bearer.")
        secrets[field] = value
    if secrets["runtime_api_key"] == secrets["atlas_token"]:
        raise InvalidOptions("A chave do túnel e o token do Atlas são credenciais diferentes.")
    args = [
        BINARY, "run",
        "--control-plane.tunnel-id", tunnel_id,
        "--control-plane.api-key", "env:CONTROL_PLANE_API_KEY",
        "--mcp.server-url", f"channel=main,url={ENDPOINT}",
        "--mcp.extra-headers", f"User-Agent: {USER_AGENT}",
        "--mcp.discovery-extra-headers", f"User-Agent: {USER_AGENT}",
        "--mcp.extra-headers", "Authorization: env:ATLAS_AUTH_HEADER",
        "--mcp.discovery-extra-headers", "Authorization: env:ATLAS_AUTH_HEADER",
        "--health.listen-addr", "127.0.0.1:0",
        "--health.url-file", "/tmp/umdoislab-tunnel-health.url",
    ]
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "CONTROL_PLANE_API_KEY": secrets["runtime_api_key"],
        "ATLAS_AUTH_HEADER": "Bearer " + secrets["atlas_token"],
        "MCP_OAUTH_DISCOVERY": "disabled",
        "LOG_LEVEL": "warn",
        "LOG_FORMAT": "struct-text",
    }
    return args, env


def main() -> int:
    try:
        options = json.loads(OPTIONS.read_text(encoding="utf-8"))
        args, env = build_launch(options)
    except (OSError, UnicodeError, json.JSONDecodeError):
        print("Não foi possível ler as opções do add-on.", file=sys.stderr)
        return 78
    except InvalidOptions as error:
        print(str(error), file=sys.stderr)
        return 78
    try:
        os.execve(BINARY, args, env)
    except OSError:
        print("Não foi possível iniciar o cliente do túnel.", file=sys.stderr)
        return 69


if __name__ == "__main__":
    sys.exit(main())
