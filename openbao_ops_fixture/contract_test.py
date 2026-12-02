import json
from pathlib import Path
m=json.loads(Path("config.yaml").read_text())
assert m["boot"]=="manual" and m["arch"]==["aarch64"] and not m["ingress"]
assert m["schema"]=={"trusted_cert":"str"} and m["options"]=={"trusted_cert":""}
for k in ("ports","host_network","privileged","docker_api","hassio_api","homeassistant_api","full_access","map"):
    assert k not in m,k
print("OPS_MANIFEST_CONTRACT=PASS")
