"""Exercise credential operations with a real n8n OCI rootfs and a disposable TLS probe."""

import http.cookiejar
import json
import os
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from n8n_lifecycle import SecureN8n
from provision import digest, kanban_grant
from runtime import tls

root = Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory(prefix="n8n-credential-fixture-") as work:
    workspace = Path(work)
    tls(workspace / "tls")
    cert = workspace / "tls" / "cert.pem"
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/home/node", "N8N_USER_FOLDER": "/home/node",
           "N8N_HOST": "localhost", "N8N_PORT": "15678", "N8N_LISTEN_ADDRESS": "127.0.0.1",
           "N8N_PROTOCOL": "https", "N8N_SSL_CERT": "/home/node/tls/cert.pem", "N8N_SSL_KEY": "/home/node/tls/key.pem",
           "N8N_DIAGNOSTICS_ENABLED": "false", "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
           "N8N_TEMPLATES_ENABLED": "false", "N8N_PERSONALIZATION_ENABLED": "false", "N8N_RUNNERS_ENABLED": "false",
           "N8N_LOG_LEVEL": "warn", "N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS": "true",
           "NODE_EXTRA_CA_CERTS": "/home/node/tls/cert.pem", "N8N_LICENSE_AUTO_RENEW_ENABLED": "false", "N8N_MCP_REGISTRY_ENABLED": "false", "N8N_SSRF_ALLOWED_IP_RANGES": "127.0.0.1/32"}
    command = ["bwrap", "--die-with-parent", "--unshare-user", "--uid", "0", "--gid", "0", "--ro-bind", str(root), "/",
               "--dev", "/dev", "--proc", "/proc", "--bind", work, "/home/node",
               "--tmpfs", "/tmp", "--chdir", "/home/node", "--clearenv"]
    for key, value in env.items():
        command += ["--setenv", key, value]
    command += ["/usr/local/bin/n8n"]
    ctx = ssl.create_default_context(cafile=cert)
    browser = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx),
                                         urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def req(path, body=None):
        request = urllib.request.Request("https://localhost:15678" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", "Origin": "https://localhost:15678"})
        with browser.open(request, timeout=5) as response:
            if path != "/healthz": print("N8N_FIXTURE_ROUTE", path, response.status, response.headers.get_content_type(), flush=True)
            return json.load(response)

    with (workspace / "service.log").open("wb") as local_log:
        service = subprocess.Popen(command + ["start"], stdout=local_log, stderr=subprocess.STDOUT)
        try:
            for attempt in range(80):
                assert service.poll() is None, "N8N_PROCESS_EXIT"
                try:
                    req("/healthz/readiness")
                    break
                except (OSError, ValueError):
                    time.sleep(.25)
            else:
                raise RuntimeError("N8N_HEALTH_TIMEOUT")
            req("/rest/owner/setup", {"email":"owner@example.invalid","firstName":"Local","lastName":"Fixture",
                                     "password": secrets.token_urlsafe(24) + "Z9a"})
            key = req("/rest/api-keys", {"label":"disposable","scopes":["credential:create","credential:read","credential:delete"],
                                        "expiresAt":int(time.time()) + 3600})["data"]["rawApiKey"]
            client = SecureN8n("https://localhost:15678", key, ca=cert)
            client.preflight()
            bearer = secrets.token_hex(32)
            lease = secrets.token_hex(16)
            meta = {"lease_id":lease, "service":"portal-kanban-mcp","consumer":"n8n","audience":"portal-governanca","token_hash":digest(bearer),
                    "expires_at":int(time.time()*1000)+180000}
            receipt = client.provision(meta, bearer)
            assert client.get(receipt["credential_id"])
            print("N8N_2_47_3_REAL_CREATE_AND_GET=PASS", flush=True)
            workflow_key = req("/rest/api-keys", {"label":"fixture workflows",
                "scopes":["workflow:create","workflow:activate","workflow:deactivate"],
                "expiresAt":int(time.time())+3600})["data"]["rawApiKey"]

            def automation(path, body=None, *, method="POST", authenticated=True):
                headers = {"Content-Type":"application/json"}
                if authenticated:
                    headers["X-N8N-API-KEY"] = workflow_key
                request = urllib.request.Request("https://localhost:15678"+path,
                    data=json.dumps(body).encode() if body is not None else None, method=method, headers=headers)
                with browser.open(request, timeout=15) as response:
                    value = response.read()
                    return json.loads(value) if value else None

            observations = []
            grants_file = workspace / "kanban-grants.json"
            scope = {"actor": "disposable-proof", "projectId": "disposable", "repository": "mmcromero/disposable-test-only",
                     "repositoryId": "DISPOSABLE", "operations": ["discover"]}
            allowed = {}

            def grant(value):
                entry = kanban_grant(value, scope)["grants"][0]
                allowed[value["token_hash"]] = entry

            def update_grants():
                temporary = grants_file.with_suffix(".tmp")
                temporary.write_text(json.dumps({"version": 1, "grants": list(allowed.values())}))
                temporary.chmod(0o600)
                temporary.replace(grants_file)

            grant(meta)
            update_grants()
            shutil.copyfile(cert, workspace / "tls" / "mcp-server.pem")
            shutil.copyfile(cert.with_name("key.pem"), workspace / "tls" / "mcp-server-key.pem")
            for name in ("mcp-server.pem", "mcp-server-key.pem"):
                (workspace / "tls" / name).chmod(0o600)
            portal_env = {"PATH": os.environ["PATH"], "NODE_ENV": "production", "PORT": "0",
                          "PORTAL_HOST": "127.0.0.1", "GITHUB_TOKEN": "synthetic-unused-fixture",
                          "PORTAL_BASIC_USER": "fixture", "PORTAL_BASIC_PASSWORD": secrets.token_urlsafe(24),
                          "PORTAL_KANBAN_MCP_ENABLED": "true", "PORTAL_KANBAN_MCP_TLS_ENABLED": "true",
                          "PORTAL_KANBAN_MCP_GRANTS_PATH": str(grants_file),
                          "PORTAL_KANBAN_MCP_JOURNAL_DIR": str(workspace / "kanban"),
                          "PORTAL_CREDENTIAL_ADMIN_DIRECTORY": str(workspace / "tls")}
            repository = Path(__file__).resolve().parents[1]
            portal = subprocess.Popen(["node", "server/index.mjs"], cwd=repository, env=portal_env,
                                      stdout=local_log, stderr=subprocess.STDOUT)

            def install_probe(workflow_id, credential):
                workflow = {
                    "name": "Disposable credential probe",
                    "nodes": [
                        {"parameters": {"httpMethod": "POST", "path": workflow_id,
                                        "responseMode": "lastNode"},
                         "id": "trigger", "name": "Trigger", "webhookId": workflow_id,
                         "type": "n8n-nodes-base.webhook", "typeVersion": 2, "position": [0, 0]},
                        {"parameters": {"url": "https://127.0.0.1:8444/internal/kanban-mcp",
                                        "method": "POST", "sendBody": True, "specifyBody": "json",
                                        "jsonBody": json.dumps({"jsonrpc":"2.0","id":1,"method":"initialize",
                                                                "params":{"protocolVersion":"2025-11-25"}}),
                                        "authentication": "genericCredentialType",
                                        "genericAuthType": "httpHeaderAuth",
                                        "options": {"response": {"response": {"neverError": True, "fullResponse": True}}}},
                         "id": "probe", "name": "Probe", "type": "n8n-nodes-base.httpRequest",
                         "typeVersion": 4.2, "position": [200, 0],
                         "credentials": {"httpHeaderAuth": {"id": credential["credential_id"],
                                                            "name": credential["name"]}}},
                    ],
                    "connections": {"Trigger": {"main": [[{"node":"Probe","type":"main","index":0}]]}},
                    "settings": {},
                }
                created = automation("/api/v1/workflows", workflow)
                published = automation("/api/v1/workflows/" + created["id"] + "/publish", {})
                print("N8N_FIXTURE_WORKFLOW_PUBLISHED=" + str(bool(published.get("activeVersionId"))), flush=True)
                time.sleep(1)
                return created["id"]

            def probe(workflow_id, bearer, status):
                response = automation("/webhook/" + workflow_id, {}, authenticated=False)
                assert response["statusCode"] == status
                if status == 200:
                    assert response["body"]["result"]["serverInfo"]["name"] == "portal-kanban"
                    session = response["headers"]["mcp-session-id"]
                    validation = urllib.request.Request(
                        "https://localhost:8444/internal/kanban-mcp",
                        data=b'{"jsonrpc":"2.0","method":"notifications/initialized"}',
                        headers={"Authorization": "Bearer " + bearer, "Content-Type": "application/json",
                                 "Mcp-Session-Id": session, "Mcp-Protocol-Version": "2025-11-25"},
                    )
                    # A session initialized by another bearer rejects this request.
                    with browser.open(validation, timeout=5) as confirmed:
                        assert confirmed.status == 202
                observations.append((digest(bearer), status))

            try:
                for _ in range(40):
                    assert portal.poll() is None
                    try:
                        urllib.request.urlopen("https://localhost:8444/healthz", context=ctx, timeout=1)
                    except urllib.error.HTTPError as response:
                        if response.code == 404:
                            break
                    except OSError:
                        time.sleep(.1)
                else:
                    raise RuntimeError("PORTAL_MCP_TLS_STARTUP")
                original_workflow = secrets.token_hex(8)
                original_id = install_probe(original_workflow, receipt)
                probe(original_workflow, bearer, 200)
                replacement = secrets.token_hex(32)
                renewed = {**meta, "lease_id": secrets.token_hex(16), "token_hash": digest(replacement),
                           "expires_at": int(time.time()*1000) + 180000}
                class LostResponse(SecureN8n):
                    def _request(self, path, method="GET", data=None, idempotency=None):
                        result = super()._request(path, method, data, idempotency)
                        if path == "credentials" and method == "POST":
                            raise TimeoutError("synthetic response loss after real write")
                        return result

                interrupted = LostResponse("https://localhost:15678", key, ca=cert)
                try:
                    interrupted.provision(renewed, replacement)
                except TimeoutError:
                    pass
                else:
                    raise AssertionError("loss fixture unexpectedly returned receipt")
                inferred = client.identity(renewed)
                probe_reference = {"credential_id": inferred["id"], "name": inferred["name"]}
                replacement_workflow = secrets.token_hex(8)
                replacement_id = install_probe(replacement_workflow, probe_reference)
                grant(renewed)
                update_grants()
                probe(replacement_workflow, replacement, 200)
                new_receipt = client.reconcile(
                    renewed, lambda value, _id: observations[-1] == (value["token_hash"], 200))
                assert new_receipt["credential_id"] == inferred["id"]
                allowed.pop(meta["token_hash"])
                update_grants()
                probe(original_workflow, bearer, 401)
                client.revoke(meta, receipt, True)
                assert client.get(receipt["credential_id"]) is None
                allowed.pop(renewed["token_hash"])
                update_grants()
                probe(replacement_workflow, replacement, 401)
                client.revoke(renewed, new_receipt, True)
                assert client.get(new_receipt["credential_id"]) is None
                for workflow_id in (original_id, replacement_id):
                    automation("/api/v1/workflows/"+workflow_id+"/unpublish", {})
            finally:
                portal.terminate()
                portal.wait(timeout=10)
            print("N8N_2_47_3_EXECUTED_TLS_PROOF_ROTATION_REVOCATION=PASS", flush=True)
        except urllib.error.HTTPError as failure:
            print("N8N_FIXTURE_HTTP_STATUS=" + str(failure.code), flush=True)
            raise SystemExit(1) from None
        except Exception as failure:
            print("N8N_FIXTURE_EXCEPTION=" + type(failure).__name__, flush=True)
            raise SystemExit(1) from None
        finally:
            if service.poll() is None:
                service.terminate()
                try:
                    service.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    service.kill()
                    service.wait()
