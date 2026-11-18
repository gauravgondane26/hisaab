"""A reviewer's value (API) is stored exactly as the worker stores a model's, so final fields,
eval cases and eval scoring compare like with like."""

import json

from hisaab_api.corrections import canonical_value
from hisaab_schemas import SCALAR_FIELDS
from hisaab_schemas.llm import LLMInvoice, LLMLineItem
from hisaab_worker.extraction import field_text, to_extraction
from hisaab_worker.jobs import _stored_value

AS_PRINTED = {
    "invoice_number": " INV/25-26/0042 ",
    "invoice_date": "17-12-2025",
    "seller_name": "Sharma   Traders Pvt Ltd",
    "seller_gstin": "27aapfu0939f1zv",
    "buyer_name": " Mehta Agencies",
    "buyer_gstin": "33AAACL 6442L1ZH",
    "taxable_total": "₹1,500.5",
    "cgst": "Rs. 135.05",
    "sgst": "135.045",
    "igst": "0",
    "grand_total": "1,770.60",
}


def test_api_stores_values_exactly_as_the_worker_does() -> None:
    item = LLMLineItem(
        description=" Steel  rod ",
        hsn_sac="7214 ",
        quantity="2",
        rate="750.25",
        taxable_value="1,500.5",
    )
    ext, errors, _ = to_extraction(LLMInvoice(**AS_PRINTED, line_items=[item]), gstin_repair=False)
    assert errors == {}

    for field in SCALAR_FIELDS:
        assert canonical_value(field, AS_PRINTED[field]) == field_text(ext, field), field

    api_items = json.dumps(
        [{**item.model_dump(), "taxable_value": "1500.5"}]  # the API takes plain JSON numbers
    )
    assert canonical_value("line_items", api_items) == _stored_value(ext, "line_items")
