"""Offline qualification of both restricted and temporary-admin upstream MCP profiles."""
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from admin_access import (
    AdminAccessError, duration_minutes, enable_command, lease_matches,
    parse_remote_status, pending_state,
)
from ssh_start import (
    ADMIN_DISABLED, ADMIN_TOOLS, COMMAND_ALLOWLIST, RESTRICTED_DISABLED,
    TOOLS, arguments, load_profile,
)

EXPECTED_COMMAND_ALLOWLIST = "hostname|id|uname -m|publisher-inspect|publisher-upgrade"
assert COMMAND_ALLOWLIST == EXPECTED_COMMAND_ALLOWLIST, "Unexpected restricted allowlist"
_pattern = re.compile("^(?:" + COMMAND_ALLOWLIST + ")$")
assert _pattern.fullmatch("publisher-inspect")
assert _pattern.fullmatch("publisher-upgrade")
for forbidden in ("publisher-upgrade; id", "publisher-upgrade --help",
                  "publisher-inspect; id", "publisher-inspect --help"):
    assert not _pattern.fullmatch(forbidden), "Restricted command accepted: " + forbidden
assert enable_command(15) == "ssh-mcp-admin-enable-15"
assert enable_command("30") == "ssh-mcp-admin-enable-30"
try:
    duration_minutes(10)
    raise AssertionError("Invalid lease duration accepted")
except AdminAccessError:
    pass

now = int(time.time())
pending = pending_state(30, now)
remote = {
    "schema": 1, "state": "active", "lease_id": "a" * 32,
    "started_at": now + 1, "expires_at": now + 1801, "duration_minutes": 30,
}
assert lease_matches(pending, remote, now + 2), "Pending lease recovery failed"
active = dict(remote)
active["state"] = "active"
assert lease_matches(active, remote, now + 2), "Active lease resume failed"
assert not lease_matches(active, remote, remote["expires_at"]), "Expired lease accepted"
assert parse_remote_status(json.dumps(remote))["lease_id"] == "a" * 32
assert parse_remote_status('{"schema":1,"state":"inactive"}')["state"] == "inactive"
try:
    parse_remote_status('{"schema":1,"state":"active","lease_id":"bad"}')
    raise AssertionError("Malformed remote status accepted")
except AdminAccessError:
    pass

with tempfile.TemporaryDirectory() as temp:
    directory = Path(temp)
    (directory / "known_hosts").touch()
    (directory / "config").touch()
    profile = directory / "profile.json"
    profile.write_text(json.dumps({"schema":1,"profile":"admin","expires_at":now+60}))
    os.chmod(profile, 0o600)
    assert load_profile(profile, now=now) == "admin"
    assert load_profile(profile, now=now+61) == "restricted"
    profile.write_text("{")
    assert load_profile(profile, now=now) == "restricted"

    restricted = arguments("192.0.2.1/32", directory, "restricted")
    assert restricted[restricted.index("--command-allowlist") + 1] == EXPECTED_COMMAND_ALLOWLIST
    assert restricted[restricted.index("--disable-tools") + 1].split(",") == list(RESTRICTED_DISABLED)
    assert "--enable-terminal" not in restricted

    admin = arguments("192.0.2.1/32", directory, "admin")
    assert "--command-allowlist" not in admin, "Admin profile must rely on remote lease guard"
    assert admin[admin.index("--disable-tools") + 1].split(",") == list(ADMIN_DISABLED)
    assert "--enable-terminal" in admin
    assert admin[admin.index("--max-terminals") + 1] == "1"
    assert "--rate-limit-file-ops" in admin
    assert admin[admin.index("--host-allowlist") + 1] == "192.0.2.1/32"

    env = {"HOME": temp, "USER": "qualification", "PATH": "/usr/local/bin:/usr/bin:/bin"}
    for profile_name, expected_tools in (("restricted", TOOLS), ("admin", ADMIN_TOOLS)):
        command = arguments("192.0.2.1/32", directory, profile_name)
        proc = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, env=env,
        )
        seq = 0

        def request(method, params, notification=False):
            nonlocal_seq[0] += 1
            message = {"jsonrpc": "2.0", "method": method, "params": params}
            if not notification:
                message["id"] = nonlocal_seq[0]
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()
            if notification:
                return None
            while True:
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError("MCP stream closed: " + method)
                response = json.loads(line)
                if "method" in response and "id" not in response:
                    continue
                if response.get("id") != nonlocal_seq[0] or "error" in response:
                    raise RuntimeError("Unexpected qualification response: " + method + ": " + repr(response))
                return response["result"]

        nonlocal_seq = [0]
        try:
            init = request("initialize", {
                "protocolVersion":"2025-06-18", "capabilities":{},
                "clientInfo":{"name":"ha-qualification","version":"1.0"},
            })
            assert init["serverInfo"]["name"] == "ssh-mcp"
            request("notifications/initialized", {}, True)
            listed = {item["name"] for item in request("tools/list", {})["tools"]}
            assert listed == expected_tools, "Unexpected " + profile_name + " tools: " + repr(listed)
            result = request("tools/call", {"name":"ssh_list_sessions","arguments":{}})
            assert not result.get("isError"), "Read-only session listing failed"
            denial = request("tools/call", {
                "name":"ssh_connect",
                "arguments":{"host":"192.0.2.2","user":"qualification"},
            })
            assert denial.get("isError") and "allowlist" in json.dumps(denial).lower(), "Host restriction failed"
            print("QUALIFICATION PASS: " + profile_name + " profile, exact tool set, host restriction", flush=True)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
