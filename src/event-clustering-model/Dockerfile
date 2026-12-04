# Independent offline training environment. This image depends on the sibling inference package, never the reverse.
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12.10 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/model-venv PATH="/opt/model-venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CLUSTERING_DATA_DIR=/data \
    CLUSTERING_MODEL_WORK=/work HF_HOME=/models HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    WANDB_MODE=offline TRADE_RISK_REPO_ROOT=/repo
WORKDIR /repo
COPY src/event-clustering/pyproject.toml src/event-clustering/uv.lock src/event-clustering/README.md ./src/event-clustering/
COPY src/event-clustering/src ./src/event-clustering/src
COPY src/event-clustering/configs ./src/event-clustering/configs
COPY src/event-clustering-model/pyproject.toml src/event-clustering-model/uv.lock src/event-clustering-model/README.md ./src/event-clustering-model/
COPY src/event-clustering-model/src ./src/event-clustering-model/src
COPY src/event-clustering-model/runtime-cpu ./src/event-clustering-model/runtime-cpu
WORKDIR /repo/src/event-clustering-model
# TORCH=cpu (default, local): runtime-cpu/uv.lock, same versions with CPU PyTorch wheels.
# TORCH=cuda (GPU training host): the model uv.lock with CUDA PyTorch. Both locks must pass uv's lock check.
ARG TORCH=cpu
ENV MODEL_TORCH=${TORCH}
RUN --mount=type=cache,id=trade-risk-clustering-model-uv,target=/root/.cache/uv \
    if [ "$TORCH" = cpu ]; then P="--project runtime-cpu"; elif [ "$TORCH" = cuda ]; then P=""; else exit 1; fi; \
    uv lock --check $P && uv sync $P --frozen --no-default-groups --group encoder --group llm --group track

FROM base AS dev
RUN --mount=type=cache,id=trade-risk-clustering-model-uv,target=/root/.cache/uv \
    if [ "$MODEL_TORCH" = cpu ]; then P="--project runtime-cpu"; else P=""; fi; \
    uv sync $P --frozen --no-default-groups --group encoder --group llm --group track --group dev
COPY src/event-clustering-model/tests ./tests
COPY src/event-clustering-model/experiments ./experiments
COPY src/event-clustering-model/docker-entrypoint.sh /usr/local/bin/model-entrypoint
ENTRYPOINT ["model-entrypoint"]
CMD ["bash"]

FROM base AS train
ENTRYPOINT ["event-clustering-model"]
CMD ["--help"]
