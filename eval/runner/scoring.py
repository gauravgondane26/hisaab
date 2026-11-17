"""Score a predicted extraction against expected values, after PLAN.md section 6 normalization.

Predictions and expectations are both canonical strings from `field_text` (amounts to 2
places, ISO dates, uppercase GSTINs), so most checks are exact string matches. Names compare
case-insensitively with whitespace collapsed.
"""

from decimal import Decimal

from hisaab_schemas import InvoiceExtraction
from hisaab_validators.normalize import normalize_name
from hisaab_validators.totals import TOLERANCE as SUM_TOLERANCE  # same as the totals validator
from hisaab_worker.extraction import field_text

NAME_FIELDS = ("seller_name", "buyer_name")


def predicted_value(ext: InvoiceExtraction, check: str) -> str | None:
    if check == "line_item_count":
        return str(len(ext.line_items))
    if check == "line_items_sum":
        if not ext.line_items:
            return None
        return f"{sum(i.taxable_value for i in ext.line_items):.2f}"
    return field_text(ext, check)


def is_correct(check: str, predicted: str | None, expected: str | None) -> bool:
    if predicted is None or expected is None:
        return predicted == expected
    if check in NAME_FIELDS:
        return normalize_name(predicted) == normalize_name(expected)
    if check == "line_items_sum":
        return abs(Decimal(predicted) - Decimal(expected)) <= SUM_TOLERANCE
    return predicted == expected
