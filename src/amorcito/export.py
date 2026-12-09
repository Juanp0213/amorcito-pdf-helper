"""Write the statement to .xlsx and .csv next to the PDF (never overwriting)."""

import csv
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from amorcito.statement import Statement

COLUMNS = ["Fecha", "Descripción", "Sucursal", "Dcto.", "Valor", "Débito", "Crédito", "Saldo", "Página", "Revisar"]
WIDTHS = [9, 40, 14, 10, 16, 16, 16, 18, 8, 24]
SUSPECT_COLUMNS = {"date": ["Fecha"], "amount": ["Valor", "Débito", "Crédito"], "balance": ["Saldo"]}
SUMMARY_LABELS = {"opening_balance": "Saldo anterior", "total_credits": "Total abonos",
                  "total_debits": "Total cargos", "closing_balance": "Saldo actual"}

YELLOW = PatternFill("solid", start_color="FFF2CC")   # row to check
ORANGE = PatternFill("solid", start_color="F4B183")   # likely wrong cell
GREEN = PatternFill("solid", start_color="E2EFDA")
RED = PatternFill("solid", start_color="F8CBAD")
MONEY = "#,##0.00"
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def output_paths(pdf_path: Path, out_dir: Path | None = None) -> tuple[Path, Path]:
    """name.xlsx / name.csv, or name (1).xlsx / name (1).csv if either exists already."""
    pdf_path = Path(pdf_path)
    folder = Path(out_dir) if out_dir else pdf_path.parent
    n = 0
    while True:
        stem = pdf_path.stem if n == 0 else f"{pdf_path.stem} ({n})"
        xlsx, csv_ = folder / f"{stem}.xlsx", folder / f"{stem}.csv"
        if not xlsx.exists() and not csv_.exists():
            return xlsx, csv_
        n += 1


def _values(row) -> list:
    amount = row.amount if row.amount is not None else row.raw.get("amount", row.raw.get("debit", ""))
    balance = row.balance if row.balance is not None else row.raw.get("balance", "")
    return [row.date, row.description, row.branch, row.document, amount, row.debit, row.credit,
            balance, row.page, ", ".join(row.issues)]


def _set_text(cell, value: str):
    """Plain text, never a formula (a description starting with '=' must stay text)."""
    cell.value = value
    cell.data_type = "s"


def write_xlsx(st: Statement, path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Movimientos"
    ws.append(COLUMNS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for i, row in enumerate(st.rows, start=2):
        for j, value in enumerate(_values(row), start=1):
            cell = ws.cell(row=i, column=j)
            if isinstance(value, Decimal):
                cell.value = value
                cell.number_format = MONEY
            elif isinstance(value, int):
                cell.value = value
            elif value is not None:
                _set_text(cell, value)
                cell.number_format = "@"   # Fecha "1/08" stays text, Excel won't turn it into a date
            if row.issues:
                cell.fill = YELLOW
        for key in row.suspect:
            for name in SUSPECT_COLUMNS.get(key, []):
                ws.cell(row=i, column=COLUMNS.index(name) + 1).fill = ORANGE
    for j, w in enumerate(WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{max(len(st.rows) + 1, 2)}"

    rs = wb.create_sheet("Resumen")
    rs.append(["Resumen del extracto", "Valor"])
    for key, label in SUMMARY_LABELS.items():
        rs.append([label, st.summary.get(key)])
        rs.cell(row=rs.max_row, column=2).number_format = MONEY
    rs.append([])
    rs.append(["Verificación", "Resultado", "Detalle"])
    for c in st.checks:
        result = "OK" if c.ok else ("NO COINCIDE" if c.ok is False else "NO VERIFICABLE")
        rs.append([c.name, result, c.detail])
        rs.cell(row=rs.max_row, column=2).fill = GREEN if c.ok else (RED if c.ok is False else YELLOW)
    rs.append([])
    rs.append(["Movimientos", len(st.rows)])
    rs.append(["Filas para revisar", len(st.flagged)])
    rs.append(["Perfil", st.profile])
    rs.append(["Separador decimal del extracto", st.decimal_sep])
    for note in st.notes:
        rs.append([note])
    rs.append([])
    rs.append(["Colores: amarillo = fila para revisar; naranja = celda probablemente mal leída."])
    for r in (1, 7):
        for cell in rs[r]:
            cell.font = Font(bold=True)
    rs.column_dimensions["A"].width = 52
    rs.column_dimensions["B"].width = 18
    rs.column_dimensions["C"].width = 50
    for row in rs.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top")
    wb.save(path)
    return Path(path)


def _csv_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value:.2f}".replace(".", ",")   # Spanish-locale Excel: comma decimal, no thousands mark
    text = str(value)
    if text.startswith(FORMULA_START):
        return "'" + text   # stop Excel from running it as a formula
    return text


def write_csv(st: Statement, path: Path) -> Path:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLUMNS)
        for row in st.rows:
            w.writerow([_csv_value(v) for v in _values(row)])
    return Path(path)
