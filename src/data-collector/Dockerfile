# Two targets from one base, so dev and prod share the Python image, the uv binary and uv.lock:
#   prod (deploy/gcp.sh and compose's data-collector name it with --target prod / target: prod; also the last stage,
#        so the default): runtime dependencies and the code baked in; the Cloud Run Job image
#   dev  (docker compose build dev-collector): runtime + the dev group (pytest) in /opt/venv, outside /app, so a bind
#        mount of the source over /app hides neither the venv nor the editable install that points at /app/src.
#        docker-entrypoint.dev.sh syncs that venv with the mounted uv.lock when a container starts
# Neither installs the research group (pyproject.toml).

FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./


FROM base AS dev
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-default-groups --group dev --no-install-project
# Names this venv; the entrypoint rebuilds a venv volume copied from an image with another id
RUN cat /proc/sys/kernel/random/uuid | tee /etc/dev-image-id > /opt/venv/.image-id
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-default-groups --group dev
COPY docker-entrypoint.dev.sh /usr/local/bin/

# The image has the dependencies; the entrypoint only picks up changes to pyproject.toml / uv.lock since the build.
# No .pyc files in the mounted source
ENV PATH="/opt/venv/bin:$PATH" COLLECTOR_DATA_DIR=/data PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["docker-entrypoint.dev.sh"]
CMD ["bash"]


FROM base AS prod
# Dependencies first (cached layer), then our code. The uv cache is a build cache mount, so it stays out of the image
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH" COLLECTOR_DATA_DIR=/data
ENTRYPOINT ["collect"]
CMD ["--ts", "latest"]
