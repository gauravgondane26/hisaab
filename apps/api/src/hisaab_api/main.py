import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from hisaab_api import health
from hisaab_api.corrections import router as corrections_router
from hisaab_api.documents import router as documents_router
from hisaab_api.eval_runs import router as eval_runs_router
from hisaab_api.logs import configure_logging, log_context
from hisaab_api.settings import get_settings
from hisaab_api.spend import router as spend_router

configure_logging(get_settings().log_level)  # uvicorn has set up its loggers by now
log = logging.getLogger("hisaab_api.requests")

app = FastAPI(title="Hisaab API")
app.include_router(documents_router)
app.include_router(corrections_router)
app.include_router(eval_runs_router)
app.include_router(spend_router)

# A caller's X-Request-ID is kept if it looks like an id; otherwise the API makes one.
REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
DOCUMENT_PATH = re.compile(r"/documents/([0-9a-f]{8}-[0-9a-f-]{27})")
PROBES = {"/healthz", "/readyz"}  # polled every few seconds; logged at debug only


@app.middleware("http")
async def request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Give each request an id (echoed as X-Request-ID) that every line it logs carries, then
    log the request itself: method, path, status and duration."""
    incoming = request.headers.get("x-request-id", "")
    request_id = incoming if REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
    document = DOCUMENT_PATH.match(request.url.path)
    start = time.perf_counter()
    with log_context(request_id=request_id, document_id=document and document.group(1)):
        fields = {"method": request.method, "path": request.url.path}
        try:
            response = await call_next(request)
        except Exception:
            log.exception("request failed", extra={"fields": fields})
            raise
        fields |= {
            "status": response.status_code,
            "duration_ms": round((time.perf_counter() - start) * 1000),
        }
        level = logging.DEBUG if request.url.path in PROBES else logging.INFO
        log.log(level, "request", extra={"fields": fields})
    response.headers["X-Request-ID"] = request_id
    return response


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
def readyz() -> JSONResponse:
    results: dict[str, str] = {}
    for name, check in health.CHECKS.items():
        try:
            check()
            results[name] = "ok"
        except Exception as exc:
            results[name] = f"error: {type(exc).__name__}"
    ready = all(v == "ok" for v in results.values())
    return JSONResponse(
        {"status": "ok" if ready else "unavailable", "checks": results},
        status_code=200 if ready else 503,
    )
