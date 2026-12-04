"""Opt-in storage of externally issued credentials. No runtime activation or root access.
An authenticated caller supplies a narrowly scoped OpenBao identity and a trusted profile.
Never return secret values from the intake method or persist them in metadata receipts.
"""
from dataclasses import dataclass
import re

MOUNT = 'external-credentials'
_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,79}\Z')


def require(ok):
    if not ok:
        raise ValueError('EXTERNAL_CREDENTIAL_CONTRACT')


@dataclass(frozen=True)
class ExternalProfile:
    service: str
    consumer: str
    credential: str

    def __post_init__(self):
        require(all(isinstance(x, str) and _ID.fullmatch(x) for x in
                    (self.service, self.consumer, self.credential)))

    @property
    def path(self):
        return f'{MOUNT}/data/{self.service}/{self.consumer}/{self.credential}'

    def policy(self, role):
        require(role in ('intake', 'consumer'))
        capability = 'create' if role == 'intake' else 'read'
        return f'path "{self.path}" {{ capabilities = ["{capability}"] }}\n'


class ExternalCredentialStore:
    def __init__(self, client, profile):
        require(isinstance(profile, ExternalProfile))
        self.client = client
        self.profile = profile

    def intake(self, identity, value):
        require(isinstance(value, str) and 1 <= len(value) <= 8192 and
                not any(ord(c) < 32 or ord(c) == 127 for c in value))
        try:
            response = self.client.put(self.profile.path, identity,
                                       {'options': {'cas': 0}, 'data': {'value': value}})
            require(response['data']['version'] == 1)
        except Exception:
            # A lost response may have committed the secret. Never retry automatically.
            raise RuntimeError('EXTERNAL_INTAKE_UNCONFIRMED') from None
        return {'service': self.profile.service, 'consumer': self.profile.consumer,
                'credential': self.profile.credential, 'version': 1, 'state': 'stored'}

    def read_for_consumer(self, identity):
        # Trusted server-side consumer only, never a panel response or log.
        try:
            result = self.client.request(self.profile.path, identity)['data']
            require(result['metadata']['version'] == 1 and
                    not result['metadata'].get('destroyed') and
                    not result['metadata'].get('deletion_time') and
                    set(result['data']) == {'value'})
            value = result['data']['value']
            require(isinstance(value, str) and 1 <= len(value) <= 8192 and
                    not any(ord(c) < 32 or ord(c) == 127 for c in value))
            return value
        except Exception:
            raise RuntimeError('EXTERNAL_CREDENTIAL_UNAVAILABLE') from None
