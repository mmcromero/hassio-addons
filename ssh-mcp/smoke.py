"""Offline qualification of the real upstream MCP binary."""
import json
import os
import selectors
import subprocess
import tempfile
from pathlib import Path
from ssh_start import arguments, TOOLS

with tempfile.TemporaryDirectory() as temp:
    directory = Path(temp)
    (directory / "known_hosts").touch()
    (directory / "config").touch()
    env = {"HOME": temp, "USER": "qualification", "PATH": "/usr/local/bin:/usr/bin:/bin"}
    proc = subprocess.Popen(arguments("192.0.2.1/32", directory),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, env=env)
    selector = selectors.DefaultSelector()
    selector.register(proc.stdout, selectors.EVENT_READ)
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
        if not selector.select(timeout=10):
            raise RuntimeError("MCP response timeout: " + method)
        response = json.loads(proc.stdout.readline())
        if response.get("id") != seq or "error" in response:
            raise RuntimeError("Unexpected MCP response: " + method)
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
        selector.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
