# Two targets from one base, so dev and prod share the Python image, the uv binary and uv.lock (as data-collector and
# data-processor):
#   prod (compose's event-extractor names it with target: prod; also the last stage, so the default): runtime
#        dependencies and the code baked in; the image a future Cloud Run Job would run (none is deployed)
#   dev  (docker compose build dev-extractor): runtime + the dev group (pytest) in /opt/venv. docker-entrypoint.dev.sh
#        syncs that venv with the mounted uv.lock when a container starts
#
# Both keep the package at its repo path, /repo/src/event-extractor, with /repo standing for the repo root
# (TRADE_RISK_REPO_ROOT). /repo/data/dev is a link to /data, where compose mounts $PIPELINE_DATA_DIR (./data/dev by
# default): the frozen runs were made from src/event-extractor with PROCESSOR_DATA_DIR=../../data/dev, so their
# manifests link runs as ../../data/dev/events/... and disruption-v1's pins name data/dev/events/...; both resolve
# here unchanged. New runs are written under PROCESSOR_DATA_DIR=/data. No data, cache or credentials are in the image.

FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /repo/src/event-extractor
RUN mkdir -p /data /repo/data && ln -s /data /repo/data/dev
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
# No .pyc files in the mounted source. CODE_VERSION=dev marks every manifest a dev container writes
ENV PATH="/opt/venv/bin:$PATH" PROCESSOR_DATA_DIR=/data TRADE_RISK_REPO_ROOT=/repo CODE_VERSION=dev \
    PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["docker-entrypoint.dev.sh"]
CMD ["bash"]


FROM base AS prod
# Dependencies first (cached layer), then our code. The uv cache is a build cache mount, so it stays out of the image
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
ENV PATH="/repo/src/event-extractor/.venv/bin:$PATH"
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

# ARG after the dependency layers: a new commit reuses them
ARG GIT_SHA=dev
ENV PROCESSOR_DATA_DIR=/data TRADE_RISK_REPO_ROOT=/repo CODE_VERSION=$GIT_SHA PYTHONUNBUFFERED=1
ENTRYPOINT ["event-extractor"]
CMD ["--help"]
