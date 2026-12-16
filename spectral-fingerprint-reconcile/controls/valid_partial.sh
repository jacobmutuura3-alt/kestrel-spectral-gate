#!/bin/sh
set -eu
mkdir -p /workspace/output
cat > /workspace/output/answer.json <<'JSON'
{"species":"Arabidopsis thaliana","evidence":"The blank replicates were used to normalize and subtract the shared sample contribution.","blank_normalization_ratio":0.91}
JSON
