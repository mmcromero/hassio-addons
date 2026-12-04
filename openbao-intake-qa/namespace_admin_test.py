import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from namespace_admin import bootstrap, session, NAMESPACE, ACL, POLICY, MOUNT, MARKER, ISSUER, AUDIENCE


class Fixture:
    def __init__(self):
        self.data = {}
        self.calls = []
        self.writes = 0
        self.revoked = False
        self.policies = [POLICY]

    def request(self, path, token, **kw):
        self.calls.append(('read', path))
        assert token == 'synthetic-authority'
        if path.endswith('/sys/mounts') or path.endswith('/sys/auth'):
            prefix = path + '/'
            result = {k[len(prefix):]+'/': v for k, v in self.data.items() if k.startswith(prefix)}
        else:
            result = self.data.get(path)
        if kw.get('with_status'):
            return (200, {'data': result}) if result is not None else (404, {})
        if path.endswith('/sys/mounts') or path.endswith('/sys/auth'):
            return result
        return {'data': result}

    def put(self, path, token, body):
        self.calls.append(('write', path))
        if path.endswith('/login'):
            assert token is None
            assert path == NAMESPACE + '/auth/' + MOUNT + '/login'
            assert body['role'] == 'owner'
            self.jwt = body['jwt']
            return {'auth': {'client_token': 'synthetic-session', 'policies': self.policies, 'lease_duration': 180}}
        if path.endswith('/revoke-self'):
            assert token == 'synthetic-session'
            self.revoked = True
            return {}
        assert token == 'synthetic-authority'
        self.writes += 1
        assert path not in self.data
        if path == 'sys/namespaces/' + NAMESPACE:
            self.data[path] = {'path': NAMESPACE + '/', 'id': 'synthetic-id', 'custom_metadata': body['custom_metadata']}
        else:
            self.data[path] = body
        return {}


class Tests(unittest.TestCase):
    def setUp(self):
        self.client = Fixture()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key = Path(self.tmp.name)/'owner.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(self.key)], check=True, capture_output=True)
        self.key.chmod(0o600)
        self.pub = subprocess.run(['openssl', 'pkey', '-in', str(self.key), '-pubout'], check=True, capture_output=True).stdout.decode('ascii')

    def test_initial_and_idempotent(self):
        r = bootstrap(self.client, 'synthetic-authority', self.pub)
        self.assertEqual(r['namespace_id'], 'synthetic-id')
        self.assertEqual(r['state'], 'prepared')
        n = self.client.writes
        self.assertEqual(bootstrap(self.client, 'synthetic-authority', self.pub), r)
        self.assertEqual(self.client.writes, n)
        self.assertTrue(all(p == 'sys/namespaces/'+NAMESPACE or p.startswith(NAMESPACE+'/') for _, p in self.client.calls))

    def test_reject_existing_namespace_conflict(self):
        self.client.data['sys/namespaces/'+NAMESPACE] = {'id':'synthetic','path':NAMESPACE+'/','custom_metadata':{'purpose':'other'}}
        with self.assertRaises(ValueError): bootstrap(self.client, 'synthetic-authority', self.pub)
        self.assertEqual(self.client.writes, 0)

    def test_reject_policy_conflict(self):
        bootstrap(self.client, 'synthetic-authority', self.pub)
        self.client.data[NAMESPACE+'/sys/policies/acl/'+POLICY]['policy'] = 'different'
        n = self.client.writes
        with self.assertRaises(ValueError): bootstrap(self.client, 'synthetic-authority', self.pub)
        self.assertEqual(self.client.writes,n)

    def test_privilege_boundary(self):
        self.assertIn('sys/policies/acl/external-*', ACL)
        self.assertIn('sys/auth/external-*', ACL)
        for x in ('sys/namespaces', 'sys/raw', 'provision/', 'sys/policies/acl/*', 'auth/token/create', 'path "*"'):
            self.assertNotIn(x, ACL)

    def test_signed_session_and_revoke(self):
        with session(self.client, self.key) as (child, token):
            self.assertEqual(token, 'synthetic-session')
            self.assertFalse(self.client.revoked)
            msg, sig = self.client.jwt.rsplit('.',1)
            header, payload = msg.split('.')
            decode = lambda v: base64.urlsafe_b64decode(v+'='*(-len(v)%4))
            claims = json.loads(decode(payload))
            self.assertEqual((claims['iss'], claims['aud'], claims['sub']), (ISSUER, AUDIENCE, POLICY))
            self.assertEqual(claims['exp']-claims['iat'],30)
            pub = Path(self.tmp.name)/'public.pem';pub.write_text(self.pub)
            signature = Path(self.tmp.name)/'sig';signature.write_bytes(decode(sig))
            subprocess.run(['openssl','dgst','-sha256','-verify',str(pub),'-signature',str(signature)], input=msg.encode('ascii'),check=True,capture_output=True)
        self.assertTrue(self.client.revoked)

    def test_wrong_policy_revoked(self):
        self.client.policies = [POLICY,'unexpected']
        with self.assertRaises(ValueError):
            with session(self.client,self.key): self.fail('must not enter')
        self.assertTrue(self.client.revoked)

    def test_key_path_rejected(self):
        self.key.chmod(0o644)
        with self.assertRaises(ValueError):
            with session(self.client,self.key): self.fail('must not enter')
        self.key.chmod(0o600)
        link=Path(self.tmp.name)/'link';link.symlink_to(self.key)
        with self.assertRaises(OSError):
            with session(self.client,link): self.fail('must not enter')
        self.assertFalse(self.client.calls)


if __name__ == '__main__': unittest.main(verbosity=2)
