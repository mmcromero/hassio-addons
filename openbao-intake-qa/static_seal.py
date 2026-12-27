"""Native local auto-unseal. The key stays in the app's private persistent data."""
import os
from pathlib import Path
import secrets
import shutil
import stat
import tempfile

from owner_recovery import private_dir, read, save, sync_dir
from runtime import require

KEY_DIR = "static-seal"
KEY_FILE = "unseal.key"
SEAL_MARKER = b'seal "static" {'


def _checkpoint(source, target):
    """Save the existing encrypted Raft data before the service starts."""
    private_dir(source)
    require(any(source.iterdir()), "LOCAL_SEAL_NO_RAFT_DATA")
    for item in source.rglob("*"):
        info = item.lstat()
        require(info.st_uid == os.getuid() and
                (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)),
                "LOCAL_SEAL_CHECKPOINT_PATH")
    shutil.copytree(source, target)
    for base, _, files in os.walk(target, topdown=False):
        folder = Path(base)
        for name in files:
            path = folder / name
            path.chmod(0o600)
            with path.open("rb") as file:
                os.fsync(file.fileno())
        folder.chmod(0o700)
        sync_dir(folder)


def configuration(root, *, enabled):
    root = Path(root)
    directory = root / KEY_DIR
    key = directory / KEY_FILE
    existing_config = root / "service" / "bao.hcl"
    if not os.path.lexists(directory):
        # If a prior startup selected static seal, never invent a replacement
        # key for the same data after a missing directory or partial restore.
        if os.path.lexists(existing_config):
            require(SEAL_MARKER not in read(existing_config), "LOCAL_SEAL_KEY_MISSING")
        if not enabled:
            return ""
        private_dir(root)
        with tempfile.TemporaryDirectory(prefix=".static-seal-", dir=root) as tmp:
            pending = Path(tmp) / "setup"
            pending.mkdir(mode=0o700)
            _checkpoint(root / "service" / "raft", pending / "pre-migration-raft")
            save(pending / KEY_FILE, secrets.token_bytes(32))
            sync_dir(pending)
            pending.rename(directory)
            sync_dir(root)
    private_dir(directory)
    require(len(read(key, 32)) == 32, "LOCAL_SEAL_KEY_INVALID")
    require(stat.S_IMODE(key.stat().st_mode) == 0o600, "LOCAL_SEAL_KEY_MODE")
    # Keep the same seal across option reset and later restarts. Returning to
    # Shamir requires an explicit seal migration, not a checkbox or downgrade.
    require(key.is_absolute() and all(ch not in str(key) for ch in ('"', '\\', '\r', '\n')),
            "LOCAL_SEAL_PATH")
    return ('seal "static" {\n'
            '  current_key_id = "local-v1"\n'
            f'  current_key = "file://{key}"\n'
            '}\n')
