"""Opt-in snapshot and delivery command for an external scheduler."""

import argparse
import os
import sys
from pathlib import Path

from backup_delivery import publish
from provision import check
from snapshot_backup import save


def require_mount(destination, source):
    """Require an explicit mount point and exact source, not an underlying directory."""
    path = destination.resolve(strict=True)
    check(path == destination and source and not any(char.isspace() for char in str(path) + source))
    matches = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        local, remote = line.split(" - ", 1)
        fields, filesystem = local.split(), remote.split()
        if fields[4] == str(path):
            matches.append((fields[0], filesystem[0], filesystem[1]))
    check(len(matches) == 1)
    mount_id, filesystem_type, actual_source = matches[0]
    check(filesystem_type not in ("tmpfs", "overlay", "ramfs") and actual_source == source)
    return mount_id


def run_job(args, stdin):
    check(args.enable)
    mount = require_mount(args.destination, args.mount_source)
    token = stdin.readline(4097).strip()
    check(0 < len(token) <= 4096)
    bundle, _ = save(token, args.recipient, args.staging, args.ca, args.address)
    del token
    check(require_mount(args.destination, args.mount_source) == mount)
    publish(bundle, args.destination, args.keep)
    check(require_mount(args.destination, args.mount_source) == mount)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable", action="store_true")
    parser.add_argument("--recipient", type=Path, required=True)
    parser.add_argument("--staging", type=Path, required=True)
    parser.add_argument("--ca", type=Path, required=True)
    parser.add_argument("--address", default="https://localhost:8200")
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--mount-source", required=True)
    parser.add_argument("--keep", type=int, default=14)
    args = parser.parse_args()
    try:
        run_job(args, sys.stdin)
    except Exception:
        print("OPENBAO_BACKUP_JOB=FAIL", file=sys.stderr)
        return 1
    print("OPENBAO_BACKUP_JOB=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
