# Config is env-only at run time. .env and secret files are excluded by .dockerignore.
# Base is the 2026-11-24 Python 3.12.16 bookworm index (amd64 and arm64).
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

WORKDIR /build
COPY requirements.txt .
RUN pip install --upgrade pip \
 && pip install -r requirements.txt

FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}"

# uid 10001 owns /app. A mounted store volume on the NAS must be writable by this uid.
RUN groupadd --gid 10001 cassandra \
 && useradd --uid 10001 --gid cassandra --create-home --shell /usr/sbin/nologin cassandra

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=cassandra:cassandra . .

USER cassandra

ARG REVISION=unknown
LABEL org.opencontainers.image.title="cassandra" \
      org.opencontainers.image.source="https://github.com/Netie-AI/Cassandra" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.description="Cassandra decision-support API. No order execution."

EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=3 \
  CMD ["/opt/venv/bin/python", "-c", "import json,urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=4); p=json.load(r); assert r.status == 200 and p.get('status') == 'ok'"]

CMD ["/opt/venv/bin/uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8080"]
