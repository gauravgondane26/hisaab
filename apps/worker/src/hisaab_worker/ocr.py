"""OCR behind an interface so Tesseract can be swapped (PLAN.md section 2)."""

from typing import Protocol

import pytesseract
from PIL import Image

from hisaab_schemas.ocr import OCRWord


class OCREngine(Protocol):
    name: str

    def read(self, image: Image.Image) -> tuple[str, list[OCRWord]]:
        """Return the page text (one line per text line) and its words with pixel boxes."""
        ...


class TesseractEngine:
    def __init__(self, lang: str = "eng") -> None:
        self.lang = lang
        self.name = f"tesseract-{pytesseract.get_tesseract_version()}"

    def read(self, image: Image.Image) -> tuple[str, list[OCRWord]]:
        data = pytesseract.image_to_data(image, lang=self.lang, output_type=pytesseract.Output.DICT)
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
