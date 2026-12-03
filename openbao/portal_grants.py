"""Opt-in grants adapter for a private Portal grant store."""

import fcntl
import json
import os
import stat
import tempfile
import time
from pathlib import Path

from credential_lifecycle import Contract
from provision import HEX, Request, check, kanban_grant


class PortalGrants:
    def __init__(self, directory, project_id, probe_denial, *, consumer="n8n", fixture_writes=False):
        check(consumer in ("n8n", "portal-direct"))
        check(type(fixture_writes) is bool and (not fixture_writes or consumer == "portal-direct"))
        if consumer == "portal-direct":
            check(project_id == "poc-kanban-mcp-001")
        self.fixture_writes = fixture_writes
        self.consumer = consumer
        self.directory = Path(directory)
        status = self.directory.lstat()
        check(stat.S_ISDIR(status.st_mode) and status.st_uid == os.getuid()
              and status.st_mode & 0o077 == 0)
        self.path = self.directory / "kanban-grants.json"
        self.project_id = project_id
        self.probe_denial = probe_denial

    def _scope(self):
        return {
            "actor": "homologacao-17",
            "projectId": self.project_id,
            "repository": "mmcromero/poc-kanban-mcp-001",
            "repositoryId": "R_kgDOWD-y9Q",
            "operations": ["discover", "get_board", "get_card", "verify"] + (
                ["ensure_board", "add_issue", "edit_draft", "move", "reorder", "configure_columns"]
                if self.fixture_writes else []),
        }

    def contract(self, delivery, ttl):
        request = Request("portal-kanban-mcp", self.consumer, "portal-governanca", ttl)
        scope = self._scope()
        binding = (scope["actor"], scope["projectId"], scope["repository"],
                   scope["repositoryId"], "/internal/kanban-mcp", *scope["operations"])
        return Contract(request, self, delivery, "kanban-fixture-21" if self.consumer == "n8n" else "kanban-direct-21", binding)

    def _grant(self, meta):
        ttl = (meta["expires_at"] - meta["issued_at"]) // 1000
        check(self.contract(None, ttl).binding() == meta.get("contract_hash"))
        return kanban_grant(meta, self._scope())["grants"][0]

    def _read(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return []
        with os.fdopen(fd, "rb") as source:
            status = os.fstat(source.fileno())
            check(stat.S_ISREG(status.st_mode) and status.st_mode & 0o077 == 0 and status.st_size <= 65536)
            value = json.load(source)
        check(set(value) == {"version", "grants"} and value["version"] == 1)
        grants = value["grants"]
        check(isinstance(grants, list) and len(grants) <= 100)
        keys = {"actor", "projectId", "repository", "repositoryId", "operations", "tokenHash", "expiresAt"}
        check(all(isinstance(grant, dict) and set(grant) == keys and HEX.fullmatch(grant["tokenHash"])
                  for grant in grants))
        check(len({grant["tokenHash"] for grant in grants}) == len(grants))
        return grants

    def _update(self, grant, publish):
        fd = os.open(self.directory / ".grants.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            grants = self._read()
            matches = [value for value in grants if value["tokenHash"] == grant["tokenHash"]]
            check(not matches or matches == [grant])
            if publish == bool(matches):
                return
            updated = [*grants, grant] if publish else [value for value in grants if value != grant]
            check(len(updated) <= 100)
            with tempfile.TemporaryDirectory(dir=self.directory) as staging:
                temporary = Path(staging) / "grants"
                with temporary.open("wb") as target:
                    os.fchmod(target.fileno(), 0o600)
                    target.write(json.dumps({"version": 1, "grants": updated}).encode("ascii"))
                    target.flush()
                    os.fsync(target.fileno())
                os.replace(temporary, self.path)
            directory_fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
            check(self._read() == updated)
        finally:
            os.close(fd)

    def read_active(self):
        now = int(time.time() * 1000)
        return [grant for grant in self._read() if grant["expiresAt"] > now]

    def publish(self, meta):
        self._update(self._grant(meta), True)

    def deny(self, meta):
        self._update(self._grant(meta), False)
        return self.probe_denial(meta) is True

    def deny_legacy(self, meta):
        check("contract_hash" not in meta)
        original = kanban_grant(meta, self._scope())["grants"][0]
        self._update(original, False)
        return self.probe_denial(meta) is True
