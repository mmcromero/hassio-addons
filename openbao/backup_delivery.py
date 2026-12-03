"""Verify and publish a ciphertext-only backup to a private mounted destination."""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from provision import check
from snapshot_backup import MAX_BYTES


NAME = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{64}")
FILES = ("snapshot.cms", "manifest.json")
MAX_CIPHERTEXT = MAX_BYTES + 65536


def private_directory(path):
    status = path.lstat()
    check(stat.S_ISDIR(status.st_mode) and status.st_mode & 0o077 == 0 and status.st_uid == os.getuid())


def read_private(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        status = os.fstat(stream.fileno())
        check(stat.S_ISREG(status.st_mode) and status.st_mode & 0o077 == 0 and status.st_size <= limit)
        data = stream.read(limit + 1)
        check(len(data) <= limit)
        return data


def verify(directory, name):
    private_directory(directory)
    check(NAME.fullmatch(name))
    manifest_bytes = read_private(directory / "manifest.json", 4096)
    manifest = json.loads(manifest_bytes)
    ciphertext = read_private(directory / "snapshot.cms", MAX_CIPHERTEXT)
    digest = hashlib.sha256(ciphertext).hexdigest()
    check(manifest["format"] == "CMS-DER-AES-256-GCM-RSA-OAEP-SHA256")
    check(len(ciphertext) == manifest["bytes"] and len(ciphertext) > 0)
    check(digest == manifest["sha256"] == name.rsplit("-", 1)[1])
    check(manifest["created_utc"] == name.split("-", 1)[0])
    return ciphertext, manifest_bytes


def publish(source, destination, keep):
    """Copy, read back, then prune only verified bundles recognized by this tool."""
    import fcntl

    source, destination = Path(source), Path(destination)
    private_directory(destination)
    check(type(keep) is int and 1 <= keep <= 365)
    check(not source.resolve().is_relative_to(destination.resolve()))
    fd = os.open(destination / ".delivery.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        expected = verify(source, source.name)
        target = destination / source.name
        if not os.path.lexists(target):
            with tempfile.TemporaryDirectory(dir=destination) as staging:
                bundle = Path(staging) / "bundle"
                bundle.mkdir(mode=0o700)
                for name, data in zip(FILES, expected):
                    with (bundle / name).open("xb") as stream:
                        os.fchmod(stream.fileno(), 0o600)
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                check(verify(bundle, source.name) == expected)
                bundle.rename(target)
        check(verify(target, source.name) == expected)
        directory_fd = os.open(destination, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
            candidates = sorted((p for p in destination.iterdir() if NAME.fullmatch(p.name)), reverse=True)
            # Keep the just-verified delivery even when an older bundle is retried.
            protected = {target}
            protected.update([p for p in candidates if p != target][:keep - 1])
            for expired in candidates:
                if expired in protected:
                    continue
                try:
                    verify(expired, expired.name)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                # Preserve unrecognized files even in an otherwise valid bundle.
                if {p.name for p in expired.iterdir()} == set(FILES):
                    shutil.rmtree(expired)
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return target
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--keep", type=int, default=14)
    args = parser.parse_args()
    try:
        publish(args.bundle, args.destination, args.keep)
    except (OSError, ValueError, KeyError, TypeError):
        parser.exit(1, "OPENBAO_EXTERNAL_BACKUP=FAIL\n")
    print("OPENBAO_EXTERNAL_BACKUP=PASS")


if __name__ == "__main__":
    main()
