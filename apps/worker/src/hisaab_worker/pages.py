"""Render an uploaded document to page images, server-side, so the UI overlays boxes on PNGs."""

import io
import math
from collections.abc import Iterator

import pypdfium2
from PIL import Image, ImageOps

RENDER_DPI = 300  # Tesseract is most accurate around 300 DPI
# Invoices run to a few pages. More is unlikely to be an invoice, and every page costs OCR
# time, prompt tokens and, rendered all at once, memory the worker doesn't have (W7D47).
MAX_PAGES = 10
# About an A3 page at 300 DPI (17 MP). Bigger pages and photos render smaller, so one page
# stays well inside the worker's memory limit; A4 and Letter render at the full 300 DPI.
MAX_PAGE_PIXELS = 20_000_000


class UnusableDocument(Exception):
    """The file opens but can't be processed as an invoice; trying again won't change that."""


def render_pages(data: bytes, content_type: str) -> Iterator[Image.Image]:
    """RGB page images, one at a time, so a long PDF is never in memory all at once."""
    if content_type == "application/pdf":
        yield from _pdf_pages(data)
        return
    image = Image.open(io.BytesIO(data))
    image.draft("RGB", _fit(image.size))  # a huge JPEG decodes at a fraction of full size
    image = ImageOps.exif_transpose(image)  # phone photos store their rotation in EXIF
    image.thumbnail(_fit(image.size))  # never enlarges
    yield _on_white(image)


def _pdf_pages(data: bytes) -> Iterator[Image.Image]:
    pdf = pypdfium2.PdfDocument(data)  # a corrupt or empty (no pages) PDF fails here
    try:
        if len(pdf) > MAX_PAGES:
            raise UnusableDocument(f"the PDF has {len(pdf)} pages; the limit is {MAX_PAGES}")
        for page in pdf:
            width, height = page.get_size()  # in points, 72 per inch
            # pdfium rounds each side up, so a capped page can be a few pixels over the cap.
            scale = min(RENDER_DPI / 72, math.sqrt(MAX_PAGE_PIXELS / (width * height)))
            yield page.render(scale=scale).to_pil()
    finally:
        pdf.close()


def _fit(size: tuple[int, int]) -> tuple[int, int]:
    """`size` scaled down, keeping its shape, to at most MAX_PAGE_PIXELS."""
    width, height = size
    shrink = min(1.0, math.sqrt(MAX_PAGE_PIXELS / (width * height)))
    return max(1, int(width * shrink)), max(1, int(height * shrink))


def _on_white(image: Image.Image) -> Image.Image:
    """RGB with transparency flattened onto white: converted directly, transparent pixels
    keep whatever color they hold (often black) and can hide the text."""
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        page = Image.new("RGB", rgba.size, "white")
        page.paste(rgba, mask=rgba.getchannel("A"))
        return page
    return image.convert("RGB")


def to_png(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
