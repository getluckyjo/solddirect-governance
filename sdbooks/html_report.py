"""HTML management accounts in the Sold Direct house style (navy masthead, green for
emphasis, Bricolage Grotesque display, Inclusive Sans body)."""
from __future__ import annotations

import base64
from datetime import date, timedelta
from decimal import Decimal
from html import escape
from pathlib import Path

from .ledger import month_end

ASSETS = Path(__file__).resolve().parent / "assets"
Z = Decimal(0)


def _r(x) -> str:
    if x is None:
        return ""
    v = int(Decimal(x).quantize(Decimal("1")))
    if v == 0:
        return "&ndash;"
    s = f"{abs(v):,}".replace(",", "&#8239;")
    return f"({s})" if v < 0 else s


def _rk(x) -> str:
    """Rand for a headline tile: R1 234, or (R1 234) for a negative."""
    v = int(Decimal(x).quantize(Decimal("1")))
    s = "R" + f"{abs(v):,}".replace(",", "&#8239;")
    return f"({s})" if v < 0 else s


def _cls(x) -> str:
    return " neg" if x is not None and Decimal(x) < 0 else ""


CSS = """
:root {
  /* Layout: one paper column; a forest masthead; wide tables scroll inside their own frame. */
  --paper: #f6f8f7; --surface: #eef2ef; --card: #ffffff;
  --ink: #1c2433; --muted: #5b6678; --line: rgba(11,23,43,.10); --line-strong: rgba(11,23,43,.22);
  --forest: #0b172b; --night: #070f1d; --green: #2c9940; --lime: #36b44a; --on-forest: #f4f6f9;
  --bar-rev: #2c9940; --bar-cost: #b8c2cf; --neg: #b3261e; --warn-bg: #fff6d6; --warn-line: #e3c45a;
  --display: "Bricolage Grotesque", "Helvetica Neue", Arial, sans-serif;
  --body: "Inclusive Sans", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --paper: #070f1d; --surface: #111c30; --card: #0b172b;
  --ink: #eef2f7; --muted: #a3afc0; --line: rgba(238,242,247,.10); --line-strong: rgba(238,242,247,.24);
  --forest: #0b172b; --night: #050b16; --green: #6fd27f; --lime: #36b44a; --on-forest: #f4f6f9;
  --bar-rev: #6fd27f; --bar-cost: #3c4a60; --neg: #f08a80; --warn-bg: #2a2611; --warn-line: #8a7630;
  color-scheme: dark; } }
:root[data-theme="dark"] {
  --paper: #070f1d; --surface: #111c30; --card: #0b172b;
  --ink: #eef2f7; --muted: #a3afc0; --line: rgba(238,242,247,.10); --line-strong: rgba(238,242,247,.24);
  --forest: #0b172b; --night: #050b16; --green: #6fd27f; --lime: #36b44a; --on-forest: #f4f6f9;
  --bar-rev: #6fd27f; --bar-cost: #3c4a60; --neg: #f08a80; --warn-bg: #2a2611; --warn-line: #8a7630;
  color-scheme: dark; }
body { background: var(--paper); color: var(--ink); font-family: var(--body); font-size: 15px; line-height: 1.55; }
.band { background: var(--forest); color: var(--on-forest);
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
.wrap { max-width: 1120px; margin: 0 auto; }
.page { padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); padding-block: 8px 64px; }
.mast { padding-block: 36px 32px; display: grid; gap: 10px; }
.eyebrow { font-size: 12px; letter-spacing: .12em; text-transform: uppercase; opacity: .8; }
h1 { font-family: var(--display); font-weight: 800; font-size: clamp(32px, 5.4vw, 54px);
  line-height: .95; margin: 0; letter-spacing: .01em; text-wrap: balance; }
h1 em { font-style: normal; color: var(--lime); }
.mast p { margin: 0; max-width: 68ch; opacity: .9; }
h2 { font-family: var(--display); font-weight: 700; font-size: 26px; line-height: 1;
  margin: 48px 0 6px; letter-spacing: .01em; text-wrap: balance; }
h3 { font-size: 15px; margin: 28px 0 8px; }
.lede { color: var(--muted); margin: 0 0 16px; max-width: 72ch; }
.founders { background: var(--card); border: 1px solid var(--line); border-left: 4px solid var(--lime); border-radius: 12px;
  padding: 22px 24px; margin: 0 0 28px; }
.founders h2 { margin-top: 0; }
.founders .when { color: var(--muted); font-size: 13px; margin: -6px 0 12px; }
.founders .lead { font-size: 17px; line-height: 1.5; margin: 0 0 16px; max-width: 72ch; }
.founders .sign { margin: 16px 0 0; font-weight: 700; }
@media (max-width: 520px) { .founders { padding: 18px 16px; } }
.kpis { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1px; background: var(--line);
  border: 1px solid var(--line); border-radius: 14px; overflow: hidden; margin-top: 28px; }
.kpi { background: var(--card); padding: 16px 18px; display: grid; gap: 4px; min-width: 0; }
.kpi .k { font-size: 12px; color: var(--muted); letter-spacing: .04em; }
.kpi .v { font-family: var(--display); font-weight: 800; font-size: clamp(22px, 1.6vw + 8px, 30px); overflow-wrap: anywhere; line-height: 1; font-variant-numeric: tabular-nums; }
.kpi .s { font-size: 12px; color: var(--muted); }
.neg { color: var(--neg); }
.frame { overflow-x: auto; border: 1px solid var(--line); border-radius: 12px; background: var(--card); }
table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; font-size: 13.5px; }
th, td { padding: 7px 10px; text-align: right; white-space: nowrap; border-bottom: 1px solid var(--line); }
th:first-child, td:first-child { text-align: left; position: sticky; left: 0; background: var(--card); white-space: normal; min-width: 210px; }
thead th { font-size: 11.5px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); font-weight: 600; background: var(--surface); }
thead th:first-child { background: var(--surface); }
tr.sec td { font-weight: 700; padding-top: 16px; border-bottom: none; color: var(--green); font-size: 12px; text-transform: uppercase; letter-spacing: .08em; }
tr.tot td { font-weight: 700; border-top: 1px solid var(--line-strong); }
tr.strong td { font-weight: 800; background: var(--surface); }
tr.strong td:first-child { background: var(--surface); }
td.ytd, th.ytd { background: color-mix(in srgb, var(--lime) 14%, transparent); }
td.adj, th.adj { background: var(--surface); font-style: italic; }
.years { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 6px; }
.years a { color: var(--on-forest); text-decoration: none; font-size: 13px; padding: 5px 12px; border-radius: 999px;
  border: 1px solid rgba(247,248,244,.35); }
.years a[aria-current="page"] { background: var(--lime); border-color: var(--lime); color: var(--forest); font-weight: 700; }
.years a:hover:not([aria-current]) { border-color: var(--lime); }
.years a:focus-visible { outline: 3px solid var(--lime); outline-offset: 2px; }
td.cmp, th.cmp { color: var(--muted); }
.note { font-size: 13px; color: var(--muted); margin: 8px 0 0; }
.chart { border: 1px solid var(--line); border-radius: 12px; background: var(--card); padding: 14px 14px 6px; }
.chart svg { display: block; width: 100%; height: auto; max-width: 100%; }
.legend { display: flex; gap: 18px; flex-wrap: wrap; font-size: 12px; color: var(--muted); margin: 0 0 6px; }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; }
.flags { display: grid; gap: 10px; }
.flag { background: var(--warn-bg); border: 1px solid var(--warn-line); border-radius: 10px; padding: 10px 14px; font-size: 14px; }
.pill { display: inline-block; font-size: 11px; padding: 1px 8px; border-radius: 999px; background: var(--surface); color: var(--muted); }
.notes { display: grid; grid-template-columns: minmax(150px, 220px) 1fr; gap: 10px 20px; margin: 0; max-width: 980px; }
.notes dt { font-weight: 700; }
.notes dd { margin: 0; color: var(--ink); }
@media (max-width: 640px) { .notes { grid-template-columns: 1fr; gap: 2px; } .notes dd { margin-bottom: 10px; } }
.basis { display: grid; gap: 6px; padding-left: 18px; margin: 0; max-width: 78ch; }
.ok { color: var(--green); font-weight: 600; }
footer { color: var(--muted); font-size: 12px; margin-top: 48px; border-top: 1px solid var(--line); padding-top: 14px; }
@media (max-width: 720px) { .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 520px) { th:first-child, td:first-child { min-width: 150px; } .kpi { padding: 14px; } .kpi .v { font-size: 22px; } }
"""


def _font_face() -> str:
    out = []
    for fam, fn, w in (("Bricolage Grotesque", "BricolageGrotesque-normal.woff2", "400 800"),
                       ("Inclusive Sans", "InclusiveSans-normal.woff2", "400")):
        f = ASSETS / fn
        if f.exists():
            b64 = base64.b64encode(f.read_bytes()).decode()
            out.append(f'@font-face {{ font-family: "{fam}"; font-weight: {w}; font-display: swap; '
                       f'src: url(data:font/woff2;base64,{b64}) format("woff2"); }}')
    return "".join(out)


def _col_cls(name: str) -> str:
    from .reports import ADJ_LABEL
    return "ytd" if name == "YTD" else "adj" if name == ADJ_LABEL else ""


def _pnl_table(lg, fig, cols) -> str:
    head = "".join(f'<th class="{_col_cls(n)}">{escape(n)}</th>' for n, _ in cols)
    head += "".join(f'<th class="cmp">{escape(n)}</th>' for n, _ in lg.pnl_compare)
    out = [f'<div class="frame"><table><thead><tr><th>Figures in Rand</th>{head}</tr></thead><tbody>']
    for row in lg.layout["pnl"]:
        if "section" in row:
            out.append(f'<tr class="sec"><td colspan="{len(cols) + len(lg.pnl_compare) + 1}">{escape(row["section"])}</td></tr>')
            continue
        from .reports import empty_line
        if empty_line(lg, row, cols):
            continue
        key = row.get("line") or row.get("total")
        cls = "strong" if row.get("strong") else ("tot" if "total" in row else "")
        cells = "".join(f'<td class="{_col_cls(n)}{_cls(v[key]) if "total" in row else ""}">{_r(v[key])}</td>' for n, v in cols)
        for _, c in lg.pnl_compare:
            cmp_v = Decimal(c.get(key, 0))
            cells += f'<td class="cmp{_cls(cmp_v) if "total" in row else ""}">{_r(cmp_v)}</td>'
        out.append(f'<tr class="{cls}"><td>{escape(row["label"])}</td>{cells}</tr>')
    out.append("</tbody></table></div>")
    return "".join(out)


def _bs_table(lg, fig, dates) -> str:
    bss = [fig.bs_lines(d) for d in dates]
    head = "".join(f"<th>{d:%d %b %Y}</th>" for d in dates)
    head += "".join(f'<th class="cmp">{escape(n)}</th>' for n, _ in lg.bs_compare)
    out = [f'<div class="frame"><table><thead><tr><th>Figures in Rand</th>{head}</tr></thead><tbody>']
    for row in lg.layout["balance_sheet"]:
        if "section" in row:
            out.append(f'<tr class="sec"><td colspan="{len(dates) + len(lg.bs_compare) + 1}">{escape(row["section"])}</td></tr>')
            continue
        key = row.get("line") or row.get("total")
        if key == "loans_to_shareholders" and not any(b[key] for b in bss) and not any(c.get(key) for _, c in lg.bs_compare):
            continue  # shown only when a loan account is in debit
        cls = "strong" if row.get("strong") else ("tot" if "total" in row else "")
        cells = "".join(f'<td class="{_cls(b[key])}">{_r(b[key])}</td>' for b in bss)
        cells += "".join(f'<td class="cmp">{_r(c.get(key, 0))}</td>' for _, c in lg.bs_compare)
        out.append(f'<tr class="{cls}"><td>{escape(row["label"])}</td>{cells}</tr>')
    out.append("</tbody></table></div>")
    return "".join(out)


def _chart(fig, cols) -> str:
    from .reports import ADJ_LABEL
    months = [c for c in cols if c[0] not in ("YTD", ADJ_LABEL)]
    if not months:
        return ""
    rev = [v["revenue"] for _, v in months]
    cost = [v["cost_of_sales"] + v["opex"] for _, v in months]
    top = max(max(rev), max(cost), Decimal(1))
    step = Decimal(100000)
    top = ((top / step).to_integral_value(rounding="ROUND_CEILING")) * step
    W, H, L, B, T = 760, 260, 58, 30, 12
    pw, ph = W - L - 10, H - B - T
    n = len(months)
    gw = pw / n
    bw = min(22, gw * 0.32)
    y = lambda v: T + ph - float(v / top) * ph
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Revenue and costs by month">']
    ticks = 4
    for i in range(ticks + 1):
        val = top * i / ticks
        yy = y(val)
        parts.append(f'<line x1="{L}" x2="{W - 10}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="var(--line)" stroke-width="1"/>')
        parts.append(f'<text x="{L - 8}" y="{yy + 4:.1f}" text-anchor="end" font-size="11" fill="var(--muted)">'
                     f'{int(val / 1000):,}k</text>')
    for i, ((name, _), rv, cv) in enumerate(zip(months, rev, cost)):
        cx = L + gw * i + gw / 2
        parts.append(f'<rect x="{cx - bw - 1:.1f}" y="{y(rv):.1f}" width="{bw:.1f}" height="{y(0) - y(rv):.1f}" rx="2" fill="var(--bar-rev)"><title>{name} revenue R{int(rv):,}</title></rect>')
        parts.append(f'<rect x="{cx + 1:.1f}" y="{y(cv):.1f}" width="{bw:.1f}" height="{y(0) - y(cv):.1f}" rx="2" fill="var(--bar-cost)"><title>{name} costs R{int(cv):,}</title></rect>')
        parts.append(f'<text x="{cx:.1f}" y="{H - 10}" text-anchor="middle" font-size="11" fill="var(--muted)">{escape(name)}</text>')
    parts.append("</svg>")
    return ('<div class="chart"><div class="legend"><span><i style="background:var(--bar-rev)"></i>Revenue</span>'
            '<span><i style="background:var(--bar-cost)"></i>Costs (cost of sales + operating expenses)</span></div>'
            + "".join(parts) + "</div>")




CURRENT = ' aria-current="page"'


def _pill(text: str) -> str:
    return f' <span class="pill">{escape(text)}</span>' if text else ""


def render_parts(lg, fig, fy, nav: list[tuple[str, str, bool]] | None = None, download: str | None = None,
                 shareholder: bool = False) -> tuple[str, str]:
    """(head, body) of the page. nav = [(label, href, current)] links between the years.
    shareholder=True leaves out bank-line detail (the lines-to-check table)."""
    from .reports import bill_rows, cap_table, headline, invoice_rows, review_rows

    c = lg.company
    h = headline(lg, fig)
    cols = fig.monthly_pnl()
    months = fig.months
    last3 = fig.month_cols()[-3:]
    avg_cost = sum((v["cost_of_sales"] + v["opex"] - v["ex_depreciation"] for _, v in last3), Z) / max(len(last3), 1)
    avg_rev_ex = sum((v["revenue"] - v.get("rev_sponsorship", Z) for _, v in last3), Z) / max(len(last3), 1)
    period = f"{lg.opening_date + timedelta(days=1):%d %B %Y} to {lg.period_end:%d %B %Y}"
    cmp_name, cmp_vals = (lg.pnl_compare or [("", {})])[0]
    ytd_word = "year to date"

    kpis = [
        (f"Revenue, {ytd_word}", h["revenue"], f"{cmp_name}: R" + f"{int(cmp_vals.get('revenue', 0)):,}".replace(",", " ")),
        (f"Net loss, {ytd_word}", h["net"], f"{len(months)} months"),
        (f"Cash at {lg.period_end:%d %b}", h["cash"], "bank and Paysoft accounts"),
        ("Monthly costs, last 3 months", avg_cost, "average, excl. depreciation"),
        ("Revenue", avg_rev_ex, "monthly average, last 3 months"),
        ("Owed to shareholders", h["loans"], "loan accounts"),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><span class="k">{escape(k)}</span><span class="v{_cls(v)}">{_rk(v)}</span><span class="s">{escape(s)}</span></div>'
        for k, v, s in kpis)

    # employee costs
    emp_rows = []
    emp_codes = [c for c, a in lg.accounts.items() if a["line"] == "ex_employees"
                 and (lg.balance(c, lg.period_end, lg.opening_date) or fig.account_adj(c))]
    for code in emp_codes:
        vals = [fig.account_month(code, me) for me in months]
        adj = f'<td class="adj">{_r(fig.account_adj(code))}</td>' if fig.has_adj else ""
        ytd = lg.balance(code, lg.period_end, lg.opening_date)
        emp_rows.append(f'<tr><td>{escape(lg.accounts[code]["name"])}</td>' + "".join(f"<td>{_r(v)}</td>" for v in vals)
                        + adj + f'<td class="ytd">{_r(ytd)}</td></tr>')
    from .reports import ADJ_LABEL
    emp = (f'<div class="frame"><table><thead><tr><th>Figures in Rand</th>' + "".join(f"<th>{m:%b %y}</th>" for m in months)
           + (f'<th class="adj">{ADJ_LABEL}</th>' if fig.has_adj else "")
           + f'<th class="ytd">YTD</th></tr></thead><tbody>' + "".join(emp_rows) + "</tbody></table></div>")
    emp_note = escape(c.get("report", {}).get("employees_note", "Staff and contractors are booked when paid."))

    # balance sheet
    prev = months[-2] if len(months) > 1 else lg.opening_date
    bs = _bs_table(lg, fig, [lg.period_end, prev, lg.opening_date])

    # cash flow
    groups, cf, opening_cash, cash_codes = fig.cashflow()
    cf_rows, bal = [], opening_cash
    opens, closes = [], []
    for me in months:
        opens.append(bal)
        bal = sum((lg.balance(cc, me) for cc in cash_codes), Z)
        closes.append(bal)
    cf_rows.append("<tr><td>Cash at start of month</td>" + "".join(f"<td>{_r(v)}</td>" for v in opens) + f'<td class="ytd">{_r(opening_cash)}</td></tr>')
    for g in groups:
        cf_rows.append(f"<tr><td>{escape(g)}</td>" + "".join(f'<td class="{_cls(cf[g].get(me, Z))}">{_r(cf[g].get(me, Z))}</td>' for me in months)
                       + f'<td class="ytd{_cls(sum(cf[g].values(), Z))}">{_r(sum(cf[g].values(), Z))}</td></tr>')
    cf_rows.append('<tr class="strong"><td>Cash at end of month</td>' + "".join(f"<td>{_r(v)}</td>" for v in closes) + f'<td class="ytd">{_r(bal)}</td></tr>')
    cfh = (f'<div class="frame"><table><thead><tr><th>Figures in Rand</th>' + "".join(f"<th>{m:%b %y}</th>" for m in months)
           + f'<th class="ytd">YTD</th></tr></thead><tbody>' + "".join(cf_rows) + "</tbody></table></div>")
    proof = [p for p in lg.bank_proof if p["statement"] is not None]
    proof_ok = all(p["ok"] for p in proof)
    explained = "".join(f' At {p["month"]:%d %b %Y} the ledger is R{abs(int(p["explained"][1])):,} below the statement: {escape(p["explained"][0])}.'.replace(",", "&#8239;")
                        for p in proof if p.get("explained"))
    if not proof_ok:
        proof_txt = '<p class="note neg">Ledger cash does not agree to the bank at every month-end; see the flags below.</p>'
    else:
        proof_txt = (f'<p class="note"><span class="ok">Reconciled.</span> Ledger cash agrees to the Capitec statement balance at all '
                     f'{len(proof)} month-ends.{explained}</p>')
    cf_note = ""

    # loans
    loan_rows = "".join(
        f'<tr><td>{escape(x["holder"])}</td><td>{_r(x["opening"])}</td><td>{_r(x["earned"])}</td><td>{_r(-x["bank"])}</td>'
        f'<td>{_r(x["journals"])}</td><td class="ytd{_cls(x["closing"])}"><b>{_r(x["closing"])}</b></td></tr>'
        for x in fig.loans())
    loans = (f'<div class="frame"><table><thead><tr><th>Figures in Rand</th><th>{lg.opening_date:%d %b %Y}</th><th>Pay earned</th>'
             f'<th>Paid out (received)</th><th>Journals</th><th class="ytd">{lg.period_end:%d %b %Y}</th></tr></thead><tbody>'
             + loan_rows + "</tbody></table></div>")

    # cap table
    cap_html = ""
    ct = cap_table(lg)
    if ct:
        rows_ = "".join(
            f'<tr><td>{escape(h["name"])}{_pill(h["role"])}</td>'
            f'<td>{h["shares"]}</td><td>{h["pct"]:.0f}%</td><td>{_r(h["paid"])}</td>'
            f'<td class="{_cls(h["loan"])}">{_r(h["loan"])}</td><td style="text-align:left">{escape(h["loan_is"])}</td></tr>'
            for h in ct["rows"])
        rows_ += (f'<tr class="tot"><td>Total</td><td>{ct["issued"]}</td><td>100%</td><td>{_r(ct["paid"])}</td>'
                  f'<td>{_r(ct["loans"])}</td><td></td></tr>')
        cap_html = (f'<h2>Shareholders</h2><p class="lede">{ct["issued"]} ordinary shares in issue. Share capital of '
                    f'{_rk(ct["share_capital"])} was paid by Michelle Hewitt and Domino Capital; the founders\' shares were issued '
                    f'at formation. Loan accounts at {lg.period_end:%d %b %Y} are what the company owes each shareholder: for the founders this is salary earned but not yet paid, not money put in.</p>'
                    '<div class="frame"><table><thead><tr><th>Shareholder</th><th>Shares</th><th>Held</th><th>Paid for shares</th>'
                    f'<th>Loan account</th><th style="text-align:left">The loan is</th></tr></thead><tbody>{rows_}</tbody></table></div>'
                    )

    # year-end adjustments
    adj_html = ""
    if fig.has_adj:
        from .reports import ADJ
        entries: dict = {}
        for p_ in lg.postings:
            if p_.source == ADJ:
                entries.setdefault((p_.date, p_.ref, p_.memo), []).append(p_)
        rows = []
        for (d, ref, memo), ps in sorted(entries.items()):
            lines = "; ".join(f'{escape(lg.accounts[x.account]["name"])} {"Dr" if x.amount > 0 else "Cr"} {_r(abs(x.amount))}' for x in ps)
            rows.append(f'<tr><td style="white-space:normal;min-width:260px">{escape(memo)}</td><td>{d:%d %b %Y}</td>'
                        f'<td style="text-align:left;white-space:normal;min-width:280px">{lines}</td></tr>')
        adj_html = ('<h3>Year-end adjustments from the draft AFS</h3><div class="frame"><table><thead><tr><th>Adjustment</th><th>Date</th>'
                    '<th style="text-align:left">Entry</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")

    # flags
    items = review_rows(lg)
    flag_html = "".join(f'<div class="flag">{escape(w)}</div>' for w in lg.warnings)
    rv_rows = "".join(
        f'<tr><td>{escape(i.description[:70])}</td><td>{i.date:%d %b}</td><td class="{_cls(i.amount)}">{_r(i.amount)}</td>'
        f'<td style="text-align:left">{escape(lg.accounts[i.account]["name"])}</td><td style="text-align:left;white-space:normal;min-width:260px">{escape(i.note)}</td></tr>'
        for i in items)
    review = ('<div class="frame"><table><thead><tr><th>Bank line</th><th>Date</th><th>Rand</th><th style="text-align:left">Posted to</th>'
              '<th style="text-align:left">Why it needs a look</th></tr></thead><tbody>' + rv_rows + "</tbody></table></div>") if items and not shareholder else ""

    inv = invoice_rows(lg)
    wo = any(x["written_off"] for x in inv)   # the column only when something was written off
    inv_rows = "".join(
        f'<tr><td>{escape(x["number"])}</td><td style="text-align:left">{escape(x["customer"])}</td>'
        f'<td>{x["date"]:%d %b %Y}</td><td>{_r(x["amount"])}</td><td>{_r(x["paid"])}</td>'
        + (f'<td>{_r(x["written_off"])}</td>' if wo else "")
        + f'<td class="ytd"><b>{_r(x["owed"])}</b></td></tr>'
        for x in inv)
    invoices_html = ('<h2>Invoices</h2><p class="lede">Income when the invoice is issued (or for the period it bills); '
                     'owed to us until the bank shows the payment.</p><div class="frame"><table><thead><tr><th>Invoice</th>'
                     '<th style="text-align:left">Customer</th><th>Date</th><th>Amount</th><th>Paid</th>' + ('<th>Written off</th>' if wo else '') +
                     '<th class="ytd">Still owed</th></tr></thead><tbody>' + inv_rows + "</tbody></table></div>"
                     ) if inv_rows else ""
    bill_tr = "".join(
        f'<tr><td style="text-align:left">{escape(x["supplier"])}</td><td>{escape(x["number"])}</td>'
        f'<td style="text-align:left;white-space:normal;min-width:220px">{escape(x["description"])}</td>'
        f'<td>{x["cost_date"]:%b %Y}</td><td>{x["due"]:%d %b}</td><td>{_r(x["amount"])}</td><td>{_r(x["paid"])}</td>'
        f'<td class="ytd"><b>{_r(x["owed"])}</b></td></tr>'
        for x in bill_rows(lg))
    bills_html = ('<h2>Supplier bills</h2><p class="lede">A cost of the month each bill belongs to; owed (trade payables) '
                  'until the bank shows the payment.</p><div class="frame"><table><thead><tr><th style="text-align:left">Supplier</th>'
                  '<th>Bill</th><th style="text-align:left">For</th><th>Month</th><th>Due</th><th>Amount</th><th>Paid</th>'
                  '<th class="ytd">Still owed</th></tr></thead><tbody>' + bill_tr + "</tbody></table></div>"
                  ) if bill_tr else ""
    n_stmts = sum(len(x.statements) for x in lg.histories.values())
    rep = c.get("report", {})
    source = (f"Built from {n_stmts} bank statements ({len(lg.bank_rows):,} bank lines) and the journals in journals/. "
              + rep.get("source", ""))
    title = f"Management accounts <em>to {lg.period_end:%d %b %Y}</em>"
    pnl_lede = rep.get("pnl_lede", "By month, with the year to date. Costs are positive; losses are in brackets.")
    nav_html = ""
    if nav:
        nav_html = '<nav class="years" aria-label="Financial year">' + "".join(
            f'<a href="{escape(href)}"{CURRENT if cur else ""}>{escape(label)}</a>' for label, href, cur in nav)
        if download:
            nav_html += f'<a href="{escape(download)}" download>Excel workbook</a>'
        nav_html += "</nav>"
    basis = "".join(f"<li>{b}</li>" for b in rep.get("basis", []))
    from .reports import founders_note, notes
    fn = founders_note(lg)
    founders_html = ('<section class="founders"><h2>A note from the founders</h2>'
                     f'<p class="when">{fn["date"].day} {fn["date"]:%B %Y} &middot; {escape(fn["source"])}</p>'
                     f'<p class="lead">{escape(fn["lead"])}</p><dl class="notes">'
                     + "".join(f"<dt>{escape(t)}</dt><dd>{escape(x)}</dd>" for t, x in fn["points"])
                     + f'</dl><p class="sign">{escape(fn["signed"])}</p></section>') if fn else ""
    items = notes(lg)
    notes_html = ('<h2>Notes on the figures</h2><dl class="notes">' + "".join(
        f'<dt>{escape(t)}</dt><dd>{escape(x)}</dd>' for t, x in items) + "</dl>") if items else ""

    head = f"""<title>Sold Direct Management Accounts</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>{_font_face()}{CSS}</style>"""
    body = f"""<header class="band"><div class="wrap mast">
  <span class="eyebrow">{escape(c['company'])} &middot; {fy} &middot; unaudited</span>
  <h1>{title}</h1>
  <p>{len(months)} months, {period}. {source}</p>
  {nav_html}
</div></header>
<main class="page"><div class="wrap">
  {founders_html}
  <div class="kpis">{kpi_html}</div>

  <h2>Income statement</h2>
  <p class="lede">{pnl_lede}</p>
  {_chart(fig, cols)}
  <div style="height:14px"></div>
  {_pnl_table(lg, fig, cols)}
  {adj_html}

  <h3>Employee costs</h3>
  {emp}
  <p class="note">{emp_note}</p>

  {notes_html}

  <h2>Balance sheet</h2>
  {bs}

  <h2>Cash flow</h2>
  {cfh}
  {proof_txt}
  {cf_note}

  <h2>Loan accounts</h2>
  <p class="lede">Positive means the company owes the shareholder; brackets mean the shareholder owes the company.</p>
  {loans}

  {cap_html}

  {invoices_html}
  {bills_html}

  <h2>Needs your eye</h2>
  <div class="flags">{flag_html}</div>
  <div style="height:12px"></div>
  {review}

  <h2>How these numbers are made</h2>
  <ul class="basis">{basis}</ul>
  <footer>Generated {date.today():%d %B %Y} by the Sold Direct books. Unaudited management information for the directors and shareholders.</footer>
</div></main>
"""
    return head, body


def render(lg, fig, fy) -> str:
    """The page as an Artifact body (no html/body tags)."""
    head, body = render_parts(lg, fig, fy)
    return head + "\n" + body


def document(lg, fig, fy, nav=None, download=None) -> str:
    """A complete HTML document for the hosted site (the shareholders' view: no bank lines)."""
    head, body = render_parts(lg, fig, fy, nav=nav, download=download, shareholder=True)
    head = head.replace("<title>Sold Direct Management Accounts</title>",
                        f"<title>Sold Direct Management Accounts {fy}</title>")
    return ('<!doctype html>\n<html lang="en-ZA">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            '<meta name="robots" content="noindex, nofollow">\n'
            + head.replace("<style>", "<style>body{margin:0}", 1) + "\n</head>\n<body>\n" + body + "</body>\n</html>\n")
