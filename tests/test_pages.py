import pytest

from amorcito.pages import page_count, private_tempdir, render_page, text_layer_words
from fake_statement import make_statement, write_digital_pdf, write_scanned_pdf


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    d = tmp_path_factory.mktemp("pdfs")
    st = make_statement(70, seed=2)
    return write_digital_pdf(st, d / "digital.pdf"), write_scanned_pdf(st, d / "scanned.pdf")


def test_page_count(pdfs):
    digital, scanned = pdfs
    assert page_count(digital) == page_count(scanned) == 2


def test_scanned_page_has_no_text_layer(pdfs):
    assert text_layer_words(pdfs[1], 0) is None


def test_digital_page_text_layer_is_used(pdfs):
    words = text_layer_words(pdfs[0], 0, dpi=300)
    assert words and any(w.text == "FECHA" for w in words)
    # coordinates are in 300-DPI pixels: inside a US letter page (2550 x 3300)
    assert all(0 <= w.x0 < w.x1 <= 2550 and 0 <= w.top < w.bottom <= 3300 for w in words)


def test_render_page_grayscale_300dpi(pdfs):
    img = render_page(pdfs[1], 0, dpi=300)
    assert img.mode == "L"
    w, h = img.size  # Pillow's page size can be off by a pixel
    assert abs(w - 2550) <= 2 and abs(h - 3300) <= 2


def test_private_tempdir_is_removed_even_on_error():
    with pytest.raises(RuntimeError):
        with private_tempdir() as d:
            (d / "page.png").write_bytes(b"x")
            saved = d
            raise RuntimeError("boom")
    assert not saved.exists()


def _page_images(pdf, dpi=200):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(pdf))
    try:
        return [doc[i].render(scale=dpi / 72, grayscale=True).to_pil().convert("L") for i in range(len(doc))]
    finally:
        doc.close()


def test_image_files_are_pages(pdfs, tmp_path):
    from amorcito.pages import is_image
    imgs = _page_images(pdfs[1])
    png = tmp_path / "p.png"
    imgs[0].save(png)
    tif = tmp_path / "all.tiff"
    imgs[0].save(tif, save_all=True, append_images=imgs[1:])
    assert is_image(png) and is_image(tif)
    assert page_count(png) == 1 and page_count(tif) == len(imgs)
    assert text_layer_words(png, 0) is None
    page = render_page(tif, 1, dpi=300)
    assert page.mode == "L" and page.width == 2550   # scaled to a letter page at 300 DPI
