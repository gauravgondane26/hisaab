"""Eval runs queued by `POST /eval/runs`, worked by the eval-worker service (`rq worker eval`)."""

import os
from pathlib import Path

from sqlalchemy.orm import Session

from eval.runner.config import EvalConfig
from eval.runner.run import run_eval
from hisaab_api.db import get_engine
from hisaab_api.models import EvalRun
from hisaab_api.storage import get_store
from hisaab_worker.jobs import get_llm_client, get_ocr_engine

CONFIGS = Path(__file__).resolve().parents[1] / "configs"


def run_config(config_name: str, dataset: str | None = None) -> int:
    """Run eval/configs/<config_name>.yaml (on `dataset` if given); returns the new run's id."""
    config = EvalConfig.load(CONFIGS / f"{config_name}.yaml", dataset)
    with Session(get_engine()) as session:
        return run_with_real_clients(config, session, trigger="queued").id


def run_with_real_clients(config: EvalConfig, session: Session, trigger: str) -> EvalRun:
    """`run_eval` with the configured store, OCR engine and LLM client, as `make eval` and the
    eval worker run it. GIT_SHA comes from `make eval` (CLI) or the last `make up` (queued)."""
    return run_eval(
        config,
        session,
        get_store(),
        get_ocr_engine(),
        get_llm_client(),
        git_sha=os.environ.get("GIT_SHA", "unknown"),
        trigger=trigger,
    )
