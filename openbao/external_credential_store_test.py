import unittest
from external_credential_store import ExternalProfile, ExternalCredentialStore


class Fixture:
    def __init__(self):
        self.data = {}
        self.roles = {}
        self.lost = False
    def put(self, path, identity, body):
        assert self.roles[identity] == (path, 'create')
        assert body['options'] == {'cas': 0}
        assert path not in self.data
        self.data[path] = body['data']
        if self.lost:
            raise RuntimeError('response lost')
        return {'data': {'version': 1}}
    def request(self, path, identity):
        assert self.roles[identity] == (path, 'read')
        return {'data': {'data': self.data[path], 'metadata': {'version': 1, 'destroyed': False, 'deletion_time': ''}}}


class Tests(unittest.TestCase):
    def setUp(self):
        self.client = Fixture()
        self.a = ExternalProfile('service', 'fixture', 'positive')
        self.b = ExternalProfile('service', 'fixture', 'negative')
        self.one = ExternalCredentialStore(self.client, self.a)
        self.two = ExternalCredentialStore(self.client, self.b)
        for p in (self.a, self.b):
            self.client.roles[p.credential+'-write'] = (p.path, 'create')
            self.client.roles[p.credential+'-read'] = (p.path, 'read')
    def test_policies(self):
        self.assertIn('["create"]', self.a.policy('intake'))
        self.assertIn('["read"]', self.b.policy('consumer'))
        self.assertNotIn('*', self.a.policy('intake'))
        with self.assertRaises(ValueError): self.a.policy('root')
        with self.assertRaises(ValueError): ExternalProfile('../other', 'fixture', 'secret')
    def test_isolation(self):
        receipt = self.one.intake('positive-write', 'synthetic-a')
        self.two.intake('negative-write', 'synthetic-b')
        self.assertNotIn('synthetic-a', str(receipt))
        self.assertEqual(self.one.read_for_consumer('positive-read'), 'synthetic-a')
        self.assertEqual(self.two.read_for_consumer('negative-read'), 'synthetic-b')
        with self.assertRaises(RuntimeError): self.one.read_for_consumer('negative-read')
        with self.assertRaises(RuntimeError): self.one.read_for_consumer('positive-write')
        with self.assertRaises(RuntimeError): self.two.intake('positive-write', 'wrong')
    def test_no_overwrite(self):
        self.one.intake('positive-write', 'synthetic-a')
        with self.assertRaises(RuntimeError): self.one.intake('positive-write', 'synthetic-b')
        self.assertEqual(self.one.read_for_consumer('positive-read'), 'synthetic-a')
    def test_lost_response(self):
        self.client.lost = True
        with self.assertRaisesRegex(RuntimeError, '^EXTERNAL_INTAKE_UNCONFIRMED$'):
            self.one.intake('positive-write', 'synthetic-a')
        self.assertEqual(self.one.read_for_consumer('positive-read'), 'synthetic-a')
    def test_invalid_value(self):
        for value in ('', 'bad\nvalue', 'x'*8193):
            with self.assertRaises(ValueError): self.one.intake('positive-write', value)
        self.assertEqual(self.client.data, {})

if __name__ == '__main__': unittest.main(verbosity=2)
