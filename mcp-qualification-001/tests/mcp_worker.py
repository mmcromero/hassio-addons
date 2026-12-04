from __future__ import annotations

import argparse
import asyncio
import ctypes
import errno
import json
import os
import platform
import resource
import sys
from pathlib import Path


def _set_soft_limit(kind: int, requested: int) -> int:
    soft, hard = resource.getrlimit(kind)
    actual = requested if hard == resource.RLIM_INFINITY else min(requested, hard)
    resource.setrlimit(kind, (actual, hard))
    return actual


def _proc_status() -> dict[str, str]:
    wanted = {"Uid", "Gid", "CapEff", "NoNewPrivs", "Seccomp"}
    result = {}
    for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            if key in wanted:
                result[key] = value.strip()
    return result



# Linux 6.18 AArch64 syscall ABI; source:
# torvalds/linux include/uapi/asm-generic/unistd.h, v6.18,
# blob 04e0077fb4c97a4d565da86d3d0d1d243f32336e.
AUDIT_ARCH_AARCH64 = 0xC00000B7
SECCOMP_MODE_FILTER = 2
PR_SET_SECCOMP = 22
PR_GET_SECCOMP = 21
SECCOMP_RET_KILL_PROCESS = 0x80000000
SECCOMP_RET_ERRNO = 0x00050000
SECCOMP_RET_ALLOW = 0x7FFF0000

# Deny high-risk kernel-control, namespace, tracing, keyring and exec syscalls.
# This is a per-worker denylist filter, not a claim of a complete syscall allowlist.
DENIED_SYSCALLS = {
    "umount2": 39, "mount": 40, "pivot_root": 41, "chroot": 51,
    "quotactl": 60, "acct": 89, "unshare": 97, "kexec_load": 104,
    "init_module": 105, "delete_module": 106, "clock_settime": 112,
    "syslog": 116, "ptrace": 117, "reboot": 142,
    "sethostname": 161, "setdomainname": 162, "settimeofday": 170,
    "adjtimex": 171, "add_key": 217, "request_key": 218, "keyctl": 219,
    "execve": 221, "swapon": 224, "swapoff": 225, "perf_event_open": 241,
    "fanotify_init": 262, "fanotify_mark": 263, "name_to_handle_at": 264,
    "open_by_handle_at": 265, "setns": 268, "process_vm_readv": 270,
    "process_vm_writev": 271, "finit_module": 273, "bpf": 280,
    "execveat": 281, "userfaultfd": 282, "kexec_file_load": 294,
    "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427,
    "open_tree": 428, "move_mount": 429, "fsopen": 430, "fsconfig": 431,
    "fsmount": 432, "fspick": 433, "pidfd_getfd": 438,
    "mount_setattr": 442,
}


class _SockFilter(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_ushort),
        ("jt", ctypes.c_ubyte),
        ("jf", ctypes.c_ubyte),
        ("k", ctypes.c_uint32),
    ]


class _SockFprog(ctypes.Structure):
    _fields_ = [
        ("len", ctypes.c_ushort),
        ("filter", ctypes.POINTER(_SockFilter)),
    ]


def _install_seccomp_filter() -> tuple[int, int, int]:
    if platform.machine().lower() not in {"aarch64", "arm64"}:
        raise RuntimeError(f"expected AArch64 worker, got {platform.machine()}")

    # BPF: verify AArch64 ABI; return EPERM for each denied syscall; allow the rest.
    instructions = [
        _SockFilter(0x20, 0, 0, 4),  # BPF_LD | BPF_W | BPF_ABS: seccomp_data.arch
        _SockFilter(0x15, 1, 0, AUDIT_ARCH_AARCH64),  # JEQ: skip KILL only on AArch64
        _SockFilter(0x06, 0, 0, SECCOMP_RET_KILL_PROCESS),
        _SockFilter(0x20, 0, 0, 0),  # seccomp_data.nr
    ]
    for syscall_number in sorted(set(DENIED_SYSCALLS.values())):
        instructions.append(_SockFilter(0x15, 0, 1, syscall_number))
        instructions.append(_SockFilter(0x06, 0, 0, SECCOMP_RET_ERRNO | errno.EPERM))
    instructions.append(_SockFilter(0x06, 0, 0, SECCOMP_RET_ALLOW))

    filters = (_SockFilter * len(instructions))(*instructions)
    program = _SockFprog(len(instructions), filters)
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = [
        ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p,
        ctypes.c_ulong, ctypes.c_ulong,
    ]
    libc.prctl.restype = ctypes.c_int
    pointer = ctypes.cast(ctypes.pointer(program), ctypes.c_void_p)
    if libc.prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, pointer, 0, 0) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), "PR_SET_SECCOMP")

    mode = libc.prctl(PR_GET_SECCOMP, 0, 0, 0, 0)
    if mode != SECCOMP_MODE_FILTER:
        raise RuntimeError(f"seccomp filter mode mismatch: {mode}")

    # Harmless probe: execve points to a deliberately nonexistent path.
    # The filter must return EPERM before the kernel can return ENOENT/EFAULT.
    probe_path = ctypes.create_string_buffer(b"/__mcp_seccomp_probe_missing__")
    libc.syscall.restype = ctypes.c_long
    ctypes.set_errno(0)
    probe_result = libc.syscall(
        DENIED_SYSCALLS["execve"],
        ctypes.cast(probe_path, ctypes.c_void_p),
        ctypes.c_void_p(),
        ctypes.c_void_p(),
    )
    probe_errno = ctypes.get_errno()
    if probe_result != -1 or probe_errno != errno.EPERM:
        raise RuntimeError(
            f"seccomp denylist probe failed: result={probe_result}, errno={probe_errno}"
        )
    return mode, probe_errno, len(set(DENIED_SYSCALLS.values()))


async def _serve(args: argparse.Namespace) -> None:
    # Start as container root, then irreversibly drop to the worker's own UID/GID.
    os.setgid(args.gid)
    os.setuid(args.uid)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    os.umask(0o077)
    os.chdir(args.home)

    limits = {
        "cpu": _set_soft_limit(resource.RLIMIT_CPU, 30),
        "as": _set_soft_limit(resource.RLIMIT_AS, 1024 * 1024 * 1024),
        "fsize": _set_soft_limit(resource.RLIMIT_FSIZE, 4 * 1024 * 1024),
        "nofile": _set_soft_limit(resource.RLIMIT_NOFILE, 64),
    }

    # Import the application stack only after the privilege drop.
    import uvicorn
    from mcp.server import MCPServer

    seccomp_mode, seccomp_probe_errno, seccomp_denied_count = _install_seccomp_filter()
    home = Path(args.home)
    own_value = (home / "sentinel.txt").read_text(encoding="utf-8")
    try:
        Path(args.foreign_sentinel).read_text(encoding="utf-8")
        foreign_denied = False
    except PermissionError:
        foreign_denied = True

    status = _proc_status()
    server = MCPServer(args.name)

    def whoami() -> str:
        return f"{args.name}:{os.getuid()}"

    server.add_tool(whoami, name="whoami")
    app = server.streamable_http_app(json_response=True)
    instance = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=args.port,
                       log_level="critical", access_log=False)
    )
    task = asyncio.create_task(instance.serve())
    for _ in range(400):
        if instance.started:
            break
        if task.done():
            await task
            raise RuntimeError("HTTP server exited before startup")
        await asyncio.sleep(0.025)
    else:
        raise RuntimeError("HTTP server startup timeout")

    report = {
        "name": args.name,
        "uid": os.getuid(),
        "gid": os.getgid(),
        "own_file_read": own_value == args.name,
        "foreign_file_denied": foreign_denied,
        "cap_eff": int(status.get("CapEff", "0"), 16),
        "no_new_privs": int(status.get("NoNewPrivs", "0")),
        "seccomp": seccomp_mode,
        "seccomp_proc_status": int(status.get("Seccomp", "0")),
        "seccomp_probe_errno": seccomp_probe_errno,
        "seccomp_denied_syscalls": seccomp_denied_count,
        "seccomp_install_mode": seccomp_mode,
        "rlimits": limits,
        "network_namespace": os.readlink("/proc/self/ns/net"),
        "apparmor_profile": Path("/proc/self/attr/current").read_text(encoding="utf-8").strip(),
    }
    (home / "ready.json").write_text(json.dumps(report), encoding="utf-8")
    await task


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--uid", required=True, type=int)
    parser.add_argument("--gid", required=True, type=int)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--home", required=True)
    parser.add_argument("--foreign-sentinel", required=True)
    try:
        asyncio.run(_serve(parser.parse_args()))
    except Exception as exc:
        print(f"WORKER_START_FAILED={type(exc).__name__}:{exc}", file=sys.stderr, flush=True)
        raise


if __name__ == "__main__":
    main()
