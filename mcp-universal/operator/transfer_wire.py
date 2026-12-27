"""Bounded private protocol between trusted operator and registered source.

Transport authentication is a deployment prerequisite, not an MCP route.
The source resolves only its own immutable registry. The authenticated
operator peer is supplied by the transport, never by JSON or a header.
No arbitrary file path, command, URL, secret value or caller-chosen profile
definition crosses this interface. Never expose the endpoint to an agent.
"""
import json
import re
from types import MappingProxyType
from owner_operations import canonical, require, DecisionError, HASH, PROFILE
from service_transfer import Challenge, Envelope, TransferProfile, MAX_SECRET

MAX_REQUEST = 2048
MAX_REPLY = 2 * (MAX_SECRET + 16) + 512
HEX = re.compile(r'[0-9a-f]+\Z')

def _pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, 'wire_invalid')
        result[key] = value
    return result

def _decode(raw, limit, keys):
    try:
        require(type(raw) is bytes and 0 < len(raw) <= limit, 'wire_invalid')
        data = json.loads(raw.decode('ascii'), object_pairs_hook=_pairs)
        require(type(data) is dict and set(data) == set(keys), 'wire_invalid')
        return data
    except Exception:
        raise DecisionError('wire_invalid') from None

def _hex(value, minimum, maximum):
    require(type(value) is str and minimum*2 <= len(value) <= maximum*2
            and len(value)%2 == 0 and HEX.fullmatch(value), 'wire_invalid')
    return bytes.fromhex(value)

def _encode(data):
    return canonical(data).encode('ascii')

def request(profile, challenge=None):
    require(isinstance(profile, TransferProfile), 'profile_invalid')
    base = {'version': 1, 'action': 'check', 'profile': profile.name,
            'profile_revision': profile.revision, 'challenge': None}
    if challenge is not None:
        require(isinstance(challenge, Challenge) and challenge.profile_revision == profile.revision,
                'profile_mismatch')
        base.update(action='seal', challenge={'request_id': challenge.request_id,
            'execution_id': challenge.execution_id, 'profile_revision': challenge.profile_revision,
            'plan_revision': challenge.plan_revision, 'receiver_key': challenge.receiver_key.hex()})
    return _encode(base)

class RegisteredSource:
    def __init__(self, profiles, adapters, authenticated_operator):
        require(type(authenticated_operator) is str and bool(authenticated_operator), 'operator_identity_required')
        self.operator = authenticated_operator
        registry = {}
        for p in profiles:
            require(isinstance(p, TransferProfile) and p.name not in registry
                    and p.source_peer in adapters, 'profile_registry_invalid')
            registry[p.name] = p
        self.profiles = MappingProxyType(registry)
        self.adapters = MappingProxyType(dict(adapters))

    def handle(self, raw, verified_peer):
        # verified_peer must come from an authenticated service-only channel
        # (for example pinned SSH principal); never the request body.
        try:
            require(type(verified_peer) is str and verified_peer == self.operator, 'operator_denied')
            data = _decode(raw, MAX_REQUEST, ('version','action','profile','profile_revision','challenge'))
            require(type(data['version']) is int and data['version']==1 and type(data['profile']) is str
                    and PROFILE.fullmatch(data['profile']), 'wire_invalid')
            p = self.profiles.get(data['profile'])
            require(p is not None and p.revision == data['profile_revision'], 'profile_unavailable')
            adapter = self.adapters[p.source_peer]
            require(adapter.check_profile(p) is True, 'source_not_authorized')
            if data['action'] == 'check':
                require(data['challenge'] is None, 'wire_invalid')
                return _encode({'version':1,'status':'ready','profile_revision':p.revision})
            require(data['action']=='seal', 'wire_invalid')
            c = data['challenge']
            require(type(c) is dict and set(c)=={'request_id','execution_id','profile_revision','plan_revision','receiver_key'},
                    'wire_invalid')
            ch = Challenge(c['request_id'],c['execution_id'],c['profile_revision'],c['plan_revision'],_hex(c['receiver_key'],32,32))
            require(ch.profile_revision == p.revision, 'profile_mismatch')
            env = adapter.seal(p,ch)
            require(isinstance(env,Envelope),'wire_invalid')
            return _encode({'version':1,'status':'sealed','profile_revision':p.revision,
                'request_id':ch.request_id,'execution_id':ch.execution_id,
                'sender_key':env.sender_key.hex(),'nonce':env.nonce.hex(),'ciphertext':env.ciphertext.hex()})
        except Exception:
            # No raw exceptions or profile existence disclosure to the caller.
            return _encode({'version':1,'status':'denied'})

class WireSource:
    def __init__(self, peer, exchange):
        self.peer=peer
        # exchange is installed by the trusted operator and must authenticate
        # the expected source peer on every call. No generic agent endpoint.
        require(callable(exchange),'transport_required')
        self.exchange=exchange
    def _call(self,p,c=None):
        require(isinstance(p,TransferProfile) and p.source_peer==self.peer,'profile_unavailable')
        try: return self.exchange(self.peer,request(p,c))
        except Exception:raise DecisionError('source_unavailable') from None
    def check_profile(self,p):
        try:
            d=_decode(self._call(p),MAX_REPLY,('version','status','profile_revision'))
            return type(d['version']) is int and d['version']==1 and d['status']=='ready' and d['profile_revision']==p.revision
        except Exception:return False
    def seal(self,p,c):
        try:
            d=_decode(self._call(p,c),MAX_REPLY,('version','status','profile_revision','request_id','execution_id','sender_key','nonce','ciphertext'))
            require(type(d['version']) is int and d['version']==1 and d['status']=='sealed'
                and d['profile_revision']==p.revision and d['request_id']==c.request_id
                and d['execution_id']==c.execution_id,'wire_invalid')
            return Envelope(_hex(d['sender_key'],32,32),_hex(d['nonce'],12,12),
                            _hex(d['ciphertext'],17,MAX_SECRET+16))
        except Exception:raise DecisionError('source_unavailable') from None
