from __future__ import annotations

import argparse
import asyncio
import json
import os
import resource
from pathlib import Path

import uvicorn
from mcp.server import MCPServer


def proc_status() -> dict[str, str]:
    wanted = {"Uid", "Gid", "CapEff", "NoNewPrivs", "Seccomp"}
    result: dict[str, str] = {}
    for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        if key in wanted:
            result[key] = value.strip()
    return result


async def serve(args: argparse.Namespace) -> None:
    home = Path(args.home)
    own_value = (home / "sentinel.txt").read_text(encoding="utf-8")
    try:
        Path(args.foreign_sentinel).read_text(encoding="utf-8")
        foreign_denied = False
    except PermissionError:
        foreign_denied = True

    status = proc_status()
    limits = {
        "cpu": resource.getrlimit(resource.RLIMIT_CPU)[0],
        "as": resource.getrlimit(resource.RLIMIT_AS)[0],
        "fsize": resource.getrlimit(resource.RLIMIT_FSIZE)[0],
        "nofile": resource.getrlimit(resource.RLIMIT_NOFILE)[0],
    }

    server = MCPServer(args.name)

    def whoami() -> str:
        return f"{args.name}:{os.getuid()}"

    server.add_tool(whoami, name="whoami")
    app = server.streamable_http_app(json_response=True)
    instance = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=args.port,
            log_level="critical",
            access_log=False,
        )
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
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--home", required=True)
    parser.add_argument("--foreign-sentinel", required=True)
    asyncio.run(serve(parser.parse_args()))


if __name__ == "__main__":
    main()
