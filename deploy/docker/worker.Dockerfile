# syntax=docker/dockerfile:1
# RQ worker (OCR + extraction). Two final targets share the dependency layers:
#   runtime (default): production image, non-editable install, non-root.
#   dev: editable install for the eval services, which bind-mount apps/ and packages/ over
#        /app so an eval always runs the working tree's code (see docker-compose.yml).
FROM python:3.12-slim-bookworm AS base
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONUNBUFFERED=1
WORKDIR /app

FROM base AS deps
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never \
    PATH="/opt/venv/bin:$PATH"
# Third-party dependencies first, so a code change doesn't reinstall them. The uv cache mount
# survives across builds, so a uv.lock change only downloads what changed.
COPY pyproject.toml uv.lock .python-version ./
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
COPY packages/schemas/pyproject.toml packages/schemas/
COPY packages/validators/pyproject.toml packages/validators/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-default-groups --package hisaab-worker --no-install-workspace
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY packages packages

FROM deps AS dev
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-default-groups --package hisaab-worker
CMD ["python", "-m", "hisaab_worker"]

FROM deps AS build
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-default-groups --package hisaab-worker --no-editable

FROM base AS runtime
RUN useradd --system --uid 10001 --no-create-home app
COPY --from=build /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
USER 10001
CMD ["python", "-m", "hisaab_worker"]
