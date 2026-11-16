import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from hisaab_schemas import InvoiceExtraction
from hisaab_validators import run_all
from hisaab_validators.dates import check_invoice_date
from hisaab_validators.required import REQUIRED_FIELDS, check_required

TODAY = date(2026, 1, 15)
AFTER_DATASET_FY = date(2026, 4, 1)  # synthetic-v1 dates fall in FY 2025-26
DATASET = Path(__file__).resolve().parents[3] / "eval" / "datasets" / "synthetic-v1"


# --- dates ---


@pytest.mark.parametrize(
    ("invoice_date", "passed"),
    [(date(2025, 6, 1), True), (TODAY, True), (date(2026, 1, 16), False)],
)
def test_invoice_date_not_in_future(invoice_date: date, passed: bool) -> None:
    r = check_invoice_date(InvoiceExtraction(invoice_date=invoice_date), today=TODAY)
    assert r is not None and r.passed is passed
    assert r.fields == ("invoice_date",)


def test_impossible_calendar_date_rejected_by_schema() -> None:
    with pytest.raises(ValueError):
        InvoiceExtraction(invoice_date="2025-02-30")


def test_date_check_skipped_without_date() -> None:
    assert check_invoice_date(InvoiceExtraction(), today=TODAY) is None


# --- required fields ---


def test_required_fields_all_present() -> None:
    ext = InvoiceExtraction(
        invoice_number="INV/1",
        invoice_date=TODAY,
        seller_gstin="27AAACM3025E1ZZ",
        grand_total=Decimal("10.00"),
    )
    results = check_required(ext)
    assert [r.fields[0] for r in results] == list(REQUIRED_FIELDS)
    assert all(r.passed for r in results)


def test_missing_and_blank_required_fields_fail() -> None:
    ext = InvoiceExtraction(invoice_number="   ", invoice_date=TODAY)
    failed = {r.fields[0] for r in check_required(ext) if not r.passed}
    assert failed == {"invoice_number", "seller_gstin", "grand_total"}


# --- run_all ---


def test_run_all_on_empty_extraction_reports_only_required_failures() -> None:
    results = run_all(InvoiceExtraction(), today=TODAY)
    assert {r.name for r in results} == {"required"}
    assert not any(r.passed for r in results)


def test_run_all_flags_a_wrong_grand_total() -> None:
    ext = InvoiceExtraction.model_validate_json((DATASET / "0001.json").read_text(encoding="utf-8"))
    ext.grand_total += Decimal("5.00")
    failed = [r for r in run_all(ext, today=AFTER_DATASET_FY) if not r.passed]
    assert [r.name for r in failed] == ["grand_total"]
    assert "grand_total" in failed[0].fields


def test_every_synthetic_invoice_passes_every_validator() -> None:
    manifest = json.loads((DATASET / "manifest.json").read_text(encoding="utf-8"))
    for doc in manifest["documents"]:
        raw = (DATASET / f"{doc['id']}.json").read_text(encoding="utf-8")
        results = run_all(InvoiceExtraction.model_validate_json(raw), today=AFTER_DATASET_FY)
        assert {r.name for r in results} >= {"gstin", "tax_consistency", "grand_total", "required"}
        assert all(r.passed for r in results), [r for r in results if not r.passed]
