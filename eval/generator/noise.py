"""Make a rendered invoice look scanned: lower resolution, skew, blur, a rubber stamp.

Seeded per document: `noise_params` draws the values, `degrade` applies them. The result is
a PDF holding one JPEG-compressed image per page, which is what a scanner or a phone-scan app
produces, so the pipeline handles it exactly like a real scan.
"""

import io
import random
import time

import pypdfium2
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# Ranges per noise level; each document draws its own values from them.
LEVELS = {
    # An office scanner: legible, slightly crooked, a stamp on about half the pages.
    "scan": {
        "dpi": (150, 200),
        "skew": 1.5,
        "blur": (0.0, 0.8),
        "stamp": 0.5,
        "quality": (60, 85),
    },
    # A poor scan or a photo of the page: low resolution, visibly crooked, blurred, stamped.
    "heavy": {
        "dpi": (100, 130),
        "skew": 4.0,
        "blur": (0.6, 1.4),
        "stamp": 1.0,
        "quality": (35, 60),
    },
}
STAMP_WORDS = ("PAID", "RECEIVED", "VERIFIED", "ENTERED", "ORIGINAL")
STAMP_COLORS = ((200, 30, 30), (30, 60, 180), (90, 40, 150))
FIXED_DATE = time.strptime("2025-01-01", "%Y-%m-%d")


def noise_params(rng: random.Random, level: str) -> dict:
    """One document's noise, drawn from the level's ranges (recorded in the manifest)."""
    r = LEVELS[level]
    return {
        "level": level,
        "dpi": rng.randint(*r["dpi"]),
        "skew": round(rng.uniform(-r["skew"], r["skew"]), 2),  # degrees, counter-clockwise
        "blur": round(rng.uniform(*r["blur"]), 2),  # Gaussian radius in pixels at that dpi
        "jpeg_quality": rng.randint(*r["quality"]),
        "stamp": _stamp_params(rng) if rng.random() < r["stamp"] else None,
    }


def _stamp_params(rng: random.Random) -> dict:
    return {
        "word": rng.choice(STAMP_WORDS),
        "color": list(rng.choice(STAMP_COLORS)),
        "x": round(rng.uniform(0.2, 0.8), 3),  # stamp centre, as a share of page width
        "y": round(rng.uniform(0.15, 0.85), 3),  # and of page height
        "angle": round(rng.uniform(-35, 35), 1),
        "opacity": round(rng.uniform(0.45, 0.8), 2),
    }


def degrade(pdf: bytes, params: dict) -> bytes:
    """Rasterize every page at the params' dpi, degrade it, and wrap the images in a PDF."""
    doc = pypdfium2.PdfDocument(pdf)
    try:
        pages = [page.render(scale=params["dpi"] / 72).to_pil().convert("RGB") for page in doc]
    finally:
        doc.close()
    scanned = [degrade_page(page, params) for page in pages]
    buf = io.BytesIO()
    scanned[0].save(
        buf,
        "PDF",
        save_all=True,
        append_images=scanned[1:],
        resolution=params["dpi"],
        quality=params["jpeg_quality"],
        # Fixed dates: Pillow otherwise stamps the current time, breaking byte-identical output.
        creationDate=FIXED_DATE,
        modDate=FIXED_DATE,
    )
    return buf.getvalue()


def degrade_page(image: Image.Image, params: dict) -> Image.Image:
    if params["stamp"]:
        image = _stamp(image, params["stamp"], params["dpi"])
    if params["skew"]:
        image = image.rotate(
            params["skew"], resample=Image.Resampling.BICUBIC, expand=True, fillcolor="white"
        )
    if params["blur"]:
        image = image.filter(ImageFilter.GaussianBlur(params["blur"]))
    return image


def _stamp(page: Image.Image, stamp: dict, dpi: int) -> Image.Image:
    """A boxed word in ink colour, rotated and pressed onto the page at partial opacity."""
    font = ImageFont.load_default(size=round(0.4 * dpi))  # letters about 0.4 inch tall
    left, top, right, bottom = ImageDraw.Draw(page).textbbox((0, 0), stamp["word"], font=font)
    pad, line = round(0.1 * dpi), max(2, round(0.03 * dpi))
    layer = Image.new("RGBA", (right - left + 2 * pad, bottom - top + 2 * pad), (0, 0, 0, 0))
    ink = (*stamp["color"], round(255 * stamp["opacity"]))
    draw = ImageDraw.Draw(layer)
    draw.rounded_rectangle(
        (0, 0, layer.width - 1, layer.height - 1), radius=pad, outline=ink, width=line
    )
    draw.text((pad - left, pad - top), stamp["word"], font=font, fill=ink)
    layer = layer.rotate(stamp["angle"], resample=Image.Resampling.BICUBIC, expand=True)
    x = round(stamp["x"] * page.width - layer.width / 2)
    y = round(stamp["y"] * page.height - layer.height / 2)
    stamped = page.copy()
    stamped.paste(layer, (x, y), layer)
    return stamped
