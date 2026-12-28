"""Owns the upstream MCP server process and its profile, restricted or administrative."""
import contextlib
import os
import signal
import subprocess
import threading

from universal_http import PORT, launch_http


def busy_connections(port=PORT, tables=("/proc/net/tcp", "/proc/net/tcp6")):
    """How many callers are connected to the server now. Each call keeps its connection
    open until the answer, so none means no command is running through it. The server
    listens on both families where IPv6 exists, and then every caller is in tcp6."""
    listening, callers = 0, 0
    for table in tables:
        try:
            with open(table, encoding="ascii") as stream:
                rows = [line.split() for line in stream.readlines()[1:]]
        except FileNotFoundError:
            continue
        mine = [r[3] for r in rows if r[1].endswith(":%04X" % port)]
        listening += mine.count("0A")
        callers += mine.count("01")
    # Without seeing the server itself, "nobody connected" would mean nothing.
    if not listening:
        raise OSError("server not visible in the connection tables")
    return callers


class Listener:
    def __init__(self, host, token, launch=launch_http, busy=busy_connections):
        self.host, self.token, self.launch, self.busy = host, token, launch, busy
        self.lock = threading.RLock()
        self.admin, self.process, self.closed = False, None, False

    def start(self):
        with self.lock:
            self._start(False)

    def _start(self, admin):
        self.process = self.launch(self.host, self.token, admin)
        self.admin = admin

    def set(self, admin):
        with self.lock:
            if self.closed or admin == self.admin:
                return
            self._stop()
            self._start(admin)

    def restart(self):
        with self.lock:
            if not self.closed:
                self._stop()
                self._start(self.admin)

    def failed(self):
        """Exit code when the server ended by itself, else None."""
        with self.lock:
            code = None if self.closed or self.process is None else self.process.poll()
            return None if code is None else int(code or 1)

    @contextlib.contextmanager
    def quiet(self):
        """Yields True with the server paused and no command in flight. A call that
        arrives meanwhile waits in the queue for the second or two this takes."""
        with self.lock:
            if self.busy():
                yield False
                return
            self._signal(signal.SIGSTOP)
            try:
                yield not self.busy()
            finally:
                self._signal(signal.SIGCONT)

    def close(self):
        with self.lock:
            self.closed = True
            self._stop()

    def _signal(self, number):
        try:
            os.killpg(self.process.pid, number)
        except ProcessLookupError:
            pass

    def _stop(self):
        if self.process is None or self.process.poll() is not None:
            return
        for number, wait in ((signal.SIGTERM, 3), (signal.SIGKILL, 3)):
            self._signal(number)
            try:
                self.process.wait(timeout=wait)
                return
            except subprocess.TimeoutExpired:
                pass
