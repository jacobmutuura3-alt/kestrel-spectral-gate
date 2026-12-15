FROM python:3.11-slim@sha256:61e01f72680f86a5279ad510818ab7b2ee9f049822589d4e34e33e044360356c
WORKDIR /workspace
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY spectral-fingerprint-reconcile/instruction.md /workspace/instruction.md
COPY spectral-fingerprint-reconcile/data/ /workspace/data/
RUN mkdir -p /workspace/output
CMD ["/bin/sh"]
