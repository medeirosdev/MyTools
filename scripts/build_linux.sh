#!/usr/bin/env bash
# Local Linux build: creates dist/MyTools/ and release/MyTools-linux-x64.tar.gz
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-.venv/bin/python}"
"$PY" -m PyInstaller --noconfirm --clean mytools.spec
cp packaging/linux/install.sh dist/MyTools/
mkdir -p release
tar -C dist -czf release/MyTools-linux-x64.tar.gz MyTools
du -sh dist/MyTools release/MyTools-linux-x64.tar.gz
