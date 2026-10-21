FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# Dependencies first (cached layer), then our code
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

# Cache the embedding model into the image so a container start does no downloading.
ENV HF_HOME=/opt/hf
RUN uv run python -c "from sentence_transformers import SentenceTransformer as S; S('BAAI/bge-small-en-v1.5')"

ENV PATH="/app/.venv/bin:$PATH" BASELINE_DATA_DIR=/data/baseline
ENTRYPOINT ["baseline"]
CMD ["doctor"]
