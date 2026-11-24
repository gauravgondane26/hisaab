from fastapi import FastAPI
from fastapi.responses import JSONResponse

from hisaab_api import health
from hisaab_api.corrections import router as corrections_router
from hisaab_api.documents import router as documents_router
from hisaab_api.eval_runs import router as eval_runs_router
from hisaab_api.spend import router as spend_router

app = FastAPI(title="Hisaab API")
app.include_router(documents_router)
app.include_router(corrections_router)
app.include_router(eval_runs_router)
app.include_router(spend_router)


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
