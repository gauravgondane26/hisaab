import io
import json
import shutil
from pathlib import Path

import pypdfium2
import pytest
from PIL import Image

from hisaab_worker.pages import (
    MAX_PAGE_PIXELS,
    MAX_PAGES,
    RENDER_DPI,
    UnusableDocument,
    render_pages,
    to_png,
)

DATASET = Path(__file__).resolve().parents[3] / "eval" / "datasets" / "synthetic-v1"
tesseract_missing = shutil.which("tesseract") is None
EXIF_ORIENTATION = 0x0112


def pdf_of(*sizes: tuple[float, float]) -> bytes:
    """A PDF with blank pages of the given sizes, in points."""
    pdf = pypdfium2.PdfDocument.new()
    for width, height in sizes:
        pdf.new_page(width, height)
    buf = io.BytesIO()
    pdf.save(buf)
    pdf.close()
    return buf.getvalue()


def encoded(image: Image.Image, fmt: str, **save) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format=fmt, **save)
    return buf.getvalue()


def test_pdf_renders_one_image_per_page_at_ocr_resolution() -> None:
    pages = list(render_pages((DATASET / "0001.pdf").read_bytes(), "application/pdf"))
    assert len(pages) == 1
    width, height = pages[0].size
    assert abs(width - round(8.27 * RENDER_DPI)) <= 2  # A4 width in inches
    assert abs(height - round(11.69 * RENDER_DPI)) <= 2


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_images_render_as_a_single_rgb_page(fmt: str) -> None:
    pages = list(render_pages(encoded(Image.new("L", (40, 30), 255), fmt), f"image/{fmt.lower()}"))
    assert [(p.size, p.mode) for p in pages] == [((40, 30), "RGB")]


def test_to_png_round_trips() -> None:
    image = Image.new("RGB", (10, 10), (255, 0, 0))
    assert Image.open(io.BytesIO(to_png(image))).getpixel((5, 5)) == (255, 0, 0)


# --- input edge cases (W7D47) ---


def test_multi_page_pdf_renders_every_page_in_order() -> None:
    sizes = [(595, 842), (420, 595), (595, 842)]  # A4, A5, A4 in points
    pages = list(render_pages(pdf_of(*sizes), "application/pdf"))
    assert len(pages) == 3
    for page, (width, height) in zip(pages, sizes, strict=True):  # 300 DPI, sides rounded up
        assert 0 <= page.width - width * RENDER_DPI / 72 < 1.01
        assert 0 <= page.height - height * RENDER_DPI / 72 < 1.01


def test_pdf_over_the_page_limit_is_refused_before_rendering() -> None:
    too_many = pdf_of(*[(595, 842)] * (MAX_PAGES + 1))
    with pytest.raises(UnusableDocument, match=f"{MAX_PAGES + 1} pages; the limit is {MAX_PAGES}"):
        next(render_pages(too_many, "application/pdf"))


def test_pdf_with_no_pages_fails_to_open() -> None:
    # pdfium won't load it, so the document fails at OCR like any corrupt PDF (W7D43).
    with pytest.raises(pypdfium2.PdfiumError):
        next(render_pages(pdf_of(), "application/pdf"))


def test_a_huge_pdf_page_renders_within_the_pixel_cap() -> None:
    poster = (100 * 72, 100 * 72)  # 100 x 100 inches: 900 MP at 300 DPI
    (page,) = render_pages(pdf_of(poster), "application/pdf")
    assert page.width * page.height <= MAX_PAGE_PIXELS * 1.001  # each side rounded up
    assert page.width == page.height


def test_a_huge_photo_is_scaled_down_keeping_its_shape() -> None:
    photo = Image.new("RGB", (8000, 6000), "white")  # 48 MP, a phone camera's full size
    (page,) = render_pages(encoded(photo, "JPEG"), "image/jpeg")
    assert page.width * page.height <= MAX_PAGE_PIXELS
    assert abs(page.width / page.height - 8000 / 6000) < 0.01


def test_transparent_png_is_flattened_onto_white() -> None:
    image = Image.new("RGBA", (20, 10), (0, 0, 0, 0))  # transparent black, the usual export
    image.paste((0, 0, 0, 255), (0, 0, 10, 10))  # opaque black text on the left half
    (page,) = render_pages(encoded(image, "PNG"), "image/png")
    assert page.mode == "RGB"
    assert page.getpixel((15, 5)) == (255, 255, 255)  # was transparent: white, not black
    assert page.getpixel((5, 5)) == (0, 0, 0)


def test_photo_with_an_exif_rotation_renders_upright() -> None:
    upright = Image.new("RGB", (30, 60), "white")
    upright.paste((0, 0, 0), (0, 0, 30, 10))  # a dark band across the top
    exif = Image.Exif()
    exif[EXIF_ORIENTATION] = 6  # stored turned a quarter left; display rotates it right
    stored = upright.rotate(90, expand=True)  # PIL rotates counterclockwise
    (page,) = render_pages(encoded(stored, "JPEG", exif=exif), "image/jpeg")
    assert page.size == (30, 60)
    assert page.getpixel((15, 2))[0] < 50 and page.getpixel((15, 50))[0] > 200


@pytest.mark.skipif(tesseract_missing, reason="tesseract binary not installed")
def test_tesseract_reads_invoice_text_and_boxes() -> None:
    from hisaab_worker.ocr import TesseractEngine

    page = next(render_pages((DATASET / "0002.pdf").read_bytes(), "application/pdf"))
    text, words = TesseractEngine().read(page)
    truth = json.loads((DATASET / "0002.json").read_text(encoding="utf-8"))

    assert truth["invoice_number"] in text
    assert "2120005.00" in text
    assert len(words) > 50
    for word in words:
        x0, y0, x1, y1 = word.bbox
        assert 0 <= x0 < x1 <= page.width and 0 <= y0 < y1 <= page.height


@pytest.mark.skipif(tesseract_missing, reason="tesseract binary not installed")
def test_tesseract_reads_a_sideways_phone_photo_of_an_invoice() -> None:
    from hisaab_worker.ocr import TesseractEngine

    upright = next(render_pages((DATASET / "0002.pdf").read_bytes(), "application/pdf"))
    exif = Image.Exif()
    exif[EXIF_ORIENTATION] = 6
    photo = encoded(upright.rotate(90, expand=True), "JPEG", exif=exif, quality=90)
    (page,) = render_pages(photo, "image/jpeg")
    text, _ = TesseractEngine().read(page)
    truth = json.loads((DATASET / "0002.json").read_text(encoding="utf-8"))
    assert truth["invoice_number"] in text
