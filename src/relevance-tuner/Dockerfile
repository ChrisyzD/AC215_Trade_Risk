# One image for every step (tuner events | profiles | pairs | label | dataset | train | status | evaluate | review).
#   prod: runtime dependencies and the code; compose's `relevance-tuner` service runs it with the processor's output
#         mounted read-only, the work folder mounted read-write and gcloud ADC mounted read-only
#   dev:  plus pytest and ruff; `docker compose run --rm dev-tuner` runs the tests
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" \
    TRADE_RISK_REPO_ROOT=/repo TUNER_PROCESSED_DIR=/data/processed TUNER_WORK_DIR=/work
WORKDIR /repo/src/relevance-tuner

FROM base AS dev
COPY pyproject.toml uv.lock README.md GUIDELINE.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --group dev --no-install-project
COPY src ./src
COPY tests ./tests
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --group dev
CMD ["pytest", "-q"]

FROM base AS prod
COPY pyproject.toml uv.lock README.md GUIDELINE.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev
ENTRYPOINT ["tuner"]
CMD ["--help"]
