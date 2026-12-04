from __future__ import annotations

import asyncio
import json
import os
import platform
import tempfile
import sys
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import pytest

pytestmark = pytest.mark.skipif(
    platform.machine().lower() not in {"aarch64", "arm64"},
    reason="AArch64 seccomp/network syscall ABI; execute this isolation suite on ARM64",
)

HERE = Path(__file__).resolve().parent
LAUNCHER = HERE / "stdio_launcher.py"
WORKER = HERE / "stdio_worker.py"
RLIMIT_AS_MAX = 1024 * 1024 * 1024
RLIMIT_CPU_MAX = 30
RLIMIT_FSIZE_MAX = 4 * 1024 * 1024
RLIMIT_NOFILE_MAX = 64


def _temp_root():
    temporary = tempfile.TemporaryDirectory(prefix="mcp-stdio-", dir="/tmp")
    root = Path(temporary.name)
    os.chmod(root, 0o711)
    return temporary, root


def _home(root: Path, name: str, uid: int, sentinel_value: str | None = None):
    home = root / name
    home.mkdir(mode=0o700)
    os.chown(home, uid, uid)
    os.chmod(home, 0o700)
    sentinel = home / "sentinel.txt"
    sentinel.write_text(sentinel_value if sentinel_value is not None else name, encoding="utf-8")
    os.chown(sentinel, uid, uid)
    os.chmod(sentinel, 0o600)
    return home, sentinel


def _params(name: str, uid: int, home: Path, foreign: Path) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=[
            str(LAUNCHER),
            "--uid", str(uid),
            "--gid", str(uid),
            "--home", str(home),
            "--worker", str(WORKER),
            "--name", name,
            "--foreign-sentinel", str(foreign),
        ],
        env={
            "HOME": str(home),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
        },
        cwd=str(HERE),
    )


async def _open_worker(name: str, uid: int, home: Path, foreign: Path):
    stack = AsyncExitStack()
    try:
        read, write = await stack.enter_async_context(stdio_client(_params(name, uid, home, foreign)))
        session = await stack.enter_async_context(ClientSession(read, write))
        await asyncio.wait_for(session.initialize(), timeout=15)
        return stack, session
    except Exception:
        await stack.aclose()
        raise


async def _report(session: ClientSession) -> dict:
    result = await asyncio.wait_for(session.call_tool("whoami", arguments={}), timeout=10)
    assert result.content and hasattr(result.content[0], "text")
    return json.loads(result.content[0].text)


def _assert_report(report: dict, name: str, uid: int) -> None:
    assert report["name"] == name
    assert report["uid"] == uid
    assert report["gid"] == uid
    assert report["cap_eff"] == 0
    assert report["no_new_privs"] == 1
    assert report["seccomp"] == 2
    assert report["seccomp_proc_status"] == 2
    assert report["execve_probe_errno"] == 1
    assert report["socket_errno"] == 1
    assert report["connect_errno"] == 1
    assert report["socketpair_inet_errno"] == 1
    assert report["socketpair_unix_ok"] is True
    assert report["network_syscalls_denied"] >= 8
    assert report["network_socket_fd_inherited"] is False
    assert report["own_file_read"] is True
    assert report["foreign_file_denied"] is True
    assert 0 < report["rlimits"]["cpu"] <= RLIMIT_CPU_MAX
    assert 256 * 1024 * 1024 <= report["rlimits"]["as"] <= RLIMIT_AS_MAX
    assert 0 < report["rlimits"]["fsize"] <= RLIMIT_FSIZE_MAX
    assert 16 <= report["rlimits"]["nofile"] <= RLIMIT_NOFILE_MAX


def test_stdio_workers_run_mcp_without_network_syscalls():
    async def run():
        temporary, root = _temp_root()
        names = ("alpha", "beta", "gamma")
        uids = (22001, 22002, 22003)
        homes = {name: _home(root, name, uid) for name, uid in zip(names, uids)}
        stacks = []
        sessions = {}
        try:
            for index, (name, uid) in enumerate(zip(names, uids)):
                foreign = homes[names[(index + 1) % len(names)]][1]
                stack, session = await _open_worker(name, uid, homes[name][0], foreign)
                stacks.append(stack)
                sessions[name] = session

            reports = {}
            for name, uid in zip(names, uids):
                tools = await sessions[name].list_tools()
                assert {tool.name for tool in tools.tools} == {"whoami", "crash"}
                reports[name] = await _report(sessions[name])
                _assert_report(reports[name], name, uid)

            # Workers share the container network namespace, but their seccomp
            # filters deny all IP sockets and network syscalls.
            assert len({reports[name]["network_namespace"] for name in names}) == 1
        finally:
            for stack in reversed(stacks):
                try:
                    await stack.aclose()
                except Exception:
                    pass
            temporary.cleanup()

    asyncio.run(run())


def test_stdio_worker_crash_isolated_and_restartable():
    async def run():
        temporary, root = _temp_root()
        names = ("alpha", "beta", "gamma")
        uids = (22101, 22102, 22103)
        homes = {name: _home(root, name, uid) for name, uid in zip(names, uids)}
        stacks = {}
        sessions = {}
        try:
            for index, (name, uid) in enumerate(zip(names, uids)):
                foreign = homes[names[(index + 1) % len(names)]][1]
                stacks[name], sessions[name] = await _open_worker(name, uid, homes[name][0], foreign)

            alpha_report = await _report(sessions["alpha"])
            beta_report = await _report(sessions["beta"])
            gamma_report = await _report(sessions["gamma"])
            gamma_pid = gamma_report["pid"]

            try:
                await asyncio.wait_for(sessions["gamma"].call_tool("crash", arguments={}), timeout=5)
            except Exception:
                pass
            else:
                raise AssertionError("gamma worker did not crash")

            try:
                await stacks["gamma"].aclose()
            except Exception:
                pass
            for _ in range(40):
                try:
                    os.kill(gamma_pid, 0)
                except ProcessLookupError:
                    break
                await asyncio.sleep(0.05)
            else:
                raise AssertionError("crashed gamma process was not reaped")

            assert (await _report(sessions["alpha"]))["pid"] == alpha_report["pid"]
            assert (await _report(sessions["beta"]))["pid"] == beta_report["pid"]

            restart_home, _ = _home(root, "gamma-restart", uids[2], sentinel_value="gamma")
            restart_stack, restart_session = await _open_worker(
                "gamma", uids[2], restart_home, homes["alpha"][1]
            )
            stacks["gamma-restart"] = restart_stack
            restarted = await _report(restart_session)
            _assert_report(restarted, "gamma", uids[2])
            assert restarted["pid"] != gamma_pid
        finally:
            for stack in reversed(list(stacks.values())):
                try:
                    await stack.aclose()
                except Exception:
                    pass
            temporary.cleanup()

    asyncio.run(run())
