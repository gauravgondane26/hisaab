"""Invoice extraction schema: the shape of ground truth and of model output (PLAN.md section 6)."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str
    hsn_sac: str
    quantity: Decimal
    rate: Decimal
    taxable_value: Decimal


class InvoiceExtraction(BaseModel):
    """Every scalar is optional because a model may fail to find it; ground truth fills all."""

    model_config = ConfigDict(extra="forbid")

    invoice_number: str | None = None
    invoice_date: date | None = None
    seller_name: str | None = None
    seller_gstin: str | None = None
    buyer_name: str | None = None
    buyer_gstin: str | None = None
    taxable_total: Decimal | None = None
    cgst: Decimal | None = None
    sgst: Decimal | None = None
    igst: Decimal | None = None
    grand_total: Decimal | None = None
    line_items: list[LineItem] = []


# The fields the eval scores one by one.
SCALAR_FIELDS: tuple[str, ...] = tuple(
    f for f in InvoiceExtraction.model_fields if f != "line_items"
)
AMOUNT_FIELDS: tuple[str, ...] = ("taxable_total", "cgst", "sgst", "igst", "grand_total")
