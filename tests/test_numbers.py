from decimal import Decimal as D

import pytest

from amorcito.dates import parse_date
from amorcito.numbers import detect_decimal_separator, parse_amount


@pytest.mark.parametrize("text, expected", [
    ("1,234,567.89", D("1234567.89")),
    ("-78,000.00", D("-78000.00")),
    ("24.76", D("24.76")),
    (".00", D("0.00")),
    ("5,025,319", D("5025319")),
    ("1234.5", D("1234.5")),
    ("$ 9,133,701.24", D("9133701.24")),
    ("COP 1,000.00", D("1000.00")),
    ("(1,234.50)", D("-1234.50")),
    ("1,234.50-", D("-1234.50")),
    ("−1,234.50", D("-1234.50")),       # unicode minus
    ("1, 234 ,567 .89", D("1234567.89")),    # stray spaces
    ("1,O00.0O", D("1000.00")),              # O -> 0
    ("l,234.5S", D("1234.55")),              # l -> 1, S -> 5
    ("7", D("7")),
])
def test_parse_dot_decimal(text, expected):
    assert parse_amount(text, ".") == expected


@pytest.mark.parametrize("text, expected", [
    ("1.234.567,89", D("1234567.89")),
    ("-78.000,00", D("-78000.00")),
    ("24,76", D("24.76")),
    (",00", D("0.00")),
    ("$ 9.133.701,24", D("9133701.24")),
    ("(1.234,50)", D("-1234.50")),
    ("1.234,50-", D("-1234.50")),
])
def test_parse_comma_decimal(text, expected):
    assert parse_amount(text, ",") == expected


@pytest.mark.parametrize("text", [
    "", "   ", "abc", "$", "-", "1,23,456.00",   # bad grouping
    "9.055,701.24",                              # mixed-up separators
    "1,234,56.00", "12a34", "--5", None,
])
def test_invalid_amounts_return_none(text):
    assert parse_amount(text, ".") is None


@pytest.mark.parametrize("text, sep, expected", [
    ("1,792,724,44", ".", D("1792724.44")),   # decimal point misread as comma
    ("-78,000,00", ".", D("-78000.00")),
    ("24,76", ".", D("24.76")),
    ("1.792.724.44", ",", D("1792724.44")),   # same, comma-decimal documents
])
def test_misread_decimal_mark_in_last_two_digit_group(text, sep, expected):
    assert parse_amount(text, sep) == expected


def test_wrong_separator_setting_is_rejected_not_guessed():
    # "1,234.56" is not a valid comma-decimal number: must not become 1.23456 or similar.
    assert parse_amount("1,234.56", ",") is None


def test_detect_decimal_dot():
    assert detect_decimal_separator(["-78,000.00", "9,055,701.24", "24.76", ".00", "5,025,319"]) == "."


def test_detect_decimal_comma():
    assert detect_decimal_separator(["-78.000,00", "9.055.701,24", "24,76", ",00", "5.025.319"]) == ","


def test_detect_single_thousands_groups():
    assert detect_decimal_separator(["1.000", "25.000", "3.500"]) == ","
    assert detect_decimal_separator(["1,000", "25,000", "3,500"]) == "."


def test_detect_defaults_when_no_evidence():
    assert detect_decimal_separator(["7", "abc", ""], default=",") == ","
    assert detect_decimal_separator([], default=".") == "."


def test_detect_majority_wins_over_ocr_noise():
    texts = ["1,234.56"] * 10 + ["1.234,56"]
    assert detect_decimal_separator(texts) == "."


@pytest.mark.parametrize("text, expected", [
    ("1/08", "1/08"),
    ("31/12", "31/12"),
    (" 3 / 08 ", "3/08"),
    ("O3/08", "03/08"),
    ("15/03/2026", "15/03/2026"),
    ("15-03-26", "15-03-26"),
])
def test_dates_kept_as_printed(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize("text", ["", "32/01", "0/05", "1/13", "1/00", "abc", "1/08/123", "1/08-2026", "108"])
def test_invalid_dates(text):
    assert parse_date(text) is None
