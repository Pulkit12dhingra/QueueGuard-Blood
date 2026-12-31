#!/bin/sh
set -eu
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
mkdir -p output
scripts/blood check
scripts/blood test
scripts/blood lint
scripts/blood build queueguard_cli.main -o "$ROOT/output/queueguard"
scripts/blood build queueguard_api.main -o "$ROOT/output/queueguard-api"
python3 scripts/integration_test.py
python3 scripts/api_integration_test.py
