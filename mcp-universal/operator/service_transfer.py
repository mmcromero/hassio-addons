"""Private service-to-service transfer protocol; not a public tool.

No generic file reader, shell command, URL, key generation or HA write is
provided here. Trusted source and consumer adapters must implement fixed,
owner-registered profiles and authenticate their peers. The model sees only
the operation status, never this protocol's key, envelope or raw result.
"""
from dataclasses import dataclass, field, asdict
import os
import re
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey,X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from owner_operations import Binding,Execution,DecisionError,sha,canonical,require,PROFILE,HASH,RID

MAX_SECRET=4096
SLUG=re.compile(r'[a-z0-9_][a-z0-9_-]{0,127}\Z')
FIELD=re.compile(r'[a-zA-Z][a-zA-Z0-9_]{0,63}\Z')
PEER=re.compile(r'[a-z][a-z0-9_-]{0,63}\Z')
# Access/identity roots are never configured through generic transfer.
# The source registry must designate a service credential, not an account or
# arbitrary system file. This check complements the recipient owner's registry.
PROTECTED=('mcp_universal','ha_mcp','ssh_mcp','tailscale','nginx_proxy','memoria_compartilhada','central_credenciais','openbao','ssh','duckdns','obsidian_syncserver_ssl')

@dataclass(frozen=True)
class TransferProfile:
    # All fields come from protected operator settings, never MCP arguments.
    name: str
    source_peer: str
    source_reference: str
    source_revision: str
    recipient_peer: str
    recipient_app: str
    recipient_field: str
    format: str = 'opaque_ascii'
    def __post_init__(self):
        require(all(isinstance(x,str) and PROFILE.fullmatch(x) for x in (self.name,self.source_reference)),'profile_invalid')
        require(all(isinstance(x,str) and PEER.fullmatch(x) for x in (self.source_peer,self.recipient_peer)),'peer_invalid')
        require(self.source_peer!=self.recipient_peer,'peer_conflict')
        require(isinstance(self.source_revision,str) and HASH.fullmatch(self.source_revision),'source_revision_invalid')
        require(isinstance(self.recipient_app,str) and SLUG.fullmatch(self.recipient_app),'recipient_invalid')
        require(not any(self.recipient_app==n or self.recipient_app.endswith('_'+n) for n in PROTECTED),'access_root_protected')
        require(isinstance(self.recipient_field,str) and FIELD.fullmatch(self.recipient_field),'recipient_field_invalid')
        require(self.recipient_field.lower().endswith(('_token','_key','_secret','_password')) or self.recipient_field in ('token','api_key','secret','password'),'not_secret_field')
        require(self.format=='opaque_ascii','format_invalid')
    @property
    def revision(self):return sha(asdict(self))

@dataclass(frozen=True)
class TransferPlan:
    profile_revision: str
    destination_revision: str
    mode: str
    def __post_init__(self):
        require(all(isinstance(v,str) and HASH.fullmatch(v) for v in (self.profile_revision,self.destination_revision)),'revision_invalid')
        require(self.mode in ('initial','rotate'),'mode_invalid')
    @property
    def revision(self):return sha(asdict(self))

@dataclass(frozen=True)
class Challenge:
    request_id: str
    execution_id: str
    profile_revision: str
    plan_revision: str
    receiver_key: bytes = field(repr=False)
    def __post_init__(self):
        require(all(isinstance(v,str) and RID.fullmatch(v) for v in (self.request_id,self.execution_id)),'challenge_identity_invalid')
        require(all(isinstance(v,str) and HASH.fullmatch(v) for v in (self.profile_revision,self.plan_revision)),'challenge_revision_invalid')
        require(type(self.receiver_key) is bytes and len(self.receiver_key)==32,'challenge_key_invalid')
    def aad(self):
        return canonical({'protocol':'service-transfer-v1','request':self.request_id,'execution':self.execution_id,'profile':self.profile_revision,'plan':self.plan_revision,'receiver_key':self.receiver_key.hex()}).encode()

@dataclass(frozen=True)
class Envelope:
    sender_key: bytes=field(repr=False)
    nonce: bytes=field(repr=False)
    ciphertext: bytes=field(repr=False)
    def __post_init__(self):
        require(type(self.sender_key) is bytes and len(self.sender_key)==32 and type(self.nonce) is bytes and len(self.nonce)==12 and type(self.ciphertext) is bytes and 17<=len(self.ciphertext)<=MAX_SECRET+16,'envelope_invalid')

def public(key):return key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)

def derive(key,other,challenge):
    shared=key.exchange(X25519PublicKey.from_public_bytes(other))
    return HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=b'mcp-universal/service-transfer/v1\0'+challenge.aad()).derive(shared)

def valid_secret(value):
    require(type(value) is bytes and 1<=len(value)<=MAX_SECRET and all(33<=v<=126 for v in value),'source_format_invalid')
    return value

def seal(profile,challenge,secret):
    """Called solely within authenticated source adapter, after its own
    protected profile and peer checks. The caller cannot choose a file path.
    Encryption does not authenticate the source; the transport must do so.
    """
    require(isinstance(profile,TransferProfile) and isinstance(challenge,Challenge) and profile.revision==challenge.profile_revision,'profile_mismatch')
    valid_secret(secret)
    try:
        key=X25519PrivateKey.generate();nonce=os.urandom(12);cipher=AESGCM(derive(key,challenge.receiver_key,challenge)).encrypt(nonce,secret,challenge.aad())
        return Envelope(public(key),nonce,cipher)
    except Exception:raise DecisionError('seal_failed') from None

def open_envelope(key,challenge,envelope):
    require(isinstance(challenge,Challenge) and isinstance(envelope,Envelope) and public(key)==challenge.receiver_key,'envelope_context_invalid')
    try:return valid_secret(AESGCM(derive(key,envelope.sender_key,challenge)).decrypt(envelope.nonce,envelope.ciphertext,challenge.aad()))
    except Exception:raise DecisionError('envelope_rejected') from None

def binding_for(agent,profile,plan):
    require(isinstance(profile,TransferProfile) and isinstance(plan,TransferPlan) and plan.profile_revision==profile.revision,'profile_changed')
    return Binding(agent,'secret_transfer',profile.name,profile.revision,plan.revision,plan.mode)

def transfer(store,rid,agent,profile,plan,source,recipient):
    """Coordinate one approved operation, via independently authenticated adapters.

    source.check_profile(profile) -> True (peer identity, root registry revision,
      lease active). source.seal(profile,challenge) -> Envelope over trusted link.
    recipient.check_profile(profile) -> True (native consumer/field verified).
    recipient.revision(profile,mode) -> opaque stable state revision, never
      value; initial vs rotate enforced by native adapter and current state.
    recipient.apply(profile,expected_revision,mode,secret) -> True only on
      native exact-field write, preserving all other settings and rejecting
      a changed revision; no auto retry. recipient.verify(profile,secret) ->
      True only on exact saved field and health/required activation confirmed.
    If these contracts are not established, do not install/enable the adapter.
    Never pass raw adapter exceptions, secrets, envelope or keys to a log/model.
    """
    binding=binding_for(agent,profile,plan)
    require(store.status(agent,rid)=="approved","operation_not_approved")
    # These preflights do not read the source secret or mutate state.
    try:
        require(source.check_profile(profile) is True and recipient.check_profile(profile) is True,'adapter_profile_unavailable')
        require(recipient.revision(profile,plan.mode)==plan.destination_revision,'destination_changed')
    except Exception:raise DecisionError('preflight_failed') from None
    execution=store.claim(rid,binding)
    verified=False
    try:
        # Recheck after claim and before source export. A revoked host lease
        # or stale recipient can never silently widen authority.
        require(source.check_profile(profile) is True and recipient.check_profile(profile) is True,'adapter_profile_unavailable')
        require(recipient.revision(profile,plan.mode)==plan.destination_revision,'destination_changed')
        private=X25519PrivateKey.generate()
        challenge=Challenge(execution.request_id,execution.execution_id,profile.revision,plan.revision,public(private))
        envelope=source.seal(profile,challenge)
        # Source crypto alone is not source authentication: check_profile and
        # source.seal must use the same authenticated private transport.
        secret=open_envelope(private,challenge,envelope)
        require(recipient.check_profile(profile) is True and recipient.revision(profile,plan.mode)==plan.destination_revision,'destination_changed')
        require(recipient.apply(profile,plan.destination_revision,plan.mode,secret) is True,'apply_unconfirmed')
        require(recipient.verify(profile,secret) is True,'verify_unconfirmed')
        verified=True
    except Exception:
        # Deliberately no exception text, traceback or retry: source/consumer
        # errors may include credentials. A cancelled/interrupted call is uncertain.
        pass
    finally:
        # Python bytes cannot guarantee memory zeroization; keep secret lifetime
        # limited to the process and avoid persisting/transmitting it to the model.
        if 'secret' in locals():del secret
        if 'private' in locals():del private
        status=store.finish(execution,verified)
    return {'request_id':rid,'status':status}
