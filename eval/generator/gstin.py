"""GSTIN generation, using the checksum from hisaab_validators."""

import random
import string

from hisaab_validators.gstin import checksum_char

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
