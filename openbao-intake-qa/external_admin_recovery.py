"""One-time namespace setup. Requires a caller-controlled, bounded loopback window."""

import base64
import hashlib
import json
import os
import re
from pathlib import Path

from external_profiles import PROFILE, ExternalProfiles, canonical, keypair
from namespace_admin import POLICY, bootstrap, session
from owner_recovery import RecoveryError, gpg, keyring, private_dir, read, save, sync_dir
from provision import check

_DISABLED = (400, 403, 404, 405)
_ATTEMPT = "sys/generate-root/attempt"


class NamespaceRecovery:
    def __init__(self, recovery, directory, maintenance, *, preflight):
        self.recovery = recovery
        self.client = recovery.client
        self.directory = Path(directory)
        self.maintenance = maintenance
        self.preflight = preflight
        private_dir(self.directory)
        self.profiles = ExternalProfiles(self.client, self.directory, gate=preflight)
        self.intent = self.directory / "recovery-intent.json"
        self.dispatched = self.directory / "generation-dispatched.json"
        self.sealed_authority = self.directory / "pending-authority.pgp"
        self.retired = self.directory / "authority-retired.json"
        self.confirmed = self.directory / "namespace-configured.json"

    def normal_listener(self):
        self.recovery.readiness(active=True)
        self.client.request(_ATTEMPT, expected=_DISABLED)

    def _revoke(self, token):
        try:
            self.client.put("auth/token/revoke-self", token, {})
        except Exception:
            pass  # A lost response does not prevent a fresh readback.
        if self.recovery.root_active(token):
            raise RecoveryError("EXTERNAL_AUTHORITY_UNCONFIRMED")
        if not os.path.lexists(self.retired):
            save(self.retired, canonical({"revoked": True}))

    def _read_authority(self, home):
        try:
            result = gpg(home, "--decrypt", data=read(self.sealed_authority, 32768)).decode("ascii")
            check(re.fullmatch(r"[A-Za-z0-9._-]{16,4096}", result))
            return result
        except Exception:
            raise RecoveryError("EXTERNAL_AUTHORITY_UNCONFIRMED") from None

    def _configure(self, home, share, public):
        if os.path.lexists(self.dispatched):
            if os.path.lexists(self.retired) and os.path.lexists(self.confirmed):
                return
            if not os.path.lexists(self.sealed_authority):
                raise RecoveryError("EXTERNAL_GENERATION_UNCONFIRMED")
        else:
            if self.client.request(_ATTEMPT).get("started") is not False:
                raise RecoveryError("EXTERNAL_GENERATION_UNCONFIRMED")
            save(self.dispatched, canonical({"step": "root-attempt"}))
            attempt = self.client.put(_ATTEMPT, None, {"pgp_key":
                base64.b64encode(read(self.recovery.public)).decode("ascii")})
            check(attempt.get("started") is True and attempt.get("required") == 1)
            nonce = attempt["nonce"]
            check(isinstance(nonce, str) and re.fullmatch(r"[0-9a-f-]{1,64}", nonce))
            result = self.client.put("sys/generate-root/update", None, {"key": share, "nonce": nonce})
            check(result.get("complete") is True and result.get("progress") == 1)
            ciphertext = base64.b64decode(result["encoded_token"], validate=True)
            check(0 < len(ciphertext) <= 32768)
            save(self.sealed_authority, ciphertext)

        token = self._read_authority(home)
        try:
            if self.recovery.root_active(token):
                prepared = bootstrap(self.client, token, public)
                check(prepared["role"] == POLICY)
                if not os.path.lexists(self.confirmed):
                    save(self.confirmed, canonical(prepared))
                else:
                    check(read(self.confirmed) == canonical(prepared))
            elif not os.path.lexists(self.confirmed):
                raise RecoveryError("EXTERNAL_AUTHORITY_UNCONFIRMED")
        finally:
            self._revoke(token)

    def prepare(self, raw, principal):
        """Invoked only after a fresh protected owner action. Unknown outcomes fail closed."""
        with self.profiles.locked(), keyring() as home:
            check(isinstance(principal, str) and PROFILE.fullmatch(principal))
            if self.profiles.ready():
                check(self.profiles.owns(principal))
                return "EXTERNAL_ADMIN_ALREADY_READY"
            self.preflight()
            self.normal_listener()
            check(self.recovery.state()["phase"] == "BOOTSTRAP_COMPLETE")
            self.recovery.open_key(home, raw, self.recovery.public)
            share = self.recovery.custody_share(home)
            public = keypair(self.profiles.key)
            pin = hashlib.sha256(public.encode("ascii")).hexdigest()
            intent = canonical({"schema": 1, "owner_public_sha256": pin, "owner_principal": principal})
            if not os.path.lexists(self.intent):
                save(self.intent, intent)
            check(read(self.intent) == intent)

            if os.path.lexists(self.dispatched) and not (os.path.lexists(self.sealed_authority) or
                    os.path.lexists(self.retired) and os.path.lexists(self.confirmed)):
                raise RecoveryError("EXTERNAL_GENERATION_UNCONFIRMED")
            if not (os.path.lexists(self.retired) and os.path.lexists(self.confirmed)):
                with self.maintenance(share):
                    self._configure(home, share, public)
            self.normal_listener()
            check(read(self.retired) == canonical({"revoked": True}))
            with session(self.client, self.profiles.key) as (child, token):
                child.request("sys/mounts", token)
                self.client.request("sys/mounts", token, expected=(403,))
            prepared = json.loads(read(self.confirmed))
            ready = {"schema": 1, "namespace": prepared["namespace"], "namespace_id": prepared["namespace_id"],
                     "owner_public_sha256": pin, "owner_principal": principal}
            save(self.profiles.receipt, canonical(ready))
            if os.path.lexists(self.sealed_authority):
                self.sealed_authority.unlink()
                sync_dir(self.directory)
            return "EXTERNAL_ADMIN_READY"
