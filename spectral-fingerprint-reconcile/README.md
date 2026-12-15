# Spectral Reconcile

Harbor-style task package for reconciling replicate spectral measurements against a biological reference panel in the presence of batch-specific blank artifacts and smooth baseline drift.

- Agent-facing input: `instruction.md` and `data/`.
- Agent environment: `environment/Dockerfile`.
- Reference wrapper: `solution/solve.sh`.
- Verifier image and script: `tests/Dockerfile`, `tests/test.sh`, and `tests/verify.py`.
- Structured rubric: `rubrics.json` (mirrored at `tests/rubrics.json`).
- Control fixtures: `controls/expectations.json`.

All dataset files are synthetic and licensed CC0-1.0. The verifier uses only the Python standard library; no package installation or network access is required during solve or verification.
