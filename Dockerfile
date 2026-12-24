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

ARG APP_UID=1200
ARG APP_GID=1200

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}"

# NAS mounts the store as this uid/gid. Override only if the host user differs.
RUN groupadd --gid ${APP_GID} cassandra \
 && useradd --uid ${APP_UID} --gid ${APP_GID} --create-home --shell /usr/sbin/nologin cassandra

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=${APP_UID}:${APP_GID} . .
# A pipeline run writes here. knowledge/ is not in the build context and /app belongs to root.
RUN mkdir -p /app/store /app/knowledge /app/reports \
 && chown -R ${APP_UID}:${APP_GID} /app/store /app/knowledge /app/reports

USER ${APP_UID}:${APP_GID}

ARG REVISION=unknown
LABEL org.opencontainers.image.title="cassandra" \
      org.opencontainers.image.source="https://github.com/Netie-AI/Cassandra" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.description="Cassandra decision-support API. No order execution."

EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=3 \
  CMD ["/opt/venv/bin/python", "-c", "import json,urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=4); p=json.load(r); assert r.status == 200 and p.get('status') == 'ok'"]

CMD ["/opt/venv/bin/uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8080"]
