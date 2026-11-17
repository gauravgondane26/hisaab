"""Replay a labeled dataset through the pipeline in memory and record an eval run.

Writes only to eval_* tables (PLAN.md section 7): never extraction_attempts or final_fields.
OCR output is cached in object storage per document, so repeated runs pay for OCR once.
"""

import logging
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from eval.runner.config import EvalConfig
from eval.runner.scoring import is_correct, predicted_value
from eval.runner.seed import seed_dataset
from hisaab_api.models import Document, EvalCase, EvalResult, EvalRun
from hisaab_api.storage import ObjectStore
from hisaab_schemas.ocr import OCRResult
from hisaab_worker.llm import LLMClient
from hisaab_worker.ocr import OCREngine
from hisaab_worker.pipeline import ocr_key, run_extraction, run_ocr

log = logging.getLogger(__name__)

# Checks derived from the line items are scored with the line items' confidence.
LINE_ITEM_CHECKS = {"line_item_count": "line_items", "line_items_sum": "line_items"}


def load_or_run_ocr(doc: Document, store: ObjectStore, engine: OCREngine) -> OCRResult:
    """Cached OCR is reused only if the same engine and settings produced it."""
    try:
        cached = OCRResult.model_validate_json(store.get(ocr_key(doc.id)))
        if cached.engine == engine.name:
            return cached
    except store.missing:
        pass
    return run_ocr(doc.id, doc.storage_key, doc.content_type, store, engine)


def run_eval(
    config: EvalConfig,
    session: Session,
    store: ObjectStore,
    engine: OCREngine,
    llm: LLMClient,
    git_sha: str,
) -> EvalRun:
    docs = seed_dataset(session, store, config.dataset)
    results: list[EvalResult] = []
    total = Decimal("0")

    for n, doc in enumerate(docs, start=1):
        cases = session.scalars(select(EvalCase).where(EvalCase.document_id == doc.id)).all()
        ocr = load_or_run_ocr(doc, store, engine)
        extraction = run_extraction(config.tier, ocr, llm, gstin_repair=config.gstin_repair)
        cost = extraction.cost_usd
        total += cost
        share = (cost / len(cases)).quantize(Decimal("0.000001"))
        for case in cases:
            predicted = predicted_value(extraction.extraction, case.field_name)
            results.append(
                EvalResult(
                    document_id=doc.id,
                    field_name=case.field_name,
                    predicted=predicted,
                    expected=case.expected_value,
                    correct=is_correct(case.field_name, predicted, case.expected_value),
                    confidence=extraction.confidence.get(
                        LINE_ITEM_CHECKS.get(case.field_name, case.field_name)
                    ),
                    tier_used=config.tier,
                    cost_usd=share,
                )
            )
        log.info("%s %d/%d %s $%s", config.name, n, len(docs), doc.filename, cost)

    run = EvalRun(
        config_name=config.name,
        # The OCR engine name includes a preprocessing fingerprint, so the run records exactly
        # which OCR code produced its inputs.
        config={**config.model_dump(), "ocr_engine": engine.name},
        git_sha=git_sha,
        document_count=len(docs),
        total_cost_usd=total,
    )
    session.add(run)
    session.flush()
    for result in results:
        result.run_id = run.id
    session.add_all(results)
    session.commit()  # the run and all its results land together, or not at all
    return run
