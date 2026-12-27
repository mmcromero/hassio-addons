import json, unittest
from dataclasses import replace
from unittest.mock import Mock
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from owner_operations import DecisionError
from service_transfer import TransferProfile,Challenge,public,seal,open_envelope
from transfer_wire import RegisteredSource,WireSource,request,MAX_REQUEST

class WireTests(unittest.TestCase):
    def setUp(self):
        self.p=TransferProfile('fixture','source_host','ref','1'*64,'sink_app','local_fixture','source_token')
        self.secret=b'synthetic-fixture-only'
        self.key=X25519PrivateKey.generate()
        self.c=Challenge('a'*32,'b'*32,self.p.revision,'c'*64,public(self.key))
        self.adapter=Mock()
        self.adapter.check_profile.return_value=True
        self.adapter.seal.side_effect=lambda p,c:seal(p,c,self.secret)
        self.server=RegisteredSource([self.p],{'source_host':self.adapter},'trusted-operator')
        self.client=WireSource('source_host',lambda peer,raw:self.server.handle(raw,'trusted-operator'))
    def test_roundtrip_no_plaintext_on_wire(self):
        self.assertTrue(self.client.check_profile(self.p))
        self.adapter.seal.assert_not_called()
        raw=self.server.handle(request(self.p,self.c),'trusted-operator')
        self.assertNotIn(self.secret,raw)
        self.assertEqual(open_envelope(self.key,self.c,self.client.seal(self.p,self.c)),self.secret)
    def test_unauthenticated_and_revoked(self):
        denied=self.server.handle(request(self.p,self.c),'agent')
        self.assertEqual(json.loads(denied)['status'],'denied')
        self.adapter.check_profile.assert_not_called()
        self.adapter.check_profile.return_value=False
        self.assertFalse(self.client.check_profile(self.p))
        with self.assertRaises(DecisionError):self.client.seal(self.p,self.c)
        self.adapter.seal.assert_not_called()
    def test_extra_duplicate_stale_oversize(self):
        raw=request(self.p,self.c)
        for bad in (raw+b'{}',b'x'*(MAX_REQUEST+1),raw.replace(b'"version":1',b'"version":1,"version":1'),
                    raw.replace(b'"action":"seal"',b'"action":"seal","path":"/fixture"'),
                    raw.replace(self.p.revision.encode(),b'0'*64)):
            self.assertEqual(json.loads(self.server.handle(bad,'trusted-operator'))['status'],'denied')
        self.adapter.seal.assert_not_called()
    def test_wrong_source_and_replayed_response(self):
        self.assertFalse(WireSource('other',Mock()).check_profile(self.p))
        bound=self.server.handle(request(self.p,self.c),'trusted-operator')
        bad=WireSource('source_host',lambda _p,_r:bound)
        with self.assertRaises(DecisionError):bad.seal(self.p,replace(self.c,execution_id='d'*32))
    def test_malformed_envelope_and_sanitized_errors(self):
        self.adapter.seal.side_effect=RuntimeError(self.secret.decode())
        raw=self.server.handle(request(self.p,self.c),'trusted-operator')
        self.assertNotIn(self.secret,raw)
        with self.assertRaisesRegex(DecisionError,'source_unavailable'):self.client.seal(self.p,self.c)
        self.adapter.seal.side_effect=lambda p,c:seal(p,c,self.secret)
        raw=json.loads(self.server.handle(request(self.p,self.c),'trusted-operator'))
        raw['nonce']='ff'
        with self.assertRaises(DecisionError):WireSource('source_host',lambda p,r:json.dumps(raw).encode()).seal(self.p,self.c)
