# The Jev student API. Build context: this folder plus model/, the registered bundle that deploy/gcp.sh copies in.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv

# Dependencies first (cached layer), then our code, then the model
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev
COPY model ./model

ENV PATH="/opt/venv/bin:$PATH" STUDENT_MODEL_DIR=/app/model PORT=8080 PYTHONUNBUFFERED=1
EXPOSE 8080
USER nobody
ENTRYPOINT ["student-api"]
