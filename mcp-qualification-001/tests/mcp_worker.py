from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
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
        "seccomp": int(status.get("Seccomp", "0")),
        "rlimits": limits,
        "network_namespace": os.readlink("/proc/self/ns/net"),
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
