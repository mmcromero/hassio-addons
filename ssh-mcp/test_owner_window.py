"""The owner's window: what was chosen stays in force; failures never flip the switch."""
import contextlib
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import panel
from admin_access import AdminAccessError
from listener import Listener, busy_connections
from owner_window import CHOICES, ForjaLease, OwnerWindow

NOW = 1_800_000_000


class Forja:
    """Same contract as the root helper: one lease, bound to the boot, ended by its clock."""
    def __init__(self, test):
        self.t, self.lease, self.down, self.calls, self.n = test, None, False, [], 0

    def __call__(self, argv, **_):
        command = argv[-1].removeprefix("ssh-mcp-admin-")
        self.calls.append(command)
        if self.down:
            raise subprocess.TimeoutExpired("ssh", 15)
        if self.lease and self.lease["expires_at"] <= self.t.now:
            self.lease = None
        if command == "disable":
            self.lease = None
        elif command.startswith("enable-") and not self.lease:
            self.n += 1
            minutes = int(command[7:])
            self.lease = {"status": "active", "lease_id": "%032x" % self.n,
                          "expires_at": self.t.now + minutes * 60, "duration_minutes": minutes}
        return Mock(returncode=0, stdout="SSH_MCP_ADMIN_LEASE=" + json.dumps(self.lease or {"status": "inactive"}))


class FakeListener:
    def __init__(self):
        self.admin, self.busy, self.restarts, self.closed = False, False, 0, False

    def set(self, admin):
        self.admin = admin

    def restart(self):
        self.restarts += 1

    def close(self):
        self.closed = True

    @contextlib.contextmanager
    def quiet(self):
        yield not self.busy


class OwnerWindowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "owner-window.json"
        self.now, self.forja, self.supervisor_down, self.refuse, self.writes = NOW, Forja(self), False, False, 0
        self.o = {"mode": "universal", "host": "100.91.192.102", "ssh_user": "ssh_mcp", "ssh_port": 22,
                  "admin_access": False, "admin_access_duration": "30", "admin_access_indefinite": False}
        self.patch_time = patch("admin_access.time.time", lambda: self.now)
        self.patch_time.start()
        self.addCleanup(self.patch_time.stop)
        self.boot()
        self.w.tick()

    def boot(self):
        self.listener = FakeListener()
        self.w = OwnerWindow(dict(self.o), ForjaLease("100.91.192.102", Path("/x/config"), self.forja),
                             self.listener, self.path, self.read, self.apply, lambda: self.now, lambda: self.now)

    def read(self):
        if self.supervisor_down:
            raise AdminAccessError("supervisor_self_options_update_failed")
        return dict(self.o)

    def apply(self, before, after):
        if self.refuse or self.supervisor_down:
            raise AdminAccessError("supervisor_self_options_update_failed")
        self.assertEqual(before, self.o)
        self.o = dict(after)
        self.writes += 1

    def on(self, term="indefinido"):
        return self.w.switch_on(term, self.w.view().get("desde", 0))

    def later(self, seconds):
        self.now += seconds
        self.w.tick()

    def test_starts_off_and_never_indefinite_by_default(self):
        self.assertEqual(self.w.view()["estado"], "desligado")
        self.assertFalse(self.listener.admin)
        self.assertIsNone(self.forja.lease)

    def test_indefinite_is_kept_for_days(self):
        v = self.on()
        self.assertEqual((v["estado"], v["ate"], v["pronto"], self.listener.admin), ("ativo", None, True, True))
        for _ in range(3 * 24 * 60):
            self.later(60)
            self.assertIsNotNone(self.forja.lease)
            self.assertTrue(self.w.view()["pronto"])
        self.assertEqual(self.w.view()["desde"], NOW)
        self.assertEqual(self.writes, 1)

    def test_renewal_waits_for_running_commands(self):
        self.on()
        first = self.forja.lease["lease_id"]
        self.listener.busy = True
        self.later(40 * 60)
        self.assertEqual(self.forja.lease["lease_id"], first)
        self.listener.busy = False
        self.later(31)
        self.assertNotEqual(self.forja.lease["lease_id"], first)

    def test_dated_window_ends_on_time_and_not_before(self):
        for term in ("15", "30", "60"):
            v = self.on(term)
            self.assertEqual(v["ate"], self.now + int(term) * 60)
            self.later(int(term) * 60 - 1)
            self.assertEqual((self.w.view()["estado"], self.listener.admin), ("ativo", True))
            self.later(1)
            self.assertEqual((self.w.view()["estado"], self.w.view()["motivo"]), ("desligado", "prazo"))
            self.assertEqual((self.o["admin_access"], self.listener.admin, self.forja.lease), (False, False, None))

    def test_restart_keeps_choice_start_and_end(self):
        for term in CHOICES:
            before = self.on(term)
            for clean in (True, False):
                if clean:
                    self.w.stop()
                    self.assertTrue(self.listener.closed)
                    self.assertIsNone(self.forja.lease)
                self.now += 60
                self.assertTrue(self.o["admin_access"])
                self.boot()
                self.w.tick()
                after = self.w.view()
                self.assertEqual((after["estado"], after["desde"], after["ate"], after["pronto"]),
                                 ("ativo", before["desde"], before["ate"], True), (term, clean))
                self.assertTrue(self.listener.admin)
            self.w.switch_off()

    def test_expired_while_stopped_comes_back_off(self):
        self.on("15")
        self.w.stop()
        self.now += 16 * 60
        self.boot()
        self.w.tick()
        self.assertEqual((self.w.view()["estado"], self.w.view()["motivo"]), ("desligado", "prazo"))
        self.assertEqual((self.o["admin_access"], self.listener.admin, self.forja.lease), (False, False, None))

    def test_forja_restart_reopens_the_same_window(self):
        for term in ("indefinido", "60"):
            v = self.on(term)
            self.forja.lease = None  # Its boot changed.
            self.later(31)
            self.assertIsNotNone(self.forja.lease)
            self.assertEqual((self.w.view()["desde"], self.w.view()["ate"]), (v["desde"], v["ate"]))
            self.assertEqual(self.listener.restarts, 1)
            self.listener.restarts = 0

    def test_one_failure_or_a_long_outage_never_turns_it_off(self):
        self.on()
        self.forja.down = True
        for _ in range(200):
            self.later(60)
        v = self.w.view()
        self.assertEqual((v["estado"], v["pronto"], v["problema"]), ("ativo", False, "forja_sem_resposta"))
        self.assertTrue(self.o["admin_access"])
        self.forja.down = False
        self.later(5)
        self.assertTrue(self.w.view()["pronto"] and self.forja.lease and self.listener.admin)
        self.supervisor_down = True
        self.later(5)
        self.assertEqual((self.w.view()["estado"], self.w.view()["pronto"]), ("ativo", False))
        self.supervisor_down = False
        self.later(5)
        self.assertTrue(self.w.view()["pronto"])

    def test_forja_silent_at_start_stays_restricted_until_it_answers(self):
        self.on()
        self.forja.down = True
        self.boot()
        self.w.tick()
        self.assertEqual((self.w.view()["estado"], self.listener.admin), ("ativo", False))
        self.forja.down = False
        self.later(5)
        self.assertTrue(self.listener.admin)

    def test_supervisor_silent_at_start_goes_on_with_the_open_window(self):
        for term in ("indefinido", "60"):
            v = self.on(term)
            self.w.stop()
            self.supervisor_down = True
            self.boot()
            self.w.tick()
            now = self.w.view()
            self.assertEqual((now["pronto"], now["desde"], now["ate"], self.listener.admin),
                             (True, v["desde"], v["ate"], True), term)
            self.supervisor_down = False
            self.later(5)
            self.assertTrue(self.w.view()["pronto"])
            # Once heard, its silence is a problem again; an owner's change is then obeyed.
            self.supervisor_down = True
            self.later(5)
            self.assertFalse(self.w.view()["pronto"])
            self.supervisor_down = False
            self.w.switch_off()

    def test_supervisor_silent_at_start_never_opens_changes_or_ends_a_window(self):
        def start():
            self.supervisor_down = True
            self.boot()
            self.w.tick()
            self.supervisor_down = False
            return self.w.view()["estado"], self.listener.admin
        self.assertEqual(start(), ("desligado", False))
        self.o = {**self.o, "admin_access": True, "admin_access_indefinite": True}
        self.assertEqual(start(), ("desligado", False))  # Off in the file: wait for the answer.
        self.w.tick()
        self.assertTrue(self.listener.admin)
        self.o = {**self.o, "admin_access_indefinite": False}
        self.assertEqual(start(), ("ativo", False))  # Another term was asked.
        self.o = {**self.o, "admin_access": False, "admin_access_indefinite": True}
        self.assertEqual(start(), ("ativo", False))  # Switched off meanwhile.
        self.w.tick()
        self.assertEqual(self.w.view()["estado"], "desligado")
        self.on("15")
        self.now += 16 * 60
        self.assertEqual(start(), ("ativo", False))  # Its time is over.
        self.w.tick()
        self.on()
        self.w._mark("closing", "proprietario")
        self.assertEqual(start(), ("desligando", False))
        self.path.unlink()
        self.assertEqual(start(), ("indisponivel", False))

    def test_supervisor_silent_at_start_still_obeys_the_panel_switch_off(self):
        self.on()
        self.supervisor_down = True
        self.boot()
        self.w.tick()
        self.assertTrue(self.listener.admin)
        with self.assertRaises(AdminAccessError):
            self.w.switch_off()
        self.assertEqual((self.listener.admin, self.forja.lease), (False, None))
        self.later(5)
        self.assertFalse(self.listener.admin)
        self.supervisor_down = False
        self.later(5)
        self.assertEqual((self.w.view()["estado"], self.o["admin_access"]), ("desligado", False))

    def test_switch_off_cuts_at_once_whatever_is_down(self):
        self.on()
        v = self.w.switch_off()
        self.assertEqual((v["estado"], v["motivo"], self.forja.lease, self.listener.admin),
                         ("desligado", "proprietario", None, False))
        self.on()
        self.forja.down = True
        v = self.w.switch_off()
        self.assertEqual((v["estado"], self.listener.admin, self.o["admin_access"]), ("desligado", False, False))
        self.assertTrue(v["problema"])
        self.forja.down = False
        self.later(5)
        self.assertEqual((self.forja.lease, self.w.view()["problema"]), (None, ""))
        self.on()
        self.supervisor_down = True
        with self.assertRaises(AdminAccessError):
            self.w.switch_off()
        self.assertEqual((self.w.view()["estado"], self.listener.admin, self.forja.lease), ("desligando", False, None))
        # Not even a restart in this moment brings it back.
        self.boot()
        self.supervisor_down = False
        self.w.tick()
        self.assertEqual((self.w.view()["estado"], self.o["admin_access"], self.listener.admin), ("desligado", False, False))

    def test_the_app_side_is_cut_before_waiting_for_the_forja(self):
        self.on()
        seen = []
        real = self.w.lease.disable
        self.w.lease.disable = lambda: (seen.append(self.listener.admin), real())[1]
        self.w.switch_off()
        self.assertEqual(seen, [False])

    def test_switch_off_survives_a_full_disk(self):
        self.on()
        with patch("owner_window.write_private", side_effect=OSError):
            with self.assertRaises(OSError):
                self.w.switch_off()
            self.assertEqual((self.w.view()["estado"], self.listener.admin), ("desligando", False))
            self.w.tick()
            self.assertFalse(self.listener.admin)
        self.later(5)
        self.assertEqual((self.w.view()["estado"], self.o["admin_access"]), ("desligado", False))

    def test_native_form_works_without_the_panel(self):
        self.o.update(admin_access=True, admin_access_indefinite=True)
        self.later(5)
        self.assertEqual((self.w.view()["estado"], self.w.view()["ate"], self.listener.admin), ("ativo", None, True))
        self.o.update(admin_access=False)
        self.later(5)
        self.assertEqual((self.w.view()["estado"], self.listener.admin, self.forja.lease), ("desligado", False, None))

    def test_changing_the_term(self):
        self.on()
        self.now += 600
        v = self.on("15")
        self.assertEqual((v["prazo"], v["ate"]), ("15", self.now + 900))
        self.later(900)
        self.assertEqual(self.w.view()["estado"], "desligado")
        v = self.on("15")
        self.refuse = True
        with self.assertRaises(AdminAccessError):
            self.on()
        self.refuse = False
        self.assertEqual(self.w.view()["ate"], v["ate"])
        self.later(10)
        self.assertEqual(self.w.view()["ate"], v["ate"])
        with self.assertRaisesRegex(AdminAccessError, "estado_mudou"):
            self.w.switch_on("60", 0)

    def test_damaged_or_missing_state_comes_back_off_and_says_so(self):
        for reason, damage in (("estado_ausente", self.path.unlink),
                               ("estado_invalido", lambda: self.path.write_text("{")),
                               ("estado_invalido", lambda: self.path.chmod(0o644)),
                               ("estado_invalido", lambda: self.path.write_text(json.dumps({**json.loads(self.path.read_text()), "until": 9})))):
            self.on()
            damage()
            self.boot()
            self.w.tick()
            self.assertEqual((self.w.view()["estado"], self.w.view()["motivo"]), ("desligado", reason))
            self.assertEqual((self.o["admin_access"], self.listener.admin), (False, False))

    def test_changed_target_is_refused(self):
        self.on()
        self.o["host"] = "10.0.0.9"
        self.later(31)
        self.assertEqual(self.w.view()["problema"], "target_changed")
        with self.assertRaisesRegex(AdminAccessError, "target_changed"):
            self.on("60")

    def test_panel_only_for_the_owner(self):
        with patch.object(panel, "SUPERVISOR_IP", "127.0.0.1"), panel.create_panel(self.w, 0) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)

            def call(method, path, headers, body=None):
                c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
                c.request(method, path, None if body is None else json.dumps(body), headers)
                r = c.getresponse()
                text = r.read().decode()
                c.close()
                return r.status, text
            owner = {"X-Remote-User-Id": "a" * 32, "X-Remote-User-Groups": "system-admin"}
            json_type = {"Content-Type": "application/json"}
            turn_on = {"acao": "ligar", "prazo": "indefinido", "visto": 0}
            for headers in ({}, {**owner, "X-Remote-User-Groups": "system-users"}, {**owner, "X-Remote-User-Id": "x"}):
                self.assertEqual(call("GET", "/", headers)[0], 403)
            self.assertEqual(call("POST", "/acao", {**owner, **json_type}, turn_on)[0], 403)
            self.assertFalse(self.o["admin_access"])
            token = {"X-Painel-Token": call("GET", "/", owner)[1].split('name="painel-token" content="')[1][:64]}
            code, body = call("POST", "/acao", {**owner, **json_type, **token}, turn_on)
            self.assertEqual((code, json.loads(body)["ate"], self.o["admin_access_indefinite"]), (200, None, True))
            self.assertEqual(call("POST", "/acao", {**owner, **json_type, **token}, turn_on)[0], 409)
            self.assertEqual(json.loads(call("POST", "/acao", {**owner, **json_type, **token}, {"acao": "desligar"})[1])["estado"], "desligado")
            with patch.object(panel, "SUPERVISOR_IP", "172.30.32.2"):
                self.assertEqual(call("GET", "/", owner)[0], 403)


class ListenerTests(unittest.TestCase):
    def setUp(self):
        self.launched, self.connections = [], 0

        def launch(_host, _token, admin):
            self.launched.append(admin)
            return subprocess.Popen([sys.executable, "-c", "import time;time.sleep(60)"], start_new_session=True)
        self.l = Listener("h", "t", launch, lambda: self.connections)
        self.l.start()
        self.addCleanup(self.l.close)

    def test_profile_changes_only_when_needed(self):
        for admin in (False, True, True, False):
            self.l.set(admin)
        self.assertEqual(self.launched, [False, True, False])
        self.assertIsNone(self.l.failed())
        os.kill(self.l.process.pid, signal.SIGKILL)
        self.l.process.wait()
        self.assertTrue(self.l.failed())

    def test_quiet_pauses_and_always_resumes(self):
        def state():
            return Path("/proc/%d/stat" % self.l.process.pid).read_text().rsplit(")", 1)[1].split()[0]
        with self.assertRaises(ValueError), self.l.quiet() as idle:
            self.assertTrue(idle)
            os.waitid(os.P_PID, self.l.process.pid, os.WSTOPPED | os.WNOWAIT)
            self.assertEqual(state(), "T")
            raise ValueError
        os.waitid(os.P_PID, self.l.process.pid, os.WCONTINUED)
        self.assertNotEqual(state(), "T")
        self.connections = 1
        with self.l.quiet() as idle:
            self.assertFalse(idle)
        counts = iter((0, 1))  # A call arrived just before the pause.
        self.l.busy = lambda: next(counts)
        with self.l.quiet() as idle:
            self.assertFalse(idle)

    def test_closed_never_starts_again(self):
        self.l.close()
        self.l.set(True)
        self.l.restart()
        self.assertEqual(self.launched, [False])

    def test_counts_callers_in_both_families(self):
        with tempfile.TemporaryDirectory() as tmp:
            four, six = Path(tmp) / "tcp", Path(tmp) / "tcp6"
            any6, mapped = "0" * 32, "0000000000000000FFFF0000010011AC"
            other = " 3: 0100007F:9999 0100007F:2257 01 x\n"
            four.write_text("header\n 0: 00000000:2257 00000000:0000 0A x\n 1: 0100007F:2257 0100007F:9999 01 x\n"
                            " 2: 0100007F:2257 0100007F:9998 06 x\n" + other)
            self.assertEqual(busy_connections(8791, (four, six)), 1)
            # As on the Raspberry: one dual-stack socket, callers only in tcp6.
            four.write_text("header\n" + other)
            six.write_text("header\n 0: %s:2257 %s:0000 0A x\n" % (any6, any6))
            self.assertEqual(busy_connections(8791, (four, six)), 0)
            six.write_text(six.read_text() + " 1: %s:2257 %s:9999 01 x\n" % (mapped, mapped))
            self.assertEqual(busy_connections(8791, (four, six)), 1)
            six.write_text("header\n")
            with self.assertRaises(OSError):
                busy_connections(8791, (four, six))

    def test_counts_a_real_caller_of_a_real_server(self):
        for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::")):
            try:
                server = socket.create_server((address, 0), family=family, dualstack_ipv6=family == socket.AF_INET6)
            except (OSError, ValueError):
                continue  # No IPv6 here.
            with server:
                port = server.getsockname()[1]
                self.assertEqual(busy_connections(port), 0)
                with socket.create_connection(("127.0.0.1", port)):
                    self.assertEqual(busy_connections(port), 1)


if __name__ == "__main__":
    unittest.main()
