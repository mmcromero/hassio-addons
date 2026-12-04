"""Local opt-in delivery adapter; not a vault or remote transport.
A qualified consumer selects the exact lease file; no implicit current pointer.
Directory must be provisioned privately for that consumer's trusted boundary.
"""
import json
import os
import stat
import time
from contextlib import contextmanager
from provision import HEX, check, digest, path_for

_FIELDS = {'lease_id','service','consumer','audience','issued_at','expires_at','token_hash','state','contract_hash'}


class PrivateLeaseDelivery:
    def __init__(self, directory, binding):
        check(HEX.fullmatch(binding))
        self.directory, self.binding = directory, binding
        with self._directory():
            pass

    @contextmanager
    def _directory(self):
        fd = os.open(self.directory, os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            s = os.fstat(fd)
            check(stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077)
            yield fd
        finally:
            os.close(fd)

    def _name(self, meta):
        check(set(meta) == _FIELDS and meta['contract_hash'] == self.binding)
        path_for(meta['service'], meta['lease_id'])
        check(meta['state'] == 'issued' and HEX.fullmatch(meta['token_hash']))
        return meta['lease_id']+'.json'

    @staticmethod
    def _read(fd, name):
        try:
            file = os.open(name, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK, dir_fd=fd)
        except FileNotFoundError:
            return None
        with os.fdopen(file,'rb') as f:
            s = os.fstat(f.fileno())
            check(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077 and 0 < s.st_size <= 8192)
            raw = f.read(8193)
            check(len(raw) == s.st_size)
            return json.loads(raw)

    def provision(self, meta, token):
        name = self._name(meta)
        check(meta['issued_at'] <= int(time.time()*1000) < meta['expires_at'])
        check(digest(token) == meta['token_hash'])
        value = {'meta':meta,'token':token}
        raw = json.dumps(value, separators=(',',':')).encode('ascii')
        temp = '.pending-'+meta['lease_id']
        with self._directory() as fd:
            prior = self._read(fd,name)
            staged = self._read(fd,temp)
            check(prior is None or prior == value)
            check(staged is None or staged == value)
            if prior is None:
                if staged is None:
                    f = os.open(temp, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW, 0o600, dir_fd=fd)
                    with os.fdopen(f,'wb') as out:
                        out.write(raw);out.flush();os.fsync(out.fileno())
                try:
                    os.link(temp,name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
                except FileExistsError:
                    pass
                check(self._read(fd,name) == value)
            if self._read(fd,temp) is not None:
                check(self._read(fd,temp) == value)
                os.unlink(temp,dir_fd=fd)
            os.fsync(fd)
            check(self._read(fd,name) == value and self._read(fd,temp) is None)
        return {'credential_id':meta['lease_id']}

    def revoke(self, meta, receipt, destination_denied):
        name = self._name(meta)
        check(destination_denied is True and receipt == {'credential_id':meta['lease_id']})
        names = (name,'.pending-'+meta['lease_id'])
        with self._directory() as fd:
            present = []
            for candidate in names:
                value = self._read(fd,candidate)
                if value is not None:
                    check(set(value) == {'meta','token'} and value['meta'] == meta and digest(value['token']) == meta['token_hash'])
                    present.append(candidate)
            # Validate both copies before removing either; ambiguous staging stays pending.
            for candidate in present:
                os.unlink(candidate,dir_fd=fd)
            os.fsync(fd)
            check(all(self._read(fd,candidate) is None for candidate in names))
        return {'state':'consumer_absent'}

    def cleanup_unpublished(self, meta):
        """Trusted callback; Lifecycle invokes only after destination denial."""
        return self.revoke(meta, {'credential_id':meta['lease_id']}, True) == {'state':'consumer_absent'}
