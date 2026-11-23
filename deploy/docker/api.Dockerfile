# syntax=docker/dockerfile:1
# Production API image: dependencies in a build stage, only the virtualenv and the Alembic
# migrations in the runtime stage, running as a non-root user.
FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Third-party dependencies first, so a code change doesn't reinstall them. The uv cache mount
# survives across builds, so a uv.lock change only downloads what changed.
COPY pyproject.toml uv.lock .python-version ./
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
COPY packages/schemas/pyproject.toml packages/schemas/
COPY packages/validators/pyproject.toml packages/validators/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-default-groups --package hisaab-api --no-install-workspace

COPY apps/api apps/api
COPY apps/worker apps/worker
COPY packages packages
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-default-groups --package hisaab-api --no-editable

FROM python:3.12-slim-bookworm
RUN useradd --system --uid 10001 --no-create-home app
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
# For the migration job: `alembic -c apps/api/alembic.ini upgrade head`.
COPY apps/api/alembic.ini apps/api/alembic.ini
COPY apps/api/alembic apps/api/alembic
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
CMD ["uvicorn", "hisaab_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
