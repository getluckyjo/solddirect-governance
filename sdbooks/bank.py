"""Load statements, file new ones from inbox/, and build one clean line list per account.

Statements overlap (Capitec sends monthly, mid-month and stamped copies), so
lines are de-duplicated on (balance after, net movement, date within 3 days).
The merged list is then walked from the opening balance: every line must land
exactly on the balance the bank printed.  Any break is reported as a gap.
"""
from __future__ import annotations

import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from .parsers import BankLine, PasswordRequired, Statement, candidate_passwords, parse

ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / "inbox"
STATEMENTS = ROOT / "statements"


@dataclass
class AccountHistory:
    number: str
    statements: list[Statement] = field(default_factory=list)
    lines: list[BankLine] = field(default_factory=list)
    breaks: list[str] = field(default_factory=list)
    covered: list[tuple[date, date]] = field(default_factory=list)

    def balance_at(self, d: date) -> Decimal | None:
        """Balance at the end of day d (None if no statement covers it)."""
        first = min(self.statements, key=lambda s: s.period_start, default=None)
        if first is None or d < first.period_start - timedelta(days=1):
            return None
        last = None
        for i, ln in enumerate(self.lines):  # chain order = the bank's order
            if ln.date <= d:
                last = i
        return self.lines[last].balance if last is not None else first.opening_balance


def _decrypt_copy(src: Path, dst: Path) -> None:
    """Store an unprotected copy so the build never needs the password again."""
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(str(src))
    if reader.is_encrypted:
        for pw in candidate_passwords():
            try:
                if reader.decrypt(pw):
                    break
            except Exception:
                continue
        writer = PdfWriter(clone_from=reader)
        dst.parent.mkdir(parents=True, exist_ok=True)
        with open(dst, "wb") as fh:
            writer.write(fh)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def file_inbox(accounts_by_suffix: dict[str, str]) -> list[str]:
    """Parse every file in inbox/, verify it, and file it under statements/<account>/.

    Returns human readable messages.  Files that fail verification stay in the
    inbox so nothing unproven is ever posted.
    """
    msgs = []
    for f in sorted(INBOX.glob("*.pdf")):
        try:
            st = parse(f)
        except PasswordRequired as exc:
            msgs.append(f"LOCKED   {f.name}: {exc}")
            continue
        except Exception as exc:
            msgs.append(f"UNREAD   {f.name}: {exc}")
            continue
        problems = st.verify()
        if problems:
            msgs.append(f"REJECTED {f.name}: running balance does not agree ({problems[0]})")
            continue
        folder = next((v for k, v in accounts_by_suffix.items() if st.account_number.endswith(k)), None)
        if folder is None:
            msgs.append(f"UNKNOWN  {f.name}: account ...{st.account_number[-4:]} is not in config/company.yaml")
            continue
        dst = STATEMENTS / folder / f"{st.period_start}_{st.period_end}_{st.layout}.pdf"
        if dst.exists():
            f.unlink()
            msgs.append(f"DUPLICATE {f.name}: already filed as {dst.relative_to(ROOT)}")
            continue
        _decrypt_copy(f, dst)
        f.unlink()
        msgs.append(f"FILED    {f.name} -> {dst.relative_to(ROOT)} ({len(st.lines)} lines, "
                    f"{st.period_start} to {st.period_end}, closing R{st.closing_balance:,})")
    return msgs


def _same(a: BankLine, b: BankLine) -> bool:
    return a.balance == b.balance and a.net == b.net and abs((a.date - b.date).days) <= 3


def load_account(folder: Path) -> AccountHistory:
    stmts = []
    for f in sorted(folder.glob("*.pdf")):
        st = parse(f)
        st.source = str(f.relative_to(ROOT))
        for ln in st.lines:
            ln.source = st.source
        stmts.append(st)
    if not stmts:
        return AccountHistory(number=folder.name)
    # Longest statements win; a statement whose whole period is already covered
    # (e.g. a mid-month copy) is skipped, because Capitec may print the same
    # transactions in a different order and the line-by-line balances then differ.
    def days(s: Statement) -> set[date]:
        return {s.period_start + timedelta(n) for n in range((s.period_end - s.period_start).days + 1)}

    accepted = list(stmts)
    removed = True
    while removed:
        removed = False
        # mid-month copies go first, then the shortest
        for st in sorted(accepted, key=lambda s: (s.period_start.day <= 3, (s.period_end - s.period_start).days)):
            others = set().union(*(days(o) for o in accepted if o is not st))
            if days(st) <= others:
                accepted.remove(st)
                removed = True
                break
    stmts = sorted(accepted, key=lambda s: (s.period_start, s.period_end))
    hist = AccountHistory(number=stmts[0].account_number, statements=stmts)

    merged: list[BankLine] = []
    by_balance: dict[Decimal, list[BankLine]] = defaultdict(list)
    for rank, st in enumerate(stmts):
        for ln in st.lines:
            if any(_same(ln, m) for m in by_balance[ln.balance]):
                continue
            ln.seq = rank * 100000 + ln.seq
            merged.append(ln)
            by_balance[ln.balance].append(ln)

    # Order by following the balance chain: the next line is the one that starts
    # from the balance the previous line ended on.  (Capitec prints lines in
    # balance order, which is not always strict date order.)
    merged.sort(key=lambda ln: (ln.date, ln.seq))
    starts: dict[Decimal, list[BankLine]] = defaultdict(list)
    for ln in merged:
        starts[ln.balance_before].append(ln)
    used: set[int] = set()
    ordered: list[BankLine] = []
    running = stmts[0].opening_balance
    last_date = merged[0].date if merged else None
    cursor = 0  # first unused line in date order
    while len(ordered) < len(merged):
        cands = [ln for ln in starts.get(running, ()) if id(ln) not in used
                 and abs((ln.date - last_date).days) <= 7]
        if cands:
            nxt = min(cands, key=lambda ln: (ln.date, ln.seq))
        else:
            while id(merged[cursor]) in used:
                cursor += 1
            nxt = merged[cursor]
            if nxt.balance_before == running:
                # a quiet stretch (e.g. a notice account with one line a month): the balance
                # carries straight on, so nothing is missing
                used.add(id(nxt))
                ordered.append(nxt)
                running, last_date = nxt.balance, nxt.date
                continue
            hist.breaks.append(
                f"after {last_date}: balance was R{running:,} but the next line ({nxt.date}) starts "
                f"from R{nxt.balance_before:,} - difference R{nxt.balance_before - running:,}; "
                f"a statement for this period is missing"
            )
        used.add(id(nxt))
        ordered.append(nxt)
        running, last_date = nxt.balance, nxt.date
    hist.lines = ordered

    # coverage: merge statement periods
    cov: list[list[date]] = []
    prev = None
    for s in sorted(stmts, key=lambda s: (s.period_start, s.period_end)):
        a, b = s.period_start, s.period_end
        follows = prev is not None and s.opening_balance == prev.closing_balance and a > prev.period_end
        if cov and (a <= cov[-1][1] + timedelta(days=2) or follows):
            cov[-1][1] = max(cov[-1][1], b)
        else:
            cov.append([a, b])
        if prev is None or b >= prev.period_end:
            prev = s
    hist.covered = [tuple(c) for c in cov]
    return hist


def load_all() -> dict[str, AccountHistory]:
    out = {}
    if not STATEMENTS.exists():
        return out
    for folder in sorted(p for p in STATEMENTS.iterdir() if p.is_dir()):
        out[folder.name] = load_account(folder)
    return out
