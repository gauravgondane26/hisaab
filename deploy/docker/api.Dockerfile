# Dev image for the API. Production images come in W5.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"
WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
COPY apps/api/pyproject.toml apps/api/pyproject.toml
COPY apps/api/src apps/api/src
COPY packages/schemas/pyproject.toml packages/schemas/pyproject.toml
COPY packages/schemas/src packages/schemas/src
COPY packages/validators/pyproject.toml packages/validators/pyproject.toml
COPY packages/validators/src packages/validators/src
RUN uv sync --frozen --no-default-groups

EXPOSE 8000
CMD ["uvicorn", "hisaab_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
