import random
from pathlib import Path

import numpy as np
import pypdfium2
import pytest
from PIL import Image

from eval.generator.noise import LEVELS, degrade, degrade_page, noise_params

CLEAN_PDF = Path(__file__).resolve().parents[2] / "datasets" / "synthetic-v1" / "0001.pdf"


@pytest.mark.parametrize("level", sorted(LEVELS))
def test_params_are_seeded_and_within_the_level(level: str) -> None:
    ranges = LEVELS[level]
    for i in range(50):
        params = noise_params(random.Random(f"7:{i}:noise"), level)
        assert params == noise_params(random.Random(f"7:{i}:noise"), level)
        assert ranges["dpi"][0] <= params["dpi"] <= ranges["dpi"][1]
        assert abs(params["skew"]) <= ranges["skew"]
        assert ranges["blur"][0] <= params["blur"] <= ranges["blur"][1]
    stamped = [noise_params(random.Random(f"7:{i}:noise"), "heavy")["stamp"] for i in range(20)]
    assert all(stamped)  # the heavy level always stamps


def test_degrade_is_deterministic_and_scans_at_the_chosen_dpi() -> None:
    params = noise_params(random.Random("1:1:noise"), "heavy")
    pdf = CLEAN_PDF.read_bytes()
    scanned = degrade(pdf, params)
    assert scanned == degrade(pdf, params)

    doc = pypdfium2.PdfDocument(scanned)
    try:
        assert len(doc) == 1
        width_pt, _ = doc[0].get_size()
        # The page holds one image at the scan's dpi; the skewed page is a little wider.
        image = doc[0].get_objects().__next__().get_bitmap().to_pil()
        assert image.width == pytest.approx(width_pt / 72 * params["dpi"], rel=0.01)
    finally:
        doc.close()


def test_stamp_skew_and_blur_change_the_page() -> None:
    page = Image.new("RGB", (800, 1100), "white")
    clean = {"dpi": 100, "skew": 0, "blur": 0, "stamp": None}
    assert degrade_page(page, clean).tobytes() == page.tobytes()

    stamp = {
        "word": "PAID",
        "color": [200, 30, 30],
        "x": 0.5,
        "y": 0.5,
        "angle": 20.0,
        "opacity": 0.7,
    }
    stamped = np.asarray(degrade_page(page, clean | {"stamp": stamp}))
    assert stamped.shape == (1100, 800, 3)
    ink = (stamped[..., 0] > 150) & (stamped[..., 1] < 150)  # red, not white
    assert ink.any() and ink[:, :200].sum() == 0  # pressed near the centre, not the edge

    skewed = degrade_page(page, clean | {"skew": 3.0})
    assert skewed.width > page.width and skewed.height > page.height  # expanded, not cropped
