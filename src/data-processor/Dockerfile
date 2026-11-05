# Two targets from one base, so dev and prod share the Python image, the uv binary and uv.lock:
#   prod (compose's data-processor services name it with target: prod; also the last stage, so the default): runtime
#        dependencies and the code baked in; the pipeline image `make run` builds, on a laptop or the VM
#   dev  (docker compose build dev-processor): runtime + the dev group (pytest) in /opt/venv. It lives at the repo's
#        own path, /repo/src/data-processor, because layer1_eval and jev_lab find the repo root and
#        src/data-collector/dev by walking up from their files; compose bind-mounts the source over it

FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy


FROM base AS dev
WORKDIR /repo/src/data-processor
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-default-groups --group dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-default-groups --group dev

# Everything is installed at build time: UV_NO_SYNC stops `uv run` / `uv add` from changing the venv at run time,
# so a dependency change means `uv lock` and a rebuild. No .pyc files in the mounted source. CODE_VERSION=dev marks
# every manifest a dev container writes
ENV PATH="/opt/venv/bin:$PATH" PROCESSOR_DATA_DIR=/data COLLECTOR_DATA_DIR=/data CODE_VERSION=dev \
    UV_NO_SYNC=1 PYTHONDONTWRITEBYTECODE=1
CMD ["bash"]


FROM base AS prod
WORKDIR /app

# Dependencies first (cached layer), then our code. The uv cache is a build cache mount, so it stays out of the image
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
ENV PATH="/app/.venv/bin:$PATH"
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

ARG GIT_SHA=dev
ENV PROCESSOR_DATA_DIR=/data CODE_VERSION=$GIT_SHA
ENTRYPOINT ["processor"]
