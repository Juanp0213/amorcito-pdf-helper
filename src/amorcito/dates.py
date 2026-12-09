"""Dates are kept exactly as printed (e.g. "1/08"); no year is added.

We only clean common OCR noise and check that day and month are valid.
"""

import re

OCR_FIXES = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "S": "5"})
DATE = re.compile(r"(\d{1,2})([/\-.])(\d{1,2})(?:\2(\d{2}|\d{4}))?")


def parse_date(text: str) -> str | None:
    """Return the cleaned date text (day/month[/year]) or None if it is not a valid date."""
    if not text:
        return None
    s = re.sub(r"\s+", "", text.translate(OCR_FIXES))
    m = DATE.fullmatch(s)
    if not m:
        return None
    day, month = int(m.group(1)), int(m.group(3))
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return None
    return s
