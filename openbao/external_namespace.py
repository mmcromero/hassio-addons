"""Candidate namespace isolation for external-credential administration.
No production bootstrap, secret storage, or recovery-key access in this module.
"""
import re

NAMESPACE = 'credential-services'
SEGMENT = re.compile(r'[a-zA-Z0-9_-]+\Z')


class NamespaceClient:
    """Adapt a trusted loopback OpenBao client; namespace is fixed, not user input."""
    def __init__(self, client):
        self.client = client

    @staticmethod
    def path(path):
        if not isinstance(path, str) or not path or len(path) > 1024:
            raise ValueError('EXTERNAL_NAMESPACE_PATH')
        if any(not SEGMENT.fullmatch(part) for part in path.split('/')):
            raise ValueError('EXTERNAL_NAMESPACE_PATH')
        return NAMESPACE + '/' + path

    def request(self, path, *args, **kwargs):
        response = self.client.request(self.path(path), *args, **kwargs)
        # OpenBao 2.7.x documents the mount/auth tables under data.
        # Keep compatibility with the legacy flattened table; never query parent.
        if path in ('sys/mounts', 'sys/auth') and not kwargs.get('with_status'):
            if not isinstance(response, dict):
                raise ValueError('EXTERNAL_NAMESPACE_TABLE')
            table = response.get('data', response)
            if not isinstance(table, dict):
                raise ValueError('EXTERNAL_NAMESPACE_TABLE')
            return table
        return response

    def put(self, path, *args, **kwargs):
        return self.client.put(self.path(path), *args, **kwargs)
