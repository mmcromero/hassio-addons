"""Administrative preparation for a single external-credentials namespace.
Bootstrap requires an already-authorized temporary administrator. Runtime sessions
use the dedicated, short-lived namespace identity, never the parent root token.
No endpoint for root generation, no automatic runtime activation.
"""
import base64
import contextlib
import json
import os
import stat
import subprocess
import time

from external_namespace import NAMESPACE, NamespaceClient

MOUNT = 'credential-owner-admin'
ROLE = 'owner'
POLICY = 'credential-owner-admin'
ISSUER = 'credential-owner-admin-v1'
AUDIENCE = 'credential-services-admin'
TTL = 180
MARKER = {'purpose': 'external-credential-management', 'schema': '1'}
# This is a privileged namespace administrator, not an ordinary consumer.
# It can author external-* policies inside this namespace; no parent permission.
ACL = '''path "sys/mounts" { capabilities = ["read"] }
path "sys/auth" { capabilities = ["read"] }
path "sys/auth/external-*" { capabilities = ["create", "read", "update", "sudo"] }
path "sys/policies/acl/external-*" { capabilities = ["create", "read", "update"] }
path "auth/external-*" { capabilities = ["create", "read", "update", "list"] }
path "auth/token/revoke-self" { capabilities = ["update"] }
'''


def require(ok):
    if not ok:
        raise ValueError('NAMESPACE_ADMIN_CONTRACT')


def payload(response):
    require(isinstance(response, dict))
    value = response.get('data', response)
    require(isinstance(value, dict))
    return value


def bootstrap(client, authority, public_key):
    """Run only with owner-approved temporary authority. Never overwrite conflicts."""
    require(isinstance(public_key, str) and public_key.startswith('-----BEGIN PUBLIC KEY-----')
            and 'PRIVATE KEY' not in public_key and len(public_key) <= 16384)
    path = 'sys/namespaces/' + NAMESPACE
    status, _ = client.request(path, authority, expected=(200, 404), with_status=True)
    if status == 404:
        client.put(path, authority, {'custom_metadata': MARKER})
    ns = payload(client.request(path, authority))
    require(ns.get('path') == NAMESPACE + '/' and ns.get('custom_metadata') == MARKER and bool(ns.get('id')))
    child = NamespaceClient(client)
    mounts = child.request('sys/mounts', authority)
    if 'external-credentials/' not in mounts:
        child.put('sys/mounts/external-credentials', authority, {'type': 'kv', 'options': {'version': '2'}})
    mount = child.request('sys/mounts', authority)['external-credentials/']
    require(mount.get('type') == 'kv' and mount.get('options', {}).get('version') == '2')
    policy_path = 'sys/policies/acl/' + POLICY
    status, _ = child.request(policy_path, authority, expected=(200, 404), with_status=True)
    if status == 404:
        child.put(policy_path, authority, {'policy': ACL})
    require(payload(child.request(policy_path, authority))['policy'].strip() == ACL.strip())
    auths = child.request('sys/auth', authority)
    if MOUNT + '/' not in auths:
        child.put('sys/auth/' + MOUNT, authority, {'type': 'jwt'})
    require(child.request('sys/auth', authority)[MOUNT + '/']['type'] == 'jwt')
    config_path = 'auth/' + MOUNT + '/config'
    status, config = child.request(config_path, authority, expected=(200, 404), with_status=True)
    wanted = {'jwt_validation_pubkeys': [public_key], 'bound_issuer': ISSUER, 'jwt_supported_algs': ['RS256']}
    if status == 404 or not payload(config).get('jwt_validation_pubkeys'):
        child.put(config_path, authority, wanted)
    config = payload(child.request(config_path, authority))
    require([v.strip() for v in config['jwt_validation_pubkeys']] == [public_key.strip()]
            and config.get('bound_issuer') == ISSUER and config.get('jwt_supported_algs') == ['RS256'])
    role_path = 'auth/' + MOUNT + '/role/' + ROLE
    wanted = {'role_type': 'jwt', 'user_claim': 'sub', 'bound_subject': POLICY,
              'bound_audiences': [AUDIENCE], 'token_policies': [POLICY],
              'token_no_default_policy': True, 'token_ttl': TTL,
              'token_explicit_max_ttl': TTL, 'token_type': 'service'}
    status, _ = child.request(role_path, authority, expected=(200, 404), with_status=True)
    if status == 404:
        child.put(role_path, authority, wanted)
    actual = payload(child.request(role_path, authority))
    require(all(actual.get(k) == v for k, v in wanted.items()))
    return {'namespace': NAMESPACE, 'namespace_id': ns['id'], 'role': POLICY, 'state': 'prepared'}


def enc(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=')


@contextlib.contextmanager
def session(client, private_key):
    """Trusted, local server-side operation after owner authorization.

    Caller must implement the owner authorization gate and private key custody.
    A failed revocation propagates; no success claim or retry on an ambiguous response.
    """
    child = NamespaceClient(client)
    now = int(time.time())
    claims = {'iss': ISSUER, 'aud': AUDIENCE, 'sub': POLICY, 'iat': now, 'exp': now + 30}
    message = enc(b'{"alg":"RS256","typ":"JWT"}') + b'.' + enc(json.dumps(claims, separators=(',', ':')).encode('ascii'))
    fd = os.open(private_key, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077 and 0 < s.st_size <= 65536)
        signed = subprocess.run(['openssl', 'dgst', '-sha256', '-sign', '/proc/self/fd/' + str(fd)],
                                input=message, capture_output=True, pass_fds=(fd,), check=True, timeout=5).stdout
        require(bool(signed))
    finally:
        os.close(fd)
    assertion = (message + b'.' + enc(signed)).decode('ascii')
    token = None
    try:
        response = child.put('auth/' + MOUNT + '/login', None, {'role': ROLE, 'jwt': assertion})['auth']
        token = response['client_token']
        require(isinstance(token, str) and 0 < len(token) <= 4096)
        require(set(response['policies']) == {POLICY} and 0 < response['lease_duration'] <= TTL)
        yield child, token
    finally:
        if isinstance(token, str) and 0 < len(token) <= 4096:
            child.put('auth/token/revoke-self', token, {})
