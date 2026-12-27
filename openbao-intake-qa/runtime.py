"""HA candidate. Never accept real secrets or export bootstrap material."""
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import sys
import re
import shutil
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

VERSION = "0.1.0-test.3"  # QA baseline unchanged; monitor separately tested
ROOT = Path("/data/openbao")
class Failure(Exception):
    pass

def require(ok, stage):
    if not ok:
        raise Failure(stage)
def passed(stage):
    print("OPENBAO_QA " + stage + "=PASS", flush=True)

def tls(path):
    if path.exists():
        require(path.is_dir() and not path.is_symlink(), "TLS_PATH")
        for name in ("cert.pem", "key.pem"):
            p = path / name
            require(p.is_file() and not p.is_symlink(), "TLS_FILE")
        require((path / "key.pem").stat().st_mode & 0o077 == 0, "TLS_KEY_MODE")
        return
    tmp = Path(tempfile.mkdtemp(prefix="tls-", dir=path.parent))
    try:
        subprocess.run(["openssl","req","-x509","-newkey","rsa:3072","-nodes",
                        "-days","30","-subj","/CN=localhost",
                        "-addext","subjectAltName=DNS:localhost,IP:127.0.0.1",
                        "-addext","basicConstraints=critical,CA:FALSE",
                        "-keyout",str(tmp/"key.pem"),"-out",str(tmp/"cert.pem")],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (tmp/"key.pem").chmod(0o600)
        (tmp/"cert.pem").chmod(0o600)
        tmp.rename(path)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)

def configure(path, cert, port, *, seal_config=''):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    (path/"raft").mkdir(mode=0o700, exist_ok=True)
    cfg = path/"bao.hcl"
    require(not cfg.is_symlink() and not (path/"raft").is_symlink(), "CONFIG_PATH")
    cfg.write_text(
        'ui = false\n'
        'disable_mlock = true\n'
        'log_level = "warn"\n'
        f'api_addr = "https://localhost:{port}"\n'
        f'cluster_addr = "https://127.0.0.1:{port+1}"\n'
        'storage "raft" {\n'
        f'  path = "{path}/raft"\n'
        '  node_id = "openbao-single"\n}\n'
        'listener "tcp" {\n'
        f'  address = "127.0.0.1:{port}"\n'
        f'  cluster_address = "127.0.0.1:{port+1}"\n'
        f'  tls_cert_file = "{cert}/cert.pem"\n'
        f'  tls_key_file = "{cert}/key.pem"\n'
        '  tls_min_version = "tls12"\n'
        '  max_request_size = 8388608\n'
        '  max_request_duration = "30s"\n}\n'
        + seal_config +
        'audit "file" "file" {\n'
        '  description = "Mandatory local HMAC audit"\n'
        '  options {\n'
        f'    file_path = "{path.parent}/audit.jsonl"\n'
        '    log_raw = "false"\n'
        '    mode = "0600"\n'
        '  }\n}\n')
    cfg.chmod(0o600)
    return cfg

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class Client:
    def __init__(self, port, cert=None, *, ca_file=None):
        self.base = f"https://localhost:{port}/v1/"
        ctx = ssl.create_default_context(cafile=str(ca_file) if ca_file else str(cert/"cert.pem") if cert else None)
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}),
            NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
    def request(self, path, token=None, data=None, method=None, expected=(200,204), raw=False,
                with_status=False, timeout=15):
        require(not path.startswith("/") and ".." not in path, "API_PATH")
        headers = {}
        if token:
            headers["X-Vault-Token"] = token
        if isinstance(data, bytes):
            headers["Content-Type"] = "application/octet-stream"
        elif data is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(data).encode()
        req = urllib.request.Request(self.base+path, data=data, headers=headers, method=method)
        try:
            with self.http.open(req, timeout=timeout) as response:
                status = response.status
                body = response.read(16*1024*1024)
        except urllib.error.HTTPError as exc:
            status = exc.code
            body = b""
            exc.close()
        require(status in expected, "HTTP_"+str(status)+"_"+path.replace("/","_").replace("-","_"))
        value = body if raw else (json.loads(body) if body else {})
        return (status, value) if with_status else value
    def put(self, path, token, data, **kw):
        return self.request(path, token, data, method="POST", **kw)

def start(cfg, client):
    process = subprocess.Popen(["bao","server","-config",str(cfg)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(90):
            require(process.poll() is None, "SERVER_EXIT")
            try:
                client.request("sys/health",expected=(200,429,472,473,501,503))
                return process
            except urllib.error.URLError:
                time.sleep(0.5)
        raise Failure("SERVER_TIMEOUT")
    except BaseException:
        stop(process)
        raise

def stop(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

def init(client):
    result = client.put("sys/init",None,{"secret_shares":3,"secret_threshold":2})
    return result["root_token"],result["keys_base64"]
def unseal(client, keys, *, migrate=False):
    for k in keys[:2]:
        data = {"key": k}
        if migrate:
            data["migrate"] = True
        if not migrate:
            client.put("sys/unseal", None, data)
            continue
        try:
            client.put("sys/unseal", None, data, timeout=35)
        except (Failure, OSError) as exc:
            # A disconnect/error response can arrive after Raft accepted the
            # migration. Never re-send the share solely because of that.
            try:
                wait_unsealed(client, seconds=45)
            except (Failure, OSError):
                cause = str(exc) if isinstance(exc, Failure) else type(exc).__name__
                require(re.fullmatch(r"[A-Za-z0-9_]{1,100}", cause) is not None,
                        "SEAL_MIGRATION_REQUEST_FAILED")
                raise Failure("SEAL_MIGRATION_" + cause) from None
    wait_unsealed(client, seconds=60 if migrate else 30)


def wait_unsealed(client, *, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            status = client.request("sys/seal-status")
            if status.get("sealed") is False:
                client.request("sys/health")
                return
        except (Failure, OSError):
            pass
        time.sleep(0.5)
    raise Failure("UNSEAL_TIMEOUT")


def wait_restore_sealed(client, process, timeout=60):
    """A force restore with a different Shamir key returns before Raft finishes."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        require(process.poll() is None, "RESTORE_PROCESS_EXIT")
        try:
            status = client.request("sys/seal-status")
            if status.get("initialized") is True and status.get("sealed") is True:
                return
        except (urllib.error.URLError, Failure):
            pass
        time.sleep(0.5)
    raise Failure("RESTORE_SEAL_TIMEOUT")

def setup(client, root, audit):
    devices = client.request("sys/audit",root)["data"]
    require(devices.get("file/",{}).get("type") == "file", "AUDIT_DECLARATIVE")
    require(devices["file/"]["options"].get("file_path") == str(audit), "AUDIT_PATH_CONFIG")
    client.put("sys/mounts/technical",root,{"type":"kv","options":{"version":"2"}})
    client.put("technical/config",root,{"cas_required":True,"max_versions":10})
    client.put("sys/auth/approle",root,{"type":"approle"})
    client.put("sys/quotas/rate-limit/global",root,{"rate":100,"interval":"1s"})
    target = "technical/data/qa/lab/synthetic"
    for role, caps in (("reader",["read"]),("writer",["create","update"])):
        policy = f'path "{target}" {{ capabilities = {json.dumps(caps)} }}'
        if role == "reader":
            policy += '\npath "auth/token/renew-self" { capabilities = ["update"] }'
        client.put("sys/policies/acl/qa-"+role,root,{"policy":policy})
        client.put("auth/approle/role/qa-"+role,root,
                   {"token_policies":["qa-"+role],"token_type":"service",
                    "token_no_default_policy":True,"token_ttl":"120s",
                    "token_max_ttl":"600s","secret_id_ttl":"120s",
                    "secret_id_num_uses":1,"bind_secret_id":True})
    return target

def login(client, root, role):
    path = "auth/approle/role/qa-"+role
    role_id = client.request(path+"/role-id",root)["data"]["role_id"]
    secret_id = client.put(path+"/secret-id",root,{})["data"]["secret_id"]
    data = {"role_id":role_id,"secret_id":secret_id}
    auth = client.put("auth/approle/login",None,data)["auth"]
    client.put("auth/approle/login",None,data,expected=(400,403))
    return auth

def check_value(client, token, path, value):
    actual = client.request(path,token)["data"]["data"]["value"]
    require(actual == value,"SECRET_VALUE")

def qa():
    proc = other = None
    with tempfile.TemporaryDirectory(prefix="qa-",dir=ROOT) as work:
        path = Path(work)
        cert = path/"tls"
        tls(cert)
        cfg = configure(path/"source",cert,18200)
        client = Client(18200,cert)
        try:
            proc = start(cfg,client)
            # An untrusted TLS connection must fail before any HTTP request.
            try:
                Client(18200).request("sys/health",expected=(501,503))
            except urllib.error.URLError as exc:
                require(isinstance(exc.reason, ssl.SSLCertVerificationError),"TLS_NEGATIVE")
            else:
                raise Failure("TLS_UNTRUSTED_ACCEPTED")
            passed("TLS")
            require(client.request("sys/init")["initialized"] is False,"FRESH")
            root,keys = init(client)
            unseal(client,keys)
            passed("SHAMIR")
            audit = path/"audit.jsonl"
            target = setup(client,root,audit)
            writer = login(client,root,"writer")["client_token"]
            reader_auth = login(client,root,"reader")
            reader = reader_auth["client_token"]
            value1 = "synthetic-"+secrets.token_hex(24)
            value2 = "synthetic-"+secrets.token_hex(24)
            client.put(target,writer,{"data":{"value":value1},"options":{"cas":0}})
            check_value(client,reader,target,value1)
            client.request(target,expected=(403,))
            client.request("technical/data/qa/other/synthetic",reader,expected=(403,))
            client.request(target,writer,expected=(403,))
            client.put(target,reader,{"data":{"value":"denied"},"options":{"cas":1}},expected=(403,))
            passed("APPROLE_ACL")
            client.put(target,writer,{"data":{"value":value2},"options":{"cas":1}})
            check_value(client,reader,target,value2)
            client.put(target,writer,{"data":{"value":"stale"},"options":{"cas":1}},expected=(400,))
            old = client.request(target+"?version=1",reader)["data"]["data"]["value"]
            require(old == value1,"KV_VERSION")
            passed("ROTATION_CAS")
            client.put("auth/token/renew-self",reader,{"increment":"120s"})
            client.put("auth/token/revoke-accessor",root,{"accessor":reader_auth["accessor"]})
            client.request(target,reader,expected=(403,))
            passed("RENEW_REVOKE")
            require(audit.is_file(),"AUDIT_MISSING")
            log = audit.read_text()
            for secret in (value1,value2,root,writer,reader,*keys):
                require(secret not in log,"AUDIT_PLAINTEXT")
            require("technical/data/qa/lab/synthetic" in log,"AUDIT_PATH")
            passed("AUDIT")
            stop(proc)
            proc = start(cfg,client)
            require(client.request("sys/seal-status")["sealed"] is True,"RESTART_NOT_SEALED")
            unseal(client,keys)
            reader2 = login(client,root,"reader")["client_token"]
            check_value(client,reader2,target,value2)
            passed("PERSIST_RESTART")
            # Snapshot is encrypted by Bao; restore ONLY to a newly created QA directory.
            snapshot = client.request("sys/storage/raft/snapshot",root,raw=True)
            require(snapshot[:2] == b"\x1f\x8b","SNAPSHOT_FORMAT")
            require(value1.encode() not in snapshot and value2.encode() not in snapshot,"SNAPSHOT_PLAINTEXT")
            print("OPENBAO_QA SNAPSHOT_SHA256="+hashlib.sha256(snapshot).hexdigest(),flush=True)
            measurements = []
            for _ in range(12):
                t = time.monotonic()
                check_value(client,reader2,target,value2)
                measurements.append((time.monotonic()-t)*1000)
            print("OPENBAO_QA LATENCY_MS_MEDIAN="+str(round(sorted(measurements)[len(measurements)//2],2)),flush=True)
            stop(proc)
            proc = None
            restored_cfg = configure(path/"restore",cert,18300)
            restored = Client(18300,cert)
            other = start(restored_cfg,restored)
            dest_root,dest_keys = init(restored)
            unseal(restored,dest_keys)
            restored.put("sys/storage/raft/snapshot-force",dest_root,snapshot)
            wait_restore_sealed(restored,other)
            stop(other)
            other = start(restored_cfg,restored)
            unseal(restored,keys)
            check_value(restored,root,target,value2)
            restored_reader = login(restored,root,"reader")["client_token"]
            check_value(restored,restored_reader,target,value2)
            passed("ISOLATED_RESTORE")
            restored.put("auth/token/revoke-self",root,{})
            restored.request(target,root,expected=(403,))
            passed("ROOT_REVOKE")
        finally:
            stop(proc)
            stop(other)
    passed("CLEANUP")

def main():
    require(platform.machine()=="aarch64","ARCH")
    passed("ARM64")
    # No user secrets: QA uses random synthetic values in its own temporary Raft stores.
    receipt = ROOT / ("qa-"+VERSION+".json")
    if receipt.exists():
        require(not receipt.is_symlink() and json.loads(receipt.read_text())=={"version":VERSION,"result":"PASS"},"RECEIPT_INVALID")
    else:
        qa()
        tmp = receipt.with_suffix(".tmp")
        require(not tmp.is_symlink(),"RECEIPT_PATH")
        tmp.write_text(json.dumps({"version":VERSION,"result":"PASS"})+"\n")
        tmp.replace(receipt)
        print("OPENBAO_QA RESULT=PASS",flush=True)
    # New qualification only. Preserve test.3 receipt and do not rerun unchanged QA.
    ops_receipt=ROOT/"qa-0.1.0-test.4-ops.json"
    if ops_receipt.exists():
        require(not ops_receipt.is_symlink() and json.loads(ops_receipt.read_text())=={"version":"0.1.0-test.4","snapshot_policy_cms":"PASS"},"OPS_RECEIPT_INVALID")
    else:
        from snapshot_test import qualify
        qualify(ROOT)
        tmp=ops_receipt.with_suffix(".tmp")
        require(not tmp.is_symlink(),"OPS_RECEIPT_PATH")
        tmp.write_text(json.dumps({"version":"0.1.0-test.4","snapshot_policy_cms":"PASS"})+"\n")
        tmp.replace(ops_receipt)
    provision_receipt=ROOT/"qa-0.1.0-test.5-provision.json"
    if provision_receipt.exists():
        require(not provision_receipt.is_symlink() and json.loads(provision_receipt.read_text())=={"version":"0.1.0-test.5","provision":"PASS"},"PROVISION_RECEIPT_INVALID")
    else:
        from provision_test import qualify as qualify_provision
        qualify_provision(ROOT)
        tmp=provision_receipt.with_suffix(".tmp")
        require(not tmp.is_symlink(),"PROVISION_RECEIPT_PATH")
        tmp.write_text(json.dumps({"version":"0.1.0-test.5","provision":"PASS"})+"\n")
        tmp.replace(provision_receipt)
    # Production-like candidate starts on loopback only, with no initialization.
    # An operator-controlled bootstrap and authenticated internal access are later gates.
    cert=ROOT/"tls"
    tls(cert)
    from static_seal import configuration
    seal = configuration(ROOT, enabled=os.environ.get("OPENBAO_LOCAL_AUTO_UNSEAL") == "true")
    cfg=configure(ROOT/"service",cert,8200,seal_config=seal)
    if seal:
        print("OPENBAO_LOCAL_AUTO_UNSEAL=CONFIGURED", flush=True)
    print("OPENBAO_RUNTIME LOCAL_TLS_ONLY; manual bootstrap; no real secrets",flush=True)
    from memory_monitor import record, supervise
    record(ROOT,"MONITOR_STARTING",None,int(time.time()),emit=False)
    scheduler = None
    administrative = None
    qa_channel = None
    owner_panel = None
    owner_server = None
    owner_thread = None
    managed = None
    external_delivery = None
    external_portal_admin = None
    if os.environ.get("OPENBAO_CREDENTIAL_QA_PREPARE") == "true":
        if os.environ.get("OPENBAO_CREDENTIAL_ADMIN_ENABLED") == "true" or os.environ.get("OPENBAO_BACKUP_SCHEDULE_ENABLED") == "true":
            print("CREDENTIAL_QA_CHANNEL=DISABLED_CONFLICT", flush=True)
        else:
            from qa_channel import prepare
            from n8n_tls_probe import probe
            qa_channel = prepare(ROOT / "credential-qa", True, os.environ.get("OPENBAO_CREDENTIAL_QA_PEER_CERT", ""), os.environ.get("OPENBAO_CREDENTIAL_QA_PEER_SHA", ""))
            try:
                result = probe("https://a0d7b954-n8n:80")
                print("CREDENTIAL_QA_N8N_TLS=" + json.dumps(result, sort_keys=True), flush=True)
            except Exception:
                print("CREDENTIAL_QA_N8N_TLS=PROBE_FAILED", flush=True)
    if os.environ.get("OPENBAO_BACKUP_SCHEDULE_ENABLED") == "true":
        from backup_scheduler import open_private
        scheduler_config = ROOT / "backup-schedule.json"
        with open_private(scheduler_config):
            pass
        scheduler = subprocess.Popen(
            ["python3", str(Path(__file__).with_name("backup_scheduler.py")), str(scheduler_config)],
            stdout=None, stderr=subprocess.DEVNULL,
        )
    try:
        if os.environ.get("OPENBAO_OWNER_SETUP_ENABLED") == "true":
            require(os.environ.get("OPENBAO_BACKUP_SCHEDULE_ENABLED") != "true" and os.environ.get("OPENBAO_CREDENTIAL_QA_PREPARE") != "true","OWNER_SETUP_CONFLICT")
            if os.environ.get("OPENBAO_EXTERNAL_ADMIN_PREPARE") == "true":
                from threading import Thread
                from bao_maintenance import ManagedBao
                from owner_panel import runtime_panel
                client = Client(8200, cert)
                candidate = ManagedBao(cfg, client, lambda configuration: start(configuration, client))
                try:
                    owner_server = runtime_panel(candidate.window)
                except Exception:
                    print("EXTERNAL_ADMIN_PREPARE=UNAVAILABLE", flush=True)
                else:
                    managed = candidate
                    owner_thread = Thread(target=owner_server.serve_forever, daemon=True)
                    owner_thread.start()
            if owner_server is None:
                owner_panel = subprocess.Popen(["python3",str(Path(__file__).with_name("owner_panel.py"))],stderr=subprocess.DEVNULL)
        if os.environ.get("OPENBAO_CREDENTIAL_ADMIN_ENABLED") == "true":
            administrative = subprocess.Popen(
                ["python3", str(Path(__file__).with_name("admin_runtime.py")), str(ROOT / "credential-admin")],
                stdout=None, stderr=subprocess.DEVNULL,
            )
        if os.path.lexists(ROOT / "external-delivery" / "delivery.json"):
            external_delivery = subprocess.Popen(
                ["python3", str(Path(__file__).with_name("external_runtime.py"))],
                stdout=None, stderr=subprocess.DEVNULL,
            )
        if administrative is None and os.path.lexists(ROOT / "external-portal-admin" / "admin.json"):
            external_portal_admin = subprocess.Popen(
                ["python3", str(Path(__file__).with_name("external_runtime.py")), "portal-admin"],
                stdout=None, stderr=subprocess.DEVNULL,
            )
        raise SystemExit(supervise(["/usr/bin/bao","server","-config",str(cfg)],ROOT,
                                   required_child=tuple(p for p in (administrative,owner_panel) if p is not None),
                                   managed=managed))
    finally:
        if owner_server is not None:
            owner_server.shutdown()
            owner_server.server_close()
            owner_thread.join(timeout=5)
        if external_delivery is not None:
            stop(external_delivery)
        if external_portal_admin is not None:
            stop(external_portal_admin)
        if qa_channel is not None:
            stop(qa_channel)
        if administrative is not None:
            stop(administrative)
        if scheduler is not None:
            stop(scheduler)
        if owner_panel is not None:
            stop(owner_panel)

if __name__=="__main__":
    # Tests import runtime helpers; share the Failure class with the entry point.
    sys.modules["runtime"] = sys.modules[__name__]
    try:
        main()
    except Failure as e:
        stage = re.sub(r"(?<![a-f0-9])[a-f0-9]{32}(?![a-f0-9])", "LEASE", str(e))
        print("OPENBAO_QA RESULT=FAIL stage="+(stage if re.fullmatch(r"[A-Za-z0-9_]{1,200}",stage) else "UNCLASSIFIED"),flush=True)
        raise SystemExit(1)
    except SystemExit:
        raise
    except BaseException as e:
        # Never print exception messages, request bodies, environment or tracebacks.
        print("OPENBAO_QA RESULT=FAIL class="+type(e).__name__,flush=True)
        raise SystemExit(1)
