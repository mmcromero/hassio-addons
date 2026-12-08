"""Install only the named binary from a digest-pinned official release."""
import hashlib
import io
import os
from pathlib import Path
import platform
from urllib.request import urlopen
from zipfile import ZipFile

VERSION = "v0.0.21"
DIGESTS = {
    "amd64": "fa53182b766aeaceb652d86aee291c48daf7b90b5d73586dba370f4c1801325e",
    "arm64": "164b757ee0c0389508e6e17e129b0080f7733d8b3108e0bd1d7fe31e01016f97",
}
MAX_ASSET_BYTES = 100 * 1024 * 1024


def verify_and_install(asset: bytes, arch: str, dest: Path) -> None:
    if len(asset) > MAX_ASSET_BYTES or hashlib.sha256(asset).hexdigest() != DIGESTS[arch]:
        raise ValueError("Official tunnel-client archive checksum mismatch")
    with ZipFile(io.BytesIO(asset)) as archive:
        names = [name for name in archive.namelist() if name.rsplit("/", 1)[-1] == "tunnel-client-runtime"]
        if len(names) != 1:
            raise ValueError("Expected exactly one tunnel-client executable")
        dest.mkdir(parents=True, exist_ok=True)
        binary = dest / "tunnel-client"
        binary.write_bytes(archive.read(names[0]))
        binary.chmod(0o755)
        for name in archive.namelist():
            filename = name.rsplit("/", 1)[-1]
            if filename in {"LICENSE", "NOTICE"} or filename.endswith(("-licenses.txt", ".spdx.json")):
                (dest / filename).write_bytes(archive.read(name))


def target_arch() -> str:
    supplied = os.environ.get("TARGETARCH")
    if supplied:
        return supplied
    return {"aarch64": "arm64", "x86_64": "amd64"}.get(platform.machine(), "")


def main() -> None:
    arch = target_arch()
    if arch not in DIGESTS:
        raise ValueError("Unsupported target architecture")
    asset = f"tunnel-client-runtime-{VERSION}-linux-{arch}.zip"
    url = f"https://github.com/openai/tunnel-client/releases/download/{VERSION}/{asset}"
    with urlopen(url, timeout=60) as response:
        payload = response.read(MAX_ASSET_BYTES + 1)
    verify_and_install(payload, arch, Path("/out"))


if __name__ == "__main__":
    main()
