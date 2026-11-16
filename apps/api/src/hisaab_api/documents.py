import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from hisaab_api.db import get_session
from hisaab_api.models import Document
from hisaab_api.settings import get_settings
from hisaab_api.storage import ObjectStore, get_store
from hisaab_schemas.api import DocumentCreated

router = APIRouter(prefix="/documents", tags=["documents"])

# Magic bytes -> (content type, extension). The client's declared type is not trusted.
SIGNATURES = [
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
]


def detect_type(data: bytes) -> tuple[str, str] | None:
    for magic, content_type, ext in SIGNATURES:
        if data.startswith(magic):
            return content_type, ext
    return None


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DocumentCreated)
def upload_document(
    file: UploadFile,
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[ObjectStore, Depends(get_store)],
) -> DocumentCreated:
    limit = get_settings().max_upload_bytes
    data = file.file.read(limit + 1)
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "empty file")
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"file exceeds {limit} bytes")
    detected = detect_type(data)
    if detected is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "only PDF, PNG or JPEG")
    content_type, ext = detected

    doc_id = uuid.uuid4()
    key = f"documents/{doc_id}/original.{ext}"
    # Store the object first: a failed insert leaves a harmless orphan object,
    # whereas the reverse would leave a row pointing at nothing.
    store.put(key, data, content_type)
    doc = Document(
        id=doc_id,
        storage_key=key,
        filename=file.filename or f"upload.{ext}",
        content_type=content_type,
    )
    session.add(doc)
    session.commit()
    return DocumentCreated(id=doc.id, status=doc.status)
