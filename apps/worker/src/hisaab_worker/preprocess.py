"""Image preprocessing before OCR.

Table grid lines confuse Tesseract's page segmentation: on bordered tables it merges cells,
reads borders as characters and drops whole blocks (the W1D7 baseline lost 71% of the bordered
layout's totals). Removing long straight lines first lets it see plain text in columns.
"""

import cv2
import numpy as np
from PIL import Image

# A ruled line is long and thin, relative to the page so DPI doesn't matter:
# - at least 1/40 of the page dimension long (an A4 page at 300 DPI is ~2480 px wide, so
#   ~62 px; ordinary glyphs are far shorter);
# - at most 1/250 of the page width thick (~10 px), so the thick strokes of large bold
#   headings like "INVOICE", which can be taller than the length threshold, survive.
MIN_LINE_FRACTION = 1 / 40
MAX_THICKNESS_FRACTION = 1 / 250


def _thin_runs(ink: np.ndarray, kernel: np.ndarray, thickness_axis: int, max_thick: int):
    """Ink runs at least as long as `kernel`, keeping only components thin enough to be lines."""
    runs = cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(runs, connectivity=8)
    size = cv2.CC_STAT_HEIGHT if thickness_axis == 0 else cv2.CC_STAT_WIDTH
    keep = np.zeros(count, dtype=bool)
    keep[1:] = stats[1:, size] <= max_thick  # label 0 is background
    return np.where(keep[labels], 255, 0).astype(np.uint8)


def remove_table_lines(image: Image.Image) -> Image.Image:
    """Paint long, thin horizontal and vertical strokes white; leave everything else."""
    gray = np.array(image.convert("L"))
    # Dark-on-light binarization (Otsu picks the threshold), inverted so ink is 255.
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)

    height, width = ink.shape
    max_thick = max(3, int(width * MAX_THICKNESS_FRACTION))
    h_len = max(1, int(width * MIN_LINE_FRACTION))
    v_len = max(1, int(height * MIN_LINE_FRACTION))
    rect = cv2.MORPH_RECT
    lines = _thin_runs(ink, cv2.getStructuringElement(rect, (h_len, 1)), 0, max_thick) | (
        _thin_runs(ink, cv2.getStructuringElement(rect, (1, v_len)), 1, max_thick)
    )
    # Grow the mask a little so anti-aliased line edges go too.
    lines = cv2.dilate(lines, cv2.getStructuringElement(rect, (3, 3)))

    cleaned = gray.copy()
    cleaned[lines > 0] = 255
    return Image.fromarray(cleaned)
