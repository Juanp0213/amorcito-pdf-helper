"""Synthetic bank statements for tests. All names and numbers are made up.

The layout mimics a Bancolombia savings statement: a RESUMEN box on page 1, a table
with grid lines (FECHA | DESCRIPCIÓN | SUCURSAL | DCTO. | VALOR | SALDO), monospaced
data, D/MM dates, signed amounts, a footer and "PÁGINA: n".

- write_digital_pdf(): a PDF with real text (uses PDF built-in fonts, no font files).
- write_scanned_pdf(): the same pages rendered to images, saved as an image-only PDF,
  like the statements this tool is built for.

Errors can be injected to test the checks:
- printed={row_index: {"amount": "...", "balance": "..."}} prints a wrong value
- skip_rows={row_index} leaves a row out of the PDF
"""

import random
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

PAGE_W, PAGE_H = 612, 792            # US letter, points
LEFT, RIGHT = 25, 590
COL_FRACTIONS = [0.105, 0.295, 0.156, 0.098, 0.182, 0.164]
HEADERS = ["FECHA", "DESCRIPCIÓN", "SUCURSAL", "DCTO.", "VALOR", "SALDO"]
TABLE_BOTTOM = 740
ROW_PITCH = 11.5
HEADER_H = 18
FONT_SIZE = 9

FAKE_NAMES = ["ANA PRUEBA", "LUIS EJEMPLO", "CARLOS FICTICIO", "MARIA DEMO", "PEDRO TEST",
              "SOFIA MUESTRA", "JUAN INVENTADO", "LAURA SIMULADA", "DIEGO FALSO", "ELENA MODELO"]
CREDIT_TYPES = ["PAGO QR {}", "PAGO LLAVE {}", "TRANSFERENCIA DE {}", "PAGO INTERBANC EMPRESA S.A.S"]
DEBIT_TYPES = ["IMPTO GOBIERNO 4X1000", "CUOTA PLAN CANAL NEGOCIOS", "IVA CUOTA PLAN CANAL",
               "COMPRA EN TIENDA EJEMPLO", "RETIRO CAJERO", "TRANSFERENCIA A {}"]


@dataclass
class FakeRow:
    date: str
    description: str
    amount: Decimal
    balance: Decimal


@dataclass
class FakeStatement:
    rows: list[FakeRow]
    opening_balance: Decimal
    summary: dict = field(default_factory=dict)

    @property
    def total_credits(self):
        return sum((r.amount for r in self.rows if r.amount > 0), Decimal("0"))

    @property
    def total_debits(self):
        return -sum((r.amount for r in self.rows if r.amount < 0), Decimal("0"))


def fmt(x: Decimal) -> str:
    """Bancolombia style: 9,133,701.24 / -78,000.00 / .00"""
    s = f"{abs(x):,.2f}"
    if s.startswith("0."):
        s = s[1:]
    return ("-" if x < 0 else "") + s


def make_statement(n_rows: int = 80, seed: int = 1) -> FakeStatement:
    rnd = random.Random(seed)
    opening = Decimal(rnd.randrange(1_000_000, 20_000_000)) + Decimal(rnd.randrange(100)) / 100
    balance = opening
    rows = []
    day = 1
    for i in range(n_rows):
        if rnd.random() < 0.15 and day < 28:
            day += 1
        if rnd.random() < 0.6 or balance < 500_000:   # savings account: keep the balance positive
            amount = Decimal(rnd.choice([2000, 3000, 4000, 5500, 8000, 12000, 16000, 115361]))
            if rnd.random() < 0.2:
                amount += Decimal(rnd.randrange(1, 100)) / 100
            desc = rnd.choice(CREDIT_TYPES).format(rnd.choice(FAKE_NAMES))
        else:
            amount = -(Decimal(rnd.randrange(300, 400_000)) + Decimal(rnd.randrange(0, 100)) / 100)
            desc = rnd.choice(DEBIT_TYPES).format(rnd.choice(FAKE_NAMES))
        balance += amount
        rows.append(FakeRow(f"{day}/08", desc[:28], amount, balance))
    st = FakeStatement(rows, opening)
    st.summary = {
        "SALDO ANTERIOR": fmt(opening),
        "TOTAL ABONOS": fmt(st.total_credits),
        "TOTAL CARGOS": fmt(st.total_debits),
        "SALDO ACTUAL": fmt(balance),
    }
    return st


# ---------------------------------------------------------------- minimal PDF writer

FONTS = {"F1": "Courier", "F2": "Courier-Oblique", "F3": "Helvetica-Bold", "F4": "Helvetica"}
CHAR_W = {"F1": 0.6, "F2": 0.6}   # Courier is monospaced: 0.6 em per character


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _Canvas:
    def __init__(self):
        self.ops = []

    def text(self, x, y_top, s, font="F1", size=FONT_SIZE, align="left", rotate=False):
        if align != "left":
            w = len(s) * CHAR_W.get(font, 0.55) * size
            x = x - w if align == "right" else x - w / 2
        y = PAGE_H - y_top
        m = f"0 1 -1 0 {x:.2f} {y:.2f}" if rotate else f"1 0 0 1 {x:.2f} {y:.2f}"
        self.ops.append(f"BT /{font} {size} Tf {m} Tm ({_esc(s)}) Tj ET")

    def line(self, x1, y1, x2, y2, width=0.8):
        self.ops.append(f"{width} w {x1:.2f} {PAGE_H - y1:.2f} m {x2:.2f} {PAGE_H - y2:.2f} l S")

    def fill(self, x, y_top, w, h, gray=0.8):
        self.ops.append(f"{gray} g {x:.2f} {PAGE_H - y_top - h:.2f} {w:.2f} {h:.2f} re f 0 g")


def _build_pdf(pages: list[list[str]]) -> bytes:
    objs = []  # object bodies, numbered from 1

    def add(body: bytes) -> int:
        objs.append(body)
        return len(objs)

    font_ids = {name: add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{base} /Encoding /WinAnsiEncoding >>".encode())
                for name, base in FONTS.items()}
    font_res = " ".join(f"/{n} {i} 0 R" for n, i in font_ids.items())
    pages_id = len(objs) + 1 + 2 * len(pages)   # reserved after page objects
    page_ids = []
    for ops in pages:
        data = "\n".join(ops).encode("cp1252")
        cid = add(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        page_ids.append(add(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
            f"/Resources << /Font << {font_res} >> >> /Contents {cid} 0 R >>".encode()))
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    assert add(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()) == pages_id
    catalog = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode())

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, catalog, xref)
    return bytes(out)


# ---------------------------------------------------------------- layout

def _col_edges():
    edges, x = [LEFT], LEFT
    for f in COL_FRACTIONS:
        x += f * (RIGHT - LEFT)
        edges.append(x)
    edges[-1] = RIGHT
    return edges


def _draw_resumen(c: _Canvas, st: FakeStatement, top=30, bottom=150):
    c.line(LEFT, top, RIGHT, top)
    c.line(LEFT, top, LEFT, bottom)
    c.line(RIGHT, top, RIGHT, bottom)
    c.fill(LEFT, top, RIGHT - LEFT, 15)
    c.text((LEFT + RIGHT) / 2, top + 11, "RESUMEN", font="F3", size=8, align="center")
    c.line(LEFT, top + 15, RIGHT, top + 15)
    right_side = [("SALDO PROMEDIO", "5,000,000"), ("CUENTAS X COBRAR", ".00"),
                  ("VALOR INTERESES PAGADOS", "213.27"), ("RETEFUENTE", ".00")]
    for i, (label, value) in enumerate(st.summary.items()):
        y = top + 32 + i * 18
        c.text(50, y, label, font="F2")
        c.text(150, y, "$", font="F2")
        c.text(300, y, value, font="F2", align="right")
        c.text(330, y, right_side[i][0], font="F2")
        c.text(480, y, "$", font="F2")
        c.text(580, y, right_side[i][1], font="F2", align="right")


def _draw_table_frame(c: _Canvas, top):
    edges = _col_edges()
    c.fill(LEFT, top, RIGHT - LEFT, HEADER_H)
    c.line(LEFT, top, RIGHT, top)
    c.line(LEFT, top + HEADER_H, RIGHT, top + HEADER_H)
    c.line(LEFT, TABLE_BOTTOM, RIGHT, TABLE_BOTTOM)
    for x in edges:
        c.line(x, top, x, TABLE_BOTTOM)
    for i, h in enumerate(HEADERS):
        c.text((edges[i] + edges[i + 1]) / 2, top + 13, h, font="F3", size=8, align="center")


def _draw_row(c: _Canvas, y, date, desc, amount, balance):
    e = _col_edges()
    c.text((e[0] + e[1]) / 2, y, date, align="center")
    c.text(e[1] + 3, y, desc)
    c.text(e[5] - 1.5, y, amount, align="right")   # tight against the grid line, like the real ones
    c.text(e[6] - 1.5, y, balance, align="right")


def _draw_footer(c: _Canvas, page_no):
    c.text(PAGE_W / 2, 752, "DCF:defensor@banco-ejemplo.test; www.banco-ejemplo.test; Tel 000-000",
           font="F4", size=6, align="center")
    c.text(560, 772, f"PÁGINA: {page_no}", align="right")
    c.text(14, 520, "VIGILADO SUPERINTENDENCIA FICTICIA", font="F3", size=5, rotate=True)


def _layout(st: FakeStatement, printed=None, skip_rows=()):
    printed = printed or {}
    pages, i, page_no = [], 0, 0
    rows = [(n, r) for n, r in enumerate(st.rows) if n not in skip_rows]
    while i < len(rows) or page_no == 0:
        page_no += 1
        c = _Canvas()
        if page_no == 1:
            _draw_resumen(c, st)
            top = 150
        else:
            top = 30
        _draw_table_frame(c, top)
        y = top + HEADER_H + 10
        while i < len(rows) and y < TABLE_BOTTOM - 4:
            n, r = rows[i]
            p = printed.get(n, {})
            _draw_row(c, y, p.get("date", r.date), p.get("description", r.description),
                      p.get("amount", fmt(r.amount)), p.get("balance", fmt(r.balance)))
            y += ROW_PITCH
            i += 1
        _draw_footer(c, page_no)
        pages.append(c.ops)
    return pages


def write_digital_pdf(st: FakeStatement, path: Path, printed=None, skip_rows=()) -> Path:
    Path(path).write_bytes(_build_pdf(_layout(st, printed, skip_rows)))
    return Path(path)


def write_scanned_pdf(st: FakeStatement, path: Path, dpi: int = 200, printed=None, skip_rows=()) -> Path:
    """Image-only PDF: render each page to a grayscale image, like a rasterized statement."""
    import pypdfium2 as pdfium
    from PIL import ImageFilter

    tmp = Path(path).with_suffix(".digital.pdf")
    write_digital_pdf(st, tmp, printed, skip_rows)
    pdf = pdfium.PdfDocument(str(tmp))
    images = [pdf[i].render(scale=dpi / 72, grayscale=True).to_pil().convert("L").filter(ImageFilter.GaussianBlur(0.3))
              for i in range(len(pdf))]
    pdf.close()
    tmp.unlink()
    images[0].save(path, "PDF", resolution=dpi, save_all=True, append_images=images[1:])
    return Path(path)
