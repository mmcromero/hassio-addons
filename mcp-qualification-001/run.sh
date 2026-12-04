#!/bin/sh
set -eu
cd /opt/mcp-qualification
python -m pytest -q -p no:cacheprovider tests
echo MCP_QUALIFICATION_RUNTIME_PASS
exec sleep infinity
