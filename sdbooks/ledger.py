"""Double-entry ledger built from: opening balances + bank lines + month-end journals
+ manual journals.  Debits are positive, credits negative; every entry sums to zero.
"""
from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import yaml

from . import bank
from .rules import SUSPENSE, Classifier, Decision, line_id

ROOT = Path(__file__).resolve().parents[1]
CENT = Decimal("0.01")


def D(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT)


def month_end(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def next_month_end(d: date) -> date:
    return month_end(month_end(d) + timedelta(days=1))


@dataclass
class Posting:
    date: date
    account: str
    amount: Decimal
    memo: str
    ref: str
    source: str


@dataclass
class ReviewItem:
    ref: str
    date: date
    description: str
    amount: Decimal
    account: str
    source: str
    note: str
    bank_category: str = ""


@dataclass
class Ledger:
    company: dict
    accounts: dict
    layout: dict
    opening_date: date
    period_end: date
    postings: list[Posting] = field(default_factory=list)
    bank_rows: list[dict] = field(default_factory=list)
    review: list[ReviewItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    histories: dict = field(default_factory=dict)
    bank_proof: list[dict] = field(default_factory=list)
    invoices: list[dict] = field(default_factory=list)
    bills: list[dict] = field(default_factory=list)
    # what the reports put beside the year: [(column name, {line: Rand as printed})]
    pnl_compare: list = field(default_factory=list)
    bs_compare: list = field(default_factory=list)
    # report wording that differs between the bank-built books and a rebuilt history year
    texts: dict = field(default_factory=dict)

    def post(self, entry_date: date, lines: dict[str, Decimal], memo: str, ref: str, source: str):
        total = sum(lines.values(), Decimal(0))
        if total != 0:
            raise ValueError(f"unbalanced entry {ref} {memo}: {total}")
        for acct, amt in lines.items():
            if acct not in self.accounts:
                raise ValueError(f"entry {ref}: unknown account {acct}")
            if amt:
                self.postings.append(Posting(entry_date, acct, amt, memo, ref, source))

    def post_lines(self, entry_date: date, lines: list[tuple[str, Decimal, str]], ref: str, source: str):
        """One balanced entry whose lines keep their own memo (e.g. a day of Xero transactions)."""
        total = sum((a for _, a, _ in lines), Decimal(0))
        if total != 0:
            raise ValueError(f"unbalanced entry {ref}: {total}")
        for acct, amt, memo in lines:
            if acct not in self.accounts:
                raise ValueError(f"entry {ref}: unknown account {acct}")
            if amt:
                self.postings.append(Posting(entry_date, acct, amt, memo, ref, source))

    def balance(self, account: str, upto: date, since: date | None = None) -> Decimal:
        return sum((p.amount for p in self.postings
                    if p.account == account and p.date <= upto and (since is None or p.date > since)),
                   Decimal(0))

    def balances(self, upto: date, since: date | None = None) -> dict[str, Decimal]:
        out: dict[str, Decimal] = defaultdict(Decimal)
        for p in self.postings:
            if p.date <= upto and (since is None or p.date > since):
                out[p.account] += p.amount
        return out

    def months(self) -> list[date]:
        out, m = [], month_end(self.opening_date + timedelta(days=1))
        while m <= self.period_end:
            out.append(m)
            m = next_month_end(m)
        return out


def _yaml(path: Path):
    return yaml.safe_load(path.read_text())


def build() -> Ledger:
    company = _yaml(ROOT / "config" / "company.yaml")
    chart = _yaml(ROOT / "config" / "accounts.yaml")
    accounts = {str(k): v for k, v in chart["accounts"].items()}
    opening = _yaml(sorted((ROOT / "opening").glob("*.yaml"))[-1])
    opening_date = opening["date"]

    histories = bank.load_all()
    bank_cfg = {a["folder"]: a for a in company["bank_accounts"]}

    # Reporting period ends at the last complete month the main bank account covers.
    main = histories.get(company["bank_accounts"][0]["folder"])
    covered_to = max((b for _, b in main.covered), default=opening_date) if main else opening_date
    period_end = covered_to if covered_to == month_end(covered_to) else month_end(covered_to.replace(day=1) - timedelta(days=1))
    # Before the first statement arrives (or while journals run ahead of the bank), report to the
    # month end in config/company.yaml `report_to`, never earlier than the statements allow.
    if company.get("report_to") and company["report_to"] > period_end:
        period_end = month_end(company["report_to"])

    lg = Ledger(company, accounts, chart, opening_date, period_end, histories=histories)
    # Comparative columns (a prior year's AFS) only when the chart gives them: `compare` on
    # each row, labelled by chart["compare_labels"].
    labels = chart.get("compare_labels") or {}
    pc = {r.get("line") or r.get("total"): r["compare"] for r in chart["pnl"] if "compare" in r}
    bc = {r.get("line") or r.get("total"): r["compare"] for r in chart["balance_sheet"] if "compare" in r}
    lg.pnl_compare = [(labels.get("pnl", "Prior year"), pc)] if pc else []
    lg.bs_compare = [(labels.get("balance_sheet", "Prior year"), bc)] if bc else []

    # ---- opening balances
    ob = {str(k): D(v) for k, v in opening["balances"].items()}
    bal_acct = str(opening["balancing_account"])
    ob[bal_acct] = -sum(ob.values(), Decimal(0))
    for acct, exp in (opening.get("expect") or {}).items():
        if abs(ob[str(acct)] - D(exp)) > 1:
            lg.warnings.append(f"Opening {acct} computes to {ob[str(acct)]:,} but the AFS shows {exp:,}")
    lg.post(opening_date, ob, f"Opening balances per {opening['source']}", "opening", "opening")

    # ---- income received in advance (e.g. a partner pays a quarter up front)
    rec = _yaml(ROOT / "config" / "recurring.yaml")
    deferrals = {str(d["revenue_account"]): d for d in rec.get("deferred_income", [])}
    schedule: list[tuple[dict, date, Decimal, list[date]]] = []

    def covered_months(d: date, months: int, lead_days: int) -> list[date]:
        """Calendar quarter (or period) the receipt pays for: the one containing d + lead_days."""
        ref = d + timedelta(days=lead_days)
        first = ref.month - (ref.month - 1) % months
        start = date(ref.year, first, 1)
        out, m = [], month_end(start)
        for _ in range(months):
            out.append(m)
            m = next_month_end(m)
        return out

    # ---- sales invoices: income when issued (or earned), owed to us until paid
    import re as _re

    inv_file = ROOT / "sales" / "invoices.yaml"
    invoices = (_yaml(inv_file) or {}).get("invoices", []) if inv_file.exists() else []
    for inv in invoices:
        inv["amount"] = D(inv["amount"])
        inv["account"] = str(inv["account"])
        inv["income_date"] = inv.get("earned") or inv["date"]
        inv["outstanding"] = inv["amount"]
        inv["payments"] = []
        wo = inv.get("written_off") if isinstance(inv.get("written_off"), dict) else None
        inv["written_off"] = Decimal(0)
        inv["written_off_on"] = wo["date"] if wo else None
        inv["written_off_note"] = wo.get("note", "") if wo else ""
        inv["_re"] = _re.compile(inv["match"], _re.I) if inv.get("match") else None
        if inv["account"] not in accounts:
            raise ValueError(f"sales/invoices.yaml {inv['number']}: unknown account {inv['account']}")
    # a cancelled invoice (raised in error, service never rendered) stays in the register for the
    # numbering but is never income or a receivable
    lg.invoices = [i for i in invoices if i["income_date"] <= period_end and not i.get("cancelled")]

    def match_invoice(ln) -> dict | None:
        """An open invoice this receipt pays: same customer (or invoice number) on the bank line."""
        for inv in lg.invoices:
            wo = inv.get("written_off_on")
            if inv["outstanding"] <= 0 or ln.date < inv["date"] - timedelta(days=14) or (wo and ln.date > wo):
                continue
            named = inv["number"].lower() in ln.description.lower() or (inv["_re"] and inv["_re"].search(ln.description))
            if named:
                return inv
        return None

    # ---- supplier bills: a cost of their month, owed (800) until a payment clears them
    bill_file = ROOT / "config" / "bills.yaml"
    for b in ((_yaml(bill_file) or {}).get("bills", []) if bill_file.exists() else []):
        extra = set(b) - {"supplier", "number", "date", "for", "due", "amount", "account", "match", "description"}
        if extra:  # e.g. an unquoted comma in a one-line entry splits the description
            raise ValueError(f"config/bills.yaml {b.get('number')}: unexpected {sorted(map(str, extra))}")
        b["amount"], b["account"], b["number"] = D(b["amount"]), str(b["account"]), str(b["number"])
        b["cost_date"] = max(b.get("for") or b["date"], opening_date + timedelta(days=1))
        b["outstanding"], b["payments"] = b["amount"], []
        b["_re"] = _re.compile(b["match"], _re.I)
        if b["account"] not in accounts:
            raise ValueError(f"config/bills.yaml {b['number']}: unknown account {b['account']}")
        if min(b["cost_date"], b["date"]) <= period_end:
            lg.bills.append(b)
    lg.bills.sort(key=lambda b: (b["cost_date"], b["number"]))

    def pay_bills(ln) -> list[tuple[dict, Decimal]]:
        """Open bills this payment clears, oldest first: [(bill, amount applied)]."""
        left, out = -ln.amount, []
        for b in lg.bills:
            if left <= 0:
                break
            if b["outstanding"] > 0 and b["date"] <= ln.date and b["_re"].search(ln.description):
                amt = min(left, b["outstanding"])
                b["outstanding"] -= amt
                b["payments"].append((ln.date, amt))
                out.append((b, amt))
                left -= amt
        return out

    # ---- bank lines
    clf = Classifier(accounts)

    def covers(folder: str, d: date) -> bool:
        h = histories.get(folder)
        return bool(h) and any(a <= d <= b for a, b in h.covered)

    for folder, h in histories.items():
        cfg = bank_cfg.get(folder)
        if not cfg:
            lg.warnings.append(f"statements/{folder} is not listed in config/company.yaml - ignored")
            continue
        bank_acct = cfg["ledger"]
        # split at the bank's own chain position, not by date (the bank sometimes
        # prints a line dated the 1st before the last line of the previous month)
        pre = [i for i, ln in enumerate(h.lines) if ln.date <= opening_date]
        start = (max(pre) + 1) if pre else 0
        stmt_open = h.balance_at(opening_date)
        if stmt_open is not None and stmt_open != ob.get(bank_acct, Decimal(0)):
            lg.warnings.append(f"{cfg['name']}: statement balance at {opening_date} is R{stmt_open:,} "
                               f"but the opening balance is R{ob.get(bank_acct, 0):,}")
        for b in h.breaks:
            # only gaps inside the books period matter
            gap_date = b.split("after ")[1][:10] if b.startswith("after ") else ""
            if gap_date >= str(opening_date):
                lg.warnings.append(f"{cfg['name']}: {b}")
        # receipts from before the books opened that still pay for months after it
        # (their cash is already in the opening balance; only the income is scheduled)
        for ln in h.lines[:start]:
            dec = clf.classify(line_id(folder, ln), ln)
            if dec.account in deferrals and ln.amount > 0:
                d = deferrals[dec.account]
                months = covered_months(ln.date, int(d["months"]), int(d.get("lead_days", 7)))
                if months[-1] > opening_date:
                    schedule.append((d, ln.date, ln.amount, months))
        for ln in h.lines[start:]:
            if ln.date > period_end:
                continue
            lid = line_id(folder, ln)
            dec: Decision = clf.classify(lid, ln)
            acct = dec.account
            if dec.transfer:
                acct = "999" if covers(dec.transfer, ln.date) else acct
            if acct == bank_acct:
                acct = "999"
            inv = match_invoice(ln) if ln.amount > 0 else None
            if inv:
                acct = "610"
                inv["outstanding"] -= ln.amount
                inv["payments"].append((ln.date, ln.amount))
                dec = Decision("610", "invoice", f"payment of {inv['number']} ({inv['customer']})",
                               check=inv["outstanding"] < 0)
            if acct in deferrals and ln.amount > 0:
                d = deferrals[acct]
                schedule.append((d, ln.date, ln.amount,
                                 covered_months(ln.date, int(d["months"]), int(d.get("lead_days", 7)))))
                acct = str(d["deferral_account"])
            lines = defaultdict(Decimal)
            lines[bank_acct] += ln.amount
            paid = pay_bills(ln) if ln.amount < 0 and acct not in ("999", bank_acct) else []
            if paid:
                cleared = sum((a for _, a in paid), Decimal(0))
                lines["800"] += cleared
                if -ln.amount > cleared:
                    lines[acct] -= ln.amount + cleared
                acct = "800" if -ln.amount == cleared else acct
                dec = Decision(acct, dec.source, "pays " + ", ".join(
                    f"{b['supplier']} {b['number']}" for b, _ in paid), check=dec.check, show_as=dec.show_as)
            elif dec.accrue_to and opening_date < dec.accrue_to < ln.date and ln.amount < 0:
                # the cost belongs to an earlier month: book it there as an accrued cost (800)
                # and let this payment clear the accrual
                lg.post(dec.accrue_to, {acct: -ln.amount, "800": ln.amount},
                        f"Accrued for {dec.accrue_to:%B %Y}, paid {ln.date:%d %b}: {dec.show_as or ln.description}",
                        f"accrual:{lid}", "accrual")
                lines["800"] -= ln.amount
            else:
                lines[acct] -= ln.amount
            for part, amt in (dec.split or {}).items():
                if part not in accounts:
                    raise ValueError(f"review/overrides.yaml {lid}: unknown split account {part}")
                amt = D(amt) if ln.amount < 0 else -D(amt)   # Rand of the line, booked on the same side
                lines[part] += amt
                lines[acct] -= amt
            if ln.fee:
                lines[bank_acct] += ln.fee
                lines["404"] -= ln.fee
            desc = dec.show_as or ln.description  # a rule can name the line for the reports
            lg.post(ln.date, dict(lines), desc, lid, f"bank:{dec.source}")
            row = dict(id=lid, bank=cfg["name"], date=ln.date, description=desc,
                       amount=ln.amount, fee=ln.fee, balance=ln.balance, account=acct,
                       account_name=accounts[acct]["name"], source=dec.source, note=dec.note,
                       check=dec.check, bank_category=ln.bank_category, statement=ln.source)
            lg.bank_rows.append(row)
            if dec.check or acct == SUSPENSE:
                lg.review.append(ReviewItem(lid, ln.date, desc, ln.amount, acct,
                                            dec.source, dec.note, ln.bank_category))

    # ---- invoice income (invoices from before the books opened are in opening receivables)
    for inv in lg.invoices:
        if inv["date"] <= opening_date:
            continue
        d = max(inv["income_date"], opening_date + timedelta(days=1))
        lg.post(d, {"610": inv["amount"], inv["account"]: -inv["amount"]},
                f"{inv['number']} {inv['customer']}: {inv.get('description', '')}".strip(),
                f"invoice:{inv['number']}", "invoice")
        if inv["outstanding"] < 0:
            lg.warnings.append(f"{inv['number']} {inv['customer']} was overpaid by R{-inv['outstanding']:,}")
        wo = inv.get("written_off_on")
        if wo and wo <= period_end:
            left = inv["amount"] - sum((a for d, a in inv["payments"] if d <= wo), Decimal(0))
            if left > 0:
                inv["written_off"] = left
                inv["outstanding"] -= left
                lg.post(wo, {"455": left, "610": -left},
                        f"{inv['number']} {inv['customer']} written off: {inv['written_off_note']}",
                        f"writeoff:{inv['number']}", "invoice")

    # ---- supplier bills: the cost in its month, owed until paid
    for b in lg.bills:
        if b["cost_date"] <= period_end:
            lg.post(b["cost_date"], {b["account"]: b["amount"], "800": -b["amount"]},
                    f"{b['supplier']} {b['number']}: {b.get('description', '')}".strip(),
                    f"bill:{b['number']}", "bill")

    # ---- manual journals (journals/*.yaml)
    for jf in sorted((ROOT / "journals").glob("*.yaml")):
        data = _yaml(jf) or {}
        for i, e in enumerate(data.get("entries", []), 1):
            skip = e.get("skip_if_statements_cover")
            if skip and covers(skip["folder"], skip["through"]):
                continue
            d = e["date"]
            if d <= opening_date or d > period_end:
                continue
            lines = {str(k): D(v) for k, v in e["lines"].items()}
            lg.post(d, lines, e["memo"], f"{jf.stem}#{i}", "journal")
            if e.get("pays_bill"):  # a supplier bill paid outside the bank (e.g. by a founder)
                num, amt = str(e["pays_bill"]), lines.get("800", Decimal(0))
                b = next((x for x in lg.bills if x["number"] == num), None)
                if b is None or not Decimal(0) < amt <= b["outstanding"]:
                    raise ValueError(f"{jf.name}#{i}: pays_bill {num} needs a bill in config/bills.yaml "
                                     f"and an 800 debit of no more than what it still owes")
                b["outstanding"] -= amt
                b["payments"].append((d, amt))
            if e.get("provisional"):
                lg.warnings.append(f"Provisional journal {jf.name}#{i} ({d}): {e['memo']}")

    # the opening "income received in advance" must equal what pre-opening receipts still owe
    def _share(amount: Decimal, months: list[date], me: date) -> Decimal:
        share = D(amount / len(months))
        return amount - share * (len(months) - 1) if me == months[-1] else share

    for dacct in {str(d["deferral_account"]) for d in deferrals.values()}:
        owed = sum((_share(a, ms, m) for d, r, a, ms in schedule if r <= opening_date
                    and str(d["deferral_account"]) == dacct for m in ms if m > opening_date), Decimal(0))
        if owed != -ob.get(dacct, Decimal(0)):
            lg.warnings.append(f"Opening {dacct} {accounts[dacct]['name']} is R{-ob.get(dacct, 0):,} but receipts "
                               f"before {opening_date} still cover R{owed:,} of later months")

    # ---- notes that belong on every report until resolved
    for jf in sorted((ROOT / "journals").glob("*.yaml")):
        for note in (_yaml(jf) or {}).get("notes", []) or []:
            lg.warnings.append(str(note).strip())

    # ---- month-end journals
    for me in lg.months():
        for d, received, amount, months in schedule:
            if me not in months:
                continue
            share = _share(amount, months, me)
            lg.post(me, {str(d["deferral_account"]): share, str(d["revenue_account"]): -share},
                    f"{d['name']}: {me:%B %Y} share of R{amount:,} received {received}",
                    f"deferred:{me}:{received}", "month-end")
        for r in rec.get("director_retainers", []):
            if r["from"] <= me:
                amt = D(r["monthly"])
                lg.post(me, {str(r["expense_account"]): amt, str(r["loan_account"]): -amt},
                        f"{r.get('role', 'Director')} {r['name']}: {me:%B %Y} pay, earned to the loan account", f"retainer:{me}:{r['name']}", "month-end")
        for r in rec.get("depreciation", []):
            # straight line from the day each item was paid (the AFS method: life in
            # 365-day years); the opening cost depreciates from the day the books open
            prev = month_end(me.replace(day=1) - timedelta(days=1))
            life = Decimal(365 * int(r["life_years"]))
            adds = [(max(p.date, opening_date), p.amount) for p in lg.postings
                    if p.account == str(r["cost_account"]) and p.date <= me]

            def cum(at: date) -> Decimal:
                return D(sum((a * max((at - d).days, 0) / life for d, a in adds if d <= at), Decimal(0)))

            nbv = lg.balance(str(r["cost_account"]), me) + lg.balance(str(r["accumulated_account"]), me)
            amt = min(cum(me) - cum(prev), max(nbv, Decimal(0)))
            if amt > 0:
                lg.post(me, {str(r["expense_account"]): amt, str(r["accumulated_account"]): -amt},
                        f"Depreciation {r['name']} {me:%B %Y}", f"dep:{me}:{r['name']}", "month-end")
        for r in rec.get("amortisation", []):
            if me > r["until"]:
                continue
            # what is left (as at last month end) spread evenly over the months still to go,
            # so an addition is written off over the remaining life from the month after it
            until = month_end(r["until"])
            prev = month_end(me.replace(day=1) - timedelta(days=1))
            left = (until.year - me.year) * 12 + until.month - me.month + 1
            nbv_prev = lg.balance(str(r["cost_account"]), prev) + lg.balance(str(r["accumulated_account"]), prev)
            amt = D(max(nbv_prev, Decimal(0)) / left)
            if me == until:
                amt = max(lg.balance(str(r["cost_account"]), me) + lg.balance(str(r["accumulated_account"]), me), Decimal(0))
            if amt > 0:
                lg.post(me, {str(r["expense_account"]): amt, str(r["accumulated_account"]): -amt},
                        f"Amortisation {r['name']} {me:%B %Y}", f"amort:{me}:{r['name']}", "month-end")

        # last: a share of the month's spend on one account shown under another
        for r in rec.get("reallocations", []):
            if me < month_end(r["from"]):
                continue
            prev = month_end(me.replace(day=1) - timedelta(days=1))
            spent = lg.balance(str(r["from_account"]), me, prev)
            amt = D(spent * Decimal(str(r["share"])))
            if amt:
                lg.post(me, {str(r["to_account"]): amt, str(r["from_account"]): -amt},
                        f"{r['name']}: {Decimal(str(r['share'])) * 100:.0f}% of {me:%B %Y}'s "
                        f"{accounts[str(r['from_account'])]['name']} (R{spent:,})",
                        f"realloc:{me}:{r['name']}", "month-end")

    # ---- prove cash: ledger bank balance must equal the bank's printed balance
    for folder, h in histories.items():
        cfg = bank_cfg.get(folder)
        if not cfg:
            continue
        for me in lg.months():
            stmt = h.balance_at(me) if covers(folder, me) else None
            led = lg.balance(cfg["ledger"], me)
            lg.bank_proof.append(dict(bank=cfg["name"], month=me, ledger=led, statement=stmt,
                                      ok=(stmt is None or stmt == led)))
            if stmt is not None and stmt != led:
                lg.warnings.append(f"{cfg['name']} {me}: ledger R{led:,} vs statement R{stmt:,}")
        last = max((b for _, b in h.covered), default=None)
        closed = cfg.get("closed")
        if closed and closed <= period_end and lg.balance(cfg["ledger"], period_end) != 0:
            lg.warnings.append(f"{cfg['name']} is marked closed on {closed} but the ledger still holds "
                               f"R{lg.balance(cfg['ledger'], period_end):,}")
        # a dormant account keeps its last statement balance and needs no new statements
        dormant = cfg.get("dormant")
        if last and last < period_end and not (closed and closed <= period_end) and not (dormant and last >= dormant):
            lg.warnings.append(f"{cfg['name']}: statements only run to {last}; later interest and fees "
                               f"come from journals/ until statements to {period_end} are uploaded")

    # ---- integrity
    tb = lg.balances(period_end)
    if sum(tb.values(), Decimal(0)) != 0:
        raise AssertionError("trial balance does not balance")
    clearing = tb.get("999", Decimal(0))
    if clearing:
        lg.warnings.append(f"Clearing account 999 holds R{-clearing:,} - an inter-account transfer or "
                           f"refund pair has only one side")
    return lg
