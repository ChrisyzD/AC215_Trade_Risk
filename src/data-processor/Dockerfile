# Two targets from one base, so dev and prod share the Python image, the uv binary and uv.lock:
#   prod (compose's data-processor services name it with target: prod; also the last stage, so the default): runtime
#        dependencies and the code baked in; the pipeline image `make run` builds, on a laptop or the VM
#   dev  (docker compose build dev-processor): runtime + the dev group (pytest) in /opt/venv. It lives at the repo's
#        own path, /repo/src/data-processor, so the code finds the repo root and src/data-collector/dev around it
#        (repo.py) when compose bind-mounts the repo. docker-entrypoint.dev.sh syncs the venv with the mounted uv.lock
#        when a container starts
#   pipeline (deploy/gcp.sh build): the Jev student's build_snapshot step on Vertex AI Pipelines (src/ml-workflow).
#        Runtime + the gcp group in /app like prod, plus the repo manifest the frozen inputs are checked against; no
#        repo around it, so TRADE_RISK_REPO_ROOT=/app stands for the root (repo.py)

FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy


FROM base AS dev
WORKDIR /repo/src/data-processor
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-default-groups --group dev --no-install-project
# Names this venv; the entrypoint rebuilds a venv volume copied from an image with another id
RUN cat /proc/sys/kernel/random/uuid | tee /etc/dev-image-id > /opt/venv/.image-id
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-default-groups --group dev
COPY docker-entrypoint.dev.sh /usr/local/bin/

# The image has the dependencies; the entrypoint only picks up changes to pyproject.toml / uv.lock since the build.
# No .pyc files in the mounted source. CODE_VERSION=dev marks every manifest a dev container writes
ENV PATH="/opt/venv/bin:$PATH" PROCESSOR_DATA_DIR=/data COLLECTOR_DATA_DIR=/data CODE_VERSION=dev \
    PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["docker-entrypoint.dev.sh"]
CMD ["bash"]


FROM base AS pipeline
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --group gcp --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --group gcp
COPY experiments/layer1/manifest.json ./experiments/layer1/manifest.json
# ARG after the dependency layers: a new commit reuses them
ARG GIT_SHA=dev
ENV PATH="/app/.venv/bin:$PATH" TRADE_RISK_REPO_ROOT=/app LAYER1_DATA_DIR=/data/layer1 CODE_VERSION=$GIT_SHA \
    PYTHONUNBUFFERED=1
ENTRYPOINT ["layer2-eval"]


FROM base AS prod
WORKDIR /app

# Dependencies first (cached layer), then our code. The uv cache is a build cache mount, so it stays out of the image
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --group gcp --no-install-project
ENV PATH="/app/.venv/bin:$PATH"
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --group gcp

ARG GIT_SHA=dev
ENV PROCESSOR_DATA_DIR=/data CODE_VERSION=$GIT_SHA
ENTRYPOINT ["processor"]
