"""Pipeline steps. Pure of queue concerns so the eval runner can call them in memory later."""

import uuid

from hisaab_api.storage import ObjectStore
from hisaab_schemas.ocr import OCRPage, OCRResult
from hisaab_worker.ocr import OCREngine
from hisaab_worker.pages import render_pages, to_png


def page_key(document_id: uuid.UUID, number: int) -> str:
    return f"documents/{document_id}/pages/{number}.png"


def ocr_key(document_id: uuid.UUID) -> str:
    return f"documents/{document_id}/ocr.json"


def run_ocr(
    document_id: uuid.UUID,
    storage_key: str,
    content_type: str,
    store: ObjectStore,
    engine: OCREngine,
) -> OCRResult:
    """Render pages to PNG, store them, OCR each one, and store ocr.json last.

    Every object key is deterministic, so re-running after a crash overwrites instead of
    duplicating.
    """
    pages = []
    for number, image in enumerate(render_pages(store.get(storage_key), content_type), start=1):
        key = page_key(document_id, number)
        store.put(key, to_png(image), "image/png")
        text, words = engine.read(image)
        pages.append(
            OCRPage(
                number=number,
                width=image.width,
                height=image.height,
                image_key=key,
                text=text,
                words=words,
            )
        )
    result = OCRResult(engine=engine.name, pages=pages)
    store.put(ocr_key(document_id), result.model_dump_json().encode(), "application/json")
    return result
