import pytest

import fake_statement as fs
from amorcito.numbers import parse_amount
from amorcito.ocr.base import Line
from amorcito.pipeline import detect_profile, extract
from amorcito.profiles import Profile, all_profiles, choose_profile, load_profile, normalize
from amorcito.table import assemble_rows
from conftest import needs_tesseract

HEADERS = ["FECHA", "DESCRIPCIÓN", "SUCURSAL", "DCTO.", "VALOR", "SALDO"]


# ---------------------------------------------------------------- profiles

def test_normalize():
    assert normalize("Descripción.") == "DESCRIPCION"
    assert normalize("  dcto. ") == "DCTO"


def test_bancolombia_header_mapping():
    p = load_profile("bancolombia_ahorros")
    assert p.match_header(HEADERS) == ["date", "description", "branch", "document", "amount", "balance"]


def test_header_mapping_tolerates_ocr_noise():
    p = load_profile("bancolombia_ahorros")
    keys = p.match_header(["FECHA |", "DESCRIPCION", "SUCURSAL", "DCTO", "VALOR.", "| SALDO"])
    assert p.is_complete(keys)


def test_choose_profile_prefers_specific_over_generic():
    assert choose_profile(HEADERS).name == "bancolombia_ahorros"


def test_generic_profile_handles_debit_credit_columns():
    chosen = choose_profile(["Fecha", "Concepto", "Débitos", "Créditos", "Saldo"])
    assert chosen.name == "generico"
    assert chosen.match_header(["Fecha", "Concepto", "Débitos", "Créditos", "Saldo"]) == \
        ["date", "description", "debit", "credit", "balance"]


def test_no_profile_for_unrelated_header():
    assert choose_profile(["NOMBRE", "DIRECCION", "TELEFONO"]) is None


def test_all_profiles_load_and_generic_is_last():
    profiles = all_profiles()
    assert profiles[-1].name == "generico"
    assert all(isinstance(p, Profile) for p in profiles)


def test_profile_rejects_unknown_columns():
    with pytest.raises(ValueError):
        Profile(name="x", columns={"fecha": ["FECHA"]})


# ---------------------------------------------------------------- row assembly

def L(text, top):
    return Line(text, top, top + 30)


def test_assemble_rows_aligns_columns_by_height():
    cols = {
        "date": [L("1/08", 100), L("2/08", 148)],
        "description": [L("PAGO UNO", 102), L("PAGO DOS", 147)],
        "amount": [L("-1,000.00", 99), L("500.00", 149)],
        "balance": [L("9,000.00", 101), L("9,500.00", 148)],
    }
    rows = assemble_rows(1, cols)
    assert [{k: v.text for k, v in r.cells.items()} for r in rows] == [
        {"date": "1/08", "description": "PAGO UNO", "amount": "-1,000.00", "balance": "9,000.00"},
        {"date": "2/08", "description": "PAGO DOS", "amount": "500.00", "balance": "9,500.00"},
    ]


def test_assemble_rows_drops_lines_without_date_or_amount():
    cols = {"description": [L("TEXTO SUELTO", 100)], "balance": [L(".", 300)]}
    assert assemble_rows(1, cols) == []


# ---------------------------------------------------------------- whole pages

def check_rows(statement, extraction):
    """Fraction of rows read exactly (date, description, amount, balance)."""
    rows = [r for page in extraction.pages for r in page.rows]
    assert len(rows) == len(statement.rows)
    exact = 0
    for exp, got in zip(statement.rows, rows):
        cells = {k: v.text for k, v in got.cells.items()}
        exact += (cells.get("date") == exp.date and cells.get("description") == exp.description
                  and parse_amount(cells.get("amount"), ".") == exp.amount
                  and parse_amount(cells.get("balance"), ".") == exp.balance)
    return exact / len(rows)


def test_digital_pdf_uses_text_layer_and_is_exact(tmp_path):
    st = fs.make_statement(90, seed=5)
    pdf = fs.write_digital_pdf(st, tmp_path / "d.pdf")
    ex = extract(pdf, workers=1)
    assert ex.profile.name == "bancolombia_ahorros"
    assert all(not p.used_ocr for p in ex.pages)
    assert check_rows(st, ex) == 1.0
    assert ex.pages[0].summary == {
        "opening_balance": st.summary["SALDO ANTERIOR"], "total_credits": st.summary["TOTAL ABONOS"],
        "total_debits": st.summary["TOTAL CARGOS"], "closing_balance": st.summary["SALDO ACTUAL"],
    }


@needs_tesseract
def test_scanned_pdf_ocr_end_to_end(tmp_path):
    st = fs.make_statement(110, seed=6)      # 3 pages
    pdf = fs.write_scanned_pdf(st, tmp_path / "s.pdf")
    ex = extract(pdf, workers=2)
    assert detect_profile(pdf).name == "bancolombia_ahorros"
    assert all(p.used_ocr and p.status == "ok" for p in ex.pages)
    assert check_rows(st, ex) >= 0.97   # misreads are caught by the balance checks (test_balance)
    summary = {k: parse_amount(v, ".") for k, v in ex.pages[0].summary.items()}
    assert summary["opening_balance"] == st.opening_balance
    assert summary["closing_balance"] == st.rows[-1].balance
    assert summary["total_credits"] == st.total_credits
    assert summary["total_debits"] == st.total_debits


# ---------------------------------------------------------------- description fixes

def test_description_fixes_whole_phrases_only():
    p = load_profile("bancolombia_ahorros")
    assert p.fix_description("PAGO OR ANA PRUEBA") == "PAGO QR ANA PRUEBA"
    assert p.fix_description("PAGO 0R LUIS") == "PAGO QR LUIS"
    assert p.fix_description("PAGO ORTIZ") == "PAGO ORTIZ"            # not a whole phrase
    assert p.fix_description("REPAGO OR X") == "REPAGO OR X"
    assert p.fix_description("PAGO QR ANA") == "PAGO QR ANA"


def test_profile_without_fixes_leaves_text_alone():
    assert Profile(name="x", columns={}).fix_description("PAGO OR") == "PAGO OR"
