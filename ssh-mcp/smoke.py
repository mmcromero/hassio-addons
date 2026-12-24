"""Offline qualification of both upstream MCP profiles."""
import json
import re
import subprocess
import tempfile
from pathlib import Path

from ssh_start import (
    ADMIN_COMMAND_ALLOWLIST,
    ADMIN_DISABLED,
    ADMIN_TOOLS,
    COMMAND_ALLOWLIST,
    RESTRICTED_DISABLED,
    TOOLS,
    arguments,
    selected_profile,
)


def assert_profile(profile, expected_tools, expected_disabled):
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        (directory / "known_hosts").touch()
        (directory / "config").touch()
        env = {"HOME": temp, "USER": "qualification",
               "PATH": "/usr/local/bin:/usr/bin:/bin"}
        command = arguments("192.0.2.1/32", directory, profile)
        disabled = command[command.index("--disable-tools") + 1].split(",")
        assert set(disabled) == set(expected_disabled), "Unexpected disabled tools: " + repr(disabled)
        proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
        )
        sequence = 0

        def request(method, params, notification=False):
            nonlocal sequence
            message = {"jsonrpc": "2.0", "method": method, "params": params}
            if not notification:
                sequence += 1
                message["id"] = sequence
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
                if response.get("id") != sequence or "error" in response:
                    raise RuntimeError("Unexpected qualification response: " + method + ": " + repr(response))
                return response["result"]

        try:
            init = request(
                "initialize",
                {"protocolVersion": "2025-06-18", "capabilities": {},
                 "clientInfo": {"name": "ha-qualification", "version": "1.0"}},
            )
            assert init["serverInfo"]["name"] == "ssh-mcp", "Wrong server identity"
            request("notifications/initialized", {}, True)
            listed = {tool["name"] for tool in request("tools/list", {})["tools"]}
            assert listed == expected_tools, "Unexpected " + profile + " tool exposure: " + repr(listed)
            result = request("tools/call", {"name": "ssh_list_sessions", "arguments": {}})
            assert not result.get("isError"), "Read-only session listing failed"
            denial = request(
                "tools/call",
                {"name": "ssh_connect", "arguments": {"host": "192.0.2.2", "user": "qualification"}},
            )
            assert denial.get("isError") and "allowlist" in json.dumps(denial).lower(), "Host restriction failed"
            print("QUALIFICATION PASS: " + profile + " profile tool list and host restriction", flush=True)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


assert selected_profile([]) == "restricted"
assert selected_profile(["--profile=admin"]) == "admin"
for invalid in (["admin"], ["--profile=other"], ["--profile=admin", "--extra"]):
    try:
        selected_profile(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid profile accepted: " + repr(invalid))

assert COMMAND_ALLOWLIST == "hostname|id|uname -m|publisher-inspect|publisher-upgrade"
assert re.fullmatch(COMMAND_ALLOWLIST, "publisher-inspect")
assert re.fullmatch(COMMAND_ALLOWLIST, "publisher-upgrade")
assert not re.fullmatch(COMMAND_ALLOWLIST, "publisher-upgrade; id")
assert not re.fullmatch(COMMAND_ALLOWLIST, "publisher-upgrade --help")
assert ADMIN_COMMAND_ALLOWLIST == "(?s).*"
assert re.fullmatch(ADMIN_COMMAND_ALLOWLIST, "sudo -n /bin/bash -lc 'id'")
assert set(ADMIN_TOOLS).isdisjoint(set(ADMIN_DISABLED))
assert set(TOOLS).isdisjoint(set(RESTRICTED_DISABLED))

assert_profile("restricted", TOOLS, RESTRICTED_DISABLED)
assert_profile("admin", ADMIN_TOOLS, ADMIN_DISABLED)
