from __future__ import annotations

import argparse
import ctypes
import os
import resource
import sys


def set_soft_limit(kind: int, requested: int) -> int:
    soft, hard = resource.getrlimit(kind)
    actual = requested if hard == resource.RLIM_INFINITY else min(requested, hard)
    resource.setrlimit(kind, (actual, hard))
    return actual


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--uid", required=True, type=int)
    parser.add_argument("--gid", required=True, type=int)
    parser.add_argument("--home", required=True)
    parser.add_argument("--worker", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--foreign-sentinel", required=True)
    args = parser.parse_args()

    os.setgid(args.gid)
    os.setuid(args.uid)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    set_soft_limit(resource.RLIMIT_CPU, 30)
    set_soft_limit(resource.RLIMIT_AS, 1024 * 1024 * 1024)
    set_soft_limit(resource.RLIMIT_FSIZE, 4 * 1024 * 1024)
    set_soft_limit(resource.RLIMIT_NOFILE, 64)
    os.umask(0o077)
    os.chdir(args.home)

    os.execv(
        sys.executable,
        [
            sys.executable, args.worker,
            "--name", args.name,
            "--home", args.home,
            "--foreign-sentinel", args.foreign_sentinel,
        ],
    )


if __name__ == "__main__":
    main()
