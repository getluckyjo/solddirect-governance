"""Turn a bank line into a ledger account.

Order of precedence:
  1. review/overrides.yaml - a decision taken for one specific line (by id)
  2. config/rules.yaml     - pattern rules, first match wins
  3. review/claude.yaml    - Claude's classification of lines no rule matched
  4. Suspense (850)        - left for review
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .parsers import BankLine

ROOT = Path(__file__).resolve().parents[1]
SUSPENSE = "850"


@dataclass
class Decision:
    account: str
    source: str        # override | rule | claude | suspense
    note: str = ""
    check: bool = False
    confidence: float | None = None
    transfer: str | None = None   # statement folder of the other own account
    show_as: str | None = None    # name the reports use instead of the bank's description
    accrue_to: object = None      # date: the cost belongs to that month end, paid later
    split: dict | None = None     # {account: Rand} of this line booked elsewhere (the rest to `account`)


def line_id(folder: str, ln: BankLine) -> str:
    raw = f"{folder}|{ln.date}|{ln.amount}|{ln.fee}|{ln.balance}"
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def _load_yaml(path: Path, default):
    if not path.exists():
        return default
    return yaml.safe_load(path.read_text()) or default


class Classifier:
    def __init__(self, accounts: dict):
        self.accounts = accounts
        cfg = _load_yaml(ROOT / "config" / "rules.yaml", {"rules": []})
        self.rules = []
        for i, r in enumerate(cfg.get("rules", []), 1):
            acct = str(r["account"])
            if acct not in accounts:
                raise ValueError(f"rules.yaml rule {i}: unknown account {acct}")
            self.rules.append({
                "match": re.compile(r["match"], re.I) if r.get("match") else None,
                "category": re.compile(r["category"], re.I) if r.get("category") else None,
                "dir": r.get("dir"),
                "account": acct,
                "check": bool(r.get("check")),
                "note": r.get("note", ""),
                "transfer": r.get("transfer"),
                "show_as": r.get("show_as"),
                "n": i,
            })
        self.overrides = {str(k): v for k, v in
                          (_load_yaml(ROOT / "review" / "overrides.yaml", {}) or {}).items()}
        self.claude = {str(k): v for k, v in
                       (_load_yaml(ROOT / "review" / "claude.yaml", {}) or {}).items()}

    def classify(self, lid: str, ln: BankLine) -> Decision:
        if lid in self.overrides:
            o = self.overrides[lid]
            o = o if isinstance(o, dict) else {"account": o}
            return Decision(str(o["account"]), "override", o.get("note", "set by hand"),
                            accrue_to=o.get("accrue_to"),
                            split={str(k): v for k, v in (o.get("split") or {}).items()} or None)
        direction = "in" if ln.amount > 0 else "out"
        for r in self.rules:
            if r["dir"] and r["dir"] != direction:
                continue
            if r["match"] and not r["match"].search(ln.description):
                continue
            if r["category"] and not r["category"].search(ln.bank_category or ""):
                continue
            if not r["match"] and not r["category"]:
                continue
            return Decision(r["account"], "rule", f"rule {r['n']}: {r['note']}", r["check"],
                            transfer=r["transfer"], show_as=r["show_as"])
        if lid in self.claude:
            c = self.claude[lid]
            conf = float(c.get("confidence", 0))
            return Decision(str(c["account"]), "claude", c.get("reason", ""),
                            check=conf < 0.8, confidence=conf)
        return Decision(SUSPENSE, "suspense", "no rule matched", True)
