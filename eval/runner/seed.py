"""Register a labeled dataset as documents plus eval_cases (origin "seed"). Idempotent."""

import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from hisaab_api.models import Document, EvalCase
from hisaab_api.storage import ObjectStore
from hisaab_schemas import SCALAR_FIELDS, InvoiceExtraction
from hisaab_worker.extraction import field_text

DATASETS_DIR = Path(__file__).resolve().parents[1] / "datasets"


def expected_values(truth: InvoiceExtraction) -> dict[str, str | None]:
    """Every scored check for one document, as the canonical strings the scorer compares."""
    values = {field: field_text(truth, field) for field in SCALAR_FIELDS}
    values["line_item_count"] = str(len(truth.line_items))
    # Sum check: predicted line items should add up to the true taxable total.
    values["line_items_sum"] = field_text(truth, "taxable_total")
    return values


def seed_dataset(session: Session, store: ObjectStore, dataset: str) -> list[Document]:
    """Documents for every NNNN.pdf in the dataset, each with its seed eval cases."""
    docs = []
    for pdf in sorted((DATASETS_DIR / dataset).glob("[0-9][0-9][0-9][0-9].pdf")):
        key = f"datasets/{dataset}/{pdf.name}"  # deterministic, so re-seeding finds it
        doc = session.scalars(select(Document).where(Document.storage_key == key)).first()
        if doc is None:
            store.put(key, pdf.read_bytes(), "application/pdf")
            # Labeled eval documents never enter the queue; "done" keeps them out of review.
            doc = Document(
                id=uuid.uuid4(),
                storage_key=key,
                filename=pdf.name,
                content_type="application/pdf",
                status="done",
            )
            session.add(doc)
            session.flush()

            truth = InvoiceExtraction.model_validate_json(
                pdf.with_suffix(".json").read_text(encoding="utf-8")
            )
            for field, value in expected_values(truth).items():
                session.add(
                    EvalCase(
                        document_id=doc.id, field_name=field, expected_value=value, origin="seed"
                    )
                )
        docs.append(doc)
    session.commit()
    return docs
