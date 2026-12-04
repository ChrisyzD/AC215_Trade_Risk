# CPU prod/dev are pinned separately from offline ML (root pyproject/uv.lock). No sync at container startup.
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12.10 /uv /usr/local/bin/uv
WORKDIR /repo/src/event-clustering
ENV UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/repo/src/event-clustering/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    CLUSTERING_DATA_DIR=/data CLUSTERING_OUTPUT_DIR=/outputs HF_HOME=/models \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
COPY runtime/pyproject.toml runtime/uv.lock ./runtime/
ARG GROUPS=""
RUN --mount=type=cache,id=trade-risk-clustering-cpu-uv,target=/root/.cache/uv \
    uv sync --project runtime --frozen --no-dev --no-install-project ${GROUPS}
COPY src ./src
COPY configs ./configs
COPY docker-entrypoint.prod.sh /usr/local/bin/event-clustering

FROM base AS dev
ARG GROUPS=""
RUN --mount=type=cache,id=trade-risk-clustering-cpu-uv,target=/root/.cache/uv \
    uv sync --project runtime --frozen --no-default-groups --group dev --no-install-project ${GROUPS}
COPY tests ./tests
COPY docker-entrypoint.dev.sh /usr/local/bin/docker-entrypoint.dev.sh
ENV CODE_VERSION=dev
ENTRYPOINT ["docker-entrypoint.dev.sh"]
CMD ["bash"]

# Last target is the default production image.
FROM base AS prod
ARG GIT_SHA=dev
ENV CODE_VERSION=${GIT_SHA}
ENTRYPOINT ["event-clustering"]
CMD ["--help"]
