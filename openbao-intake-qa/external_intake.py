"""Owner Ingress intake, using exact-path, short-lived OpenBao JWT identities.
No root credential is retained or used by the running intake handler.
The authority and the profiles must be provisioned by an authorized administrator.
"""
import base64
import contextlib
import hashlib
import html
import json
import os
import re
import stat
import subprocess
import time
from pathlib import Path

from external_credential_store import ExternalProfile, ExternalCredentialStore, MOUNT, require

TTL = 180
ISSUER = 'external-credential-intake-v1'
AUDIENCE = 'openbao-external-credentials'


def private_read(path, limit=65536):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        s = os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and
                not s.st_mode & 0o077 and 0 < s.st_size <= limit)
        raw = f.read(limit + 1)
        require(len(raw) == s.st_size)
        return raw


def profile_id(profile):
    return hashlib.sha256(getattr(profile, 'identity_path', profile.path).encode('ascii')).hexdigest()[:32]


def role_name(profile, role):
    require(role in ('intake', 'consumer'))
    return 'external-' + role + '-' + profile_id(profile)


def policy(profile, role):
    acl = profile.policy(role)
    if role == 'intake':
        acl += f'path "{profile.path.replace("/data/", "/metadata/", 1)}" {{ capabilities = ["read"] }}\n'
    return acl + 'path "auth/token/revoke-self" { capabilities = ["update"] }\n'


def public_key(path):
    key = private_read(path)
    result = subprocess.run(['openssl', 'pkey', '-pubout'], input=key,
                            capture_output=True, timeout=5, check=True).stdout.decode('ascii')
    require(result.startswith('-----BEGIN PUBLIC KEY-----'))
    return result


def configure_identity(client, authority, profile, role, public):
    """Privileged bootstrap only. Never overwrite an existing mismatched policy or mount."""
    require(isinstance(public, str) and public.startswith('-----BEGIN PUBLIC KEY-----') and
            'PRIVATE KEY' not in public and len(public) <= 16384)
    name = role_name(profile, role)
    mounts = client.request('sys/mounts', authority)
    if MOUNT + '/' not in mounts:
        client.put('sys/mounts/' + MOUNT, authority, {'type': 'kv', 'options': {'version': '2'}})
        mounts = client.request('sys/mounts', authority)
    require(mounts[MOUNT + '/']['type'] == 'kv' and mounts[MOUNT + '/']['options']['version'] == '2')
    path = 'sys/policies/acl/' + name
    wanted = policy(profile, role)
    status, _ = client.request(path, authority, expected=(200, 404), with_status=True)
    if status == 404:
        client.put(path, authority, {'policy': wanted})
    require(client.request(path, authority)['data']['policy'].strip() == wanted.strip())
    auths = client.request('sys/auth', authority)
    if name + '/' not in auths:
        client.put('sys/auth/' + name, authority, {'type': 'jwt'})
    require(client.request('sys/auth', authority)[name + '/']['type'] == 'jwt')
    config = 'auth/' + name + '/config'
    status, existing = client.request(config, authority, expected=(200, 404), with_status=True)
    desired = {'jwt_validation_pubkeys': [public], 'bound_issuer': ISSUER,
               'jwt_supported_algs': ['RS256']}
    if status == 404 or not existing.get('data', {}).get('jwt_validation_pubkeys'):
        client.put(config, authority, desired)
    actual = client.request(config, authority)['data']
    require([x.strip() for x in actual['jwt_validation_pubkeys']] == [public.strip()] and
            actual['bound_issuer'] == ISSUER and actual['jwt_supported_algs'] == ['RS256'])
    endpoint = 'auth/' + name + '/role/' + role
    wanted = {'role_type': 'jwt', 'user_claim': 'sub', 'bound_subject': name,
              'bound_audiences': [AUDIENCE], 'token_policies': [name],
              'token_no_default_policy': True, 'token_ttl': TTL,
              'token_explicit_max_ttl': TTL, 'token_type': 'service'}
    status, _ = client.request(endpoint, authority, expected=(200, 404), with_status=True)
    if status == 404:
        client.put(endpoint, authority, wanted)
    actual = client.request(endpoint, authority)['data']
    require(all(actual.get(k) == v for k, v in wanted.items()))
    return name


def enc(value):
    return base64.urlsafe_b64encode(value).rstrip(b'=')


@contextlib.contextmanager
def identity(client, profile, role, key):
    name = role_name(profile, role)
    now = int(time.time())
    payload = {'iss': ISSUER, 'aud': AUDIENCE, 'sub': name, 'iat': now, 'exp': now + 30}
    message = enc(b'{"alg":"RS256","typ":"JWT"}') + b'.' + enc(json.dumps(payload, separators=(',', ':')).encode('ascii'))
    fd = os.open(key, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077 and 0 < s.st_size <= 65536)
        result = subprocess.run(['openssl', 'dgst', '-sha256', '-sign', '/proc/self/fd/' + str(fd)],
                                input=message, capture_output=True, timeout=5, pass_fds=(fd,), check=True)
        require(bool(result.stdout))
    finally:
        os.close(fd)
    assertion = (message + b'.' + enc(result.stdout)).decode('ascii')
    response = client.put('auth/' + name + '/login', None, {'role': role, 'jwt': assertion})['auth']
    token = response['client_token']
    require(isinstance(token, str) and 0 < len(token) <= 4096)
    try:
        require(set(response['policies']) == {name} and 0 < response['lease_duration'] <= TTL)
        yield token
    finally:
        client.put('auth/token/revoke-self', token, {})


def metadata_state(client, profile, token):
    path = profile.path.replace('/data/', '/metadata/', 1)
    status, result = client.request(path, token, expected=(200, 404), with_status=True)
    if status == 404:
        return 'empty'
    data = result['data']
    v = data['versions'].get('1', {})
    require(data['current_version'] == 1 and v.get('destroyed') is False and not v.get('deletion_time'))
    return 'stored'


class Intake:
    def __init__(self, client, directory):
        self.client = client
        self.directory = Path(directory)
        st = self.directory.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077)
        document = json.loads(private_read(self.directory / 'profiles.json'))
        require(set(document) == {'version', 'profiles'} and document['version'] == 1)
        rows = document['profiles']
        require(isinstance(rows, list) and 1 <= len(rows) <= 16)
        self.profiles = {}
        for row in rows:
            require(set(row) == {'service', 'consumer', 'credential', 'label'})
            p = ExternalProfile(row['service'], row['consumer'], row['credential'])
            label = row['label']
            require(isinstance(label, str) and 1 <= len(label) <= 100 and all(ord(x) >= 32 for x in label))
            pid = profile_id(p)
            require(pid not in self.profiles)
            key = self.directory / (pid + '-intake.pem')
            private_read(key)
            self.profiles[pid] = (p, label, key)

    def state(self, profile, token):
        return metadata_state(self.client, profile, token)

    def list(self):
        rows = []
        for pid, (profile, label, key) in self.profiles.items():
            try:
                with identity(self.client, profile, 'intake', key) as token:
                    status = self.state(profile, token)
            except Exception:
                status = 'unavailable'
            rows.append({'id': pid, 'label': label, 'state': status})
        return rows

    def submit(self, pid, value):
        require(pid in self.profiles)
        profile, _, key = self.profiles[pid]
        require(isinstance(value, str) and 1 <= len(value) <= 8192 and not any(ord(x) < 32 or ord(x) == 127 for x in value))
        with identity(self.client, profile, 'intake', key) as token:
            require(self.state(profile, token) == 'empty')
            receipt = ExternalCredentialStore(self.client, profile).intake(token, value)
            require(self.state(profile, token) == 'stored')
        return receipt


def render(intake, base, csrf, *, administrative=False):
    """Trusted labels only. Password values never render, including after errors."""
    b = html.escape(base, quote=True)
    forms = []
    for row in intake.list():
        label = html.escape(row['label'])
        if row['state'] == 'empty':
            forms.append(f'<form data-external-profile="{row["id"]}" method="post" autocomplete="off">'
                         f'<label>{label}<input type="password" data-external-value maxlength="8192" autocomplete="new-password" required></label>'
                         '<button type="submit" disabled>Guardar no OpenBao</button></form>')
        else:
            states = {'stored': 'Armazenada' if administrative else 'Guardada', 'authorized': 'Autorizada', 'expired': 'Expirada',
                      'suspended': 'Suspensa', 'unconfirmed': 'Operação não confirmada'}
            forms.append(f'<p>{label}: ' + states.get(row['state'], 'Indisponível') + '</p>')
            if administrative and row['state'] in ('stored', 'authorized'):
                action = 'authorize' if row['state'] == 'stored' else 'suspend'
                button = 'Autorizar consumo' if action == 'authorize' else 'Suspender autorização'
                forms.append(f'<button type="button" data-external-action="{action}" '
                             f'data-profile="{row["id"]}" disabled>{button}</button>')
    return '<section><h2>Credenciais externas</h2>' + ''.join(forms) + f'<p><a href="{b}/">Consultar estado</a></p></section>'


SCRIPT = '''
for(const form of document.querySelectorAll("[data-external-profile]")){
 const button=form.querySelector("button");
 const field=form.querySelector("input[data-external-value]");
 if(!window.isSecureContext || location.protocol!=="https:" || !csrf)continue;
 button.disabled=false;
 form.addEventListener("submit",async event=>{
  event.preventDefault();
  button.disabled=true;
  for(const other of document.querySelectorAll("[data-external-profile] button"))other.disabled=true;
  let payload=JSON.stringify({profile:form.dataset.externalProfile,value:field.value});field.value="";
  try{
   const response=await fetch(base+"/external-intake",{method:"POST",credentials:"same-origin",redirect:"error",cache:"no-store",headers:{"Content-Type":"application/json","X-Owner-CSRF":csrf},body:payload});
   payload="";
   out.textContent=response.ok?"Credencial guardada. Consulte o estado para continuar.":"Operação não confirmada. Consulte o estado antes de repetir.";
  }catch{out.textContent="Conexão interrompida. Consulte o estado antes de repetir.";}
 });
}
'''
