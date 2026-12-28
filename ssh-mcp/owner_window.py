"""The owner's administration window for the Forja, kept across restarts.

The add-on's own Supervisor option is the switch; the state file keeps when it was
turned on and when it ends. The Forja itself only knows leases of 15, 30 or 60
minutes, tied to its own boot, and enforces them on every command. A window, dated
or without end, is therefore kept by one lease at a time: created again after a
restart of this add-on or of the Forja and, only without end, renewed.

A failure to reach the Forja or the Supervisor never flips the owner's switch.
"""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from admin_access import (AdminAccessError, LEASE_ID, remote_disable, remote_enable,
                          remote_status, supervisor_apply_options, supervisor_read_options)

INDEFINITE = "indefinido"
CHOICES = ("15", "30", "60", INDEFINITE)
LEASES = (15, 30, 60)
RENEW_BELOW = 30 * 60  # A command lasts at most 15 minutes: plenty of idle moments.
STEADY_CHECK = 30
CLOCK_SLACK = 60


class Denied(AdminAccessError):
    """Closed reason code, safe to show and log."""


def require(condition, code):
    if not condition:
        raise Denied(code)


def choice(options):
    return INDEFINITE if options["admin_access_indefinite"] else options["admin_access_duration"]


def target(options):
    return tuple(options[k] for k in ("mode", "host", "ssh_user", "ssh_port"))


def disabled(options):
    return {**options, "admin_access": False, "admin_access_indefinite": False}


def enabled(options, term):
    require(term in CHOICES, "duration")
    return {**options, "admin_access": True, "admin_access_indefinite": term == INDEFINITE,
            "admin_access_duration": options["admin_access_duration"] if term == INDEFINITE else term}


class ForjaLease:
    """The three fixed remote operations, with closed error codes."""

    def __init__(self, host, ssh_config, runner=subprocess.run):
        self.host, self.ssh_config, self.runner = host, ssh_config, runner

    def _call(self, operation, *args):
        try:
            return operation(self.host, self.ssh_config, *args, runner=self.runner)
        except AdminAccessError as exc:
            raise Denied(str(exc)) from None
        except (OSError, ValueError, subprocess.SubprocessError):
            raise Denied("forja_sem_resposta") from None

    def status(self):
        return self._call(remote_status)

    def enable(self, minutes):
        return self._call(remote_enable, minutes)

    def disable(self):
        return self._call(remote_disable)


def write_private(path, value):
    fd, temporary = tempfile.mkstemp(prefix=".owner-window-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def read_private(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and info.st_nlink == 1
                and stat.S_IMODE(info.st_mode) == 0o600 and info.st_size <= 4096, "estado_invalido")
        return json.loads(stream.read(4097))


class OwnerWindow:
    def __init__(self, options, lease, listener, path, read=supervisor_read_options,
                 apply=supervisor_apply_options, clock=time.time, monotonic=time.monotonic):
        self.options, self.lease, self.listener = options, lease, listener
        self.path, self.read, self.apply = Path(path), read, apply
        self.clock, self.monotonic = clock, monotonic
        self.lock = threading.RLock()
        self._view = {"estado": "verificando"}
        self._closing = None  # Reason of a switch-off the disk has not accepted yet.
        self._off_verified = False
        self._ready_until = 0.0  # Steady window: next time the Forja is asked again.
        self._heard = False  # The Supervisor has answered since this start.

    # State file: {"version", "status": "off"|"closing", "reason"} or the active window.
    def _saved(self):
        """(state, problem). Anything unreadable or unknown is a problem, never a window."""
        try:
            s = read_private(self.path)
        except FileNotFoundError:
            return None, "estado_ausente"
        except (Denied, OSError, ValueError):
            return None, "estado_invalido"
        try:
            require(type(s) is dict and s.get("version") == 1, "estado_invalido")
            if s.get("status") in ("off", "closing"):
                require(set(s) == {"version", "status", "reason"} and type(s["reason"]) is str
                        and re.fullmatch("[a-z_]{0,40}", s["reason"]), "estado_invalido")
                return s, None
            require(s.get("status") == "active"
                    and set(s) == {"version", "status", "choice", "since", "until", "lease"}
                    and s["choice"] in CHOICES and type(s["since"]) is int, "estado_invalido")
            require(s["until"] is None if s["choice"] == INDEFINITE
                    else s["until"] == s["since"] + int(s["choice"]) * 60, "estado_invalido")
            held = s["lease"]
            require(held is None or type(held) is dict
                    and set(held) == {"lease_id", "expires_at", "duration_minutes"}
                    and type(held["lease_id"]) is str and LEASE_ID.fullmatch(held["lease_id"])
                    and type(held["expires_at"]) is int and held["duration_minutes"] in LEASES,
                    "estado_invalido")
            return s, None
        except (Denied, TypeError):
            return None, "estado_invalido"

    def _mark(self, status, reason=""):
        s = {"version": 1, "status": status, "reason": reason}
        write_private(self.path, s)
        return s

    def _open(self, term, previous=None):
        now = int(self.clock())
        held = previous["lease"] if previous and previous["status"] == "active" else None
        s = {"version": 1, "status": "active", "choice": term, "since": now,
             "until": None if term == INDEFINITE else now + int(term) * 60, "lease": held}
        write_private(self.path, s)
        self._off_verified, self._ready_until = False, 0.0
        return s

    def _running(self, s):
        now = self.clock()
        require(now >= s["since"] - CLOCK_SLACK, "relogio_atrasado")
        return s["until"] is None or now < s["until"]

    def _close(self, options, reason):
        # The listener goes first: with it restricted nothing administrative gets out,
        # even if the Forja, the Supervisor or the disk do not answer now.
        self._off_verified, self._closing, self._ready_until = False, reason, 0.0
        self.listener.set(False)
        unsaved = None
        try:
            self._mark("closing", reason)
        except OSError as exc:
            unsaved = exc
        try:
            self.lease.disable()
            self._off_verified = True
        except Denied:
            pass
        if options is None:
            return
        if options["admin_access"]:
            self.apply(options, disabled(options))
        if unsaved:
            raise unsaved
        self._mark("off", reason)
        self._closing = None

    def _ensure(self, s):
        """One valid lease on the Forja for this window."""
        if self.monotonic() < self._ready_until:
            return
        current, held, now = self.lease.status(), s["lease"], self.clock()
        if held and current == {"status": "active", **held}:
            left = held["expires_at"] - now
            enough = s["until"] is not None and held["expires_at"] >= s["until"] or left >= RENEW_BELOW
            if not enough:
                # Replacing a lease ends what runs under it, so wait for an idle moment.
                with self.listener.quiet() as idle:
                    if not idle:
                        return  # Tried again at the next check, seconds from now.
                    self._renew(s, current)
        else:
            lost = held and current == {"status": "inactive"} and held["expires_at"] > now + CLOCK_SLACK
            self._renew(s, current)
            if lost:
                # The Forja restarted: drop the connections it no longer knows.
                self.listener.restart()
        self._ready_until = self.monotonic() + STEADY_CHECK

    def _renew(self, s, current):
        if current != {"status": "inactive"}:
            self.lease.disable()
        now = self.clock()
        left = 60 * 60 if s["until"] is None else s["until"] - now
        minutes = next(m for m in LEASES if m * 60 >= left or m == LEASES[-1])
        new = self.lease.enable(minutes)
        s["lease"] = {k: new[k] for k in ("lease_id", "expires_at", "duration_minutes")}
        write_private(self.path, s)

    def _show(self, s, ready=False, problem=""):
        if self._closing is not None:
            s = {"status": "closing", "reason": self._closing}
        active = bool(s) and s["status"] == "active"
        # While the Forja is silent an open listener stays: it enforces the lease itself.
        self.listener.set(active and (ready or self.listener.admin))
        if active:
            self._view = {"estado": "ativo", "prazo": s["choice"], "desde": s["since"],
                          "ate": s["until"], "pronto": ready, "problema": problem}
        elif s:
            self._view = {"estado": "desligado" if s["status"] == "off" else "desligando",
                          "motivo": s["reason"], "problema": problem}
        else:
            self._view = {"estado": "indisponivel", "problema": problem}

    def view(self):
        return dict(self._view)

    def _switches(self):
        """The Supervisor's answer. Right after a start, while it is silent, the options it
        started this app with are enough to go on with the very window that was already
        open. They never open, change or end one."""
        try:
            options = self.read()
        except AdminAccessError:
            s, _ = self._saved()
            if (self._heard or not self.options.get("admin_access") or not s
                    or s["status"] != "active" or s["choice"] != choice(self.options)
                    or not self._running(s)):
                raise
            return self.options
        self._heard = True
        return options

    def tick(self):
        with self.lock:
            problem = ""
            try:
                options = self._switches()
                require(target(options) == target(self.options), "target_changed")
                s, damage = self._saved()
                if not options["admin_access"]:
                    if s is None or s["status"] != "off":
                        self.listener.set(False)
                        reason = self._closing or (s["reason"] if s and s["status"] == "closing" else "")
                        self._closing, self._off_verified = reason, False
                        self._mark("off", reason)
                    self._closing = None
                    if not self._off_verified:
                        if self.lease.status() != {"status": "inactive"}:
                            self.lease.disable()
                        self._off_verified = True
                elif self._closing is not None:
                    self._close(options, self._closing)
                elif damage:
                    self._close(options, damage)
                elif s["status"] == "closing":
                    self._close(options, s["reason"])
                else:
                    # The owner has just switched it on, or picked another term.
                    if s["status"] == "off" or s["choice"] != choice(options):
                        s = self._open(choice(options), s)
                    if self._running(s):
                        self._ensure(s)
                    else:
                        self._close(options, "prazo")
            except AdminAccessError as exc:
                problem = str(exc)
            except Exception:
                problem = "erro_interno"
            if problem:
                self._ready_until = 0.0
            s = self._saved()[0]
            self._show(s, bool(s) and s["status"] == "active" and not problem, problem)

    # Owner panel only. No agent-facing route reaches these two methods.
    def switch_on(self, term, seen):
        with self.lock:
            require(term in CHOICES, "duration")
            options = self.read()
            require(target(options) == target(self.options), "target_changed")
            s, _ = self._saved()
            running = s and s["status"] == "active" and self._closing is None
            require(seen == (s["since"] if running else 0), "estado_mudou")
            # Nothing is saved before the Supervisor confirms: a refused change leaves
            # the window, its end or a pending switch-off exactly as they were.
            self.apply(options, enabled(options, term))
            self._open(term, s)
            self._closing = None
            self.tick()
            return self.view()

    def switch_off(self):
        with self.lock:
            try:
                try:
                    options = self.read()
                except Exception:
                    self._close(None, "proprietario")
                    raise
                self._close(options, "proprietario")
            except Exception as exc:
                # The screen must not keep saying "on" until the next check.
                self._show(self._saved()[0], problem=str(exc) if isinstance(exc, AdminAccessError) else "erro_interno")
                raise
            self.tick()
            return self.view()

    def stop(self):
        """Shutdown is not the owner's decision: end what is running, keep the choice."""
        if not self.lock.acquire(timeout=2):
            return
        try:
            self.listener.close()
            s, _ = self._saved()
            if s and s["status"] == "active" and self._view.get("pronto"):
                self.lease.disable()
        except Exception:
            pass
        finally:
            self.lock.release()
