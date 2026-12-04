"""Disposable real OpenBao qualification ONLY. No operational root or recovery key.
Exercise the documented one-time recovery path after retirement of initial root.
The temporarily enabled legacy endpoint is confined to this test's TLS loopback.
This file is not imported by runtime or the owner panel.
"""
import base64
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

from external_credential_store import ExternalProfile, ExternalCredentialStore
from external_intake import configure_identity, identity, public_key
from namespace_admin import bootstrap, session
from owner_ceremony_test import fixture, launch
from owner_recovery import keyring, gpg, read
from runtime import stop
from service_identity import ServiceIdentity

os.umask(0o077)


def keypair(path):
    subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048",
                    "-out",str(path)], check=True,timeout=15,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return public_key(path)


def qualify(base):
    cfg, client, recovery = fixture(base,18554)
    log=base/"server.log"
    proc=launch(cfg,client,log)
    owner_file=None
    owner_key=base/"namespace-owner.pem"
    owner_public=keypair(owner_key)
    pilot_path="provision/data/services/portal-kanban-mcp/"+secrets.token_hex(16)
    pilot_value="synthetic-"+secrets.token_hex(24)
    authority=None
    pilot_reader=None
    try:
        owner_file=recovery.generate()
        recovery.confirm(owner_file)
        recovery.activate(owner_file)
        with keyring() as home:
            recovery.open_key(home,owner_file,recovery.public)
            _,old_root=recovery.custody_material(home)
            assert not recovery.root_active(old_root)
        issuer=ServiceIdentity(client,"issuer",recovery.admin/"issuer-signing.pem")
        with issuer.token() as token:
            client.put(pilot_path,token,{"options":{"cas":0},"data":{"value":pilot_value}})
        client.request("sys/generate-root/attempt",expected=(400,403,404,405))
        original=cfg.read_text()
        assert 'address = "127.0.0.1:18554"' in original
        assert original.count('listener "tcp" {')==1
        assert "disable_unauthed_generate_root_endpoints" not in original
        # The fixture alone is restarted; never apply this change to an active coffer.
        stop(proc)
        cfg.write_text(original.replace('listener "tcp" {','listener "tcp" {\n  disable_unauthed_generate_root_endpoints = false'))
        proc=launch(cfg,client,log)
        recovery.activate(owner_file)
        try:
            with keyring() as home:
                recovery.open_key(home,owner_file,recovery.public)
                share,old_root=recovery.custody_material(home)
                assert not recovery.root_active(old_root)
                assert client.request("sys/generate-root/attempt")["started"] is False
                attempt=client.put("sys/generate-root/attempt",None,{"pgp_key":base64.b64encode(read(recovery.public)).decode("ascii")})
                assert attempt["started"] and attempt["required"]==1
                result=client.put("sys/generate-root/update",None,{"key":share,"nonce":attempt["nonce"]})
                assert result["complete"] and result["progress"]==1
                authority=gpg(home,"--decrypt",data=base64.b64decode(result["encoded_token"],validate=True)).decode("ascii")
            assert recovery.root_active(authority)
            assert client.request(pilot_path,authority)["data"]["data"]["value"]==pilot_value
            receipt=bootstrap(client,authority,owner_public)
            assert bootstrap(client,authority,owner_public)==receipt
            # Fixture-only orphan reader proves the pre-existing root data survives.
            client.put("sys/policies/acl/fixture-pilot-read",authority,{"policy":f'path "{pilot_path}" {{ capabilities=["read"] }}\npath "auth/token/revoke-self" {{ capabilities=["update"] }}'})
            pilot_reader=client.put("auth/token/create-orphan",authority,{"policies":["fixture-pilot-read"],"no_default_policy":True,"ttl":"600s"})["auth"]["client_token"]
        finally:
            if authority is not None:
                client.put("auth/token/revoke-self",authority,{})
                assert not recovery.root_active(authority)
        stop(proc)
        cfg.write_text(original)
        proc=launch(cfg,client,log)
        recovery.activate(owner_file)
        client.request("sys/generate-root/attempt",expected=(400,403,404,405))
        assert not recovery.root_active(old_root)
        assert client.request(pilot_path,pilot_reader)["data"]["data"]["value"]==pilot_value
        with issuer.token() as token:
            client.put("provision/data/services/portal-kanban-mcp/"+secrets.token_hex(16),token,{"options":{"cas":0},"data":{"value":"synthetic-post-maintenance"}})
        for name in ("first","second"):
            profile=ExternalProfile("synthetic-service","synthetic-consumer",name)
            keys={}
            for role in ("intake","consumer"):
                key=base/(name+"-"+role+".pem")
                keys[role]=(key,keypair(key))
            # New profiles are provisioned after temporary root retirement.
            with session(client,owner_key) as (child,token):
                client.request(pilot_path,token,expected=(403,))
                for role,(key,pub) in keys.items():
                    configure_identity(child,token,profile,role,pub)
            child.request("sys/mounts",token,expected=(403,))
            store=ExternalCredentialStore(child,profile)
            value="synthetic-"+secrets.token_hex(24)
            with identity(child,profile,"intake",keys["intake"][0]) as writer:
                store.intake(writer,value)
                child.request(profile.path,writer,expected=(403,))
            with identity(child,profile,"consumer",keys["consumer"][0]) as reader:
                assert store.read_for_consumer(reader)==value
                client.request(pilot_path,reader,expected=(403,))
                child.put(profile.path,reader,{"options":{"cas":1},"data":{"value":"denied"}},expected=(403,))
            assert value not in (base/"audit.jsonl").read_text()
        assert client.request(pilot_path,pilot_reader)["data"]["data"]["value"]==pilot_value
        client.put("auth/token/revoke-self",pilot_reader,{})
        pilot_reader=None
        assert pilot_value not in (base/"audit.jsonl").read_text()
        print("NAMESPACE_ADMIN_REAL_OPENBAO=PASS",flush=True)
    finally:
        stop(proc)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="namespace-admin-") as tmp:
        qualify(Path(tmp)/"fixture")
