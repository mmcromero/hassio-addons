"""Check real pinned server native HTTP/auth at image build, no SSH target contacted."""
import http.client
import json
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from ssh_start import arguments, TOOLS

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/"known_hosts").touch()
    (root/"config").touch()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    token = "x"*43
    env = {"HOME":tmp, "PATH":"/usr/local/bin:/usr/bin:/bin", "MCP_SSH_HTTP_TOKEN":token}
    proc = subprocess.Popen([*arguments("192.0.2.1/32",root),
        "--enable-http","--disable-stdio","--http-port",str(port)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("Native HTTP server stopped")
            try:
                with socket.create_connection(("127.0.0.1",port), timeout=.5): break
            except OSError: time.sleep(.1)
        else: raise RuntimeError("Native HTTP server not listening")
        session = None
        protocol = "2025-06-18"
        def request(method, params, auth, idx=None):
            global session, protocol
            msg = {"jsonrpc":"2.0","method":method,"params":params}
            if idx is not None: msg["id"] = idx
            headers = {"Content-Type":"application/json","Accept":"application/json, text/event-stream"}
            if auth: headers["Authorization"] = "Bearer "+auth
            if session:
                headers["Mcp-Session-Id"] = session
                headers["Mcp-Protocol-Version"] = protocol
            con = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                con.request("POST","/mcp",json.dumps(msg),headers)
                resp = con.getresponse()
                if resp.status != 200 or idx is None: return resp.status,None
                session = resp.getheader("Mcp-Session-Id") or session
                if "text/event-stream" in (resp.getheader("Content-Type") or ""):
                    for _ in range(100):
                        line = resp.readline(65536)
                        if not line: break
                        if line.startswith(b"data:"): return resp.status,json.loads(line[5:])
                    raise RuntimeError("No SSE result")
                return resp.status,json.loads(resp.read(1024*1024))
            finally: con.close()
        init = {"protocolVersion":protocol,"capabilities":{},"clientInfo":{"name":"native-smoke","version":"1"}}
        assert request("initialize",init,None,1)[0] == 401
        assert request("initialize",init,"y"*43,1)[0] == 401
        code, result = request("initialize",init,token,1)
        assert code == 200 and result["result"]["serverInfo"]["name"] == "ssh-mcp"
        protocol = result["result"]["protocolVersion"]
        assert request("notifications/initialized",{},token)[0] in (200,202,204)
        code, result = request("tools/list",{},token,2)
        assert code == 200 and {i["name"] for i in result["result"]["tools"]} == TOOLS
        print("NATIVE_HTTP_SMOKE=PASS auth and exact four tools",flush=True)
    finally:
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait()
