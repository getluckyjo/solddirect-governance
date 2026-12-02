"""Capitec 'Business Account Statement' (the layout used until mid 2026, and for
stamped statements and the 32 Day Notice account).

Columns: Post Date | Trans. Date | Description | Reference | Fees | Amount | Balance.
Signed amounts are read from the right of each row: two numbers are
amount + balance, three are fee + amount + balance.  The running balance check
in Statement.verify() catches any misread.
"""
from __future__ import annotations

import re
from decimal import Decimal

from . import BankLine, Statement, ZERO
from ._layout import dmy, lines_of, rand, text

ROW_RE = re.compile(
    r"^(\d{2}/\d{2}/\d{2})\s+(\d{2}/\d{2}/\d{2})\s+(.*?)\s*"
    r"((?:[+-]\d{1,3}(?: \d{3})*\.\d{2}\s*){1,3})$"
)
NUM_RE = re.compile(r"[+-]\d{1,3}(?: \d{3})*\.\d{2}")
BBF_RE = re.compile(r"Balance brought forward\s+([+-]\d{1,3}(?: \d{3})*\.\d{2})")
FOOTER = ("No Limit", "Prime Lending", "Statements are accepted", "Capitec Bank is",
          "Client Care", "Neutron Road", "VAT Reg. No", "Fee Total", "VAT @",
          "All fees charged", "Overdraft", "Interest Rate @", "Page:", "22.1000%",
          "0.0000%", "Contact your nearest")


def detect(first_page_text: str) -> bool:
    return "Business Account Statement" in first_page_text and "Account No." in first_page_text


def parse(pdf) -> Statement:
    page1 = pdf.pages[0].extract_text() or ""
    acct = re.search(r"Account No\.\s*(\d{8,})", page1)
    acct_type = re.search(r"Account type\s+(.+)", page1)
    st_date = re.search(r"\bDate\s+(\d{2}/\d{2}/\d{4})", page1)
    bbf = BBF_RE.search(page1)
    if not (acct and st_date and bbf):
        raise ValueError("Capitec legacy: could not read account number, date or opening balance")

    lines: list = []
    current = None
    for page in pdf.pages:
        current = None  # never carry wrapped text across a page break
        for words in lines_of(page):
            t = text(words)
            m = ROW_RE.match(t)
            if m:
                nums = [rand(n) for n in NUM_RE.findall(m.group(4))]
                if len(nums) == 1:
                    continue
                fee, amount, bal = (nums if len(nums) == 3 else [ZERO, *nums])
                current = BankLine(
                    date=dmy(m.group(1)),
                    trans_date=dmy(m.group(2)),
                    description=m.group(3).strip(),
                    amount=amount,
                    fee=fee,
                    balance=bal,
                )
                lines.append(current)
                continue
            if any(f in t for f in FOOTER):
                current = None
                continue
            if current is None or t.startswith("Balance brought"):
                continue
            if NUM_RE.search(t):
                current = None
                continue
            current.description = (current.description + " " + t).strip()

    opening = rand(bbf.group(1))
    closing = lines[-1].balance if lines else opening
    return Statement(
        bank="Capitec",
        account_number=acct.group(1),
        account_name=(acct_type.group(1).split("  ")[0].strip() if acct_type else "Capitec"),
        period_start=lines[0].date if lines else dmy(st_date.group(1)),
        period_end=dmy(st_date.group(1)) if not lines else max(dmy(st_date.group(1)), lines[-1].date),
        opening_balance=opening,
        closing_balance=closing,
        lines=lines,
        layout="capitec_legacy",
    )
