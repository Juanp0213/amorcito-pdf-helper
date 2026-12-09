"""Find the printed table grid (long straight lines) on a page image, using numpy only.

Column strips are later cropped *inside* the lines, so grid lines never reach the OCR.
"""

from dataclasses import dataclass

import numpy as np
from PIL import Image

LINE_MARGIN = 4  # pixels kept away from a grid line when cropping


@dataclass
class Grid:
    verticals: list[tuple[int, int]]    # (x_start, x_end) of each vertical line, left to right
    horizontals: list[tuple[int, int]]  # (y_start, y_end) of each horizontal line, top to bottom
    v_extents: list[tuple[int, int]]    # (y_top, y_bottom) of each vertical line

    def table_span(self) -> tuple[int, int] | None:
        """Top and bottom of the table: where the inner column separators run."""
        inner = self.v_extents[1:-1] or self.v_extents
        if not inner:
            return None
        tops = sorted(t for t, _ in inner)
        bottoms = sorted(b for _, b in inner)
        return tops[len(tops) // 2], bottoms[len(bottoms) // 2]

    def columns(self) -> list[tuple[int, int]]:
        """Inner x-range of each column between two vertical lines."""
        return [(a[1] + LINE_MARGIN, b[0] - LINE_MARGIN) for a, b in zip(self.verticals, self.verticals[1:])]

    def bands(self) -> list[tuple[int, int]]:
        """Inner y-range between consecutive horizontal lines."""
        return [(a[1] + LINE_MARGIN, b[0] - LINE_MARGIN) for a, b in zip(self.horizontals, self.horizontals[1:])]


def otsu_threshold(gray: np.ndarray) -> int:
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    levels = np.arange(256)
    w0 = np.cumsum(hist)
    m0 = np.cumsum(hist * levels)
    w1 = total - w0
    with np.errstate(divide="ignore", invalid="ignore"):
        between = (m0[-1] * w0 / total - m0) ** 2 / (w0 * w1 / total)
    return int(np.nanargmax(between))


def dark_mask(gray: np.ndarray) -> np.ndarray:
    t = min(max(otsu_threshold(gray), 100), 180)
    return gray < t


def _longest_runs(mask: np.ndarray, with_end: bool = False):
    """For each column of `mask`, the longest run of consecutive True values (top to bottom),
    and optionally the row where that run ends."""
    run = np.zeros(mask.shape[1], np.int32)
    best = np.zeros(mask.shape[1], np.int32)
    end = np.zeros(mask.shape[1], np.int32)
    for y, row in enumerate(mask):
        run += 1
        run *= row
        longer = run > best
        best[longer] = run[longer]
        end[longer] = y
    return (best, end) if with_end else best


def _group(indices: np.ndarray) -> list[tuple[int, int]]:
    """Group consecutive indices into (start, end) bands."""
    groups = []
    for i in indices.tolist():
        if groups and i - groups[-1][1] <= 2:
            groups[-1][1] = i
        else:
            groups.append([i, i])
    return [(a, b) for a, b in groups]


def find_grid(image: Image.Image, min_v_frac: float = 0.15, min_h_frac: float = 0.4) -> Grid:
    gray = np.asarray(image.convert("L"))
    mask = dark_mask(gray)
    # Bridge 1-pixel breaks (anti-aliasing, compression) along the line direction.
    v_mask = mask.copy()
    v_mask[1:-1] |= mask[:-2] & mask[2:]
    h_mask = mask.copy()
    h_mask[:, 1:-1] |= mask[:, :-2] & mask[:, 2:]
    h, w = mask.shape
    v_runs, v_end = _longest_runs(v_mask, with_end=True)
    h_runs = _longest_runs(h_mask.T)
    verticals = _group(np.nonzero(v_runs >= max(min_v_frac * h, 100))[0])
    horizontals = _group(np.nonzero(h_runs >= min_h_frac * w)[0])
    extents = []
    for a, b in verticals:
        x = a + int(np.argmax(v_runs[a:b + 1]))
        extents.append((int(v_end[x] - v_runs[x] + 1), int(v_end[x])))
    return Grid(verticals, horizontals, extents)


def binarize(image: Image.Image) -> Image.Image:
    """Pure black/white image (removes faint gray from backgrounds and line edges)."""
    gray = np.asarray(image.convert("L"))
    t = min(max(otsu_threshold(gray), 100), 200) if gray.min() < 128 else 128
    return Image.fromarray(np.where(gray < t, 0, 255).astype(np.uint8))
