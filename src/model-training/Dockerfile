# The Jev student's training image: Vertex AI custom jobs and the pipeline's steps run it (deploy/gcp.sh builds and
# pushes it). Vertex AI's prebuilt training containers are past their end of availability, so the jobs bring their own.
#   cpu  the TF-IDF baseline, evaluation, registration and job submission (the `vertex` group); no torch
#   gpu  the MiniLM student on one GPU: torch with CUDA 12.8 from the lock's `gpu` group (T4 = sm_75 is supported)
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock README.md ./

FROM base AS cpu
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --group vertex --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --group vertex
# ARG only here, after the dependency layers: declared before them, a new commit rebuilt (and pushed) them all
ARG GIT_SHA=dev
ENV PATH="/opt/venv/bin:$PATH" STUDENT_CODE_VERSION=$GIT_SHA STUDENT_CACHE_DIR=/tmp/student
ENTRYPOINT ["student"]

FROM base AS gpu
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --group gpu --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --group gpu
# ARG after the 4 GB torch layer, so a code commit pushes only the small layers above it
ARG GIT_SHA=dev
ENV PATH="/opt/venv/bin:$PATH" STUDENT_CODE_VERSION=$GIT_SHA STUDENT_CACHE_DIR=/tmp/student
# What NVIDIA's CUDA images set and python:3.12-slim does not: Vertex AI mounts the host's driver at /usr/local/nvidia,
# and without these the container does not see the GPU (the first MiniLM job trained on CPU).
ENV NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=compute,utility \
    LD_LIBRARY_PATH=/usr/local/nvidia/lib64:/usr/local/nvidia/lib
ENTRYPOINT ["student"]
