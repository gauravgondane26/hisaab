import random

from eval.generator.gstin import STATES, generate_gstin
from hisaab_validators.gstin import gstin_error


def test_generated_gstins_are_valid() -> None:
    rng = random.Random(1)
    for code in STATES:
        for _ in range(20):
            gstin = generate_gstin(rng, code)
            assert gstin[:2] == code
            assert gstin_error(gstin) is None, gstin
