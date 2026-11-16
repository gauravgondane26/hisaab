from dataclasses import dataclass


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of one validator.

    `fields` lists every field the validator checked, pass or fail: a field's validator signal is
    1.0 only if all results touching it passed, and a failure escalates all of its fields.
    """

    name: str
    passed: bool
    reason: str
    fields: tuple[str, ...]
