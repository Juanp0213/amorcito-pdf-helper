"""Load pages: as an image (for grid detection and OCR) and, if a PDF page has
embedded text, as words from the PDF text layer (so we never OCR digital pages).

Image files (PNG, JPG, TIFF; multi-page TIFF too) are accepted as well: each image
or TIFF frame is one page.
"""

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
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
SUPPORTED_SUFFIXES = {".pdf"} | IMAGE_SUFFIXES
PAGE_WIDTH_INCHES = 8.5  # images are scaled as if they were the full page width


def is_image(path: Path) -> bool:
    return Path(path).suffix.lower() in IMAGE_SUFFIXES


@dataclass
class Word:
    text: str
    x0: float
    top: float
    x1: float
    bottom: float


def page_count(pdf_path: Path) -> int:
    if is_image(pdf_path):
        with Image.open(pdf_path) as img:
            return getattr(img, "n_frames", 1)
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        return len(pdf)
    finally:
        pdf.close()


def render_page(pdf_path: Path, index: int, dpi: int = 300) -> Image.Image:
    """Render one page to a grayscale image, in memory (nothing written to disk)."""
    if is_image(pdf_path):
        return _load_image(pdf_path, index, dpi)
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        bitmap = pdf[index].render(scale=dpi / 72, grayscale=True)
        return bitmap.to_pil().convert("L")
    finally:
        pdf.close()


def _load_image(path: Path, index: int, dpi: int) -> Image.Image:
    """An image file page, scaled so its width matches a letter page at `dpi`
    (screenshots and scans come in any size; OCR works best at a consistent scale)."""
    with Image.open(path) as img:
        img.seek(index)
        gray = img.convert("L")
    target = round(PAGE_WIDTH_INCHES * dpi)
    if gray.width != target:
        gray = gray.resize((target, round(gray.height * target / gray.width)), Image.LANCZOS)
    return gray


def text_layer_words(pdf_path: Path, index: int, dpi: int = 300) -> list[Word] | None:
    """Words from the PDF's own text, scaled to the rendered image's pixels.
    Returns None if the page has (almost) no embedded text, i.e. it needs OCR."""
    if is_image(pdf_path):
        return None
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
