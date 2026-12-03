"""Initialize a sealed OpenBao once, delivering only OpenPGP-encrypted custody material."""

import argparse
import base64
import hashlib
import json
import os
import stat
from pathlib import Path

from provision import check
from runtime import Client


def public_key(path):
    with path.open("rb") as key:
        data = key.read(65537)
    # OpenBao expects base64 of a binary exported public keyring.
    check(0 < len(data) <= 65536 and packet_tag(data) == 6)
    return data


def packet_tag(data):
    check(data and data[0] & 0x80)
    return data[0] & 0x3F if data[0] & 0x40 else (data[0] >> 2) & 0x0F


def primary_key_digest(data):
    """Compare primary key bodies, independent of names, signatures and framing."""
    check(packet_tag(data) == 6 and len(data) >= 3)
    initial = data[0]
    if initial & 0x40:
        length = data[1]
        if length < 192:
            start = 2
        elif length < 224:
            length = ((length - 192) << 8) + data[2] + 192
            start = 3
        else:
            check(length == 255 and len(data) >= 6)
            length = int.from_bytes(data[2:6], "big")
            start = 6
    else:
        length_type = initial & 3
        check(length_type != 3)
        start = 1 + (1 << length_type)
        check(len(data) >= start)
        length = int.from_bytes(data[1:start], "big")
    check(0 < length <= len(data) - start)
    return hashlib.sha256(data[start:start + length]).hexdigest()


def validate_ciphertext(value):
    check(isinstance(value, str))
    check(packet_tag(base64.b64decode(value, validate=True)) == 1)
    return value


def write_private(directory_fd, name, data):
    # Publish complete, fsynced records without replacing a previous receipt.
    from secrets import token_hex
    tmp = ".receipt-" + token_hex(16)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                 dir_fd=directory_fd)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            json.dump(data, stream, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp, name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        os.fsync(directory_fd)
    finally:
        os.unlink(tmp, dir_fd=directory_fd)


def read_receipt(directory_fd, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    with os.fdopen(fd, "rb") as stream:
        s = os.fstat(stream.fileno())
        check(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077)
        check(0 < s.st_size <= 131072)
        return json.loads(stream.read(131073))


def initialize(client, directory, share_keys, root_key, threshold, *, single_owner=False):
    if single_owner:
        check(len(share_keys) == threshold == 1)
    else:
        check(3 <= len(share_keys) <= 5 and 2 <= threshold < len(share_keys))
    keys = [public_key(path) for path in (*share_keys, root_key)]
    digests = [primary_key_digest(key) for key in keys]
    if single_owner:
        check(len(set(digests)) == 1)
    else:
        check(len(set(digests)) == len(digests))
    payload = {
        "secret_shares": len(share_keys), "secret_threshold": threshold,
        "pgp_keys": [base64.b64encode(key).decode("ascii") for key in keys[:-1]],
        "root_token_pgp_key": base64.b64encode(keys[-1]).decode("ascii"),
    }
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        status = os.fstat(directory_fd)
        check(stat.S_ISDIR(status.st_mode) and status.st_uid == os.getuid() and status.st_mode & 0o077 == 0)
        check(client.request("sys/init").get("initialized") is False)
        intent = {"version": 2, "shares": len(share_keys), "threshold": threshold,
                  "primary_key_sha256": digests}
        records = {name for name in os.listdir(directory_fd) if not name.startswith(".receipt-")}
        check(records <= {"initialization-intent.json"})
        if records:
            check(read_receipt(directory_fd, "initialization-intent.json") == intent)
        else:
            write_private(directory_fd, "initialization-intent.json", intent)
        # A durable dispatch marker deliberately errs on the side of ambiguity.
        write_private(directory_fd, "initialization-dispatched.json", {"version": 2})
        result = client.put("sys/init", None, payload)
        shares = result["keys_base64"]
        check(isinstance(shares, list) and len(shares) == len(share_keys))
        bundle = {"shares": [validate_ciphertext(value) for value in shares],
                  "initial_root_token": validate_ciphertext(result["root_token"])}
        write_private(directory_fd, ".custody-pending.json", bundle)
        os.rename(".custody-pending.json", "custody.json", src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable", action="store_true")
    parser.add_argument("--ca-directory", type=Path, required=True)
    parser.add_argument("--custody-directory", type=Path, required=True)
    parser.add_argument("--share-key", type=Path, action="append", required=True)
    parser.add_argument("--root-key", type=Path, required=True)
    parser.add_argument("--threshold", type=int, required=True)
    parser.add_argument("--single-owner", action="store_true", help="Explicit owner-only 1/1 recovery; same public key for share and initial root")
    args = parser.parse_args()
    try:
        check(args.enable)
        initialize(Client(8200, args.ca_directory), args.custody_directory,
                   args.share_key, args.root_key, args.threshold, single_owner=args.single_owner)
    except Exception:
        print("OPENBAO_CUSTODY_INIT=FAIL_CHECK_INIT_AND_INTENT", flush=True)
        return 1
    print("OPENBAO_CUSTODY_INIT=PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
