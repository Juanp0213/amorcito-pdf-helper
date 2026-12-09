"""Load PDF pages: as an image (for grid detection and OCR) and, if the page has
embedded text, as words from the PDF text layer (so we never OCR digital pages)."""

import os
import shutil
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image

MIN_TEXT_CHARS = 20  # fewer embedded characters than this = treat the page as an image


@dataclass
class Word:
    text: str
    x0: float
    top: float
    x1: float
    bottom: float


def page_count(pdf_path: Path) -> int:
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        return len(pdf)
    finally:
        pdf.close()


def render_page(pdf_path: Path, index: int, dpi: int = 300) -> Image.Image:
    """Render one page to a grayscale image, in memory (nothing written to disk)."""
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        bitmap = pdf[index].render(scale=dpi / 72, grayscale=True)
        return bitmap.to_pil().convert("L")
    finally:
        pdf.close()


def text_layer_words(pdf_path: Path, index: int, dpi: int = 300) -> list[Word] | None:
    """Words from the PDF's own text, scaled to the rendered image's pixels.
    Returns None if the page has (almost) no embedded text, i.e. it needs OCR."""
    scale = dpi / 72
    with pdfplumber.open(str(pdf_path)) as pdf:
        page = pdf.pages[index]
        if len(page.chars) < MIN_TEXT_CHARS:
            return None
        return [Word(w["text"], w["x0"] * scale, w["top"] * scale, w["x1"] * scale, w["bottom"] * scale)
                for w in page.extract_words(keep_blank_chars=False, use_text_flow=False)]


@contextmanager
def private_tempdir():
    """A private temp folder for anything OCR writes to disk. Always deleted afterwards,
    also if processing fails."""
    path = Path(tempfile.mkdtemp(prefix="amorcito-"))
    try:
        os.chmod(path, 0o700)
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
