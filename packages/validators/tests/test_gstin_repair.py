import random
import string

import pytest

from hisaab_validators.gstin import checksum_char, gstin_error, repair_gstin


@pytest.mark.parametrize(
    ("ocr_read", "truth"),
    [
        # Real Tesseract misreads from the W1D7 baseline (synthetic-v1).
        ("07EDRPEO846V7ZF", "07EDRPE0846V7ZF"),  # O for 0 in the PAN digits
        ("O9RUNPC2316E7ZB", "09RUNPC2316E7ZB"),  # O for 0 in the state code
        ("O9CPZHLO905T2Z7", "09CPZHL0905T2Z7"),  # two of them
        ("O9MOIPP0620Z1Z0", "09MOIPP0620Z1ZO"),  # ...and the checksum picks O over 0 at the end
        ("33CODTP2887T9Z)", "33CODTP2887T9ZJ"),  # J read as ")"
        ("27)VCFLO387W3ZY", "27JVCFL0387W3ZY"),
        ("291YVPB5673H8ZE", "29IYVPB5673H8ZE"),  # 1 for I in the PAN letters
        ("O9YQYTC3027C7ZV", "09YQYTC3027C7ZV"),
        ("O09YQYTC3027C7ZV", "09YQYTC3027C7ZV"),  # stray extra character (16 long)
    ],
)
def test_repairs_real_ocr_misreads(ocr_read: str, truth: str) -> None:
    assert repair_gstin(ocr_read) == truth


def test_valid_gstin_returned_unchanged() -> None:
    assert repair_gstin("27AAACM3025E1ZZ") == "27AAACM3025E1ZZ"


@pytest.mark.parametrize(
    "unrepairable",
    [
        "LYHWCAY1558Z4ZM",  # Y for 9 isn't a known look-alike: left for the validator to flag
        "27AAACM3025E1Z",  # too short
        "",
        "NOT A GSTIN AT ALL",
    ],
)
def test_unrepairable_reads_return_none(unrepairable: str) -> None:
    assert repair_gstin(unrepairable) is None


def _random_gstin(rng: random.Random) -> str:
    letters = string.ascii_uppercase
    first14 = (
        f"{rng.randint(1, 37):02d}"
        + "".join(rng.choice(letters) for _ in range(5))
        + "".join(rng.choice(string.digits) for _ in range(4))
        + rng.choice(letters)
        + rng.choice("123456789")
        + "Z"
    )
    return first14 + checksum_char(first14)


def test_random_corruptions_are_almost_never_repaired_to_a_different_gstin() -> None:
    """Corrupt one random character; repair must give the truth or give up, almost always."""
    rng = random.Random(0)
    wrong = 0
    trials = 3000
    for _ in range(trials):
        truth = _random_gstin(rng)
        assert gstin_error(truth) is None
        i = rng.randrange(15)
        corrupt = truth[:i] + rng.choice(string.ascii_uppercase + string.digits) + truth[i + 1 :]
        repaired = repair_gstin(corrupt)
        if repaired is not None and repaired != truth:
            wrong += 1
    assert wrong / trials < 0.01, f"{wrong}/{trials} repaired to a different valid GSTIN"


def test_lookalike_misreads_are_mostly_fixed_and_never_wrongly() -> None:
    """Swap one look-alike (0/O, 1/I, 2/Z, 5/S, 6/G, 8/B), as OCR does."""
    pairs = [("0", "O"), ("1", "I"), ("2", "Z"), ("5", "S"), ("6", "G"), ("8", "B")]
    rng = random.Random(1)
    fixed = wrong = trials = 0
    while trials < 2000:
        truth = _random_gstin(rng)
        spots = [
            (i, b if c == a else a) for i, c in enumerate(truth) for a, b in pairs if c in (a, b)
        ]
        if not spots:
            continue
        i, ch = rng.choice(spots)
        repaired = repair_gstin(truth[:i] + ch + truth[i + 1 :])
        trials += 1
        fixed += repaired == truth
        wrong += repaired is not None and repaired != truth
    assert wrong == 0
    assert fixed / trials > 0.8
