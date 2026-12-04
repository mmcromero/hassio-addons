from __future__ import annotations

import argparse
import ctypes
import errno
import json
import os
import platform
import resource
import sys
from pathlib import Path

from mcp.server import MCPServer
from mcp_worker import (
    AUDIT_ARCH_AARCH64,
    DENIED_SYSCALLS,
    SECCOMP_MODE_FILTER,
    SECCOMP_RET_ALLOW,
    SECCOMP_RET_ERRNO,
    SECCOMP_RET_KILL_PROCESS,
    PR_SET_SECCOMP,
    PR_GET_SECCOMP,
    _SockFilter,
    _SockFprog,
)

NETWORK_SYSCALLS = {
    "socket": 198, "bind": 200, "listen": 201, "accept": 202,
    "connect": 203, "accept4": 242, "recvmmsg": 243, "sendmmsg": 269,
}
SYS_SOCKETPAIR = 199
AF_UNIX = 1
AF_INET = 2
SOCK_STREAM = 1


def _has_inherited_socket_fd() -> bool:
    for entry in Path("/proc/self/fd").iterdir():
        try:
            if os.readlink(entry).startswith("socket:["):
                return True
        except OSError:
            continue
    return False


def _proc_status() -> dict[str, str]:
    wanted = {"Uid", "Gid", "CapEff", "NoNewPrivs", "Seccomp"}
    result = {}
    for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            if key in wanted:
                result[key] = value.strip()
    return result


def _install_stdio_filter() -> tuple[int, dict[str, int | bool]]:
    if platform.machine().lower() not in {"aarch64", "arm64"}:
        raise RuntimeError(f"expected AArch64 worker, got {platform.machine()}")

    denied = dict(DENIED_SYSCALLS)
    denied.update(NETWORK_SYSCALLS)
    instructions = [
        _SockFilter(0x20, 0, 0, 4),  # seccomp_data.arch
        _SockFilter(0x15, 1, 0, AUDIT_ARCH_AARCH64),
        _SockFilter(0x06, 0, 0, SECCOMP_RET_KILL_PROCESS),
        _SockFilter(0x20, 0, 0, 0),  # seccomp_data.nr
    ]
    for number in sorted(set(denied.values())):
        instructions.append(_SockFilter(0x15, 0, 1, number))
        instructions.append(_SockFilter(0x06, 0, 0, SECCOMP_RET_ERRNO | errno.EPERM))

    # socketpair is allowed only for AF_UNIX, needed by asyncio's local wakeup pipe.
    # All IP socket creation and all network operations above are denied.
    instructions.extend([
        _SockFilter(0x15, 0, 3, SYS_SOCKETPAIR),
        _SockFilter(0x20, 0, 0, 16),  # seccomp_data.args[0], socket domain
        _SockFilter(0x15, 1, 0, AF_UNIX),
        _SockFilter(0x06, 0, 0, SECCOMP_RET_ERRNO | errno.EPERM),
        _SockFilter(0x06, 0, 0, SECCOMP_RET_ALLOW),
    ])
    filters = (_SockFilter * len(instructions))(*instructions)
    program = _SockFprog(len(instructions), filters)
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
    libc.prctl.restype = ctypes.c_int
    pointer = ctypes.cast(ctypes.pointer(program), ctypes.c_void_p)
    if libc.prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, pointer, 0, 0) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), "PR_SET_SECCOMP")
    mode = libc.prctl(PR_GET_SECCOMP, 0, 0, 0, 0)
    if mode != SECCOMP_MODE_FILTER:
        raise RuntimeError(f"Seccomp mode mismatch: {mode}")

    libc.syscall.restype = ctypes.c_long

    def probe(number: int, *args) -> tuple[int, int]:
        ctypes.set_errno(0)
        result = libc.syscall(number, *args)
        return int(result), ctypes.get_errno()

    socket_result, socket_errno = probe(198, AF_INET, SOCK_STREAM, 0)
    connect_result, connect_errno = probe(203, -1, ctypes.c_void_p(), 0)
    inet_fds = (ctypes.c_int * 2)()
    inet_pair_result, inet_pair_errno = probe(
        SYS_SOCKETPAIR, AF_INET, SOCK_STREAM, 0, ctypes.byref(inet_fds)
    )
    unix_fds = (ctypes.c_int * 2)()
    unix_pair_result, unix_pair_errno = probe(
        SYS_SOCKETPAIR, AF_UNIX, SOCK_STREAM, 0, ctypes.byref(unix_fds)
    )
    if unix_pair_result == 0:
        os.close(unix_fds[0])
        os.close(unix_fds[1])

    probe_path = ctypes.create_string_buffer(b"/__mcp_seccomp_probe_missing__")
    execve_result, execve_errno = probe(
        DENIED_SYSCALLS["execve"],
        ctypes.cast(probe_path, ctypes.c_void_p),
        ctypes.c_void_p(),
        ctypes.c_void_p(),
    )
    if socket_result != -1 or socket_errno != errno.EPERM:
        raise RuntimeError(f"socket probe not denied: {socket_result}/{socket_errno}")
    if connect_result != -1 or connect_errno != errno.EPERM:
        raise RuntimeError(f"connect probe not denied: {connect_result}/{connect_errno}")
    if inet_pair_result != -1 or inet_pair_errno != errno.EPERM:
        raise RuntimeError(f"AF_INET socketpair probe not denied: {inet_pair_result}/{inet_pair_errno}")
    if unix_pair_result != 0:
        raise RuntimeError(f"AF_UNIX socketpair not allowed: {unix_pair_result}/{unix_pair_errno}")
    if execve_result != -1 or execve_errno != errno.EPERM:
        raise RuntimeError(f"execve probe not denied: {execve_result}/{execve_errno}")

    report = {
        "seccomp_mode": mode,
        "execve_probe_errno": execve_errno,
        "socket_errno": socket_errno,
        "connect_errno": connect_errno,
        "socketpair_inet_errno": inet_pair_errno,
        "socketpair_unix_ok": unix_pair_result == 0,
        "network_syscalls_denied": len(NETWORK_SYSCALLS),
    }
    return mode, report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--home", required=True)
    parser.add_argument("--foreign-sentinel", required=True)
    args = parser.parse_args()

    home = Path(args.home)
    own_file_read = (home / "sentinel.txt").read_text(encoding="utf-8") == args.name
    try:
        Path(args.foreign_sentinel).read_text(encoding="utf-8")
        foreign_file_denied = False
    except PermissionError:
        foreign_file_denied = True

    inherited_socket_fd = _has_inherited_socket_fd()
    mode, probes = _install_stdio_filter()
    status = _proc_status()
    limits = {
        "cpu": resource.getrlimit(resource.RLIMIT_CPU)[0],
        "as": resource.getrlimit(resource.RLIMIT_AS)[0],
        "fsize": resource.getrlimit(resource.RLIMIT_FSIZE)[0],
        "nofile": resource.getrlimit(resource.RLIMIT_NOFILE)[0],
    }
    report = {
        "name": args.name,
        "pid": os.getpid(),
        "uid": os.getuid(),
        "gid": os.getgid(),
        "own_file_read": own_file_read,
        "foreign_file_denied": foreign_file_denied,
        "cap_eff": int(status.get("CapEff", "0"), 16),
        "no_new_privs": int(status.get("NoNewPrivs", "0")),
        "seccomp": mode,
        "seccomp_proc_status": int(status.get("Seccomp", "0")),
        "rlimits": limits,
        "network_namespace": os.readlink("/proc/self/ns/net"),
        "network_socket_fd_inherited": inherited_socket_fd,
        **probes,
    }

    server = MCPServer(args.name)

    def whoami() -> str:
        return json.dumps(report, sort_keys=True)

    def crash() -> str:
        os._exit(17)

    server.add_tool(whoami, name="whoami")
    server.add_tool(crash, name="crash")
    print(f"STDIO_WORKER_READY name={args.name} uid={os.getuid()} seccomp={mode}", file=sys.stderr, flush=True)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
