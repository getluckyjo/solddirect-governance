"""Shared helpers: group pdfplumber words into visual lines, read Rand amounts."""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal

AMOUNT_RE = re.compile(r"^[+-]?R?\d{1,3}(?: \d{3})*\.\d{2}$")


def lines_of(page, y_tol: float = 2.5):
    """Yield lists of words (left to right) that sit on the same baseline."""
    words = page.extract_words(x_tolerance=1.5, keep_blank_chars=False)
    words.sort(key=lambda w: (round(w["top"], 1), w["x0"]))
    rows: list[list[dict]] = []
    for w in words:
        if rows and abs(rows[-1][0]["top"] - w["top"]) <= y_tol:
            rows[-1].append(w)
        else:
            rows.append([w])
    for r in rows:
        r.sort(key=lambda w: w["x0"])
        yield r


def text(words) -> str:
    return " ".join(w["text"] for w in words)


def merge_number_tokens(words, gap: float = 4.0):
    """Join '1' '234.56' (Capitec prints thousands with a space) into one token.

    Returns a list of (text, x0, x1).
    """
    out: list[list] = []
    for w in words:
        t = w["text"]
        if out and w["x0"] - out[-1][2] <= gap and re.fullmatch(r"\d{3}(\.\d{2})?", t) \
                and re.fullmatch(r"[+-]?R?\d{1,3}( \d{3})*", out[-1][0]):
            out[-1][0] += " " + t
            out[-1][2] = w["x1"]
        else:
            out.append([t, w["x0"], w["x1"]])
    return [tuple(o) for o in out]


def rand(s: str) -> Decimal:
    s = s.replace("R", "").replace(" ", "").replace(",", "")
    return Decimal(s).quantize(Decimal("0.01"))


def is_amount(s: str) -> bool:
    return bool(AMOUNT_RE.match(s))


def dmy(s: str) -> date:
    fmt = "%d/%m/%Y" if len(s) == 10 else "%d/%m/%y"
    return datetime.strptime(s, fmt).date()
