from datetime import date
from decimal import Decimal

from hisaab_schemas.llm import LLMInvoice, LLMLineItem
from hisaab_schemas.ocr import OCRPage, OCRResult, OCRWord
from hisaab_worker.bbox import match_bboxes
from hisaab_worker.extraction import field_text, to_extraction


def llm_invoice(**overrides) -> LLMInvoice:
    fields = dict(
        invoice_number="INV/25-26/2009",
        invoice_date="17 Dec 2025",
        seller_name="Uppal   Industries",
        seller_gstin="08ccahr4038r6zb",
        buyer_name="Sood Agencies",
        buyer_gstin="33YFDPG0443F5ZE",
        taxable_total="₹ 4,35,451.10",
        cgst="0",
        sgst="0",
        igst="21,772.56",
        grand_total="₹ 4,57,224.00",
        line_items=[
            LLMLineItem(
                description="LED monitor",
                hsn_sac="8528",
                quantity="17",
                rate="10,609.62",
                taxable_value="1,80,363.54",
            )
        ],
    )
    fields.update(overrides)
    return LLMInvoice(**fields)


def test_to_extraction_normalizes_as_printed_values() -> None:
    ext, errors, _ = to_extraction(llm_invoice())
    assert errors == {}
    assert ext.invoice_date == date(2025, 12, 17)
    assert ext.seller_name == "Uppal Industries"
    assert ext.seller_gstin == "08CCAHR4038R6ZB"
    assert ext.taxable_total == Decimal("435451.10")
    assert (ext.cgst, ext.sgst) == (Decimal("0.00"), Decimal("0.00"))
    assert ext.line_items[0].taxable_value == Decimal("180363.54")
    assert field_text(ext, "grand_total") == "457224.00"
    assert field_text(ext, "invoice_date") == "2025-12-17"


def test_unparseable_values_fail_only_their_field() -> None:
    bad_item = LLMLineItem(
        description="x", hsn_sac=None, quantity="two", rate="1", taxable_value="2"
    )
    ext, errors, _ = to_extraction(
        llm_invoice(invoice_date="31/02/2025", grand_total="about 5 lakh", line_items=[bad_item])
    )
    assert ext.invoice_date is None and ext.grand_total is None
    assert set(errors) == {"invoice_date", "grand_total", "line_items[0]"}
    assert ext.taxable_total == Decimal("435451.10")  # other fields unaffected
    assert ext.line_items == []


def words(*specs: tuple[str, int], conf: float = 90) -> list[OCRWord]:
    """Words laid out left to right on line y; each spec is (text, y)."""
    out, x = [], 0
    for text, y in specs:
        out.append(OCRWord(text=text, conf=conf, bbox=(x, y, x + 10 * len(text), y + 20)))
        x += 10 * len(text) + 5
    return out


def test_bboxes_match_normalized_values_and_keep_equal_amounts_apart() -> None:
    page_words = words(
        ("Uppal", 0), ("Industries", 0), ("GSTIN:", 30), ("08CCAHR4038R6ZB", 30),
        ("Invoice", 60), ("Date:", 60), ("17", 60), ("Dec", 60), ("2025", 60),
        ("CGST", 90), ("₹", 90), ("9,000.00", 90),
        ("SGST", 120), ("₹", 120), ("9,000.00", 120),
    )  # fmt: skip
    ocr = OCRResult(
        engine="fake",
        pages=[OCRPage(number=1, width=999, height=999, image_key="k", text="", words=page_words)],
    )
    ext, _, _ = to_extraction(
        llm_invoice(cgst="9000", sgst="9,000.00", igst="0", buyer_name="Nobody Here")
    )
    boxes = match_bboxes(ext, ocr)

    assert boxes["seller_name"]["y0"] == 0 and boxes["seller_name"]["x0"] == 0
    assert boxes["seller_gstin"]["y0"] == 30
    assert boxes["invoice_date"]["y0"] == 60  # spans the three words "17 Dec 2025"
    assert boxes["cgst"]["y0"] == 90
    assert boxes["sgst"]["y0"] == 120  # same amount, next occurrence
    assert boxes["buyer_name"] is None  # not on the page
    assert boxes["igst"] is None  # 0.00 never printed


def test_gstin_repair_fixes_lookalikes_and_records_the_original() -> None:
    misread = llm_invoice(seller_gstin="O8CCAHR4038R6ZB")  # O for 0 in the state code
    ext, _, repairs = to_extraction(misread)
    assert ext.seller_gstin == "08CCAHR4038R6ZB"
    assert repairs == {"seller_gstin": "O8CCAHR4038R6ZB"}

    ext, _, repairs = to_extraction(misread, gstin_repair=False)
    assert ext.seller_gstin == "O8CCAHR4038R6ZB" and repairs == {}


def test_repaired_gstin_still_gets_its_ocr_box() -> None:
    page = OCRPage(
        number=1, width=999, height=999, image_key="k", text="",
        words=words(("GSTIN:", 30), ("O8CCAHR4038R6ZB", 30)),
    )  # fmt: skip
    ext, _, _ = to_extraction(llm_invoice(seller_gstin="O8CCAHR4038R6ZB"))
    boxes = match_bboxes(ext, OCRResult(engine="fake", pages=[page]))
    assert boxes["seller_gstin"] is not None and boxes["seller_gstin"]["y0"] == 30
