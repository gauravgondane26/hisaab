"""All randomness flows from one seeded random.Random so a seed reproduces a dataset."""

import random

from faker import Faker


def faker_from(rng: random.Random) -> Faker:
    """A Faker (en_IN) whose output is fully determined by the state of `rng`."""
    fake = Faker("en_IN")
    fake.seed_instance(rng.getrandbits(64))
    return fake
