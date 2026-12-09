"""What every OCR engine (and the PDF text layer) must provide.

To add another engine (e.g. PaddleOCR), write a class with the same `read_lines`
method and register it in `ocr/__init__.py`.
"""

from dataclasses import dataclass
from typing import Protocol

from PIL import Image

# What kind of content a column holds. Engines can use it to restrict characters.
TEXT, NUMBER, DATE = "text", "number", "date"


@dataclass
class Line:
    """One line of text inside a column, in page pixel coordinates."""
    text: str
    top: float
    bottom: float
    conf: float = 100.0   # 0-100; 100 for text that came from the PDF itself

    @property
    def center(self) -> float:
        return (self.top + self.bottom) / 2


class OcrEngine(Protocol):
    def read_lines(self, image: Image.Image, kind: str) -> list[Line]:
        """Read all text lines in `image` (coordinates relative to the image)."""
        ...
