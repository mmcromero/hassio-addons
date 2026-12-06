"""Offline qualification of the real upstream MCP binary."""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from ssh_start import arguments, TOOLS, COMMAND_ALLOWLIST

EXPECTED_COMMAND_ALLOWLIST = "hostname|id|uname -m|publisher-inspect|publisher-upgrade"
assert COMMAND_ALLOWLIST == EXPECTED_COMMAND_ALLOWLIST, "Unexpected command allowlist"
_PATTERN = re.compile("^(?:" + COMMAND_ALLOWLIST + ")$")
assert _PATTERN.fullmatch("publisher-inspect"), "Fixed diagnostic command missing"
assert _PATTERN.fullmatch("publisher-upgrade"), "Fixed publisher upgrade command missing"
assert not _PATTERN.fullmatch("publisher-upgrade; id"), "Publisher upgrade command chaining must be denied"
assert not _PATTERN.fullmatch("publisher-upgrade --help"), "Publisher upgrade arguments must be denied"
assert not _PATTERN.fullmatch("publisher-inspect; id"), "Command chaining must be denied"
assert not _PATTERN.fullmatch("publisher-inspect --help"), "Command arguments must be denied"

with tempfile.TemporaryDirectory() as temp:
    directory = Path(temp)
    (directory / "known_hosts").touch()
    (directory / "config").touch()
    env = {"HOME": temp, "USER": "qualification", "PATH": "/usr/local/bin:/usr/bin:/bin"}
    command = arguments("192.0.2.1/32", directory)
    assert command[command.index("--command-allowlist") + 1] == EXPECTED_COMMAND_ALLOWLIST
    proc = subprocess.Popen(command,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, env=env)
    seq = 0
    def request(method, params, notification=False):
        global seq
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notification:
            seq += 1
            msg["id"] = seq
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        if notification:
            return None
        # The caller enforces a 60-second process timeout. Read through
        # protocol notifications until the corresponding response arrives.
        while True:
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("MCP stream closed: " + method)
            response = json.loads(line)
            if "method" in response and "id" not in response:
                continue
            if response.get("id") != seq or "error" in response:
                raise RuntimeError("Unexpected qualification response: " + method + ": " + repr(response))
            return response["result"]
    try:
        init = request("initialize", {"protocolVersion":"2025-06-18","capabilities":{},
                                      "clientInfo":{"name":"ha-qualification","version":"1.0"}})
        assert init["serverInfo"]["name"] == "ssh-mcp", "Wrong server identity"
        request("notifications/initialized", {}, True)
        listed = {x["name"] for x in request("tools/list", {})["tools"]}
        assert listed == TOOLS, "Unexpected tool exposure: " + repr(listed)
        result = request("tools/call", {"name":"ssh_list_sessions","arguments":{}})
        assert not result.get("isError"), "Read-only session listing failed"
        denial = request("tools/call", {"name":"ssh_connect","arguments":{"host":"192.0.2.2","user":"qualification"}})
        assert denial.get("isError") and "allowlist" in json.dumps(denial).lower(), "Host restriction failed"
        print("QUALIFICATION PASS: initialize, exact tool list, list_sessions, forbidden host rejected", flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
