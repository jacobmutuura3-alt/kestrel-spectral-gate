#!/bin/sh
set -eu
TEST_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
mkdir -p /workspace/output /logs/verifier
test -f "$TEST_DIR/verify.py"
test -f "$TEST_DIR/helpers.py"
test -f "$TEST_DIR/rubrics.json"
exec python3 "$TEST_DIR/verify.py"
