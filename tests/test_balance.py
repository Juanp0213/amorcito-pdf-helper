from decimal import Decimal as D

import pytest

import fake_statement as fs
from amorcito.balance import AMOUNT_OR_MISSING, BALANCE, SIGN, check_rows
from amorcito.pipeline import extract
from amorcito.statement import ILEGIBLE, Row, build_statement
from conftest import needs_tesseract


def rows_from(pairs):
    return [Row(page=1, date="1/08", amount=None if a is None else D(a), balance=None if b is None else D(b))
            for a, b in pairs]


CLEAN = [("-100.00", "900.00"), ("50.00", "950.00"), ("-25.50", "924.50"), ("10.00", "934.50"), ("5.00", "939.50")]


def issues(rows):
    return [(r.issues, sorted(r.suspect)) for r in rows]


def test_clean_rows_pass():
    rows = rows_from(CLEAN)
    assert check_rows(rows, D("1000.00")) == 5
    assert all(not r.issues for r in rows)


def test_first_row_checked_against_opening_balance():
    rows = rows_from(CLEAN)
    check_rows(rows, D("999.00"))
    assert rows[0].issues == [AMOUNT_OR_MISSING]
    assert all(not r.issues for r in rows[1:])


def test_wrong_amount_flags_only_that_row():
    data = list(CLEAN)
    data[2] = ("-35.50", "924.50")
    rows = rows_from(data)
    check_rows(rows, D("1000.00"))
    assert issues(rows)[2] == ([AMOUNT_OR_MISSING], ["amount"])
    assert [r.issues for i, r in enumerate(rows) if i != 2] == [[]] * 4


def test_wrong_sign_is_identified():
    data = list(CLEAN)
    data[2] = ("25.50", "924.50")
    rows = rows_from(data)
    check_rows(rows, D("1000.00"))
    assert issues(rows)[2] == ([SIGN], ["amount"])


def test_wrong_balance_flags_that_balance_not_the_next_row():
    data = list(CLEAN)
    data[1] = ("50.00", "980.00")       # misread balance
    rows = rows_from(data)
    check_rows(rows, D("1000.00"))
    assert issues(rows)[1] == ([BALANCE], ["balance"])
    assert [r.issues for i, r in enumerate(rows) if i != 1] == [[]] * 4


def test_same_misread_in_consecutive_balances_is_caught():
    # OCR misreads the same digit in two balances in a row: the middle row "passes".
    data = list(CLEAN)
    data[1] = ("50.00", "959.00")       # true 950.00 (+9)
    data[2] = ("-25.50", "933.50")      # true 924.50 (+9) -> row 2 alone looks fine
    rows = rows_from(data)
    check_rows(rows, D("1000.00"))
    assert issues(rows)[1] == ([BALANCE], ["balance"])
    assert issues(rows)[2] == ([BALANCE], ["balance"])
    assert [r.issues for i, r in enumerate(rows) if i not in (1, 2)] == [[]] * 3


def test_wrong_last_balance_uses_closing_balance():
    data = list(CLEAN)
    data[4] = ("5.00", "989.50")
    rows = rows_from(data)
    check_rows(rows, D("1000.00"), closing=D("939.50"))
    assert issues(rows)[4] == ([BALANCE], ["balance"])


def test_missing_row_flags_the_next_one():
    data = list(CLEAN)
    del data[2]                          # row lost: next balance does not follow
    rows = rows_from(data)
    check_rows(rows, D("1000.00"))
    assert rows[2].issues == [AMOUNT_OR_MISSING]
    assert [r.issues for i, r in enumerate(rows) if i != 2] == [[]] * 3


def test_unreadable_balance_does_not_cascade():
    data = list(CLEAN)
    data[1] = ("50.00", None)
    rows = rows_from(data)
    rows[1].flag(ILEGIBLE, "balance")
    check_rows(rows, D("1000.00"))
    assert rows[1].issues == [ILEGIBLE]
    assert [r.issues for i, r in enumerate(rows) if i != 1] == [[]] * 4   # row 2 checked against 900+50


def test_no_opening_balance_skips_first_row_only():
    rows = rows_from(CLEAN)
    assert check_rows(rows, None) == 4
    assert all(not r.issues for r in rows)


# ---------------------------------------------------------------- whole statements

def build(pdf, **kw):
    return build_statement(extract(pdf, **kw))


def test_digital_statement_all_checks_pass(tmp_path):
    st = fs.make_statement(90, seed=8)
    s = build(fs.write_digital_pdf(st, tmp_path / "d.pdf"), workers=1)
    assert s.decimal_sep == "."
    assert len(s.rows) == 90 and not s.flagged
    assert all(c.ok for c in s.checks), [(c.name, c.detail) for c in s.checks]


def test_injected_errors_are_flagged_on_the_right_cell(tmp_path):
    st = fs.make_statement(90, seed=9)
    printed = {
        10: {"amount": fs.fmt(st.rows[10].amount + 1000)},          # wrong amount
        20: {"amount": fs.fmt(-st.rows[20].amount)},                # wrong sign
        30: {"balance": fs.fmt(st.rows[30].balance + 7)},           # wrong balance
        40: {"amount": "12,3A5.00"},                                # unreadable
    }
    s = build(fs.write_digital_pdf(st, tmp_path / "d.pdf", printed=printed, skip_rows={60}), workers=1)
    by_index = {i: (r.issues, sorted(r.suspect)) for i, r in enumerate(s.rows) if r.issues}
    assert by_index == {
        10: ([AMOUNT_OR_MISSING], ["amount"]),
        20: ([SIGN], ["amount"]),
        30: ([BALANCE], ["balance"]),
        40: ([ILEGIBLE], ["amount"]),
        60: ([AMOUNT_OR_MISSING], ["amount"]),   # row after the missing one (now at index 60)
    }
    assert s.rows[40].raw["amount"] == "12,3A5.00"
    names_failed = {c.name for c in s.checks if c.ok is False}
    assert "Suma de créditos = total abonos" in names_failed or "Suma de débitos = total cargos" in names_failed


@needs_tesseract
@pytest.mark.parametrize("seed", [21, 22])
def test_ocr_misreads_are_never_silent(tmp_path, seed):
    """Whatever OCR gets wrong in a number must end up flagged."""
    st = fs.make_statement(110, seed=seed)
    s = build(fs.write_scanned_pdf(st, tmp_path / "s.pdf"), workers=2)
    assert len(s.rows) == len(st.rows)
    for exp, got in zip(st.rows, s.rows):
        if got.amount != exp.amount or got.balance != exp.balance or got.date != exp.date:
            assert got.issues, f"silent misread on page {got.page}"
    assert len(s.flagged) <= 3
