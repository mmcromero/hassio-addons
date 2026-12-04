from __future__ import annotations

import asyncio
import ctypes
import json
import os
import resource
import socket
import subprocess
import sys
import time
from pathlib import Path

from mcp import Client

WORKER = Path(__file__).with_name("mcp_worker.py")
RLIMIT_AS = 512 * 1024 * 1024
RLIMIT_CPU = 30
RLIMIT_FSIZE = 4 * 1024 * 1024
RLIMIT_NOFILE = 64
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


def _preexec(uid: int, gid: int, home: Path):
    def apply() -> None:
        os.setgid(gid)
        os.setuid(uid)
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
        resource.setrlimit(resource.RLIMIT_CPU, (RLIMIT_CPU, RLIMIT_CPU))
        resource.setrlimit(resource.RLIMIT_AS, (RLIMIT_AS, RLIMIT_AS))
        resource.setrlimit(resource.RLIMIT_FSIZE, (RLIMIT_FSIZE, RLIMIT_FSIZE))
        resource.setrlimit(resource.RLIMIT_NOFILE, (RLIMIT_NOFILE, RLIMIT_NOFILE))
        os.umask(0o077)
        os.chdir(home)
    return apply


def _home(root: Path, name: str, uid: int) -> tuple[Path, Path]:
    directory = root / name
    directory.mkdir(mode=0o700)
    os.chown(directory, uid, uid)
    os.chmod(directory, 0o700)
    sentinel = directory / "sentinel.txt"
    sentinel.write_text(name, encoding="utf-8")
    os.chown(sentinel, uid, uid)
    os.chmod(sentinel, 0o600)
    return directory, sentinel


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
            "--port", str(port),
            "--home", str(home),
            "--foreign-sentinel", str(foreign),
        ],
        env=env,
        preexec_fn=_preexec(uid, uid, home),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    ready = home / "ready.json"
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError(f"{name} worker exited early: {process.returncode}")
        if ready.is_file():
            return {"name": name, "uid": uid, "process": process,
                    "url": f"http://127.0.0.1:{port}/mcp",
                    "ready": json.loads(ready.read_text(encoding="utf-8"))}
        time.sleep(0.05)
    process.kill()
    process.wait(timeout=3)
    raise AssertionError(f"{name} worker did not become ready")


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


def test_three_mcp_workers_have_separate_uids_files_and_limits(tmp_path):
    workers = []
    try:
        workers, _ = _three(tmp_path)
        for worker in workers:
            report = worker["ready"]
            assert report["uid"] == worker["uid"]
            assert report["gid"] == worker["uid"]
            assert report["cap_eff"] == 0
            assert report["no_new_privs"] == 1
            assert report["seccomp"] == 2
            assert report["own_file_read"] is True
            assert report["foreign_file_denied"] is True
            assert report["rlimits"] == {
                "cpu": RLIMIT_CPU,
                "as": RLIMIT_AS,
                "fsize": RLIMIT_FSIZE,
                "nofile": RLIMIT_NOFILE,
            }
            assert _call(worker["url"]) == f'{worker["name"]}:{worker["uid"]}'
    finally:
        _stop(workers)


def test_one_worker_crash_does_not_stop_peers_and_can_restart(tmp_path):
    workers = []
    restarted = []
    try:
        workers, homes = _three(tmp_path)
        alpha, beta, gamma = workers
        assert _call(alpha["url"]) == f'alpha:{alpha["uid"]}'
        assert _call(beta["url"]) == f'beta:{beta["uid"]}'
        gamma["process"].kill()
        gamma["process"].wait(timeout=3)
        assert _call(alpha["url"]) == f'alpha:{alpha["uid"]}'
        assert _call(beta["url"]) == f'beta:{beta["uid"]}'
        restart_home, _ = _home(tmp_path, "gamma-restart", gamma["uid"])
        restarted.append(_start("gamma", gamma["uid"], restart_home, homes["alpha"][1]))
        assert _call(restarted[0]["url"]) == f'gamma:{gamma["uid"]}'
    finally:
        _stop(workers + restarted)
