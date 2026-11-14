# Two targets from one base, as in src/data-processor/Dockerfile:
#   prod (the default; compose's forecaster-train names it): runtime dependencies and the code baked in
#   dev  (compose's dev-forecaster): runtime + the dev group (pytest) in /opt/venv; compose bind-mounts the source
# No credentials are baked in. W&B online needs WANDB_API_KEY at run time; Gemini and BigQuery use ADC.

FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy


FROM base AS dev
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --group dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --group dev
# Everything installed at build time; a dependency change means `uv lock` and a rebuild
ENV PATH="/opt/venv/bin:$PATH" FORECASTER_REGISTRY_DIR=/registry FORECASTER_DATA_DIR=/data CODE_VERSION=dev \
    UV_NO_SYNC=1 PYTHONDONTWRITEBYTECODE=1
CMD ["bash"]


FROM base AS prod
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
ENV PATH="/app/.venv/bin:$PATH"
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

ARG GIT_SHA=dev
ENV FORECASTER_REGISTRY_DIR=/registry FORECASTER_DATA_DIR=/data CODE_VERSION=$GIT_SHA
ENTRYPOINT ["forecaster"]
