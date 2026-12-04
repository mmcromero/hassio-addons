"""Opt-in policy layer for new consumers; shares CredentialAdmin/Lifecycle/Journal.
No project names, runtime activation, secret issuance on startup or backup.
The installed legacy admin and direct maintenance remain separate compatibility paths.
"""
import fcntl
import hashlib
import os
import re
import stat
import time
from credential_admin import CredentialAdmin
from direct_maintenance import LeaseMaintenance
from provision import HEX, check, path_for

_OWNER = frozenset(('contracts','leases','register_consumer','authorize_consumer',
                    'suspend_consumer','issue','lookup','status','history','verify',
                    'resume','renew','rotate','revoke','resolve_absent'))
_MAINTENANCE = frozenset(('contracts','leases','lookup','status','verify','resume','renew'))
_ROLE_OPS = {'owner': _OWNER, 'maintenance': _MAINTENANCE, 'destination': frozenset()}
_GATED = frozenset(('authorize_consumer','issue','renew','rotate','resume','verify'))


class UniversalCredentialAdmin(CredentialAdmin):
    """Every new contract requires configured identities, gate and grant reader.

    A destination must fetch grants for each protected request and fail closed.
    Existing adapters remain responsible for real delivery, publish and denial proofs.
    Run one admin authority per journal; its execute lock serializes lifecycle changes.
    """
    def __init__(self, lifecycle, contracts, roles, confirm, *, projects, grant_readers,
                 gates, cleanup_unpublished, restorable=(), reconcile=None, prove_absent=None):
        self.roles = {fp: dict(values) for fp, values in roles.items()}
        self.gates = dict(gates)
        self.cleanup_unpublished = dict(cleanup_unpublished)
        self.restorable = frozenset(restorable)
        check(contracts and contracts.keys() == projects.keys() == grant_readers.keys() == self.gates.keys())
        check(self.restorable <= contracts.keys())
        check(self.cleanup_unpublished.keys() == contracts.keys() and all(callable(v) for v in self.cleanup_unpublished.values()))
        check(all(callable(v) for v in self.gates.values()) and all(callable(v) for v in grant_readers.values()))
        for c in contracts.values():
            check(1 <= len(c.scope) <= 8 and len(set(c.scope)) == len(c.scope))
            check(all(re.fullmatch(r'[a-z0-9:_-]{1,80}', v) for v in c.scope))
        for fp, values in self.roles.items():
            check(HEX.fullmatch(fp) and values and values.keys() <= contracts.keys())
            check(all(role in _ROLE_OPS for role in values.values()))
            # Unattended identities cannot combine contracts or administrative roles.
            check(set(values.values()) == {'owner'} or len(values) == 1)
        for cid in contracts:
            assigned = {v[cid] for v in self.roles.values() if cid in v}
            check({'owner','destination'} <= assigned)
        super().__init__(lifecycle, contracts, {fp:set(v) for fp,v in self.roles.items()},
                         confirm, reconcile=reconcile, prove_absent=prove_absent,
                         projects=projects, grant_readers=grant_readers)

    def role(self, fingerprint, cid):
        return self.roles.get(fingerprint, {}).get(cid)

    def _active(self, cid):
        enrollment = self.lifecycle.journal.enrollment(self.contracts[cid].binding())
        return bool(enrollment and enrollment['state'] == 'active' and self.gates[cid]() is True)

    def read_grants(self, fingerprint, request):
        check(request == {})
        allowed = [cid for cid, role in self.roles.get(fingerprint, {}).items() if role == 'destination']
        check(len(allowed) == 1)
        cid = allowed[0]
        if not self._active(cid):
            return {'version':1,'grants':[]}
        c = self.contracts[cid]
        rows = self.grant_readers[cid]()
        check(isinstance(rows, list) and len(rows) <= 64)
        result = []
        seen = set()
        for row in rows:
            check(isinstance(row, dict))
            lid = row.get('lease_id')
            path_for('lease', lid)
            check(lid not in seen)
            seen.add(lid)
            meta, phase, _ = self.lifecycle.journal.read(lid)
            # No arbitrary adapter fields or data from other contracts in a response.
            check(meta == row and meta.get('contract_hash') == c.binding())
            if phase == 'grant_published' and meta['expires_at'] > int(time.time()*1000):
                result.append({**meta,'scope':list(c.scope)})
        return {'version':1,'grants':result if self._active(cid) else []}

    def _execute(self, fingerprint, request):
        check(isinstance(request, dict))
        operation = request.get('operation')
        if operation == 'contracts':
            check(set(request) <= {'operation','after'})
            roles = self.roles.get(fingerprint, {})
            keys = sorted(cid for cid,r in roles.items() if 'contracts' in _ROLE_OPS[r])
            check(keys)
            after = request.get('after')
            check(after is None or after in keys)
            keys = [cid for cid in keys if after is None or cid > after]
            page = keys[:8]
            return {'contracts':[{
                'id':cid,'service':self.contracts[cid].request.service,
                'consumer':self.contracts[cid].request.consumer,
                'audience':self.contracts[cid].request.audience,
                'ttl':self.contracts[cid].request.ttl,'scope':list(self.contracts[cid].scope),
                'role':roles[cid],**self._enrollment_info(self.contracts[cid])} for cid in page],
                'next_after':page[-1] if len(keys)>len(page) else None}
        cid = request.get('contract')
        role = self.role(fingerprint, cid)
        check(role in _ROLE_OPS and operation in _ROLE_OPS[role])
        c = self.contracts[cid]
        journal = self.lifecycle.journal
        enrollment = journal.enrollment(c.binding())
        if operation == 'leases':
            check(set(request) <= {'operation','contract','before'})
            return journal.contract_leases(c.binding(), before=request.get('before'))
        if operation in _GATED:
            check(self.gates[cid]() is True)
            if operation != 'authorize_consumer':
                check(enrollment and enrollment['state'] == 'active')
        if operation == 'authorize_consumer' and enrollment and enrollment['state'] == 'suspended':
            # Old or ambiguous leases must be cleaned/reconciled, not resurrected.
            check(not journal.has_unfinished(c.binding()) and self.grant_readers[cid]() == [])
        if operation == 'issue':
            op = request.get('operation_id')
            path_for('operation', op)
            if journal.issuance(c.binding(), op) is None:
                check(not journal.has_unfinished(c.binding()))
        if operation == 'revoke':
            # Explicit revocation stops the whole contract first; rotation still uses Lifecycle internally.
            check(enrollment and enrollment['state'] == 'suspended')
            lid = request.get('lease_id')
            check(set(request) == {'operation','contract','lease_id'})
            phase = self._status(c, lid)['phase']
            if phase in ('issuing','issued','delivery_pending','unpublished_revocation_pending','unpublished_destroyed','issuance_absent'):
                self.lifecycle.revoke_unpublished(c, c.request.consumer, lid,
                    self.cleanup_unpublished[cid], self.prove_absent)
                return self._status(c, lid)
        if operation in ('renew','rotate'):
            lid, op = request.get('lease_id'), request.get('operation_id')
            path_for('lease', lid); path_for('operation', op)
            phase = self._status(c, lid)['phase']
            key = hashlib.sha256((operation+lid+op).encode('ascii')).hexdigest()[:32]
            if phase != 'grant_published':
                # Allow reconciliation of an existing rotation, never a new emission from a retired seed.
                check(journal.issuance(c.binding(), key) is not None)
        if operation == 'resume':
            lid = request.get('lease_id')
            check(set(request) == {'operation','contract','lease_id'})
            status = self._status(c, lid)
            if status['phase'] == 'grant_published':
                check(cid in self.restorable)
                self.lifecycle.restore_consumer(c, c.request.consumer, lid)
                return self._status(c, lid)
        return super()._execute(fingerprint, request)


class UniversalMaintenance(LeaseMaintenance):
    """Same persistent rotation logic, one independent state/lock per contract."""
    def __init__(self, admin, fingerprint, contract, directory, initial_operation_id,
                 *, now=lambda: int(time.time()*1000), lead_seconds=60):
        check(isinstance(admin, UniversalCredentialAdmin))
        check(admin.role(fingerprint, contract.contract_id) == 'maintenance')
        check(admin.contracts[contract.contract_id] is contract)
        binding = contract.binding()
        super().__init__(admin, fingerprint, contract, directory, initial_operation_id,
                         now=now, lead_seconds=lead_seconds, state_name='maintenance-'+binding+'.json')
        self.lock_path = self.directory / ('maintenance-'+binding+'.lock')

    def tick(self):
        fd = os.open(self.lock_path, os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK, 0o600)
        try:
            s = os.fstat(fd)
            check(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                return 'BUSY'
            return super().tick()
        finally:
            os.close(fd)


class CredentialAdminRouter:
    """Reuse the existing private server; segregate legacy and opt-in identities.
    No fallback between authorities and no change to legacy grant representation.
    """
    def __init__(self, *authorities):
        self._authority = {}
        self.access = {}
        check(authorities)
        bindings = set()
        for authority in authorities:
            check(isinstance(authority, CredentialAdmin))
            for c in authority.contracts.values():
                check(c.binding() not in bindings)
                bindings.add(c.binding())
            for fp, ids in authority.access.items():
                check(fp not in self._authority)
                self._authority[fp] = authority
                self.access[fp] = ids

    def execute(self, fingerprint, request):
        check(fingerprint in self._authority)
        return self._authority[fingerprint].execute(fingerprint, request)

    def read_grants(self, fingerprint, request):
        check(fingerprint in self._authority)
        return self._authority[fingerprint].read_grants(fingerprint, request)
