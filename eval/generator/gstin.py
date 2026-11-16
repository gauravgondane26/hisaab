"""GSTIN generation using the checksum from PLAN.md section 6."""

import random
import string

CHARSET = string.digits + string.ascii_uppercase  # value of a char is its index (0-35)

# GST state codes with the state name used on the invoice address.
STATES: dict[str, str] = {
    "07": "Delhi",
    "09": "Uttar Pradesh",
    "19": "West Bengal",
    "24": "Gujarat",
    "27": "Maharashtra",
    "29": "Karnataka",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "36": "Telangana",
    "08": "Rajasthan",
}

# 4th PAN character: holder type (C company, F firm, P individual, ...).
PAN_HOLDER_TYPES = "CFPHAT"


def checksum_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        product = CHARSET.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return CHARSET[(36 - total % 36) % 36]


def generate_gstin(rng: random.Random, state_code: str) -> str:
    letters = string.ascii_uppercase
    pan = (
        "".join(rng.choice(letters) for _ in range(3))
        + rng.choice(PAN_HOLDER_TYPES)
        + rng.choice(letters)
        + "".join(rng.choice(string.digits) for _ in range(4))
        + rng.choice(letters)
    )
    entity = rng.choice("123456789")
    first14 = f"{state_code}{pan}{entity}Z"
    return first14 + checksum_char(first14)
