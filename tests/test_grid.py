import numpy as np
import pytest

import fake_statement as fs
from amorcito.grid import _longest_runs, binarize, dark_mask, find_grid
from amorcito.pages import render_page

DPI = 300
S = DPI / 72


@pytest.fixture(scope="module")
def scanned(tmp_path_factory):
    st = fs.make_statement(120, seed=4)
    return fs.write_scanned_pdf(st, tmp_path_factory.mktemp("g") / "s.pdf")


def expected_edges():
    return [x * S for x in fs._col_edges()]


@pytest.mark.parametrize("page", [0, 1])
def test_vertical_lines_match_columns(scanned, page):
    grid = find_grid(render_page(scanned, page, DPI))
    centers = [(a + b) / 2 for a, b in grid.verticals]
    assert len(centers) == 7
    for found, exp in zip(centers, expected_edges()):
        assert abs(found - exp) < 6


def test_horizontal_lines_page1(scanned):
    grid = find_grid(render_page(scanned, 0, DPI))
    centers = [(a + b) / 2 for a, b in grid.horizontals]
    expected = [y * S for y in (30, 45, 150, 150 + fs.HEADER_H, fs.TABLE_BOTTOM)]
    assert len(centers) == len(expected)
    for found, exp in zip(centers, expected):
        assert abs(found - exp) < 6


def test_column_crops_contain_no_line_pixels(scanned):
    img = render_page(scanned, 1, DPI)
    grid = find_grid(img)
    top, bottom = grid.horizontals[1][1] + 5, grid.horizontals[2][0] - 5
    mask = dark_mask(np.asarray(img))
    for x0, x1 in grid.columns():
        strip = mask[top:bottom, x0:x1]
        # no unbroken vertical dark run taller than one text line (~40 px at 300 DPI)
        assert _longest_runs(strip).max() < 60


def test_binarize_is_black_and_white(scanned):
    img = binarize(render_page(scanned, 0, DPI).crop((0, 0, 800, 800)))
    assert set(np.unique(np.asarray(img))) <= {0, 255}


@pytest.mark.parametrize("page, top", [(0, 150), (1, 30)])
def test_table_span(scanned, page, top):
    grid = find_grid(render_page(scanned, page, DPI))
    t, b = grid.table_span()
    assert abs(t - top * S) < 8
    assert abs(b - fs.TABLE_BOTTOM * S) < 8
