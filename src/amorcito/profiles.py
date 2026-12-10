"""Bank profiles: small YAML files describing a statement layout."""

import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from amorcito.ocr.base import DATE, NUMBER, TEXT

COLUMN_KINDS = {
    "date": DATE, "description": TEXT, "branch": TEXT, "document": TEXT,
    "amount": NUMBER, "debit": NUMBER, "credit": NUMBER, "balance": NUMBER,
}


def profiles_dir() -> Path:
    if getattr(sys, "frozen", False):  # packaged .exe: profiles live next to the executable
        return Path(sys.executable).parent / "profiles"
    return Path(__file__).parent / "profiles"


def normalize(text: str) -> str:
    """Uppercase, no accents, only letters/digits/spaces: 'Descripción.' -> 'DESCRIPCION'."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", text.upper())).strip()


@dataclass
class Profile:
    name: str
    columns: dict[str, list[str]]
    summary: dict[str, list[str]] = field(default_factory=dict)
    description: str = ""
    decimal_separator: str = "auto"
    ocr_languages: str = "spa+eng"
    dpi: int = 300
    # Known OCR misreads in descriptions, e.g. {"PAGO OR": "PAGO QR"}. Whole phrases only;
    # numbers are never touched.
    description_fixes: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        unknown = set(self.columns) - set(COLUMN_KINDS)
        if unknown:
            raise ValueError(f"Profile '{self.name}': unknown column keys {sorted(unknown)}")
        if self.decimal_separator not in ("auto", ".", ","):
            raise ValueError(f"Profile '{self.name}': decimal_separator must be auto, '.' or ','")

    def fix_description(self, text: str) -> str:
        for wrong, right in (self.description_fixes or {}).items():
            text = re.sub(rf"(?<![\w]){re.escape(wrong)}(?![\w])", lambda _: right, text)
        return text

    def match_header(self, header_texts: list[str]) -> list[str | None]:
        """Map each header cell text to a column key (or None if it matches nothing)."""
        keys = []
        for text in header_texts:
            norm = normalize(text)
            best, best_len = None, 0
            for key, words in self.columns.items():
                for w in words:
                    w = normalize(w)
                    if w and w in norm and len(w) > best_len and key not in keys:
                        best, best_len = key, len(w)
            keys.append(best)
        return keys

    @staticmethod
    def is_complete(keys) -> bool:
        k = set(keys)
        return {"date", "description", "balance"} <= k and ("amount" in k or {"debit", "credit"} <= k)


def load_profile(name_or_path: str) -> Profile:
    path = Path(name_or_path)
    if not path.suffix:
        path = profiles_dir() / f"{name_or_path}.yaml"
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return Profile(**data)


def all_profiles() -> list[Profile]:
    """Specific profiles first, the generic one last."""
    paths = sorted(profiles_dir().glob("*.yaml"), key=lambda p: (p.stem == "generico", p.stem))
    return [load_profile(str(p)) for p in paths]


def choose_profile(header_texts: list[str], profiles: list[Profile] | None = None) -> Profile | None:
    """The profile that recognizes the most header columns (first one wins on a tie)."""
    best, best_score = None, -1
    for p in profiles or all_profiles():
        keys = p.match_header(header_texts)
        if not p.is_complete(keys):
            continue
        score = sum(k is not None for k in keys)
        if score > best_score:
            best, best_score = p, score
    return best
