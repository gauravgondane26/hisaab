"""Replay a labeled dataset through the pipeline in memory and record an eval run.

Writes only to eval_* tables (PLAN.md section 7): never extraction_attempts or final_fields.
OCR output is cached in object storage per document, so repeated runs pay for OCR once.

The dataset `corrections` is every uploaded document a human reviewed, scored against its
correction-origin eval cases; folder datasets are scored against their seed cases.
"""

import logging
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from eval.runner.config import EvalConfig
from eval.runner.scoring import is_correct, predicted_value
from eval.runner.seed import seed_dataset
from hisaab_api.models import Document, EvalCase, EvalResult, EvalRun
from hisaab_api.settings import get_settings
from hisaab_api.storage import ObjectStore
from hisaab_schemas import InvoiceExtraction
from hisaab_schemas.ocr import OCRResult
from hisaab_worker.cascade import escalation_notes, route
from hisaab_worker.confidence import load_config
from hisaab_worker.llm import LLMClient
from hisaab_worker.ocr import OCREngine
from hisaab_worker.pipeline import ALL_FIELDS, ocr_key, run_extraction, run_ocr

log = logging.getLogger(__name__)

# Checks derived from the line items are scored with the line items' confidence.
LINE_ITEM_CHECKS = {"line_item_count": "line_items", "line_items_sum": "line_items"}
CORRECTIONS = "corrections"  # the reviewed uploads, not a folder
EVAL_OCR = "eval-ocr"  # fresh OCR of uploads goes here, never over the upload's own


def load_or_run_ocr(
    doc: Document, store: ObjectStore, engine: OCREngine, owned: bool = True
) -> OCRResult:
    """Cached OCR is reused only if the same engine and settings produced it.

    An upload's OCR (a document the eval doesn't own) is read but never overwritten: the review
    UI and the worker use it, so OCR from different code is cached under `eval-ocr/` instead.
    """
    prefixes = ("documents",) if owned else ("documents", EVAL_OCR)
    for prefix in prefixes:
        try:
            cached = OCRResult.model_validate_json(store.get(ocr_key(doc.id, prefix)))
            if cached.engine == engine.name:
                return cached
        except store.missing:
            pass
    return run_ocr(doc.id, doc.storage_key, doc.content_type, store, engine, prefixes[-1])


def eval_documents(session: Session, store: ObjectStore, dataset: str) -> list[Document]:
    if dataset != CORRECTIONS:
        return seed_dataset(session, store, dataset)
    reviewed = select(EvalCase.document_id).where(EvalCase.origin == "correction")
    return list(
        session.scalars(
            select(Document).where(Document.id.in_(reviewed)).order_by(Document.created_at)
        )
    )


@dataclass(frozen=True)
class Outcome:
    """What the pipeline produced for one document under a config, per field."""

    extraction: InvoiceExtraction
    confidence: dict[str, Decimal]
    tier: dict[str, str]
    needs_review: dict[str, bool] | None  # None in single mode: no routing happens
    cost_by_tier: dict[str, Decimal]

    @property
    def cost_usd(self) -> Decimal:
        return sum(self.cost_by_tier.values(), Decimal(0))


def extract(config: EvalConfig, ocr: OCRResult, llm: LLMClient) -> Outcome:
    """Run one document through the config's pipeline, in memory (writes nothing)."""
    if config.mode == "single":
        run = run_extraction(config.tier, ocr, llm, gstin_repair=config.gstin_repair)
        tier = dict.fromkeys(ALL_FIELDS, config.tier)
        return Outcome(run.extraction, run.confidence, tier, None, {config.tier: run.cost_usd})

    # Cascade: the same pure steps as jobs.cascade, without the database.
    cheap = run_extraction("cheap", ocr, llm, gstin_repair=config.gstin_repair)
    notes = escalation_notes(
        cheap.extraction, cheap.validation, cheap.signals, cheap.confidence, config.threshold
    )
    strong = None
    if notes:
        strong = run_extraction("strong", ocr, llm, gstin_repair=config.gstin_repair, notes=notes)
    routed = route(
        cheap.extraction,
        cheap.confidence,
        strong.extraction if strong else None,
        tuple(notes),
        ocr,
        config.threshold,
        load_config(get_settings().confidence_path),
    )
    cost = {"cheap": cheap.cost_usd, "strong": strong.cost_usd if strong else Decimal(0)}
    return Outcome(
        routed.extraction, routed.confidence, routed.accepted_from, routed.needs_review, cost
    )


def run_eval(
    config: EvalConfig,
    session: Session,
    store: ObjectStore,
    engine: OCREngine,
    llm: LLMClient,
    git_sha: str,
) -> EvalRun:
    docs = eval_documents(session, store, config.dataset)
    if not docs:  # a typo'd folder, or no reviews yet: refuse before spending anything
        raise ValueError(f"dataset {config.dataset!r} has no documents")
    origin = "correction" if config.dataset == CORRECTIONS else "seed"
    results: list[EvalResult] = []
    total = Decimal("0")
    by_tier: dict[str, Decimal] = {}

    for n, doc in enumerate(docs, start=1):
        cases = session.scalars(
            select(EvalCase).where(EvalCase.document_id == doc.id, EvalCase.origin == origin)
        ).all()
        ocr = load_or_run_ocr(doc, store, engine, owned=origin == "seed")
        outcome = extract(config, ocr, llm)
        cost = outcome.cost_usd
        total += cost
        for tier, amount in outcome.cost_by_tier.items():
            by_tier[tier] = by_tier.get(tier, Decimal(0)) + amount
        share = (cost / len(cases)).quantize(Decimal("0.000001"))
        for case in cases:
            predicted = predicted_value(outcome.extraction, case.field_name)
            field = LINE_ITEM_CHECKS.get(case.field_name, case.field_name)
            results.append(
                EvalResult(
                    document_id=doc.id,
                    field_name=case.field_name,
                    predicted=predicted,
                    expected=case.expected_value,
                    correct=is_correct(case.field_name, predicted, case.expected_value),
                    confidence=outcome.confidence.get(field),
                    tier_used=outcome.tier[field],
                    needs_review=None
                    if outcome.needs_review is None
                    else outcome.needs_review[field],
                    cost_usd=share,
                )
            )
        log.info("%s %d/%d %s $%s", config.name, n, len(docs), doc.filename, cost)

    run = EvalRun(
        config_name=config.name,
        # The OCR engine name includes a preprocessing fingerprint, so the run records exactly
        # which OCR code produced its inputs.
        config={**config.model_dump(mode="json"), "ocr_engine": engine.name},
        git_sha=git_sha,
        document_count=len(docs),
        total_cost_usd=total,
        cost_by_tier={tier: str(amount) for tier, amount in by_tier.items()},
    )
    session.add(run)
    session.flush()
    for result in results:
        result.run_id = run.id
    session.add_all(results)
    session.commit()  # the run and all its results land together, or not at all
    return run
