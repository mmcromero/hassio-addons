"""Explicit operator setup for credentials on an initialized, unsealed OpenBao."""

import argparse
import getpass
import warnings
from pathlib import Path

from provision import NAME, check
from runtime import Client


def enable(client, token, registry, name, kind, endpoint, **options):
    current = client.request(registry, token).get(name + "/")
    if current is not None:
        check(current["type"] == kind)
        return
    client.put(endpoint, token, {"type": kind, **options})


def configure(client, token, public_key, issuer, audience, service="portal-kanban-mcp"):
    check(NAME.fullmatch(service) and issuer and audience)
    check(public_key.startswith("-----BEGIN PUBLIC KEY-----") and "PRIVATE KEY" not in public_key)
    enable(client, token, "sys/mounts", "provision", "kv", "sys/mounts/provision",
           options={"version": "2"})
    mount = client.request("sys/mounts", token)["provision/"]
    check(mount["options"]["version"] == "2")
    enable(client, token, "sys/auth", "credential-lease", "jwt", "sys/auth/credential-lease")
    enable(client, token, "sys/auth", "credential-backup", "approle", "sys/auth/credential-backup")
    accessor = client.request("sys/auth", token)["credential-lease/"]["accessor"]
    alias = "{{identity.entity.aliases." + accessor + ".name}}"
    provision = "provision"
    policies = {
        "credential-lease-reader": (
            f'path "{provision}/data/services/{service}/{alias}" {{ capabilities = ["read"] }}\n'
            'path "auth/token/revoke-self" { capabilities = ["update"] }'
        ),
        "credential-issuer": "\n".join(
            f'path "{provision}/{kind}/services/{service}/+" {{ capabilities = ["create","update"] }}'
            for kind in ("data", "metadata")
        ),
        "credential-revoker": (
            f'path "{provision}/destroy/services/{service}/+" {{ capabilities = ["update"] }}'
        ),
        "credential-snapshot": (
            'path "sys/storage/raft/snapshot" { capabilities = ["read"] }\n'
            'path "auth/token/revoke-self" { capabilities = ["update"] }'
        ),
    }
    for name, policy in policies.items():
        client.put(f"sys/policies/acl/{name}", token, {"policy": policy})
    client.put("auth/credential-lease/config", token, {
        "jwt_validation_pubkeys": [public_key], "bound_issuer": issuer,
        "jwt_supported_algs": ["RS256"],
    })
    client.put("auth/credential-lease/role/reader", token, {
        "role_type": "jwt", "user_claim": "sub", "bound_audiences": [audience],
        "token_policies": ["credential-lease-reader"], "token_no_default_policy": True,
        "token_ttl": 30, "token_explicit_max_ttl": 30, "token_type": "service",
    })
    client.put("auth/credential-backup/role/snapshot", token, {
        "bind_secret_id": True, "secret_id_ttl": "168h", "secret_id_num_uses": 8,
        "token_no_default_policy": True, "token_type": "service",
        "token_ttl": "180s", "token_explicit_max_ttl": "180s",
        "token_policies": ["credential-snapshot"],
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable", action="store_true")
    parser.add_argument("--ca-directory", type=Path, required=True)
    parser.add_argument("--jwt-public-key", type=Path, required=True)
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--audience", required=True)
    args = parser.parse_args()
    try:
        check(args.enable)
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            token = getpass.getpass("Token temporário de bootstrap: ")
        configure(Client(8200, args.ca_directory), token, args.jwt_public_key.read_text(),
                  args.issuer, args.audience)
    except Exception:
        print("OPENBAO_CREDENTIAL_BOOTSTRAP=FAIL", flush=True)
        return 1
    print("OPENBAO_CREDENTIAL_BOOTSTRAP=PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
