from __future__ import annotations

import asyncio
import json
import os
import platform
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from mcp import Client
import pytest

pytestmark = pytest.mark.skipif(
    platform.machine().lower() not in {"aarch64", "arm64"},
    reason="AArch64 seccomp ABI; execute this isolation suite on ARM64",
)

WORKER = Path(__file__).with_name("mcp_worker.py")
RLIMIT_AS_MAX = 1024 * 1024 * 1024
RLIMIT_CPU_MAX = 30
RLIMIT_FSIZE_MAX = 4 * 1024 * 1024
RLIMIT_NOFILE_MAX = 64
DENIED_CAPS = (12, 16, 17, 19, 21, 22, 25)


def _status() -> dict[str, str]:
    result = {}
    for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            result[key] = value.strip()
    return result


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _home(root: Path, name: str, uid: int, sentinel_value: str | None = None) -> tuple[Path, Path]:
    directory = root / name
    directory.mkdir(mode=0o700)
    os.chown(directory, uid, uid)
    os.chmod(directory, 0o700)
    sentinel = directory / "sentinel.txt"
    sentinel.write_text(sentinel_value if sentinel_value is not None else name, encoding="utf-8")
    os.chown(sentinel, uid, uid)
    os.chmod(sentinel, 0o600)
    return directory, sentinel


def _temp_root():
    temporary = tempfile.TemporaryDirectory(prefix="mcp-qualification-", dir="/tmp")
    root = Path(temporary.name)
    os.chmod(root, 0o711)
    return temporary, root


def _start(name: str, uid: int, home: Path, foreign: Path):
    port = _free_port()
    env = os.environ.copy()
    env.update({
        "HOME": str(home),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
    })
    process = subprocess.Popen(
        [
            sys.executable, str(WORKER),
            "--name", name,
            "--uid", str(uid),
            "--gid", str(uid),
            "--port", str(port),
            "--home", str(home),
            "--foreign-sentinel", str(foreign),
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        close_fds=True,
    )
    ready = home / "ready.json"
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if process.poll() is not None:
            _, stderr = process.communicate(timeout=2)
            raise AssertionError(f"{name} worker exited early: {stderr}")
        if ready.is_file():
            return {"name": name, "uid": uid, "process": process,
                    "url": f"http://127.0.0.1:{port}/mcp",
                    "ready": json.loads(ready.read_text(encoding="utf-8"))}
        time.sleep(0.05)
    process.terminate()
    try:
        _, stderr = process.communicate(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        _, stderr = process.communicate(timeout=3)
    raise AssertionError(f"{name} worker did not become ready: {stderr}")


def _stop(workers) -> None:
    for worker in workers:
        process = worker["process"]
        if process.poll() is None:
            process.terminate()
    for worker in workers:
        process = worker["process"]
        if process.poll() is None:
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


def _call(url: str) -> str:
    async def run() -> str:
        async with Client(url, mode="auto") as client:
            result = await client.call_tool("whoami", {})
            assert not result.is_error
            return result.structured_content["result"]
    return asyncio.run(run())


def _three(root: Path):
    os.chmod(root, 0o711)
    names = ("alpha", "beta", "gamma")
    uids = (21001, 21002, 21003)
    homes = {}
    for name, uid in zip(names, uids):
        homes[name] = _home(root, name, uid)
    workers = []
    for index, (name, uid) in enumerate(zip(names, uids)):
        foreign = homes[names[(index + 1) % len(names)]][1]
        workers.append(_start(name, uid, homes[name][0], foreign))
    return workers, homes


def test_container_has_no_high_risk_caps_or_host_control_mounts():
    assert os.geteuid() == 0, "temporary harness must run as container root to create isolated UIDs"
    status = _status()
    caps = int(status["CapEff"], 16)
    assert all((caps & (1 << bit)) == 0 for bit in DENIED_CAPS)
    mounts = [line.split(" ")[4] for line in Path("/proc/self/mountinfo").read_text().splitlines()]
    forbidden = ("/config", "/ssl", "/share", "/media", "/backup",
                 "/run/hassio", "/var/run/docker.sock")
    assert not any(mp == path or mp.startswith(path + "/")
                   for mp in mounts for path in forbidden)
    assert not Path("/var/run/docker.sock").exists()
    print("MCP_CONTAINER_SECURITY_REPORT=" + json.dumps({
        "cap_eff": caps,
        "seccomp": int(status.get("Seccomp", "0")),
        "apparmor_profile": Path("/proc/self/attr/current").read_text(encoding="utf-8").strip(),
    }, sort_keys=True), flush=True)


def test_three_mcp_workers_have_separate_uids_files_and_limits():
    temporary, root = _temp_root()
    workers = []
    try:
        workers, _ = _three(root)
        for worker in workers:
            report = worker["ready"]
            assert report["uid"] == worker["uid"]
            assert report["gid"] == worker["uid"]
            assert report["cap_eff"] == 0
            assert report["no_new_privs"] == 1
            assert report["seccomp"] in (0, 2)
            print("MCP_WORKER_SECURITY_REPORT=" + json.dumps(report, sort_keys=True), flush=True)
            assert report["seccomp_install_mode"] == 2
            assert report["seccomp_probe_errno"] == 1  # EPERM from explicit execve deny rule
            assert report["seccomp_denied_syscalls"] >= 40
            assert report["own_file_read"] is True
            assert report["foreign_file_denied"] is True
            assert 0 < report["rlimits"]["cpu"] <= RLIMIT_CPU_MAX
            assert 256 * 1024 * 1024 <= report["rlimits"]["as"] <= RLIMIT_AS_MAX
            assert 0 < report["rlimits"]["fsize"] <= RLIMIT_FSIZE_MAX
            assert 16 <= report["rlimits"]["nofile"] <= RLIMIT_NOFILE_MAX
            assert _call(worker["url"]) == f'{worker["name"]}:{worker["uid"]}'
    finally:
        _stop(workers)
        temporary.cleanup()


def test_one_worker_crash_does_not_stop_peers_and_can_restart():
    temporary, root = _temp_root()
    workers = []
    restarted = []
    try:
        workers, homes = _three(root)
        alpha, beta, gamma = workers
        assert _call(alpha["url"]) == f'alpha:{alpha["uid"]}'
        assert _call(beta["url"]) == f'beta:{beta["uid"]}'
        gamma["process"].kill()
        gamma["process"].wait(timeout=3)
        assert _call(alpha["url"]) == f'alpha:{alpha["uid"]}'
        assert _call(beta["url"]) == f'beta:{beta["uid"]}'
        restart_home, _ = _home(root, "gamma-restart", gamma["uid"], sentinel_value="gamma")
        restarted.append(_start("gamma", gamma["uid"], restart_home, homes["alpha"][1]))
        assert restarted[0]["ready"]["own_file_read"] is True
        assert _call(restarted[0]["url"]) == f'gamma:{gamma["uid"]}'
    finally:
        _stop(workers + restarted)
        temporary.cleanup()
