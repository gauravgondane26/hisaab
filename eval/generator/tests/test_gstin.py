import random
import re

import pytest

from eval.generator.gstin import STATES, checksum_char, generate_gstin

GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


@pytest.mark.parametrize(
    "gstin",
    [
        # Public registrations of listed companies, from GSTIN lookup sites (gstzen.in).
        "27AAACM3025E1ZZ",
        "33AAACL6442L1ZH",
        "29AAACI1681G1ZL",
        "27AAPFU0939F1ZV",  # widely used documentation example
    ],
)
def test_checksum_matches_known_valid_gstins(gstin: str) -> None:
    assert checksum_char(gstin[:14]) == gstin[14]


def test_generated_gstins_have_valid_format_and_checksum() -> None:
    rng = random.Random(1)
    for code in STATES:
        gstin = generate_gstin(rng, code)
        assert GSTIN_RE.match(gstin), gstin
        assert gstin[:2] == code
        assert checksum_char(gstin[:14]) == gstin[14]
