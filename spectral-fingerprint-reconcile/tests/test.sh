#!/bin/sh
set -eu
mkdir -p /workspace/output /logs/verifier
python3 /tests/verify.py
