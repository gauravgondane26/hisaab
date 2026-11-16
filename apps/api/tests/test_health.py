import pytest
from fastapi.testclient import TestClient

from hisaab_api import health
from hisaab_api.main import app

client = TestClient(app)


def _ok() -> None:
    pass


def _fail() -> None:
    raise ConnectionError("down")


def test_healthz() -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_readyz_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "CHECKS", {"postgres": _ok, "redis": _ok})
    resp = client.get("/readyz")
    assert resp.status_code == 200
    assert resp.json()["checks"] == {"postgres": "ok", "redis": "ok"}


def test_readyz_reports_failing_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "CHECKS", {"postgres": _ok, "redis": _fail})
    resp = client.get("/readyz")
    assert resp.status_code == 503
    assert resp.json()["checks"]["redis"] == "error: ConnectionError"
