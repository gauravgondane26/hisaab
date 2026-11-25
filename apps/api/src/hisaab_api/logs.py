"""Structured logs (W7D48): one JSON object per line on stdout.

Every line carries the context of whatever logged it: `request_id` (the API request, or the
request that queued a worker job), `document_id`, `tier` and `step`, null where they don't
apply. Code adds context with `log_context(...)` around a block and extra fields with
`log.info("...", extra={"fields": {...}})`. Handlers run in the caller's context, so the
formatter reads the context when it formats the line.
"""

import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

CONTEXT_FIELDS = ("request_id", "document_id", "tier", "step")

_context: ContextVar[dict[str, str]] = ContextVar("log_context")  # replaced, never mutated


@contextmanager
def log_context(**fields: Any) -> Iterator[None]:
    """Add fields to every log line in the block; nested blocks add to (or override) outer ones."""
    added = {key: str(value) for key, value in fields.items() if value is not None}
    token = _context.set({**_context.get({}), **added})
    try:
        yield
    finally:
        _context.reset(token)


def current_context() -> dict[str, str]:
    return dict(_context.get({}))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        context = _context.get({})
        line: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            **{field: context.get(field) for field in CONTEXT_FIELDS},
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Send every logger, uvicorn's included, through one JSON handler on stdout."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    # The API's request middleware logs each request with its id; uvicorn's line would repeat it.
    logging.getLogger("uvicorn.access").disabled = True
