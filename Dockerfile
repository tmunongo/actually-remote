FROM ghcr.io/astral-sh/uv:0.13.7 AS uv
FROM python:3.15.2-slim-bookworm AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
WORKDIR /app
RUN apt-get update && apt-get install --no-install-recommends -y build-essential && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY config ./config
COPY data/regions.yaml ./data/regions.yaml
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

FROM python:3.15.2-slim-bookworm AS runtime
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 REMOTEFIT_ENV=dev XDG_CACHE_HOME=/tmp/cache
WORKDIR /app
RUN apt-get update && apt-get install --no-install-recommends -y libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fontconfig && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 10001 remotefit && useradd --uid 10001 --gid remotefit --no-create-home remotefit
COPY --from=builder --chown=10001:10001 /app /app
RUN mkdir -p /data /backups && chown 10001:10001 /data /backups
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD ["python", "-m", "remotefit.ops.probe"]
ENTRYPOINT ["python", "-m", "remotefit.ops.entrypoint"]
CMD ["uvicorn", "remotefit.web.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]
