"""Bank statement parsers.

Every parser returns a ``Statement``: the account number, the period, the
opening and closing balance, and a list of ``BankLine`` objects.  Each line
carries the running balance printed by the bank, and ``Statement.verify()``
proves that opening balance + every movement lands on every printed balance.
A statement that does not verify is never posted.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

import pdfplumber

ZERO = Decimal("0.00")


@dataclass
class BankLine:
    date: date                  # date the bank posted it (drives the ledger)
    description: str
    amount: Decimal             # money in (+) / money out (-), excluding the fee
    fee: Decimal                # bank fee charged on this line (<= 0)
    balance: Decimal            # balance printed after this line
    trans_date: date | None = None
    bank_category: str = ""     # the bank's own label, kept for context only
    source: str = ""            # file the line came from
    seq: int = 0                # position in that file

    @property
    def net(self) -> Decimal:
        return self.amount + self.fee

    @property
    def balance_before(self) -> Decimal:
        return self.balance - self.net


@dataclass
class Statement:
    bank: str
    account_number: str
    account_name: str
    period_start: date
    period_end: date
    opening_balance: Decimal
    closing_balance: Decimal
    lines: list[BankLine] = field(default_factory=list)
    source: str = ""
    layout: str = ""

    def verify(self) -> list[str]:
        """Return a list of problems; empty means every printed balance agrees."""
        problems = []
        bal = self.opening_balance
        for ln in self.lines:
            bal = bal + ln.net
            if bal != ln.balance:
                problems.append(
                    f"{self.source}: line {ln.seq} {ln.date} '{ln.description[:40]}' "
                    f"running balance {bal} but bank printed {ln.balance}"
                )
                bal = ln.balance  # resync so one bad line is reported once
        if self.lines and self.lines[-1].balance != self.closing_balance:
            problems.append(
                f"{self.source}: last line balance {self.lines[-1].balance} "
                f"!= closing balance {self.closing_balance}"
            )
        return problems


class PasswordRequired(Exception):
    pass


def candidate_passwords() -> list[str]:
    """Passwords to try on protected PDFs.

    Capitec protects emailed statements with the account number.  Supply the
    numbers through the STATEMENT_PASSWORDS environment variable (comma
    separated) or an untracked config/secrets.local.yaml, never in git.
    """
    pw = [""]
    env = os.environ.get("STATEMENT_PASSWORDS", "")
    pw += [p.strip() for p in env.split(",") if p.strip()]
    secrets = Path(__file__).resolve().parents[2] / "config" / "secrets.local.yaml"
    if secrets.exists():
        import yaml

        data = yaml.safe_load(secrets.read_text()) or {}
        pw += [str(p) for p in data.get("statement_passwords", [])]
    return pw


def open_pdf(path: Path):
    last = None
    for pw in candidate_passwords():
        try:
            pdf = pdfplumber.open(path, password=pw)
            pdf.pages[0].extract_words()  # force decryption
            return pdf, pw
        except Exception as exc:  # pdfminer raises a few different types
            last = exc
    raise PasswordRequired(f"{path.name}: could not open ({last}); add its password to STATEMENT_PASSWORDS")


def parse(path: Path) -> Statement:
    from . import capitec_legacy, capitec_v2

    pdf, _ = open_pdf(path)
    with pdf:
        first = pdf.pages[0].extract_text() or ""
        if capitec_v2.detect(first):
            st = capitec_v2.parse(pdf)
        elif capitec_legacy.detect(first):
            st = capitec_legacy.parse(pdf)
        else:
            raise ValueError(f"{path.name}: unrecognised statement layout")
    st.source = path.name
    for i, ln in enumerate(st.lines, 1):
        ln.source, ln.seq = path.name, i
    return st
