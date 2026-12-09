"""Parse amounts printed on statements, e.g. "-78,000.00", "1.234.567,89", "(1,234.50)", ".00".

Invalid input returns None: the caller keeps the raw text and flags the cell.
We never guess a value.
"""

import re
from collections import Counter
from decimal import Decimal

CURRENCY = re.compile(r"COP|USD|US\$|\$|€", re.IGNORECASE)
# Common OCR letter/digit confusions inside numbers.
OCR_FIXES = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "i": "1", "|": "1", "S": "5", "s": "5"})
MINUS_SIGNS = "-−–—"  # hyphen, minus, en dash, em dash


def _clean(text: str) -> tuple[str, bool] | None:
    """Strip currency, spaces and sign. Returns (digits_and_separators, negative)."""
    s = CURRENCY.sub("", text)
    s = s.translate(OCR_FIXES)
    s = re.sub(r"\s+", "", s)
    if not s:
        return None
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    if s and s[0] in MINUS_SIGNS:
        negative, s = True, s[1:]
    elif s and s[-1] in MINUS_SIGNS:
        negative, s = True, s[:-1]
    if not s or not re.fullmatch(r"[0-9.,]+", s) or not re.search(r"\d", s):
        return None
    return s, negative


def parse_amount(text: str, decimal_sep: str = ".") -> Decimal | None:
    """Parse one amount. `decimal_sep` is "." or ","; the other one is the thousands separator."""
    if text is None:
        return None
    cleaned = _clean(text)
    if cleaned is None:
        return None
    s, negative = cleaned
    thousands = "," if decimal_sep == "." else "."
    # OCR often misreads the decimal point as the thousands mark ("1,792,724,44").
    # A final group of exactly 2 digits can never be a thousands group, so it is the decimal part.
    if re.fullmatch(rf"\d{{1,3}}({re.escape(thousands)}\d{{3}})*{re.escape(thousands)}\d{{2}}", s):
        s = s[:-3] + decimal_sep + s[-2:]
    d = re.escape(decimal_sep)
    t = re.escape(thousands)
    valid = (
        rf"\d{{1,3}}({t}\d{{3}})+({d}\d+)?"  # 1,234,567.89
        rf"|\d+({d}\d+)?"                    # 1234567.89 / 1234
        rf"|{d}\d+"                          # .00
    )
    if not re.fullmatch(valid, s):
        return None
    number = Decimal(s.replace(thousands, "").replace(decimal_sep, "."))
    return -number if negative else number


def detect_decimal_separator(texts, default: str = ".") -> str:
    """Vote over many amounts printed in the same document.

    - Both separators present: the last one is the decimal ("1,234.56" -> ".").
    - One separator followed by exactly 2 digits at the end: decimal ("78,00" -> ",").
    - One separator followed by exactly 3 digits: thousands, so the decimal is the other one.
    """
    votes = Counter()
    for text in texts:
        cleaned = _clean(text or "")
        if cleaned is None:
            continue
        s = cleaned[0]
        seps = [c for c in s if c in ".,"]
        if not seps:
            continue
        last = seps[-1]
        other = "," if last == "." else "."
        tail = s[s.rfind(last) + 1:]
        if len(set(seps)) == 2:
            votes[last] += 2
        elif len(tail) == 2 or (len(seps) == 1 and s.startswith(last)):
            votes[last] += 1
        elif len(tail) == 3:
            votes[other] += 1
    if not votes:
        return default
    (first, n1), *rest = votes.most_common()
    if rest and rest[0][1] == n1:
        return default
    return first
