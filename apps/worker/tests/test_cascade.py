from decimal import Decimal

from apps.worker.tests.test_confidence import CONFIG, OCR, invoice
from hisaab_schemas.ocr import OCRResult
from hisaab_validators import run_all
from hisaab_worker.bbox import match_bboxes
from hisaab_worker.cascade import escalation_notes, route
from hisaab_worker.confidence import score, signals
from hisaab_worker.extraction import to_extraction
from hisaab_worker.pipeline import ALL_FIELDS, validator_status
from hisaab_worker.prompts import escalate_user_message, prompt_version

THRESHOLD = Decimal("0.8")
BAD_GSTIN = "08CCAHR4038R6ZX"  # wrong check character, no look-alike fix


def cheap_reading(first, second=None, ocr: OCRResult = OCR):
    """What the cheap tier hands the router: extraction, validation, signals, confidence."""
    ext = to_extraction(first)[0]
    other = to_extraction(second if second is not None else first)[0]
    validation = run_all(ext)
    sigs = signals(
        ALL_FIELDS, ext, other, validator_status(validation), match_bboxes(ext, ocr), ocr
    )
    return ext, validation, sigs, score(sigs, CONFIG)


def notes_for(first, second=None, threshold=THRESHOLD):
    ext, validation, sigs, conf = cheap_reading(first, second)
    return escalation_notes(ext, validation, sigs, conf, threshold)


def test_clean_reading_escalates_only_unprinted_fields() -> None:
    # The fixture's OCR doesn't print the buyer name; everything else is found and valid.
    notes = notes_for(invoice())
    assert list(notes) == ["buyer_name"]
    assert notes["buyer_name"] == 'read as "Sood Agencies"; value not found in the OCR text'


def test_failed_gstin_escalates_with_the_checksum_reason() -> None:
    notes = notes_for(invoice(seller_gstin=BAD_GSTIN))
    assert notes["seller_gstin"].startswith(f'read as "{BAD_GSTIN}"; gstin check failed:')
    assert "value not found in the OCR text" in notes["seller_gstin"]


def test_cross_field_failure_escalates_every_field_it_checked() -> None:
    notes = notes_for(invoice(grand_total="4,00,000.00"))
    for field in ("taxable_total", "cgst", "sgst", "igst", "grand_total"):
        assert "grand_total check failed" in notes[field], field
    assert "invoice_number" not in notes


def test_disagreement_alone_sits_exactly_at_0_8_and_does_not_escalate() -> None:
    # validator 0.5 + ocr 0.3 + model 0 = 0.8, which is not below a 0.8 threshold.
    assert "invoice_number" not in notes_for(invoice(), invoice(invoice_number="INV/25-26/2008"))


def test_disagreement_is_named_and_notes_follow_schema_order() -> None:
    disagree = invoice(invoice_number="INV/25-26/2008")
    notes = notes_for(invoice(), disagree, threshold=Decimal("0.9"))
    assert notes["invoice_number"] == 'read as "INV/25-26/2009"; two readings disagreed'
    assert list(notes) == [f for f in ALL_FIELDS if f in notes]


def test_line_items_note_summarizes_the_items() -> None:
    notes = notes_for(invoice(), invoice(line_items=[]), threshold=Decimal("0.9"))
    assert notes["line_items"].startswith(
        "read as 2 items with taxable values summing to 435451.10;"
    )


def test_strong_fix_is_accepted_and_document_is_done() -> None:
    cheap, _, _, conf = cheap_reading(invoice(seller_gstin=BAD_GSTIN, buyer_name="Sood Agencies"))
    strong = to_extraction(invoice())[0]
    routed = route(cheap, conf, strong, ("seller_gstin",), OCR, THRESHOLD, CONFIG)

    assert routed.extraction.seller_gstin == "08CCAHR4038R6ZB"
    assert routed.accepted_from["seller_gstin"] == "strong"
    assert routed.accepted_from["invoice_number"] == "cheap"
    assert routed.confidence["seller_gstin"] == Decimal("0.9000")  # strong answers once
    assert routed.needs_review["seller_gstin"] is False
    # buyer_name was below threshold but not escalated here, so it still needs review.
    assert routed.needs_review["buyer_name"] is True
    assert routed.status == "needs_review"


def test_unfixed_field_needs_review_and_clean_document_is_done() -> None:
    cheap, _, _, conf = cheap_reading(invoice(seller_gstin=BAD_GSTIN))
    still_bad = to_extraction(invoice(seller_gstin=BAD_GSTIN))[0]
    routed = route(cheap, conf, still_bad, ("seller_gstin",), OCR, THRESHOLD, CONFIG)
    assert routed.needs_review["seller_gstin"] is True
    assert routed.status == "needs_review"

    printed_buyer = OCRResult(
        engine="fake",
        pages=[
            OCR.pages[0].model_copy(
                update={"words": [*OCR.pages[0].words, *_words("Sood", "Agencies")]}
            )
        ],
    )
    cheap, _, _, conf = cheap_reading(invoice(), ocr=printed_buyer)
    routed = route(cheap, conf, None, (), printed_buyer, THRESHOLD, CONFIG)
    assert routed.status == "done"
    assert set(routed.accepted_from.values()) == {"cheap"}


def test_escalation_prompt_carries_the_notes() -> None:
    notes = {"seller_gstin": 'read as "X"; gstin check failed: bad checksum'}
    message = escalate_user_message(OCR, notes)
    assert message.endswith('- seller_gstin: read as "X"; gstin check failed: bad checksum')
    assert prompt_version(("seller_gstin",), escalate=True) == "extract-v1-escalate"


def _words(*texts: str):
    from hisaab_schemas.ocr import OCRWord

    return [OCRWord(text=t, conf=90, bbox=(0, 300, 10, 320)) for t in texts]
