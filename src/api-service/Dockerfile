FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/

WORKDIR /app
# The venv lives outside /app, so compose's ./src/api-service:/app bind mount does not hide it.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv

# Dependencies first (cached layer), then our code and the committed seed
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY seed ./seed
RUN uv sync --frozen --no-dev

ENV PATH="/opt/venv/bin:$PATH" API_SEED_PATH=/app/seed/events.jsonl API_HOST=0.0.0.0 API_PORT=8000
EXPOSE 8000
ENTRYPOINT ["api"]
