"""Management accounts: P&L by month, balance sheet, cash flow, loan accounts, review list.

Writes reports/FY<yyyy>/<yyyy-mm>/ (Markdown, Excel, HTML, CSVs) and reports/latest.*.
"""
from __future__ import annotations

import csv
import html
import json
import shutil
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from .ledger import Ledger, month_end

ROOT = Path(__file__).resolve().parents[1]
INCOME_TYPES = {"income", "other_income"}
PNL_TYPES = {"income", "other_income", "cost_of_sales", "expense", "other_expense", "tax"}
Z = Decimal(0)
ADJ = "afs"  # postings that are the accountant's year-end adjustments get their own column
ADJ_LABEL = "AFS adj."


def fy_label(d: date, fye_month: int = 2) -> str:
    return f"FY{d.year + (1 if d.month > fye_month else 0)}"


# --------------------------------------------------------------------------- figures
class Figures:
    def __init__(self, lg: Ledger):
        self.lg = lg
        self.acc = lg.accounts
        self.months = lg.months()
        self.line_accounts = defaultdict(list)
        for code, a in self.acc.items():
            self.line_accounts[a["line"]].append(code)
        self.has_adj = any(p.source == ADJ for p in lg.postings)

    def _balances(self, upto: date, since: date | None, mode: str | None) -> dict[str, Decimal]:
        """mode None = everything, "ops" = without the year-end adjustments, "adj" = only them."""
        if mode is None or not self.has_adj:
            return self.lg.balances(upto, since) if mode != "adj" else {}
        out: dict[str, Decimal] = defaultdict(Decimal)
        for p in self.lg.postings:
            if p.date <= upto and (since is None or p.date > since) and ((p.source == ADJ) == (mode == "adj")):
                out[p.account] += p.amount
        return out

    def account_month(self, code: str, me: date) -> Decimal:
        """Movement on one account in the month ending me (without year-end adjustments)."""
        return self._balances(me, month_end(me.replace(day=1) - timedelta(days=1)), "ops").get(code, Z)

    def account_adj(self, code: str) -> Decimal:
        return self._balances(self.lg.period_end, self.lg.opening_date, "adj").get(code, Z)

    def pnl_lines(self, since: date, upto: date, mode: str | None = None) -> dict[str, Decimal]:
        bal = self._balances(upto, since, mode)
        vals: dict[str, Decimal] = defaultdict(Decimal)
        for code, amt in bal.items():
            a = self.acc[code]
            if a["type"] in PNL_TYPES:
                vals[a["line"]] += -amt if a["type"] in INCOME_TYPES else amt
        return self._totals(self.lg.layout["pnl"], vals)

    def bs_lines(self, at: date) -> dict[str, Decimal]:
        bal = self.lg.balances(at)
        vals: dict[str, Decimal] = defaultdict(Decimal)
        pnl_total = Z
        for code, amt in bal.items():
            a = self.acc[code]
            if a["type"] in PNL_TYPES:
                pnl_total += amt
            elif a["line"] == "shareholder_loans" and amt > 0:
                vals["loans_to_shareholders"] += amt  # a loan account in debit is owed to us
            elif a["type"] == "asset":
                vals[a["line"]] += amt
            else:
                vals[a["line"]] += -amt
        vals["retained"] += -pnl_total
        return self._totals(self.lg.layout["balance_sheet"], vals)

    @staticmethod
    def _totals(layout, vals):
        vals = defaultdict(Decimal, vals)
        for row in layout:
            if "total" in row:
                t = Z
                for part in row["of"]:
                    t += -vals[part[1:]] if part.startswith("-") else vals[part]
                vals[row["total"]] = t
        return vals

    def month_cols(self):
        """One column per month; year-end adjustments are left out of the months."""
        cols, prev = [], self.lg.opening_date
        for me in self.months:
            cols.append((me.strftime("%b %y"), self.pnl_lines(prev, me, "ops")))
            prev = me
        return cols

    def monthly_pnl(self):
        cols = self.month_cols()
        if self.has_adj:
            cols.append((ADJ_LABEL, self.pnl_lines(self.lg.opening_date, self.lg.period_end, "adj")))
        cols.append(("YTD", self.pnl_lines(self.lg.opening_date, self.lg.period_end)))
        return cols

    def loans(self):
        """Movement on each shareholder loan account for the year to date."""
        out = []
        for code, a in self.acc.items():
            if a.get("line") != "shareholder_loans":
                continue
            opening = -self.lg.balance(code, self.lg.opening_date)
            moves = defaultdict(Decimal)
            for p in self.lg.postings:
                if p.account == code and self.lg.opening_date < p.date <= self.lg.period_end:
                    kind = ("Pay earned" if p.source == "month-end"
                            else "Paid to / (received from)" if p.source.startswith("bank")
                            else "Xero" if p.source == "xero" else ADJ if p.source == ADJ else "Journals")
                    moves[kind] += -p.amount
            closing = opening + sum(moves.values(), Z)
            name = a.get("loan_holder", a["name"])
            role = next((d.get("role") for d in self._directors() if d["name"] == name and d.get("role")), None)
            out.append(dict(holder=f"{name}, {role}" if role else name, code=code, opening=opening,
                            earned=moves["Pay earned"], bank=moves["Paid to / (received from)"],
                            xero=moves["Xero"], journals=moves["Journals"] + (moves[ADJ] if not self.has_adj else 0),
                            afs=moves[ADJ], closing=closing))
        return out

    def _directors(self):
        import yaml

        rec = yaml.safe_load((ROOT / "config" / "recurring.yaml").read_text())
        return rec.get("director_retainers", [])

    def cashflow(self):
        """Monthly cash flow from the bank lines (direct method). A year rebuilt from another
        ledger has no bank lines: each cash movement is then read from the other side of its entry."""
        groups = {"Receipts from customers and partners": [], "Paid to suppliers and staff": [],
                  "Paid to / from directors (loan accounts)": [], "Cameras, contracts and trademarks (capital)": [],
                  "Shareholder funding": [], "Bank charges": []}
        rows = defaultdict(lambda: defaultdict(Decimal))
        cash_codes = [a["ledger"] for a in self.lg.company["bank_accounts"]]
        directors = {c for c, a in self.acc.items() if a.get("line") == "shareholder_loans"
                     and a.get("loan_holder") in {d["name"] for d in self._directors()}}

        def group(acct: str) -> str | None:
            a = self.acc[acct]
            if acct in cash_codes or acct == "999":
                return None  # transfer between own accounts
            if a["type"] in INCOME_TYPES or acct == "610" or a["line"] == "deferred_income":
                return "Receipts from customers and partners"
            if acct in directors:
                return "Paid to / from directors (loan accounts)"
            if a["line"] == "ex_bank":
                return "Bank charges"  # monthly fees on lines of their own, as well as per-line fees
            if a["line"] in ("ppe", "intangibles"):
                return "Cameras, contracts and trademarks (capital)"
            if a["line"] in ("shareholder_loans", "share_capital"):
                return "Shareholder funding"
            return "Paid to suppliers and staff"

        for row in self.lg.bank_rows:
            m = month_end(row["date"])
            g = group(row["account"])
            if g:
                rows[g][m] += row["amount"]
            if row["fee"]:
                rows["Bank charges"][m] += row["fee"]
        if not self.lg.bank_rows:
            for p in self.lg.postings:
                if p.source in ("opening", "month-end", ADJ) or not self.lg.opening_date < p.date <= self.lg.period_end:
                    continue
                g = "Bank charges" if self.acc[p.account]["line"] == "ex_bank" else group(p.account)
                if g:
                    rows[g][month_end(p.date)] -= p.amount
            return list(groups), rows, sum((self.lg.balance(c, self.lg.opening_date) for c in cash_codes), Z), cash_codes
        # journals that touch cash (interest and fees on an account we hold no statements for):
        # each goes to the group of the entry's other side
        cash_refs = {p.ref for p in self.lg.postings if p.source == "journal" and p.account in cash_codes}
        for p in self.lg.postings:
            if p.ref in cash_refs and p.account not in cash_codes:
                g = group(p.account) or "Receipts from customers and partners"
                rows[g][month_end(p.date)] -= p.amount
        opening = sum((self.lg.balance(c, self.lg.opening_date) for c in cash_codes), Z)
        return list(groups), rows, opening, cash_codes


# --------------------------------------------------------------------------- formatting
def r(x: Decimal | None, dash: str = "-") -> str:
    if x is None:
        return ""
    v = int(x.quantize(Decimal("1")))
    if v == 0:
        return dash
    return f"({abs(v):,})".replace(",", " ") if v < 0 else f"{v:,}".replace(",", " ")


def _md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] + ["---:"] * (len(header) - 1)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(row) + " |")
    return "\n".join(out)


def invoice_rows(lg: Ledger):
    """Every invoice with what has been paid and what is still owed at the period end."""
    out = []
    for inv in sorted(lg.invoices, key=lambda i: i["date"]):
        paid = sum((a for d, a in inv["payments"] if d <= lg.period_end), Z)
        wo_on = inv.get("written_off_on")
        written_off = inv.get("written_off", Z) if wo_on and wo_on <= lg.period_end else Z
        owed = inv["amount"] - paid - written_off
        out.append(dict(number=inv["number"], customer=inv["customer"], date=inv["date"],
                        amount=inv["amount"], paid=paid, written_off=written_off, owed=owed,
                        paid_on=max((d for d, _ in inv["payments"]), default=None)))
    return out


def empty_line(lg: Ledger, row: dict, cols) -> bool:
    """A P&L line with nothing in any column (months, year, comparatives): left off the reports."""
    key = row.get("line")
    return bool(key) and not any(v[key] for _, v in cols) and not any(Decimal(c.get(key, 0)) for _, c in lg.pnl_compare)


def bill_rows(lg: Ledger):
    """Supplier bills with what has been paid and what we still owe at the period end."""
    out = []
    for b in lg.bills:
        paid = sum((a for d, a in b["payments"] if d <= lg.period_end), Z)
        out.append(dict(number=b["number"], supplier=b["supplier"], date=b["date"], cost_date=b["cost_date"],
                        due=b.get("due"), description=b.get("description", ""), amount=b["amount"],
                        paid=paid, owed=b["amount"] - paid,
                        account=lg.accounts[b["account"]]["name"]))
    return out


def notes(lg: Ledger) -> list[tuple[str, str]]:
    """config/notes.yaml with its figures filled in from the books, so they never go stale:
    {period_end}, {cash}, {net_liabilities}, {R:730+730A} (Rand), {Rm:652+654} (R millions),
    {pct:260} (share of the year's revenue) and {month:416} (the last month's charge to the nearest R100). Balances are shown unsigned."""
    import re
    import yaml

    nf = ROOT / "config" / "notes.yaml"
    if not nf.exists():
        return []
    pe = lg.period_end
    first = pe.replace(day=1)

    def rand(x: Decimal) -> str:
        return f"R{abs(int(x.quantize(Decimal(1)))):,}".replace(",", "\u00a0")

    def bal(codes: str) -> Decimal:
        return sum((lg.balance(c, pe) for c in codes.split("+")), Z)

    net_assets = sum((v for c, v in lg.balances(pe).items() if lg.accounts[c]["type"] in ("asset", "liability")), Z)
    revenue = Figures(lg).pnl_lines(lg.opening_date, pe)["revenue"]
    named = {
        "period_end": f"{pe.day} {pe:%B %Y}",
        "cash": rand(sum((lg.balance(str(b["ledger"]), pe) for b in lg.company["bank_accounts"]), Z)),
        "net_liabilities": rand(net_assets),
    }

    def fill(m: re.Match) -> str:
        kind, arg = m.group(1), m.group(2)
        if arg is None:
            if kind == "net_liabilities" and net_assets >= 0:
                raise ValueError("config/notes.yaml: assets now exceed liabilities - rewrite the note that uses {net_liabilities}")
            return named[kind]
        if kind == "R":
            return rand(bal(arg))
        if kind == "Rm":
            return f"R{abs(bal(arg)) / 1_000_000:.2f} million"
        if kind == "pct":  # share of the year's revenue
            from_ = sum((-lg.balance(c, pe, lg.opening_date) for c in arg.split("+")), Z)
            return f"{from_ / revenue * 100:.0f}%"
        if kind == "month":
            return rand(Decimal(round(sum((lg.balance(c, pe, first - timedelta(days=1)) for c in arg.split("+")), Z), -2)))
        raise ValueError(f"config/notes.yaml: unknown figure {m.group(0)}")

    items = (yaml.safe_load(nf.read_text()) or {}).get("notes", []) or []
    pat = re.compile(r"\{(R|Rm|pct|month|period_end|cash|net_liabilities)(?::([0-9A-Z+]+))?\}")
    return [(n["title"], pat.sub(fill, " ".join(str(n["text"]).split()))) for n in items]


def founders_note(lg: Ledger) -> dict | None:
    """config/founders_note.yaml for the current year's accounts (None for a rebuilt history year)."""
    import yaml

    f = ROOT / "config" / "founders_note.yaml"
    if not f.exists():
        return None
    n = yaml.safe_load(f.read_text()) or {}
    clean = lambda t: " ".join(str(t).split())  # noqa: E731
    return dict(date=n["date"], source=clean(n.get("source", "")), lead=clean(n.get("lead", "")),
                points=[(clean(p["title"]), clean(p["text"])) for p in n.get("points", [])],
                signed=clean(n.get("signed", "")))


def cap_table(lg: Ledger):
    """Shareholders with their shares, what they paid for them and their loan account at the
    period end (positive = the company owes them). None if config/cap_table.yaml is missing."""
    import yaml

    f = ROOT / "config" / "cap_table.yaml"
    if not f.exists():
        return None
    cfg = yaml.safe_load(f.read_text())
    issued = Decimal(cfg["shares_issued"])
    rows = []
    for h in cfg["shareholders"]:
        loan = -lg.balance(str(h["loan_account"]), lg.period_end) if h.get("loan_account") else Z
        paid = Decimal(str(h.get("paid", 0)))
        rows.append(dict(name=h["name"], shares=int(h["shares"]), pct=Decimal(h["shares"]) * 100 / issued,
                         paid=paid, loan=loan, loan_is=h.get("loan_is", ""), director=bool(h.get("director")),
                         role=h.get("role") or ("Director" if h.get("director") else "")))
    return dict(issued=int(issued), rows=rows,
                paid=sum((r["paid"] for r in rows), Z), loans=sum((r["loan"] for r in rows), Z),
                share_capital=-lg.balance("970", lg.period_end))


def review_rows(lg: Ledger):
    return sorted(lg.review, key=lambda i: (i.account != "850", i.date))


# --------------------------------------------------------------------------- outputs
def write_all(lg: Ledger, latest: bool = True) -> Path:
    fig = Figures(lg)
    fy = fy_label(lg.period_end, lg.company.get("financial_year_end_month", 2))
    out = ROOT / "reports" / fy / lg.period_end.strftime("%Y-%m")
    out.mkdir(parents=True, exist_ok=True)

    md = render_markdown(lg, fig, fy)
    (out / "management-accounts.md").write_text(md)
    (out / "management-accounts.html").write_text(render_html(lg, fig, fy))
    write_excel(lg, fig, out / "management-accounts.xlsx")
    write_csvs(lg, out)
    if latest:
        for name in ("management-accounts.md", "management-accounts.html", "management-accounts.xlsx"):
            shutil.copy2(out / name, ROOT / "reports" / name.replace("management-accounts", "latest"))
        write_review(lg)
    return out


def write_csvs(lg: Ledger, out: Path):
    with open(out / "bank-lines.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "bank", "date", "description", "amount", "fee", "balance", "account",
                    "account_name", "source", "note", "check", "statement"])
        for r_ in lg.bank_rows:
            w.writerow([r_["id"], r_["bank"], r_["date"], r_["description"], r_["amount"], r_["fee"],
                        r_["balance"], r_["account"], r_["account_name"], r_["source"], r_["note"],
                        "yes" if r_["check"] else "", r_["statement"]])
    with open(out / "trial-balance.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["account", "name", "type", "debit", "credit"])
        for code, amt in sorted(lg.balances(lg.period_end).items()):
            if amt:
                a = lg.accounts[code]
                w.writerow([code, a["name"], a["type"], amt if amt > 0 else "", -amt if amt < 0 else ""])
    with open(out / "journal.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "account", "account_name", "debit", "credit", "memo", "ref", "source"])
        for p in sorted(lg.postings, key=lambda p: (p.date, p.ref)):
            w.writerow([p.date, p.account, lg.accounts[p.account]["name"],
                        p.amount if p.amount > 0 else "", -p.amount if p.amount < 0 else "",
                        p.memo, p.ref, p.source])


def write_review(lg: Ledger):
    rv = ROOT / "review"
    rv.mkdir(exist_ok=True)
    with open(rv / "to-check.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "date", "description", "amount", "posted_to", "account_name", "why", "your_decision"])
        for i in review_rows(lg):
            w.writerow([i.ref, i.date, i.description, i.amount, i.account,
                        lg.accounts[i.account]["name"], i.note, ""])


def headline(lg: Ledger, fig: Figures):
    ytd = fig.pnl_lines(lg.opening_date, lg.period_end)
    bs = fig.bs_lines(lg.period_end)
    codes = [str(a["ledger"]) for a in lg.company["bank_accounts"]]
    cash = sum((lg.balance(c, lg.period_end) for c in codes), Z)
    last3 = fig.months[-3:] or [lg.period_end]
    start3 = month_end(last3[0].replace(day=1) - timedelta(days=1))
    cash3 = sum((lg.balance(c, start3) for c in codes), Z)
    burn = (cash3 - cash) / 3
    cols = fig.month_cols()[-3:]
    avg_cost = sum((v["cost_of_sales"] + v["opex"] - v["ex_depreciation"] for _, v in cols), Z) / max(len(cols), 1)
    avg_rev_ex = sum((v["revenue"] - v.get("rev_sponsorship", Z) for _, v in cols), Z) / max(len(cols), 1)
    return dict(revenue=ytd["revenue"], gross=ytd["gross_profit"], net=ytd["net_result"],
                cash=cash, burn=burn, equity=bs["equity"], loans=bs["shareholder_loans"],
                months=len(fig.months), avg_cost=avg_cost, avg_rev_ex=avg_rev_ex)


def render_markdown(lg: Ledger, fig: Figures, fy: str) -> str:
    c = lg.company
    h = headline(lg, fig)
    cols = fig.monthly_pnl()
    L = []
    L.append(f"# {c['company']} - management accounts")
    src = ("Built automatically from the bank statements and the journals in journals/. "
           + c.get("report", {}).get("source", "")).rstrip()
    if not src.endswith("Unaudited."):
        src += " Unaudited."
    L.append(f"**{fy}, {len(fig.months)} months from {lg.opening_date + timedelta(days=1):%d %B %Y} "
             f"to {lg.period_end:%d %B %Y}.** {src}")
    L.append("")
    fn = founders_note(lg)
    if fn:
        L.append("## A note from the founders")
        L.append(f"_{fn['date'].day} {fn['date']:%B %Y}. {fn['source']}._")
        L.append("")
        L.append(fn["lead"])
        L.append("")
        for t, x in fn["points"]:
            L.append(f"- **{t}.** {x}")
        L.append("")
        L.append(f"_{fn['signed']}_")
        L.append("")
    L.append("## Headlines")
    L.append(_md_table(["", "Rand"], [
        ["Revenue, year to date", r(h["revenue"])],
        ["Gross profit, year to date", r(h["gross"])],
        ["Net result, year to date", r(h["net"])],
        ["Cash at month end (all accounts)", r(h["cash"])],
        ["Average monthly costs, last 3 months (excl. depreciation)", r(h["avg_cost"])],
        ["Average monthly revenue, last 3 months", r(h["avg_rev_ex"])],
        ["Equity (net assets)", r(h["equity"])],
        ["Loans from shareholders", r(h["loans"])],
    ]))
    L.append("")
    L.append("## Income statement by month")
    header = ["Rand"] + [n for n, _ in cols] + [n for n, _ in lg.pnl_compare]
    rows = []
    for row in lg.layout["pnl"]:
        if "section" in row:
            rows.append([f"**{row['section']}**"] + [""] * (len(header) - 1))
            continue
        if empty_line(lg, row, cols):
            continue
        key = row.get("line") or row.get("total")
        label = f"**{row['label']}**" if row.get("strong") or "total" in row else row["label"]
        rows.append([label] + [r(v[key]) for _, v in cols] + [r(Decimal(c.get(key, 0))) for _, c in lg.pnl_compare])
    L.append(_md_table(header, rows))
    L.append("")
    L.append("Costs are shown as positive numbers; a loss is in brackets.")
    L.append("")

    # employee costs breakdown
    L.append("### Employee costs")
    emp = []
    for code in [c for c, a in lg.accounts.items() if a["line"] == "ex_employees"
                 and lg.balance(c, lg.period_end, lg.opening_date)]:
        emp.append([lg.accounts[code]["name"]] + [r(fig.account_month(code, me)) for me in fig.months]
                   + ([r(fig.account_adj(code))] if fig.has_adj else [])
                   + [r(lg.balance(code, lg.period_end, lg.opening_date))])
    L.append(_md_table(["Rand"] + [n for n, _ in cols], emp))
    L.append("")

    # notes on the figures (current year)
    items = notes(lg)
    if items:
        L.append("## Notes on the figures")
        for title, text in items:
            L.append(f"- **{title}.** {text}")
        L.append("")

    # balance sheet
    prev_me = fig.months[-2] if len(fig.months) > 1 else lg.opening_date
    bcols = [(f"{lg.period_end:%d %b %Y}", fig.bs_lines(lg.period_end)),
             (f"{prev_me:%d %b %Y}", fig.bs_lines(prev_me)),
             (f"{lg.opening_date:%d %b %Y}", fig.bs_lines(lg.opening_date))]
    L.append("## Balance sheet")
    rows = []
    for row in lg.layout["balance_sheet"]:
        if "section" in row:
            rows.append([f"**{row['section']}**"] + [""] * (len(bcols) + len(lg.bs_compare)))
            continue
        key = row.get("line") or row.get("total")
        label = f"**{row['label']}**" if row.get("strong") or "total" in row else row["label"]
        rows.append([label] + [r(v[key]) for _, v in bcols] + [r(Decimal(c.get(key, 0))) for _, c in lg.bs_compare])
    L.append(_md_table(["Rand"] + [n for n, _ in bcols] + [n for n, _ in lg.bs_compare], rows))
    L.append("")

    # cash flow
    groups, cf, opening_cash, cash_codes = fig.cashflow()
    L.append("## Cash flow by month")
    rows = []
    bal = opening_cash
    open_row, close_row = ["Cash at start of month"], ["**Cash at end of month**"]
    for me in fig.months:
        open_row.append(r(bal))
        bal = sum((lg.balance(cc, me) for cc in cash_codes), Z)
        close_row.append(f"**{r(bal)}**")
    rows.append(open_row + [r(opening_cash)])
    for g in groups:
        rows.append([g] + [r(cf[g].get(me, Z)) for me in fig.months] + [r(sum(cf[g].values(), Z))])
    rows.append(close_row + [f"**{r(bal)}**"])
    L.append(_md_table(["Rand"] + [me.strftime("%b %y") for me in fig.months] + ["YTD"], rows))
    L.append("")
    proof = [p for p in lg.bank_proof if p["statement"] is not None]
    ok = all(p["ok"] for p in proof)
    L.append(f"Bank reconciliation: the ledger cash balance agrees to the Capitec statement balance at "
             f"{'every' if ok else 'NOT every'} month end we hold a statement for ({len(proof)} month-ends checked).")
    for p in proof:
        if p.get("explained"):
            L.append(f"{p['month']:%d %b %Y}: ledger R{p['ledger']:,} vs statement R{p['statement']:,}, "
                     f"explained by {p['explained'][0]}.")
    L.append("")

    # loans
    L.append("## Shareholder and director loan accounts")
    L.append("Positive = the company owes the shareholder. " + c.get("report", {}).get("loans_note", ""))
    L.append("")
    L.append(_md_table(["", "Opening", "Pay earned", "Paid to / (received from)", "Journals", "Closing"],
                       [[x["holder"], r(x["opening"]), r(x["earned"]), r(-x["bank"]), r(x["journals"]), f"**{r(x['closing'])}**"]
                        for x in fig.loans()]))
    L.append("")

    # cap table
    ct = cap_table(lg)
    if ct:
        L.append("## Shareholders (cap table)")
        L.append(f"{ct['issued']} ordinary shares issued. Loan accounts at {lg.period_end:%d %B %Y} "
                 "(positive = the company owes the shareholder).")
        L.append("")
        L.append(_md_table(["Shareholder", "Shares", "%", "Paid for shares", "Loan account", "The loan is"],
                           [[h["name"] + (f" ({h['role']})" if h["role"] else ""), str(h["shares"]), f"{h['pct']:.0f}%",
                             r(h["paid"]), r(h["loan"]), h["loan_is"]]
                            for h in ct["rows"]] +
                           [["**Total**", f"**{ct['issued']}**", "**100%**", f"**{r(ct['paid'])}**",
                             f"**{r(ct['loans'])}**", ""]]))
        L.append("")

    # invoices
    inv = invoice_rows(lg)
    if inv:
        L.append("## Invoices and money owed to us")
        L.append("Invoices are income when issued (or for the period they bill) and are owed to us until the bank shows the payment.")
        L.append("")
        wo = any(x["written_off"] for x in inv)   # the column only when something was written off
        L.append(_md_table(["Invoice", "Customer", "Date", "Amount", "Paid"] + (["Written off"] if wo else []) + ["Still owed"],
                           [[x["number"], x["customer"], str(x["date"]), r(x["amount"]), r(x["paid"])]
                            + ([r(x["written_off"])] if wo else []) + [f"**{r(x['owed'])}**" if x["owed"] else "-"]
                            for x in inv]))
        L.append("")

    bills = bill_rows(lg)
    if bills:
        L.append("## Supplier bills")
        L.append("Each bill is a cost of the month it belongs to and is owed (trade payables) until the bank shows the payment.")
        L.append("")
        L.append(_md_table(["Supplier", "Bill", "For", "Due", "Cost line", "Amount", "Paid", "Still owed"],
                           [[x["supplier"], x["number"], x["cost_date"].strftime("%b %Y"), str(x["due"] or ""),
                             x["account"], r(x["amount"]), r(x["paid"]),
                             f"**{r(x['owed'])}**" if x["owed"] else "-"] for x in bills]))
        L.append("")

    # review
    items = review_rows(lg)
    L.append("## Needs your eye")
    if lg.warnings:
        for w in lg.warnings:
            L.append(f"- {w}")
    if items:
        L.append("")
        L.append(f"{len(items)} bank lines were posted but should be confirmed "
                 f"(full list in `review/to-check.csv`):")
        L.append("")
        L.append(_md_table(["Date", "Description", "Amount", "Posted to", "Why"],
                           [[str(i.date), i.description[:60].replace("|", "/"), r(i.amount),
                             f"{i.account} {lg.accounts[i.account]['name']}", i.note.replace("|", "/")]
                            for i in items]))
    L.append("")
    L.append(f"_Generated {date.today():%d %B %Y} from {sum(len(h.statements) for h in lg.histories.values())} "
             f"bank statements and {len(lg.bank_rows)} bank lines._")
    return "\n".join(L) + "\n"


def render_html(lg: Ledger, fig: Figures, fy: str) -> str:
    from .html_report import render
    return render(lg, fig, fy)


def write_excel(lg: Ledger, fig: Figures, path: Path, detail: bool = True):
    """The workbook. detail=False is the shareholders' version: no bank lines, review list or
    trial balance."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    bold = Font(bold=True)
    head = PatternFill("solid", fgColor="1F3B2D")
    white = Font(bold=True, color="FFFFFF")
    num = '#,##0;(#,##0);"-"'

    def header(ws, values):
        ws.append(values)
        for cell in ws[ws.max_row]:
            cell.font, cell.fill = white, head

    cols = fig.monthly_pnl()
    ws = wb.active
    ws.title = "Income statement"
    header(ws, ["Rand"] + [n for n, _ in cols] + [n for n, _ in lg.pnl_compare])
    for row in lg.layout["pnl"]:
        if "section" in row:
            ws.append([row["section"]])
            ws[ws.max_row][0].font = bold
            continue
        if empty_line(lg, row, cols):
            continue
        key = row.get("line") or row.get("total")
        ws.append([row["label"]] + [float(v[key]) for _, v in cols] + [float(c.get(key, 0)) for _, c in lg.pnl_compare])
        if "total" in row:
            for cell in ws[ws.max_row]:
                cell.font = bold

    ws = wb.create_sheet("Balance sheet")
    dates = [lg.period_end] + list(reversed(fig.months[:-1])) + [lg.opening_date]
    header(ws, ["Rand"] + [d.strftime("%d %b %Y") for d in dates] + [n for n, _ in lg.bs_compare])
    bss = [fig.bs_lines(d) for d in dates]
    for row in lg.layout["balance_sheet"]:
        if "section" in row:
            ws.append([row["section"]])
            ws[ws.max_row][0].font = bold
            continue
        key = row.get("line") or row.get("total")
        ws.append([row["label"]] + [float(b[key]) for b in bss] + [float(c.get(key, 0)) for _, c in lg.bs_compare])
        if "total" in row:
            for cell in ws[ws.max_row]:
                cell.font = bold

    ws = wb.create_sheet("Loan accounts")
    header(ws, ["Holder", "Opening", "Pay earned", "Paid to / (received from)", "Journals", "Closing"])
    for x in fig.loans():
        ws.append([x["holder"], float(x["opening"]), float(x["earned"]), float(-x["bank"]),
                   float(x["journals"]), float(x["closing"])])

    ct = cap_table(lg)
    if ct:
        ws = wb.create_sheet("Cap table")
        header(ws, ["Shareholder", "Director", "Shares", "% held", "Paid for shares",
                    f"Loan account {lg.period_end:%d %b %Y}", "The loan is"])
        for r_ in ct["rows"]:
            ws.append([r_["name"], "yes" if r_["director"] else "", r_["shares"], float(r_["pct"]) / 100,
                       float(r_["paid"]), float(r_["loan"]), r_["loan_is"]])
        ws.append(["Total", "", ct["issued"], 1.0, float(ct["paid"]), float(ct["loans"]), ""])
        for cell in ws[ws.max_row]:
            cell.font = bold

    if detail:
        ws = wb.create_sheet("Bank lines")
        header(ws, ["Date", "Bank", "Description", "Amount", "Fee", "Balance", "Account", "Account name",
                    "How", "Note", "Check?", "Line id"])
        for r_ in lg.bank_rows:
            ws.append([r_["date"], r_["bank"], r_["description"], float(r_["amount"]), float(r_["fee"]),
                       float(r_["balance"]), r_["account"], r_["account_name"], r_["source"], r_["note"],
                       "yes" if r_["check"] else "", r_["id"]])

    ws = wb.create_sheet("Invoices")
    header(ws, ["Invoice", "Customer", "Date", "Amount", "Paid", "Written off", "Still owed"])
    for x in invoice_rows(lg):
        ws.append([x["number"], x["customer"], x["date"], float(x["amount"]), float(x["paid"]),
                   float(x["written_off"]), float(x["owed"])])

    if lg.bills:
        ws = wb.create_sheet("Supplier bills")
        header(ws, ["Supplier", "Bill", "Bill date", "For", "Due", "Description", "Cost line", "Amount", "Paid", "Still owed"])
        for x in bill_rows(lg):
            ws.append([x["supplier"], x["number"], x["date"], x["cost_date"].strftime("%b %Y"), x["due"],
                       x["description"], x["account"], float(x["amount"]), float(x["paid"]), float(x["owed"])])

    if detail:
        ws = wb.create_sheet("Trial balance")
        header(ws, ["Account", "Name", "Type", "Debit", "Credit"])
        for code, amt in sorted(lg.balances(lg.period_end).items()):
            if amt:
                a = lg.accounts[code]
                ws.append([code, a["name"], a["type"], float(amt) if amt > 0 else None, float(-amt) if amt < 0 else None])

    if detail:
        ws = wb.create_sheet("To check")
        header(ws, ["Line id", "Date", "Description", "Amount", "Posted to", "Why"])
        for i in review_rows(lg):
            ws.append([i.ref, i.date, i.description, float(i.amount), f"{i.account} {lg.accounts[i.account]['name']}", i.note])

    for ws in wb.worksheets:
        ws.column_dimensions["A"].width = 46 if ws.title in ("Income statement", "Balance sheet") else 14
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                if isinstance(cell.value, float):
                    cell.number_format = num
        ws.freeze_panes = "B2"
    if "Cap table" in wb.sheetnames:
        ws = wb["Cap table"]
        for row in ws.iter_rows(min_row=2, min_col=4, max_col=4):
            for cell in row:
                cell.number_format = "0%"   # after the general number format above
        for col, w in (("A", 28), ("B", 9), ("D", 9), ("E", 16), ("F", 24), ("G", 28)):
            ws.column_dimensions[col].width = w
    if "Supplier bills" in wb.sheetnames:
        for col, w in (("A", 30), ("F", 54), ("G", 22)):
            wb["Supplier bills"].column_dimensions[col].width = w
    if detail:
        for name, w in (("C", 60), ("H", 34), ("J", 50)):
            wb["Bank lines"].column_dimensions[name].width = w
        wb["To check"].column_dimensions["C"].width = 60
        wb["To check"].column_dimensions["F"].width = 60
    if detail:
        wb["Trial balance"].column_dimensions["B"].width = 50
    wb["Loan accounts"].column_dimensions["A"].width = 26
    wb.save(path)
