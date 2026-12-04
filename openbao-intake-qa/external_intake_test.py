import contextlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from external_credential_store import ExternalProfile
from external_intake import Intake, profile_id, render, SCRIPT, policy, private_read


class Fixture:
    def __init__(self):
        self.values = {}
        self.lost = False
    def request(self, path, token, **kwargs):
        assert path == token.replace('/data/', '/metadata/', 1)
        if token not in self.values:
            return 404, {}
        return 200, {'data': {'current_version': 1, 'versions': {'1': {'destroyed': False, 'deletion_time': ''}}}}
    def put(self, path, token, data):
        assert path == token and path not in self.values and data['options'] == {'cas': 0}
        self.values[path] = data['data']['value']
        if self.lost:
            raise OSError('synthetic lost response')
        return {'data': {'version': 1}}


@contextlib.contextmanager
def fake_identity(client, profile, role, key):
    assert role == 'intake'
    yield profile.path


class Tests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.client = Fixture()
        self.profiles = [ExternalProfile('svc', 'fixture', n) for n in ('positive', 'negative')]
        rows = []
        for p in self.profiles:
            rows.append({'service': p.service, 'consumer': p.consumer, 'credential': p.credential, 'label': '<credential>' + p.credential})
            key = self.root / (profile_id(p) + '-intake.pem')
            key.write_text('synthetic'); key.chmod(0o600)
        f = self.root / 'profiles.json'
        f.write_text(json.dumps({'version': 1, 'profiles': rows})); f.chmod(0o600)
        self.intake = Intake(self.client, self.root)
        self.addCleanup(patch.stopall)
        patch('external_intake.identity', fake_identity).start()
    def test_storage_and_isolation(self):
        a, b = self.profiles
        self.assertEqual([r['state'] for r in self.intake.list()], ['empty', 'empty'])
        receipt = self.intake.submit(profile_id(a), 'synthetic-a')
        self.assertNotIn('synthetic-a', json.dumps(receipt))
        self.assertEqual([r['state'] for r in self.intake.list()], ['stored', 'empty'])
        self.intake.submit(profile_id(b), 'synthetic-b')
        self.assertEqual(self.client.values, {a.path: 'synthetic-a', b.path: 'synthetic-b'})
    def test_no_overwrite_or_unknown_profile(self):
        p = self.profiles[0]
        self.intake.submit(profile_id(p), 'first')
        for pid in (profile_id(p), 'unknown'):
            with self.assertRaises(ValueError): self.intake.submit(pid, 'replacement')
        self.assertEqual(self.client.values, {p.path: 'first'})
    def test_lost_response_reconciles_metadata(self):
        self.client.lost = True
        p = self.profiles[0]
        with self.assertRaises(RuntimeError): self.intake.submit(profile_id(p), 'first')
        self.assertEqual(self.intake.list()[0]['state'], 'stored')
        with self.assertRaises(ValueError): self.intake.submit(profile_id(p), 'replacement')
    def test_private_paths(self):
        p = self.root / 'profiles.json'
        p.chmod(0o644)
        with self.assertRaises(ValueError): Intake(self.client, self.root)
        p.chmod(0o600)
        link = self.root / 'link'; link.symlink_to(p)
        with self.assertRaises(OSError): private_read(link)
    def test_policy_separation(self):
        a, b = self.profiles
        self.assertIn('["create"]', policy(a, 'intake'))
        self.assertIn('/metadata/', policy(a, 'intake'))
        self.assertNotIn('/metadata/', policy(a, 'consumer'))
        self.assertNotIn(b.path, policy(a, 'intake'))
        self.assertNotIn('*', policy(a, 'consumer'))
    def test_html_never_contains_secret_or_native_named_input(self):
        p = self.profiles[0]
        self.intake.submit(profile_id(p), 'synthetic-value')
        body = render(self.intake, '/api/hassio_ingress/test', 'nonce')
        self.assertNotIn('synthetic-value', body)
        self.assertNotIn('<credential>', body)
        self.assertIn('&lt;credential&gt;', body)
        self.assertNotIn('name="value"', body)
        self.assertIn('method="post"', body)
        self.assertIn('location.protocol!=="https:"', SCRIPT)
    def test_invalid_values(self):
        p = self.profiles[0]
        for value in ('', 'x\n', 'x'*8193):
            with self.assertRaises(ValueError): self.intake.submit(profile_id(p), value)
        self.assertEqual(self.client.values, {})


if __name__ == '__main__': unittest.main(verbosity=2)
