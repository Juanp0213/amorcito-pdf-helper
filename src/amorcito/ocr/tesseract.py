"""Tesseract OCR engine (runs the local tesseract binary; nothing leaves the machine)."""

import os
import shutil
import sys
from pathlib import Path

import pytesseract
from PIL import Image

from amorcito.ocr.base import DATE, NUMBER, Line

WHITELIST = {NUMBER: "0123456789,.-()", DATE: "0123456789/"}


def find_tesseract() -> str | None:
    """Locate tesseract: AMORCITO_TESSERACT env var, a copy bundled next to the .exe,
    the usual Windows install folders, or the PATH."""
    candidates = [os.environ.get("AMORCITO_TESSERACT")]
    if getattr(sys, "frozen", False):
        candidates.append(str(Path(sys.executable).parent / "tesseract" / "tesseract.exe"))
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            candidates.append(str(Path(base) / "Tesseract-OCR" / "tesseract.exe"))
            candidates.append(str(Path(base) / "Programs" / "Tesseract-OCR" / "tesseract.exe"))
    candidates.append(shutil.which("tesseract"))
    for c in candidates:
        if c and Path(c).is_file():
            return c
    return None


class TesseractEngine:
    def __init__(self, languages: str = "spa+eng"):
        exe = find_tesseract()
        if exe is None:
            raise RuntimeError("No se encontró Tesseract. Instálelo (ver README) o defina AMORCITO_TESSERACT.")
        pytesseract.pytesseract.tesseract_cmd = exe
        bundled_data = Path(exe).parent / "tessdata"
        if bundled_data.is_dir() and "TESSDATA_PREFIX" not in os.environ:
            os.environ["TESSDATA_PREFIX"] = str(bundled_data)
        self.languages = languages

    def read_lines(self, image: Image.Image, kind: str) -> list[Line]:
        config = "--psm 6"
        if kind in WHITELIST:
            config += f" -c tessedit_char_whitelist={WHITELIST[kind]}"
        data = pytesseract.image_to_data(image, lang=self.languages, config=config,
                                         output_type=pytesseract.Output.DICT)
        groups: dict[tuple, list[int]] = {}
        for i, word in enumerate(data["text"]):
            if word.strip() and float(data["conf"][i]) >= 0:
                key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
                groups.setdefault(key, []).append(i)
        lines = []
        joiner = " " if kind not in WHITELIST else ""
        for idx in groups.values():
            idx.sort(key=lambda i: data["left"][i])
            lines.append(Line(
                text=joiner.join(data["text"][i].strip() for i in idx),
                top=min(data["top"][i] for i in idx),
                bottom=max(data["top"][i] + data["height"][i] for i in idx),
                conf=min(float(data["conf"][i]) for i in idx),
            ))
        return sorted(lines, key=lambda l: l.top)
