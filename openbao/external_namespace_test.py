import unittest
from external_namespace import NamespaceClient


class Recorder:
    def __init__(self):
        self.calls = []

    def request(self, path, *args, **kwargs):
        self.calls.append(('request', path, args, kwargs))
        return {'status': 'fixture'}

    def put(self, path, *args, **kwargs):
        self.calls.append(('put', path, args, kwargs))
        return {'status': 'fixture'}


class Tests(unittest.TestCase):
    def setUp(self):
        self.base = Recorder()
        self.client = NamespaceClient(self.base)

    def test_exact_namespace(self):
        self.client.put('sys/mounts/external-credentials', 'synthetic', {'type': 'kv'})
        self.assertEqual(self.base.calls[0][1], 'credential-services/sys/mounts/external-credentials')

    def test_metadata_read(self):
        r = self.client.request('external-credentials/metadata/svc/consumer/item', 'synthetic', expected=(200, 404), with_status=True)
        self.assertEqual(r, {'status': 'fixture'})
        self.assertEqual(self.base.calls[0][1], 'credential-services/external-credentials/metadata/svc/consumer/item')
        self.assertEqual(self.base.calls[0][3], {'expected': (200, 404), 'with_status': True})

    def test_reject_path_escape(self):
        for path in ('', '../sys/auth', '/sys/auth', 'x/../sys/auth', 'x//y', 'x/%2e%2e/sys', 'x\\y', 'x?namespace=root', 'https://localhost/x', 'x#z', 'x\n', 'x/' , None):
            with self.subTest(path=path):
                with self.assertRaises(ValueError): self.client.request(path, 'synthetic')
        self.assertEqual(self.base.calls, [])

    def test_documented_table_envelope(self):
        class Table:
            def request(self, path, *args, **kwargs):
                assert path in ('credential-services/sys/mounts', 'credential-services/sys/auth')
                return {'request_id': 'fixture', 'data': {'external-credentials/': {'type': 'kv'}}}
        client = NamespaceClient(Table())
        for path in ('sys/mounts', 'sys/auth'):
            self.assertEqual(client.request(path), {'external-credentials/': {'type': 'kv'}})

    def test_invalid_table(self):
        class Table:
            def request(self, path, *args, **kwargs):
                return {'data': None}
        with self.assertRaises(ValueError):
            NamespaceClient(Table()).request('sys/mounts')

    def test_no_fallback(self):
        class Unavailable:
            def request(self, path, *args, **kwargs):
                self.path = path
                raise OSError('fixture unavailable')
        base = Unavailable()
        with self.assertRaises(OSError): NamespaceClient(base).request('sys/auth')
        self.assertEqual(base.path, 'credential-services/sys/auth')


if __name__ == '__main__':
    unittest.main(verbosity=2)
