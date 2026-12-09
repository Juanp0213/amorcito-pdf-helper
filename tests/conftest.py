"""Every test runs with the network blocked, and fails if anything even tried
to open a connection (even if the error was swallowed somewhere)."""

import shutil

import pytest

from amorcito import netguard


def pytest_configure(config):
    netguard.install()


@pytest.fixture(autouse=True)
def _no_network_attempts():
    netguard.attempts.clear()
    yield
    assert netguard.attempts == [], f"Code attempted network access: {netguard.attempts}"
    netguard.attempts.clear()


def tesseract_available() -> bool:
    try:
        from amorcito.ocr.tesseract import find_tesseract
    except ImportError:
        return shutil.which("tesseract") is not None
    return find_tesseract() is not None


needs_tesseract = pytest.mark.skipif(not tesseract_available(), reason="Tesseract is not installed")
