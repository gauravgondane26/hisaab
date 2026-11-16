import random

from eval.generator.seeding import faker_from


def _sample(seed: int) -> list[str]:
    rng = random.Random(seed)
    fake = faker_from(rng)
    return [fake.company(), fake.address(), str(rng.random())]


def test_same_seed_same_output() -> None:
    assert _sample(7) == _sample(7)


def test_different_seed_different_output() -> None:
    assert _sample(7) != _sample(8)
