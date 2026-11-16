# Synthetic invoice generator. WeasyPrint needs Pango, which is painful on Windows,
# and pinned fonts keep PDFs byte-identical across machines.
FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /usr/local/bin/uv

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"
WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY packages packages
RUN uv sync --frozen

# The repo is bind-mounted over /app at run time (see docker-compose.yml).
CMD ["python", "-m", "eval.generator", "--help"]
