"""Turn raw page text into parsed rows. Values that cannot be read are kept as raw
text and flagged; nothing is guessed."""

from dataclasses import dataclass, field
from decimal import Decimal

from amorcito.dates import parse_date
from amorcito.numbers import detect_decimal_separator, parse_amount
from amorcito.pipeline import Extraction
from amorcito.table import RawRow

ILEGIBLE = "ilegible"
NUMBER_KEYS = ("amount", "debit", "credit", "balance")


@dataclass
class Row:
    page: int
    date: str
    description: str = ""
    branch: str = ""
    document: str = ""
    amount: Decimal | None = None
    balance: Decimal | None = None
    raw: dict[str, str] = field(default_factory=dict)  # original text of cells that could not be read
    issues: list[str] = field(default_factory=list)    # shown in the "Revisar" column
    suspect: set[str] = field(default_factory=set)     # cells to highlight: date, amount, balance

    def flag(self, issue: str, cell: str | None = None):
        if issue not in self.issues:
            self.issues.append(issue)
        if cell:
            self.suspect.add(cell)

    @property
    def debit(self) -> Decimal | None:
        return -self.amount if self.amount is not None and self.amount < 0 else None

    @property
    def credit(self) -> Decimal | None:
        return self.amount if self.amount is not None and self.amount > 0 else None


@dataclass
class Check:
    name: str
    ok: bool | None      # None = could not be checked (data missing)
    detail: str = ""


@dataclass
class Statement:
    profile: str
    decimal_sep: str
    rows: list[Row]
    summary: dict[str, Decimal | None]
    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def flagged(self) -> list[Row]:
        return [r for r in self.rows if r.issues]


def _text(raw: RawRow, key: str) -> str:
    cell = raw.cells.get(key)
    return cell.text.strip() if cell else ""


def _number(row: Row, raw: RawRow, key: str, sep: str) -> Decimal | None:
    text = _text(raw, key)
    if not text:
        return None
    value = parse_amount(text, sep)
    if value is None:
        row.raw[key] = text
    return value


def build_statement(extraction: Extraction) -> Statement:
    profile = extraction.profile
    raw_rows = [r for page in extraction.pages for r in page.rows]
    summary_raw = next((p.summary for p in extraction.pages if p.summary), {})

    sep = profile.decimal_separator
    if sep == "auto":
        texts = [_text(r, k) for r in raw_rows for k in NUMBER_KEYS] + list(summary_raw.values())
        sep = detect_decimal_separator(texts, default=".")

    rows = []
    for raw in raw_rows:
        date_text = _text(raw, "date")
        date = parse_date(date_text)
        row = Row(page=raw.page, date=date or date_text,
                  description=profile.fix_description(_text(raw, "description")),
                  branch=_text(raw, "branch"), document=_text(raw, "document"))
        if date is None:
            row.flag(ILEGIBLE, "date")

        if "amount" in raw.cells:
            row.amount = _number(row, raw, "amount", sep)
            missing = row.amount is None
        else:  # separate debit / credit columns
            debit, credit = _number(row, raw, "debit", sep), _number(row, raw, "credit", sep)
            missing = (debit is None and credit is None) or bool(row.raw)
            if not missing:
                row.amount = (credit or Decimal(0)) - abs(debit or Decimal(0))
        if missing:
            row.flag(ILEGIBLE, "amount")

        row.balance = _number(row, raw, "balance", sep)
        if row.balance is None:
            row.flag(ILEGIBLE, "balance")
        rows.append(row)

    summary = {key: parse_amount(text, sep) for key, text in summary_raw.items()}
    notes = []
    for page in extraction.pages:
        if page.status == "no_table":
            notes.append(f"Página {page.page}: no tiene tabla de movimientos.")
        elif page.status == "no_header":
            notes.append(f"Página {page.page}: no se reconocieron los encabezados de la tabla.")
    st = Statement(profile.name, sep, rows, summary, notes=notes)

    from amorcito.balance import run_checks
    run_checks(st)
    return st
