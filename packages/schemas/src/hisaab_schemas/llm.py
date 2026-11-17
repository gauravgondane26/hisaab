"""The schema the LLM fills in (via structured outputs).

Every value is a string copied as printed, because models read text: the worker normalizes it
into `InvoiceExtraction` (Decimal amounts, ISO dates) afterwards, so a badly formatted value
fails one field instead of the whole response.
"""

from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field, create_model


class LLMLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str
    hsn_sac: str | None = Field(description="HSN or SAC code as printed")
    quantity: str | None
    rate: str | None = Field(description="Unit rate as printed")
    taxable_value: str | None = Field(description="Line amount before tax, as printed")


class LLMInvoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_number: str | None = Field(description="Invoice / bill number exactly as printed")
    invoice_date: str | None = Field(description="Invoice date exactly as printed")
    seller_name: str | None = Field(description="Supplier (seller) business name")
    seller_gstin: str | None = Field(description="Supplier's 15-character GSTIN")
    buyer_name: str | None = Field(description="Recipient (buyer / billed-to) business name")
    buyer_gstin: str | None = Field(description="Recipient's 15-character GSTIN")
    taxable_total: str | None = Field(description="Total taxable value before tax")
    cgst: str | None = Field(description="Total CGST amount; '0' if CGST is not charged")
    sgst: str | None = Field(description="Total SGST/UTGST amount; '0' if not charged")
    igst: str | None = Field(description="Total IGST amount; '0' if IGST is not charged")
    grand_total: str | None = Field(description="Final invoice total after tax and round-off")
    line_items: list[LLMLineItem]


@lru_cache
def subset_schema(fields: tuple[str, ...]) -> type[BaseModel]:
    """A strict schema with only `fields`, for asking a model about some fields (escalation)."""
    unknown = set(fields) - set(LLMInvoice.model_fields)
    if unknown or not fields:
        raise ValueError(f"unknown or empty fields: {sorted(unknown) or fields}")
    definitions = {
        f: (
            LLMInvoice.model_fields[f].annotation,
            Field(description=LLMInvoice.model_fields[f].description),
        )
        for f in fields
    }
    return create_model("LLMInvoiceSubset", __config__=ConfigDict(extra="forbid"), **definitions)


def as_full_invoice(partial: BaseModel) -> LLMInvoice:
    """Lift a subset answer to a full LLMInvoice; fields that weren't asked for are empty."""
    empty = {f: None for f in LLMInvoice.model_fields} | {"line_items": []}
    return LLMInvoice.model_validate(empty | partial.model_dump())
