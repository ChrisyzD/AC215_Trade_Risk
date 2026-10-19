FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# Dependencies first (cached layer), then our code. The uv cache is a build cache mount, so it stays out of the image
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
ENV PATH="/app/.venv/bin:$PATH" FASTEMBED_CACHE_PATH=/models
# Bake the embedding model (~90 MB) into the image: runs need no download, and the model is pinned with the image
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/all-MiniLM-L6-v2', cache_dir='/models')"
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

ARG GIT_SHA=dev
ENV PROCESSOR_DATA_DIR=/data CODE_VERSION=$GIT_SHA
ENTRYPOINT ["processor"]
