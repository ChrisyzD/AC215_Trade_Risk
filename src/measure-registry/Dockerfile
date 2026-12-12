# Two targets from one base, as in src/data-processor/Dockerfile:
#   prod (the default; compose's measure-registry names it): runtime dependencies and the code baked in
#   dev  (compose's dev-registry): runtime + the dev group (pytest) in /opt/venv; compose bind-mounts the source
# The Federal Register API is open: no key, no credentials.

FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
# pdftotext: the official pull reads the annexes of proclamations and the files attached to CBP messages
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -rf /var/lib/apt/lists/*


FROM base AS dev
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --group dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --group dev
ENV PATH="/opt/venv/bin:$PATH" REGISTRY_DATA_DIR=/data CODE_VERSION=dev UV_NO_SYNC=1 PYTHONDONTWRITEBYTECODE=1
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
ENV REGISTRY_DATA_DIR=/data CODE_VERSION=$GIT_SHA
ENTRYPOINT ["registry"]
