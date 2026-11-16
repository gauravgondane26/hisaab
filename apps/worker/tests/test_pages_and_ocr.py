import io
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from hisaab_worker.pages import RENDER_DPI, render_pages, to_png

DATASET = Path(__file__).resolve().parents[3] / "eval" / "datasets" / "synthetic-v1"
tesseract_missing = shutil.which("tesseract") is None


def test_pdf_renders_one_image_per_page_at_ocr_resolution() -> None:
    pages = render_pages((DATASET / "0001.pdf").read_bytes(), "application/pdf")
    assert len(pages) == 1
    width, height = pages[0].size
    assert abs(width - round(8.27 * RENDER_DPI)) <= 2  # A4 width in inches
    assert abs(height - round(11.69 * RENDER_DPI)) <= 2


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_images_render_as_a_single_rgb_page(fmt: str) -> None:
    buf = io.BytesIO()
    Image.new("L", (40, 30), 255).save(buf, format=fmt)
    pages = render_pages(buf.getvalue(), f"image/{fmt.lower()}")
    assert [(p.size, p.mode) for p in pages] == [((40, 30), "RGB")]


def test_to_png_round_trips() -> None:
    image = Image.new("RGB", (10, 10), (255, 0, 0))
    assert Image.open(io.BytesIO(to_png(image))).getpixel((5, 5)) == (255, 0, 0)


@pytest.mark.skipif(tesseract_missing, reason="tesseract binary not installed")
def test_tesseract_reads_invoice_text_and_boxes() -> None:
    from hisaab_worker.ocr import TesseractEngine

    page = render_pages((DATASET / "0002.pdf").read_bytes(), "application/pdf")[0]
    text, words = TesseractEngine().read(page)
    truth = json.loads((DATASET / "0002.json").read_text(encoding="utf-8"))

    assert truth["invoice_number"] in text
    assert "2120005.00" in text
    assert len(words) > 50
    for word in words:
        x0, y0, x1, y1 = word.bbox
        assert 0 <= x0 < x1 <= page.width and 0 <= y0 < y1 <= page.height
