from hisaab_schemas import SCALAR_FIELDS
from hisaab_schemas.llm import LLMInvoice
from hisaab_schemas.ocr import OCRPage, OCRResult
from hisaab_worker.prompts import EXTRACT_PROMPT_VERSION, extract_user_message


def test_llm_schema_is_strict_and_covers_every_scored_field() -> None:
    schema = LLMInvoice.model_json_schema()
    assert schema["additionalProperties"] is False
    assert set(SCALAR_FIELDS) <= set(schema["properties"])
    assert "line_items" in schema["required"]
    item = schema["$defs"]["LLMLineItem"]
    assert item["additionalProperties"] is False


def test_user_message_carries_every_page() -> None:
    ocr = OCRResult(
        engine="fake",
        pages=[
            OCRPage(number=n, width=1, height=1, image_key=f"k{n}", text=f"text {n}", words=[])
            for n in (1, 2)
        ],
    )
    message = extract_user_message(ocr)
    assert "--- page 1 ---\ntext 1" in message
    assert "--- page 2 ---\ntext 2" in message


def test_prompt_is_versioned() -> None:
    assert EXTRACT_PROMPT_VERSION.startswith("extract-v")


def test_subset_schema_is_strict_and_has_only_the_asked_fields() -> None:
    from hisaab_schemas.llm import as_full_invoice, subset_schema

    schema = subset_schema(("seller_gstin", "grand_total"))
    js = schema.model_json_schema()
    assert set(js["properties"]) == {"seller_gstin", "grand_total"}
    assert js["additionalProperties"] is False and set(js["required"]) == set(js["properties"])

    full = as_full_invoice(schema(seller_gstin="07EDRPE0846V7ZF", grand_total="100.00"))
    assert full.seller_gstin == "07EDRPE0846V7ZF" and full.grand_total == "100.00"
    assert full.buyer_gstin is None and full.line_items == []


def test_subset_schema_converts_to_openai_strict_schema() -> None:
    from openai.lib._pydantic import to_strict_json_schema

    from hisaab_schemas.llm import subset_schema

    strict = to_strict_json_schema(subset_schema(("cgst", "sgst", "line_items")))
    assert set(strict["required"]) == {"cgst", "sgst", "line_items"}


def test_unknown_subset_field_rejected() -> None:
    import pytest

    from hisaab_schemas.llm import subset_schema

    with pytest.raises(ValueError):
        subset_schema(("not_a_field",))


def test_subset_request_names_the_fields_and_is_versioned_apart() -> None:
    from hisaab_worker.prompts import prompt_version

    ocr = OCRResult(engine="fake", pages=[])
    assert "Extract only these fields: cgst, sgst." in extract_user_message(ocr, ("cgst", "sgst"))
    assert prompt_version(("cgst",)) == EXTRACT_PROMPT_VERSION + "+fields"
    assert prompt_version(None) == EXTRACT_PROMPT_VERSION
