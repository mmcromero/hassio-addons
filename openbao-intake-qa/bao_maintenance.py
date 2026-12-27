"""Bounded restart of the existing loopback listener. No persistent config is changed."""

import re
import signal
import threading
from contextlib import contextmanager
from pathlib import Path

from owner_recovery import keyring, read, save
from provision import check
from runtime import wait_unsealed, stop, unseal

_OPTION = b"  disable_unauthed_generate_root_endpoints = false\n"


class ManagedBao:
    def __init__(self, config, client, launcher, *, window_seconds=45):
        self.config = Path(config)
        self.client = client
        self.launcher = launcher
        self.window_seconds = window_seconds
        self.scope = threading.Lock()
        self.state = threading.RLock()
        self.stopping = threading.Event()
        self.process = None
        self.transition = False

    def snapshot(self):
        with self.state:
            return self.process, self.transition

    def _activate(self, config):
        check(not self.stopping.is_set())
        process = self.launcher(config)
        with self.state:
            if self.stopping.is_set():
                stop(process)
                raise RuntimeError("BAO_MAINTENANCE_INTERRUPTED")
            self.process = process
        return process

    def start(self):
        return self._activate(self.config)

    def halt(self, reason=signal.SIGTERM):
        self.stopping.set()
        process, _ = self.snapshot()
        if process is not None and process.poll() is None:
            try:
                process.send_signal(reason)
            except ProcessLookupError:
                pass

    def close(self):
        self.halt()
        with self.scope:
            process, _ = self.snapshot()
            stop(process)

    @contextmanager
    def window(self, share):
        check(self.scope.acquire(blocking=False))
        try:
            original = read(self.config)
            marker = b'listener "tcp" {\n'
            check(original.count(marker) == 1 and _OPTION not in original
                  and b"disable_unauthed_generate_root_endpoints" not in original
                  and len(re.findall(rb'(?m)^  address = "127\.0\.0\.1:[0-9]+"$', original)) == 1)
            current, _ = self.snapshot()
            check(current is not None and current.poll() is None and not self.stopping.is_set())
            with keyring() as temporary:
                config = temporary / "bao-window.hcl"
                save(config, original.replace(marker, marker + _OPTION, 1))
                with self.state:
                    self.transition = True
                special = None
                watchdog = None
                def ready():
                    if b'seal "static" {' in original:
                        wait_unsealed(self.client)
                    else:
                        unseal(self.client, [share])
                try:
                    stop(current)
                    special = self._activate(config)
                    def expire():
                        if special.poll() is None:
                            try:
                                special.kill()
                            except ProcessLookupError:
                                pass
                    watchdog = threading.Timer(self.window_seconds, expire)
                    watchdog.daemon = True
                    watchdog.start()
                    ready()
                    yield
                    check(special.poll() is None)
                finally:
                    if watchdog is not None:
                        watchdog.cancel()
                        watchdog.join()
                    stop(special)
                    try:
                        if not self.stopping.is_set():
                            check(read(self.config) == original)
                            self._activate(self.config)
                            ready()
                    finally:
                        with self.state:
                            self.transition = False
        finally:
            self.scope.release()
