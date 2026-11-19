from decimal import Decimal
from pathlib import Path

import pytest

from apps.worker.tests.test_extraction_and_bbox import llm_invoice, words
from hisaab_schemas import SCALAR_FIELDS
from hisaab_schemas.llm import LLMLineItem
from hisaab_schemas.ocr import OCRPage, OCRResult
from hisaab_validators import run_all
from hisaab_worker.bbox import match_bboxes
from hisaab_worker.confidence import ConfidenceConfig, score, signals
from hisaab_worker.extraction import to_extraction
from hisaab_worker.pipeline import validator_status

CONFIG = ConfidenceConfig(Decimal("0.5"), Decimal("0.3"), Decimal("0.2"), {"cheap": 2})
FIELDS = (*SCALAR_FIELDS, "line_items")
REPO = Path(__file__).resolve().parents[3]

# Everything llm_invoice() prints, except cgst/sgst (zero, so not printed) and the buyer name.
# Read with full Tesseract confidence, so a found value's OCR signal is exactly 1.
PRINTED = words(
    ("Uppal", 0), ("Industries", 0), ("GSTIN:", 30), ("08CCAHR4038R6ZB", 30),
    ("Invoice", 60), ("No", 60), ("INV/25-26/2009", 60), ("17", 60), ("Dec", 60), ("2025", 60),
    ("33YFDPG0443F5ZE", 90), ("LED", 120), ("monitor", 120), ("1,80,363.54", 120),
    ("Office", 135), ("chairs", 135), ("2,55,087.56", 135),
    ("Taxable", 150), ("₹", 150), ("4,35,451.10", 150), ("IGST", 180), ("21,772.56", 180),
    ("Total", 210), ("₹", 210), ("4,57,224.00", 210),
    conf=100,
)  # fmt: skip
OCR = OCRResult(
    engine="fake",
    pages=[OCRPage(number=1, width=999, height=999, image_key="k", text="", words=PRINTED)],
)


CHAIRS = LLMLineItem(
    description="Office chairs", hsn_sac="9401", quantity="40", rate="6,377.19",
    taxable_value="2,55,087.56",
)  # fmt: skip


def invoice(**overrides):
    """llm_invoice() plus a second item, so the items sum to the taxable total."""
    base = llm_invoice()
    return llm_invoice(**{"line_items": [*base.line_items, CHAIRS], **overrides})


def scores(first, second=None, ocr=OCR, expected=()):
    ext, _, _ = to_extraction(first)
    other = to_extraction(second)[0] if second is not None else None
    passed = validator_status(run_all(ext))
    sigs = signals(FIELDS, ext, other, passed, match_bboxes(ext, ocr), ocr, expected)
    return score(sigs, CONFIG)


def test_all_signals_agree_scores_one() -> None:
    conf = scores(invoice(), invoice())
    assert conf["invoice_number"] == Decimal("1.0000")
    assert conf["seller_gstin"] == Decimal("1.0000")
    assert conf["cgst"] == Decimal("1.0000")  # zero tax counts as found though not printed
    assert conf["igst"] == Decimal("1.0000")


def test_value_missing_from_ocr_loses_the_ocr_weight() -> None:
    conf = scores(invoice(buyer_name="Sood Agencies"), invoice())
    assert conf["buyer_name"] == Decimal("0.7000")  # validator 0.5 + model 0.2, not in OCR


def test_failed_validator_loses_the_validator_weight() -> None:
    bad = invoice(grand_total="4,00,000.00")  # breaks the totals check
    conf = scores(bad, bad)
    assert conf["grand_total"] == Decimal("0.2000")  # not in OCR either: model only
    assert conf["taxable_total"] == Decimal("0.5000")  # implicated, but found and agreed
    assert conf["invoice_number"] == Decimal("1.0000")  # untouched by the failure


def test_disagreeing_samples_lose_the_model_weight() -> None:
    conf = scores(invoice(), invoice(invoice_number="INV/25-26/2008"))
    assert conf["invoice_number"] == Decimal("0.8000")
    assert conf["seller_gstin"] == Decimal("1.0000")


def test_names_agree_case_and_space_insensitively() -> None:
    conf = scores(invoice(), invoice(seller_name="UPPAL INDUSTRIES"))
    assert conf["seller_name"] == Decimal("1.0000")


def test_single_sample_gives_half_model_signal() -> None:
    conf = scores(invoice())
    assert conf["invoice_number"] == Decimal("0.9000")


def test_line_items_found_in_ocr_and_agreeing() -> None:
    assert scores(invoice(), invoice())["line_items"] == Decimal("1.0000")
    no_items = invoice(line_items=[])
    assert scores(invoice(), no_items)["line_items"] == Decimal("0.8000")  # disagree
    empty_page = OCRResult(engine="fake", pages=[])
    assert scores(invoice(), invoice(), empty_page)["line_items"] == Decimal("0.7000")


def test_config_file_loads_and_rejects_bad_weights(tmp_path) -> None:
    config = ConfidenceConfig.load(REPO / "config" / "confidence.yaml")
    assert config.validator + config.ocr + config.model == 1
    assert config.samples == {"cheap": 1, "strong": 1}
    assert config.expected_fields == (
        "seller_name",
        "buyer_name",
        "buyer_gstin",
        "taxable_total",
        "cgst",
        "sgst",
        "igst",
    )

    bad = tmp_path / "c.yaml"
    bad.write_text("weights: {validator: 0.5, ocr: 0.5, model: 0.2}\nsamples: {cheap: 1}\n")
    with pytest.raises(ValueError, match="sum to 1"):
        ConfidenceConfig.load(bad)


# --- decision 012: graded OCR signal, missing expected fields ---


def _ocr(conf: float) -> OCRResult:
    printed = [w.model_copy(update={"conf": conf}) for w in PRINTED]
    return OCRResult(
        engine="fake",
        pages=[OCRPage(number=1, width=999, height=999, image_key="k", text="", words=printed)],
    )


def test_ocr_signal_is_the_matched_words_tesseract_confidence() -> None:
    conf = scores(invoice(), invoice(), _ocr(60))
    assert conf["invoice_number"] == Decimal("0.8800")  # 0.5 + 0.3 * 0.6 + 0.2
    assert conf["cgst"] == Decimal("1.0000")  # an unprinted zero tax still counts as found
    assert scores(invoice(), invoice(), _ocr(-1))["invoice_number"] == Decimal("0.7000")


def test_missing_expected_field_fails_its_check() -> None:
    no_buyer = invoice(buyer_name=None)
    assert scores(no_buyer, no_buyer)["buyer_name"] == Decimal("0.7000")  # the old trap
    conf = scores(no_buyer, no_buyer, expected=("buyer_name",))
    assert conf["buyer_name"] == Decimal("0.2000")  # model agreement only
    # a present value in an expected field is unaffected
    assert scores(invoice(), invoice(), expected=("seller_name",))["seller_name"] == Decimal(
        "1.0000"
    )
