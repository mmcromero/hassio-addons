import json
from pathlib import Path
m=json.loads(Path("config.yaml").read_text())
assert m["boot"]=="manual" and m["arch"]==["aarch64"] and not m["ingress"]
assert not m["schema"] and not m["options"]
assert m["tmpfs"] is True and m["ports"]=={"18250/tcp":None}
for k in ("host_network","privileged","docker_api","hassio_api","homeassistant_api","full_access","map"):
    assert k not in m,k
print("OPS_MANIFEST_CONTRACT=PASS")
