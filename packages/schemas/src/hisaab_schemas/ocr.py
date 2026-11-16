"""OCR output stored per document (documents/<id>/ocr.json) and served to the review UI."""

from pydantic import BaseModel


class OCRWord(BaseModel):
    text: str
    conf: float  # Tesseract word confidence, 0-100
    bbox: tuple[int, int, int, int]  # x0, y0, x1, y1 in page image pixels


class OCRPage(BaseModel):
    number: int  # 1-based
    width: int
    height: int
    image_key: str  # object-store key of the rendered PNG
    text: str
    words: list[OCRWord]


class OCRResult(BaseModel):
    engine: str
    pages: list[OCRPage]

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)
