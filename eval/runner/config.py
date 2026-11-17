"""Eval configs (eval/configs/*.yaml): which dataset, and how the pipeline routes tiers."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict


class EvalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    dataset: str  # folder under eval/datasets/
    # "single": every document goes to one tier. The cascade mode arrives in W2D10.
    mode: Literal["single"]
    tier: Literal["cheap", "strong"]
    # Correct OCR look-alike characters in GSTINs when the checksum allows exactly one fix.
    gstin_repair: bool = True

    @classmethod
    def load(cls, path: str | Path) -> "EvalConfig":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
