"""Read one page: find the table, identify columns from the header, read each column,
and line the cells up into rows.

Works the same for OCR pages and pages with embedded text: only the "reader" differs.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps

from amorcito.grid import LINE_MARGIN, binarize, find_grid
from amorcito.ocr.base import NUMBER, TEXT, Line
from amorcito.pages import Word, render_page, text_layer_words
from amorcito.profiles import COLUMN_KINDS, Profile, normalize

PAD = 12  # white border added around crops: Tesseract reads text touching the edge poorly


@dataclass
class RawRow:
    page: int                      # 1-based page number
    cells: dict[str, Line]         # column key -> text read in that cell


@dataclass
class PageResult:
    page: int
    status: str                    # ok | no_table | no_header
    rows: list[RawRow] = field(default_factory=list)
    summary: dict[str, str] = field(default_factory=dict)   # summary key -> raw number text
    header_texts: list[str] = field(default_factory=list)
    used_ocr: bool = True


# ---------------------------------------------------------------- readers

class OcrReader:
    def __init__(self, image: Image.Image, engine):
        self.image, self.engine = image, engine

    def read_lines(self, box, kind) -> list[Line]:
        x0, y0, x1, y1 = box
        if x1 - x0 < 5 or y1 - y0 < 5:
            return []
        crop = ImageOps.expand(binarize(self.image.crop(box)), border=PAD, fill=255)
        lines = self.engine.read_lines(crop, kind)
        for line in lines:
            line.top += y0 - PAD
            line.bottom += y0 - PAD
        return lines


class TextLayerReader:
    def __init__(self, words: list[Word]):
        self.words = words

    def read_lines(self, box, kind) -> list[Line]:
        x0, y0, x1, y1 = box
        inside = [w for w in self.words
                  if x0 <= (w.x0 + w.x1) / 2 <= x1 and y0 <= (w.top + w.bottom) / 2 <= y1]
        inside.sort(key=lambda w: (w.top, w.x0))
        lines: list[list[Word]] = []
        for w in inside:
            if lines and abs(w.top - lines[-1][0].top) < (w.bottom - w.top) / 2:
                lines[-1].append(w)
            else:
                lines.append([w])
        joiner = " " if kind == TEXT else ""
        return [Line(joiner.join(w.text for w in sorted(ws, key=lambda w: w.x0)),
                     min(w.top for w in ws), max(w.bottom for w in ws)) for ws in lines]


# ---------------------------------------------------------------- page layout

@dataclass
class Layout:
    columns: list[tuple[int, int]]
    header: tuple[int, int]        # y-range of the header band
    body: tuple[int, int]          # y-range of the table body
    table_top: int


def find_layout(image: Image.Image) -> Layout | None:
    grid = find_grid(image)
    span = grid.table_span()
    if len(grid.verticals) < 4 or span is None:
        return None
    top, bottom = span
    # horizontal lines inside the table: the first one below the top closes the header
    inner = [h for h in grid.horizontals if top + 20 < h[0] < bottom - 20]
    if not inner:
        return None
    header_end = inner[0]
    bottom_lines = [h for h in grid.horizontals if abs(h[0] - bottom) < 15]
    body_end = bottom_lines[0][0] if bottom_lines else bottom
    return Layout(
        columns=grid.columns(),
        header=(top + LINE_MARGIN, header_end[0] - LINE_MARGIN),
        body=(header_end[1] + LINE_MARGIN, body_end - LINE_MARGIN),
        table_top=top,
    )


def read_header(reader, layout: Layout) -> list[str]:
    y0, y1 = layout.header
    return [" ".join(l.text for l in reader.read_lines((x0, y0, x1, y1), TEXT)) for x0, x1 in layout.columns]


# ---------------------------------------------------------------- rows

def assemble_rows(page: int, columns: dict[str, list[Line]]) -> list[RawRow]:
    """Group cells from all columns into rows by their vertical position."""
    items = [(key, line) for key, lines in columns.items() for line in lines]
    if not items:
        return []
    heights = sorted(l.bottom - l.top for _, l in items)
    tolerance = max(heights[len(heights) // 2] * 0.6, 5)
    items.sort(key=lambda kl: kl[1].center)
    clusters: list[list[tuple[str, Line]]] = []
    for key, line in items:
        if clusters and line.center - clusters[-1][0][1].center <= tolerance:
            clusters[-1].append((key, line))
        else:
            clusters.append([(key, line)])
    rows = []
    for cluster in clusters:
        cells: dict[str, Line] = {}
        for key, line in cluster:
            if key in cells:   # two fragments in one cell: join them
                prev = cells[key]
                sep = " " if COLUMN_KINDS[key] == TEXT else ""
                cells[key] = Line(prev.text + sep + line.text, min(prev.top, line.top),
                                  max(prev.bottom, line.bottom), min(prev.conf, line.conf))
            else:
                cells[key] = line
        if any(k in cells for k in ("date", "amount", "debit", "credit")):
            rows.append(RawRow(page, cells))
    return rows


# ---------------------------------------------------------------- summary box

def read_summary(reader, image: Image.Image, layout: Layout, profile: Profile) -> dict[str, str]:
    """Find summary labels (e.g. SALDO ANTERIOR) above the table and take the number after each."""
    if not profile.summary or layout.table_top < 100:
        return {}
    lines = reader.read_lines((0, 0, image.width, layout.table_top - LINE_MARGIN), TEXT)
    found = {}
    for line in lines:
        text = normalize_keep_numbers(line.text)
        for key, labels in profile.summary.items():
            for label in labels:
                pos = text.find(normalize(label))
                if key in found or pos < 0:
                    continue
                # first number after the label; no spaces inside, so the next label is never absorbed
                m = NUMBER_AFTER_LABEL.match(text, pos + len(normalize(label)))
                if m:
                    found[key] = m.group(1)
    return found


NUMBER_AFTER_LABEL = re.compile(r"[\s$:A-Z]*?\s*([-(]?(?:\d|[.,]\d)[\d.,OI]*\)?-?)")


def normalize_keep_numbers(text: str) -> str:
    """Like normalize(), but keeps the characters numbers are made of."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 .,()$\-]", " ", text)).strip()


# ---------------------------------------------------------------- one page

def process_page(pdf_path: Path, index: int, profile: Profile, engine=None, read_summary_box: bool = False) -> PageResult:
    image = render_page(pdf_path, index, profile.dpi)
    words = text_layer_words(pdf_path, index, profile.dpi)
    if words is not None:
        reader = TextLayerReader(words)
    else:
        if engine is None:
            from amorcito.ocr import get_engine
            engine = get_engine("tesseract", profile.ocr_languages)
        reader = OcrReader(image, engine)
    result = PageResult(page=index + 1, status="ok", used_ocr=words is None)

    layout = find_layout(image)
    if layout is None:
        result.status = "no_table"
        return result
    result.header_texts = read_header(reader, layout)
    keys = profile.match_header(result.header_texts)
    if not profile.is_complete(keys):
        result.status = "no_header"
        return result

    y0, y1 = layout.body
    columns = {}
    for key, (x0, x1) in zip(keys, layout.columns):
        if key:
            columns[key] = reader.read_lines((x0, y0, x1, y1), COLUMN_KINDS[key])
    result.rows = assemble_rows(index + 1, columns)
    if read_summary_box:
        result.summary = read_summary(reader, image, layout, profile)
    return result
