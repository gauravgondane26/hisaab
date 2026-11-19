"""Eval configs (eval/configs/*.yaml): which dataset, and how the pipeline routes tiers."""

from decimal import Decimal
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, model_validator


class EvalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    dataset: str  # folder under eval/datasets/, or `corrections` (the reviewed uploads)
    # "single": every document goes to one tier (`tier`). "cascade": the cheap tier first, then
    # flagged fields escalate to the strong tier, as in the worker (`threshold`, decision 007).
    mode: Literal["single", "cascade"]
    tier: Literal["cheap", "strong"] | None = None
    threshold: Decimal | None = None  # the worker reads ESCALATION_THRESHOLD instead
    # Correct OCR look-alike characters in GSTINs when the checksum allows exactly one fix.
    gstin_repair: bool = True

    @model_validator(mode="after")
    def _mode_fields(self) -> Self:
        if self.mode == "single" and (self.tier is None or self.threshold is not None):
            raise ValueError("mode single needs `tier` and no `threshold`")
        if self.mode == "cascade" and (self.threshold is None or self.tier is not None):
            raise ValueError("mode cascade needs `threshold` and no `tier`")
        return self

    @classmethod
    def load(cls, path: str | Path, dataset: str | None = None) -> "EvalConfig":
        """`dataset` replaces the config's own, so one config can run on every dataset."""
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls.model_validate(data | ({"dataset": dataset} if dataset else {}))
