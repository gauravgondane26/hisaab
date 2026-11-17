"""OCR behind an interface so Tesseract can be swapped (PLAN.md section 2)."""

import hashlib
from pathlib import Path
from typing import Protocol

import pytesseract
from PIL import Image

from hisaab_schemas.ocr import OCRWord
from hisaab_worker import preprocess
from hisaab_worker.preprocess import remove_table_lines

# Fingerprint of the preprocessing source. It goes into the engine name, which ocr.json
# records and the eval's OCR cache matches on, so any edit to preprocessing (including a
# revert) makes cached OCR from other code unusable. Line endings are normalized so the same
# code hashes the same on Windows and Linux.
PREPROCESS_FINGERPRINT = hashlib.sha256(
    Path(preprocess.__file__).read_bytes().replace(b"\r\n", b"\n")
).hexdigest()[:8]

PREPROCESSORS = {"none": None, "lines": remove_table_lines}


class OCREngine(Protocol):
    name: str

    def read(self, image: Image.Image) -> tuple[str, list[OCRWord]]:
        """Return the page text (one line per text line) and its words with pixel boxes."""
        ...


class TesseractEngine:
    def __init__(self, lang: str = "eng", preprocess: str = "lines", psm: int = 4) -> None:
        if preprocess not in PREPROCESSORS:
            raise ValueError(f"unknown preprocess {preprocess!r}; known: {sorted(PREPROCESSORS)}")
        self.lang = lang
        self.preprocess = preprocess
        # Page segmentation mode 4 ("single column of variable-size text") reads table rows left
        # to right; Tesseract's default (3) often reads bordered tables column by column (W2D8b).
        self.psm = psm
        # The name goes into ocr.json, so cached OCR from other settings is recognizable.
        suffix = ("" if preprocess == "none" else f"+{preprocess}.{PREPROCESS_FINGERPRINT}") + (
            f"+psm{psm}" if psm != 3 else ""
        )
        self.name = f"tesseract-{pytesseract.get_tesseract_version()}{suffix}"

    def read(self, image: Image.Image) -> tuple[str, list[OCRWord]]:
        """Word boxes are in the original image's pixels; preprocessing never moves pixels."""
        step = PREPROCESSORS[self.preprocess]
        source = step(image) if step else image
        data = pytesseract.image_to_data(
            source, lang=self.lang, config=f"--psm {self.psm}", output_type=pytesseract.Output.DICT
        )
        words: list[OCRWord] = []
        lines: dict[tuple[int, int, int], list[str]] = {}
        for i, text in enumerate(data["text"]):
            text = text.strip()
            conf = float(data["conf"][i])
            if not text or conf < 0:
                continue
            x, y, w, h = (data[k][i] for k in ("left", "top", "width", "height"))
            words.append(OCRWord(text=text, conf=conf, bbox=(x, y, x + w, y + h)))
            line = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines.setdefault(line, []).append(text)
        return "\n".join(" ".join(ws) for ws in lines.values()), words
