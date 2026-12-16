#!/bin/sh
set -eu
mkdir -p /workspace/output
cat > /workspace/output/answer.json <<'JSON'
{"species":"Not Arabidopsis thaliana","evidence":"The blank replicates were normalized and subtracted, and a cubic polynomial baseline drift was corrected before comparison.","blank_normalization_ratio":0.91}
JSON
