import csv
from decimal import Decimal as D

import pytest
from openpyxl import load_workbook

import fake_statement as fs
from amorcito.__main__ import main
from amorcito.balance import run_checks
from amorcito.export import COLUMNS, ORANGE, YELLOW, output_paths, write_csv, write_xlsx
from amorcito.statement import ILEGIBLE, Row, Statement


@pytest.fixture
def statement():
    rows = [
        Row(1, "1/08", "PAGO QR ANA PRUEBA", amount=D("-100.00"), balance=D("900.00")),
        Row(1, "2/08", "=CMD|' /C calc'!A0", amount=D("50.00"), balance=D("950.00")),
        Row(2, "3/08", "MAL LEIDO", amount=D("10.00"), balance=D("999.00")),
        Row(2, "4/08", "ILEGIBLE", amount=None, balance=D("990.00"), raw={"amount": "1O,0A0.00"}),
    ]
    rows[3].flag(ILEGIBLE, "amount")
    st = Statement("bancolombia_ahorros", ".", rows, {"opening_balance": D("1000.00"), "total_credits": D("60.00"),
                                                      "total_debits": D("100.00"), "closing_balance": D("990.00")})
    run_checks(st)
    return st


def test_xlsx_values_types_and_colors(statement, tmp_path):
    path = write_xlsx(statement, tmp_path / "x.xlsx")
    ws = load_workbook(path)["Movimientos"]
    assert [c.value for c in ws[1]] == COLUMNS
    r2 = [c.value for c in ws[2]]
    assert r2[:2] == ["1/08", "PAGO QR ANA PRUEBA"]
    assert ws["A2"].data_type == "s" and ws["A2"].number_format == "@"      # date stays text
    assert ws["E2"].value == -100 and ws["E2"].number_format == "#,##0.00"   # real number
    assert ws["F2"].value == 100 and ws["G2"].value is None                  # Débito / Crédito
    assert ws["B3"].data_type == "s"                                         # not a formula
    # row 4 (third data row): balance off -> flagged, suspect cell orange
    assert ws["J4"].value
    assert ws["A4"].fill.start_color.rgb.endswith(YELLOW.start_color.rgb[-6:])
    # unreadable amount keeps its raw text
    assert ws["E5"].value == "1O,0A0.00" and ILEGIBLE in ws["J5"].value
    assert ws["E5"].fill.start_color.rgb.endswith(ORANGE.start_color.rgb[-6:])
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref
    rs = load_workbook(path)["Resumen"]
    texts = [c.value for row in rs.iter_rows() for c in row if c.value]
    assert "NO COINCIDE" in texts


def test_csv_format_for_spanish_excel(statement, tmp_path):
    path = write_csv(statement, tmp_path / "x.csv")
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")                  # UTF-8 BOM
    rows = list(csv.reader(path.open(encoding="utf-8-sig"), delimiter=";"))
    assert rows[0] == COLUMNS
    assert rows[1][:2] == ["1/08", "PAGO QR ANA PRUEBA"]
    assert rows[1][4] == "-100,00" and rows[1][5] == "100,00" and rows[1][7] == "900,00"
    assert rows[2][1].startswith("'=")                       # formula neutralized
    assert rows[4][4] == "1O,0A0.00" and ILEGIBLE in rows[4][9]


def test_output_paths_never_overwrite(tmp_path):
    pdf = tmp_path / "extracto.pdf"
    x1, c1 = output_paths(pdf)
    assert (x1.name, c1.name) == ("extracto.xlsx", "extracto.csv")
    c1.write_text("x")
    x2, c2 = output_paths(pdf)
    assert (x2.name, c2.name) == ("extracto (1).xlsx", "extracto (1).csv")


def test_main_end_to_end_digital(tmp_path, capsys):
    st = fs.make_statement(60, seed=12)
    pdf = fs.write_digital_pdf(st, tmp_path / "extracto agosto.pdf")
    assert main([str(pdf), "--no-pause", "--workers", "1"]) == 0
    ws = load_workbook(tmp_path / "extracto agosto.xlsx")["Movimientos"]
    assert ws.max_row == 61
    assert D(str(ws["E2"].value)) == st.rows[0].amount and D(str(ws["H61"].value)) == st.rows[-1].balance
    assert (tmp_path / "extracto agosto.csv").exists()
    out = capsys.readouterr().out
    assert "NO COINCIDE" not in out
    # the console never shows statement contents
    assert st.rows[0].description not in out and fs.fmt(st.rows[0].balance) not in out


def test_main_rejects_non_pdf(tmp_path, capsys):
    f = tmp_path / "nota.txt"
    f.write_text("x")
    assert main([str(f), "--no-pause"]) == 1


def test_main_accepts_images(tmp_path):
    from conftest import tesseract_available
    if not tesseract_available():
        pytest.skip("Tesseract is not installed")
    import pypdfium2 as pdfium
    st = fs.make_statement(40, seed=13)
    pdf = fs.write_digital_pdf(st, tmp_path / "d.pdf")
    doc = pdfium.PdfDocument(str(pdf))
    doc[0].render(scale=200 / 72, grayscale=True).to_pil().convert("L").save(tmp_path / "captura.png")
    doc.close()
    assert main([str(tmp_path / "captura.png"), "--no-pause", "--workers", "1"]) == 0
    ws = load_workbook(tmp_path / "captura.xlsx")["Movimientos"]
    values = [(r[0], D(str(r[4])), D(str(r[7]))) for r in ws.iter_rows(min_row=2, values_only=True)]
    expected = [(r.date, r.amount, r.balance) for r in st.rows[:len(values)]]
    assert len(values) > 30 and values == expected
