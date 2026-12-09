"""OCR engines. To add one (e.g. PaddleOCR), implement `read_lines` (see base.py) and add it here."""


def get_engine(name: str, languages: str):
    if name == "tesseract":
        from amorcito.ocr.tesseract import TesseractEngine
        return TesseractEngine(languages)
    raise ValueError(f"Unknown OCR engine: {name}")
