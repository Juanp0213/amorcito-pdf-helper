"""Run the whole extraction for one PDF, using all CPU cores."""

import os
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from amorcito import netguard
from amorcito.pages import page_count, private_tempdir, render_page, text_layer_words
from amorcito.profiles import Profile, all_profiles, choose_profile
from amorcito.table import OcrReader, PageResult, TextLayerReader, find_layout, process_page, read_header


@dataclass
class Extraction:
    profile: Profile
    pages: list[PageResult]


class ExtractionError(Exception):
    pass


@contextmanager
def _temp_root(path):
    """Make every temp file (including Tesseract's) go into our private folder."""
    old = tempfile.tempdir
    tempfile.tempdir = str(path)
    try:
        yield
    finally:
        tempfile.tempdir = old


def _init_worker(tmp: str):
    netguard.install()
    tempfile.tempdir = tmp
    os.environ["OMP_THREAD_LIMIT"] = "1"  # one Tesseract thread per process; we parallelize by page


def _work(pdf_path: str, index: int, profile: Profile) -> PageResult:
    return process_page(Path(pdf_path), index, profile, read_summary_box=(index == 0))


def detect_profile(pdf_path: Path, profiles: list[Profile] | None = None) -> Profile:
    """Read the table header of the first page(s) that have one and pick the best profile."""
    profiles = profiles or all_profiles()
    base = profiles[0]
    for index in range(min(page_count(pdf_path), 3)):
        image = render_page(pdf_path, index, base.dpi)
        layout = find_layout(image)
        if layout is None:
            continue
        words = text_layer_words(pdf_path, index, base.dpi)
        if words is not None:
            reader = TextLayerReader(words)
        else:
            from amorcito.ocr import get_engine
            reader = OcrReader(image, get_engine("tesseract", base.ocr_languages))
        profile = choose_profile(read_header(reader, layout), profiles)
        if profile:
            return profile
    raise ExtractionError("No se reconoció la tabla de movimientos (ningún perfil coincide con los encabezados).")


def extract(pdf_path: Path, profile: Profile | None = None, workers: int | None = None, progress=None) -> Extraction:
    """Extract every page. `progress(done, total)` is called after each page."""
    pdf_path = Path(pdf_path)
    total = page_count(pdf_path)
    workers = workers or max(1, min(os.cpu_count() or 1, total))
    results: list[PageResult] = []
    with private_tempdir() as tmp, _temp_root(tmp):
        profile = profile or detect_profile(pdf_path)
        if workers == 1:
            for i in range(total):
                results.append(_work(str(pdf_path), i, profile))
                if progress:
                    progress(i + 1, total)
        else:
            with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(str(tmp),)) as pool:
                futures = [pool.submit(_work, str(pdf_path), i, profile) for i in range(total)]
                for done, _ in enumerate(as_completed(futures), 1):
                    if progress:
                        progress(done, total)
                results = [f.result() for f in futures]
    return Extraction(profile, results)
