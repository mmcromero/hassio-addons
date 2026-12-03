"""Run opt-in encrypted backup from the add-on's supervised runtime."""

import argparse
import io
import json
import ssl
import urllib.parse
import urllib.request
import os
import signal
import stat
from pathlib import Path
from threading import Event

from backup_job import run_job
from provision import check
from runtime import Client, NoRedirect
from service_identity import ServiceIdentity


def open_private(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    stream = os.fdopen(fd, encoding="utf8")
    try:
        status = os.fstat(stream.fileno())
        check(stat.S_ISREG(status.st_mode) and status.st_uid == os.getuid()
              and status.st_mode & 0o077 == 0 and 0 < status.st_size <= 4096)
    except BaseException:
        stream.close()
        raise
    return stream


def attempt(config_path):
    with open_private(config_path) as source:
        config = json.load(source)
    required = {"recipient", "staging", "ca", "destination", "mount_source"}
    credentials = set(config) - required - {"alert_origin", "alert_ca", "interval_seconds"}
    check(required <= set(config) and credentials in ({"token_file"}, {"role_id_file", "secret_id_file"}, {"jwt_key_file"}))
    check(("alert_origin" in config) == ("alert_ca" in config))
    args = argparse.Namespace(enable=True, address="https://localhost:8200", keep=14)
    for name in required - {"mount_source"}:
        value = Path(config[name])
        check(value.is_absolute())
        setattr(args, name, value)
    args.mount_source = config["mount_source"]
    try:
        if "token_file" in credentials:
            with open_private(Path(config["token_file"])) as token:
                run_job(args, token)
        elif "jwt_key_file" in credentials:
            key = Path(config["jwt_key_file"])
            check(key.is_absolute())
            identity = ServiceIdentity(Client(8200, args.ca.parent, ca_file=args.ca), "snapshot", key)
            with identity.token() as token:
                run_job(args, io.StringIO(token))
        else:
            client = Client(8200, args.ca.parent, ca_file=args.ca)
            with open_private(Path(config["role_id_file"])) as role, open_private(Path(config["secret_id_file"])) as secret:
                auth = client.put("auth/credential-backup/login", None, {
                    "role_id": role.read().strip(), "secret_id": secret.read().strip(),
                })["auth"]
            token = auth["client_token"]
            try:
                check(0 < auth["lease_duration"] <= 180)
                run_job(args, io.StringIO(token))
            finally:
                client.put("auth/token/revoke-self", token, {})
    except Exception:
        notify(config, "FAIL")
        raise
    notify(config, "PASS")


def notify(config, state):
    if "alert_origin" not in config:
        return
    try:
        target = urllib.parse.urlsplit(config["alert_origin"])
        check(target.scheme == "https" and target.hostname and
              not (target.username or target.password or target.query or target.fragment))
        context = ssl.create_default_context(cafile=config["alert_ca"])
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        http = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                          urllib.request.HTTPSHandler(context=context))
        request = urllib.request.Request(
            config["alert_origin"], data=json.dumps({"event": "openbao-backup", "status": state}).encode("ascii"),
            headers={"Content-Type": "application/json"},
        )
        with http.open(request, timeout=5) as response:
            check(200 <= response.status < 300)
    except Exception:
        print("OPENBAO_BACKUP_ALERT=FAIL", flush=True)


def schedule(config_path, interval, stop):
    check(type(interval) is int and 60 <= interval <= 86400)
    # First attempt follows one full scheduling interval.
    while not stop.wait(interval):
        try:
            attempt(config_path)
        except Exception:
            print("OPENBAO_BACKUP_SCHEDULE=FAIL", flush=True)
        else:
            print("OPENBAO_BACKUP_SCHEDULE=PASS", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--interval", type=int, default=None)
    args = parser.parse_args()
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    with open_private(args.config) as source:
        interval = json.load(source).get("interval_seconds", 86400)
    check(type(interval) is int and 60 <= interval <= 86400)
    schedule(args.config, args.interval if args.interval is not None else interval, stop)


if __name__ == "__main__":
    main()
