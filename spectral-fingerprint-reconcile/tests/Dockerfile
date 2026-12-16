FROM python:3.11-slim@sha256:61e01f72680f86a5279ad510818ab7b2ee9f049822589d4e34e33e044360356c

ENV LANG=C.UTF-8 \
    TZ=UTC \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Build context is tests/; copy only verifier-owned resources. No data/ or
# solution/ files are present in the isolated verifier image by design.
COPY verify.py helpers.py test.sh expected.json rubrics.json /tests/

RUN chmod +x /tests/test.sh \
    && mkdir -p /workspace/output /logs/verifier

ENTRYPOINT ["/bin/sh", "/tests/test.sh"]
