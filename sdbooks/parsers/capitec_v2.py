"""Capitec 'Business Current Account Statement' (the layout Capitec moved to in mid 2026).

Columns: Date | Description | Category | Money In | Money Out | Fee* | Balance.
Numbers are right aligned under their header, so each number is assigned to
the column whose header ends closest to where the number ends.
"""
from __future__ import annotations

import re
from decimal import Decimal

from . import BankLine, Statement, ZERO
from ._layout import dmy, is_amount, lines_of, merge_number_tokens, rand, text

DATE_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
STOP_WORDS = ("24hr Business Banking", "Capitec Bank is an authorised", "Unique Document No",
              "* Includes VAT", "Includes VAT")


def detect(first_page_text: str) -> bool:
    return "Business Current Account" in first_page_text and "Opening Balance" in first_page_text


def _header_columns(words):
    names = [w["text"] for w in words]
    if "Description" not in names or "Balance" not in names or "Category" not in names:
        return None
    cols = {}
    for i, w in enumerate(words):
        t = w["text"]
        if t == "Description":
            cols["desc_x0"] = w["x0"] - 3
        elif t == "Category":
            cols["cat_x0"] = w["x0"] - 3
        elif t == "In" and i and words[i - 1]["text"] == "Money":
            cols["in"] = w["x1"]
            cols["num_x0"] = words[i - 1]["x0"] - 25
        elif t == "Out" and i and words[i - 1]["text"] == "Money":
            cols["out"] = w["x1"]
        elif t.startswith("Fee"):
            cols["fee"] = w["x1"]
        elif t == "Balance":
            cols["bal"] = w["x1"]
    needed = {"desc_x0", "cat_x0", "in", "out", "fee", "bal", "num_x0"}
    return cols if needed <= cols.keys() else None


def parse(pdf) -> Statement:
    page1 = pdf.pages[0].extract_text() or ""
    acct = re.search(r"Account:\s*(.+?)\s+(\d{8,})", page1)
    start = re.search(r"From Date:\s*(\d{2}/\d{2}/\d{4})", page1)
    end = re.search(r"To Date:\s*(\d{2}/\d{2}/\d{4})", page1)
    ob = re.search(r"Opening Balance:\s*(-?R-?[\d ]+\.\d{2})", page1)
    cb = re.search(r"Closing Balance:\s*(-?R-?[\d ]+\.\d{2})", page1)
    if not (acct and start and end and ob and cb):
        raise ValueError("Capitec v2: could not read account/period/balances from page 1")

    st = Statement(
        bank="Capitec",
        account_number=acct.group(2),
        account_name=acct.group(1).strip(),
        period_start=dmy(start.group(1)),
        period_end=dmy(end.group(1)),
        opening_balance=rand(ob.group(1)),
        closing_balance=rand(cb.group(1)),
        layout="capitec_v2",
    )

    cols = None
    in_history = False
    current: BankLine | None = None
    for page in pdf.pages:
        for words in lines_of(page):
            line_text = text(words)
            hdr = _header_columns(words)
            if hdr:
                cols, in_history, current = hdr, True, None
                continue
            if line_text.startswith("Pending Card Transactions"):
                # authorisations that have not cleared; they post on a later statement
                in_history, current = False, None
                continue
            if not in_history or cols is None:
                continue
            if any(s in line_text for s in STOP_WORDS):
                current = None
                continue

            first = words[0]["text"]
            if DATE_RE.match(first):
                desc_w = [w for w in words[1:] if w["x0"] < cols["cat_x0"]]
                cat_w = [w for w in words[1:] if cols["cat_x0"] <= w["x0"] < cols["num_x0"]]
                num_w = [w for w in words[1:] if w["x0"] >= cols["num_x0"]]
                vals = {"in": ZERO, "out": ZERO, "fee": ZERO, "bal": None}
                for tok, _x0, x1 in merge_number_tokens(num_w):
                    if not is_amount(tok):
                        continue
                    col = min(("in", "out", "fee", "bal"), key=lambda c: abs(cols[c] - x1))
                    vals[col] = rand(tok)
                if vals["bal"] is None:
                    continue  # not a transaction row (e.g. a summary line)
                money_in = abs(vals["in"])
                money_out = -abs(vals["out"])
                fee = -abs(vals["fee"])
                current = BankLine(
                    date=dmy(first),
                    description=text(desc_w),
                    amount=money_in + money_out,
                    fee=fee,
                    balance=vals["bal"],
                    bank_category=text(cat_w),
                )
                st.lines.append(current)
            elif current is not None:
                # wrapped description / category text belonging to the line above
                more_desc = [w for w in words if w["x0"] < cols["cat_x0"]]
                more_cat = [w for w in words if cols["cat_x0"] <= w["x0"] < cols["num_x0"]]
                if any(is_amount(w["text"]) for w in words if w["x0"] >= cols["num_x0"]):
                    current = None
                    continue
                if more_desc:
                    current.description = (current.description + " " + text(more_desc)).strip()
                if more_cat:
                    current.bank_category = (current.bank_category + " " + text(more_cat)).strip()
    return st
