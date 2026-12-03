"""Real OpenBao initialization and encrypted recovery with disposable keys."""

import base64
import json
import subprocess
import tempfile
from pathlib import Path

from init_custody import initialize, primary_key_digest
from runtime import Client, configure, start, stop, tls, unseal


def gpg(home, *args, data=None):
    return subprocess.run(["gpg", "--homedir", str(home), "--batch", "--pinentry-mode", "loopback",
                           "--passphrase", "", *args],
                          input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout


def qualify(root):
    home = root / "gpg"
    home.mkdir(mode=0o700)
    keys = []
    for number in range(4):
        name = f"Disposable Custody {number} <custody{number}@example.invalid>"
        gpg(home, "--quick-generate-key", name, "rsa2048", "encr", "1d")
        key = root / f"public-{number}.pgp"
        key.write_bytes(gpg(home, "--export", name))
        keys.append(key)
    original = keys[0].read_bytes()
    assert primary_key_digest(original) == primary_key_digest(original + original)
    cert = root / "tls"
    tls(cert)
    client = Client(18540, cert)
    cfg = configure(root / "raft", cert, 18540)
    custody = root / "custody"
    custody.mkdir(mode=0o700)
    process = start(cfg, client)
    try:
        initialize(client, custody, keys[:3], keys[3], 2)
        envelope = json.loads((custody / "custody.json").read_text())
        assert (custody / "custody.json").stat().st_mode & 0o077 == 0
        try:
            initialize(client, custody, keys[:3], keys[3], 2)
        except ValueError:
            pass
        else:
            raise AssertionError("reinitialization accepted")
        shares = [gpg(home, "--decrypt", data=base64.b64decode(cipher)).decode("ascii")
                  for cipher in envelope["shares"][:2]]
        # PGP wraps raw shares, encoded by gpg in the fixture at the API boundary.
        token = gpg(home, "--decrypt", data=base64.b64decode(envelope["initial_root_token"])).decode("ascii")
        unseal(client, shares)
        client.request("sys/mounts", token)
        stop(process)
        process = start(cfg, client)
        assert client.request("sys/seal-status")["sealed"] is True
        unseal(client, shares)
        client.request("sys/mounts", token)
    finally:
        stop(process)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        qualify(Path(tmp))
    print("OPENBAO_ENCRYPTED_CUSTODY_RESTART=PASS")
