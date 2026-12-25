#!/bin/sh
set -eu

cd /app
exec python3 -m central_artifacts.app
