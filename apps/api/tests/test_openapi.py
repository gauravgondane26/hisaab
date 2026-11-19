from pathlib import Path

from hisaab_api.openapi import document

COMMITTED = Path(__file__).resolve().parents[3] / "apps" / "web" / "src" / "api" / "openapi.json"


def test_committed_openapi_document_is_current() -> None:
    # The web app's TS types are generated from this file; run `make types` after changing
    # an API schema or endpoint. CI's web job checks the types match it.
    assert COMMITTED.read_text(encoding="utf-8") == document()
