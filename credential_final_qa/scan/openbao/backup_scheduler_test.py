import contextlib
import io
import tempfile
from pathlib import Path
from unittest.mock import patch

import backup_scheduler


class Clock:
    def __init__(self):
        self.waits = 0

    def wait(self, interval):
        assert interval == 60
        self.waits += 1
        return self.waits == 3


with tempfile.TemporaryDirectory() as temp:
    config = Path(temp) / "backup-schedule.json"
    config.write_text("{}")
    config.chmod(0o644)
    try:
        backup_scheduler.open_private(config)
    except ValueError:
        pass
    else:
        raise AssertionError("public configuration accepted")
    config.chmod(0o600)
    with backup_scheduler.open_private(config) as stream:
        assert stream.read() == "{}"
    output = io.StringIO()
    with contextlib.redirect_stdout(output), patch.object(
        backup_scheduler, "attempt", side_effect=[OSError("synthetic"), None]
    ) as attempt:
        backup_scheduler.schedule(config, 60, Clock())
    assert attempt.call_count == 2
    assert output.getvalue().splitlines() == ["OPENBAO_BACKUP_SCHEDULE=FAIL", "OPENBAO_BACKUP_SCHEDULE=PASS"]
print("OPENBAO_BACKUP_SCHEDULER=PASS")

# The notification wire payload contains no filesystem or token data.
import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from runtime import tls

with tempfile.TemporaryDirectory() as temp:
    certificate = Path(temp) / "tls"
    tls(certificate)
    events = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            events.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/not-followed")
            else:
                self.send_response(204)
            self.end_headers()

        def log_message(self, *_):
            pass

    with HTTPServer(("127.0.0.1", 0), Receiver) as receiver:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate / "cert.pem", certificate / "key.pem")
        receiver.socket = context.wrap_socket(receiver.socket, server_side=True)
        worker = threading.Thread(target=receiver.serve_forever)
        worker.start()
        try:
            config = {"alert_origin": f"https://localhost:{receiver.server_port}/status",
                      "alert_ca": str(certificate / "cert.pem")}
            backup_scheduler.notify(config, "PASS")
            backup_scheduler.notify(config, "FAIL")
            config["alert_origin"] = config["alert_origin"].replace("localhost", "127.0.0.2")
            with contextlib.redirect_stdout(io.StringIO()) as rejected:
                backup_scheduler.notify(config, "FAIL")
            assert rejected.getvalue().strip() == "OPENBAO_BACKUP_ALERT=FAIL"
            config["alert_origin"] = f"https://localhost:{receiver.server_port}/redirect"
            with contextlib.redirect_stdout(io.StringIO()) as rejected:
                backup_scheduler.notify(config, "FAIL")
            assert rejected.getvalue().strip() == "OPENBAO_BACKUP_ALERT=FAIL"
        finally:
            receiver.shutdown()
            worker.join()
    assert events == [{"event": "openbao-backup", "status": status} for status in ("PASS", "FAIL", "FAIL")]
print("OPENBAO_BACKUP_ALERT_TLS=PASS")

# Configured interval is bounded; default remains daily and CLI override remains explicit.
import sys
for value, override, expected in ((None, None, 86400), (60, None, 60), (120, 180, 180), (59, None, None), (True, None, None), (86401, None, None)):
    with tempfile.TemporaryDirectory() as temp:
        config = Path(temp) / "backup-schedule.json"
        config.write_text(json.dumps({} if value is None else {"interval_seconds": value}))
        config.chmod(0o600)
        argv = ["backup_scheduler.py", str(config)] + (["--interval", str(override)] if override is not None else [])
        with patch.object(sys, "argv", argv), patch.object(backup_scheduler, "schedule") as run, patch.object(backup_scheduler.signal, "signal"):
            if expected is None:
                try:
                    backup_scheduler.main()
                except ValueError:
                    pass
                else:
                    raise AssertionError("invalid configured interval accepted")
                run.assert_not_called()
            else:
                backup_scheduler.main()
                assert run.call_args.args[:2] == (config, expected)
print("OPENBAO_BACKUP_INTERVAL=PASS")
