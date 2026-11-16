"""Render an uploaded document to page images, server-side, so the UI overlays boxes on PNGs."""

import io

import pypdfium2
from PIL import Image

RENDER_DPI = 300  # Tesseract is most accurate around 300 DPI


def render_pages(data: bytes, content_type: str) -> list[Image.Image]:
    if content_type == "application/pdf":
        pdf = pypdfium2.PdfDocument(data)
        try:
            return [page.render(scale=RENDER_DPI / 72).to_pil() for page in pdf]
        finally:
            pdf.close()
    image = Image.open(io.BytesIO(data))
    image.load()
    return [image.convert("RGB")]


def to_png(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
