"""Checks that must hold every month. Run: python3 -m pytest -q"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
import yaml

from sdbooks import ROOT, ai, ledger, secretary
from sdbooks.parsers import BankLine
from sdbooks.rules import Classifier


@pytest.fixture(scope="module")
def lg():
    return ledger.build()


# ------------------------------------------------------------------ the books
def test_every_statement_proves_its_own_running_balance():
    from sdbooks.parsers import parse
    for folder in (ROOT / "statements").iterdir():
        for f in folder.glob("*.pdf"):
            st = parse(f)
            assert st.lines, f"{f.name} has no lines"
            assert st.verify() == [], f"{f.name} does not reconcile"


def test_books_open_at_nil_on_incorporation(lg):
    """Sold Direct was incorporated on 3 August 2026: nothing before it."""
    assert lg.opening_date == date(2026, 8, 2)
    assert all(v == 0 for v in lg.balances(lg.opening_date).values())


def test_trial_balance_balances_every_month(lg):
    for me in lg.months():
        assert sum(lg.balances(me).values()) == 0


def test_ledger_cash_equals_bank_statement_at_every_month_end(lg):
    proven = [p for p in lg.bank_proof if p["statement"] is not None]
    assert all(p["ok"] for p in proven), [p for p in proven if not p["ok"]]


def test_no_bank_line_is_posted_twice(lg):
    ids = [r["id"] for r in lg.bank_rows]
    assert len(ids) == len(set(ids))


def test_balance_sheet_balances(lg):
    from sdbooks.reports import Figures
    fig = Figures(lg)
    for d in [lg.opening_date, *lg.months()]:
        bs = fig.bs_lines(d)
        assert abs(bs["total_assets"] - bs["total_equity_liabilities"]) < Decimal("0.01"), d


def test_costs_johannes_paid_before_the_bank_account_are_his_loan(lg):
    """The receipts in journals/fy2027.yaml: R25 973.75 from June to October 2026, plus R5 000 of PJ's bill.
    Dean paid the other R5 000 of PJ's bill."""
    assert -lg.balance("651", date(2026, 10, 31)) == Decimal("25973.75") + Decimal("5000")
    assert -lg.balance("652", date(2026, 10, 31)) == Decimal("5000")
    # November (R5 373.41); December to the 16th (R3 970.11) posts when December is reported
    if lg.period_end >= date(2026, 11, 30):
        assert -lg.balance("651", date(2026, 11, 30)) == Decimal("36347.16")
    assert lg.balance("430", date(2026, 10, 31), lg.opening_date) == Decimal("9719.16")   # June and July: start-up


def test_supplier_bills_are_costs_of_their_month_and_owed_until_paid(lg):
    from sdbooks.reports import bill_rows
    bills = {b["number"]: b for b in lg.bills}
    assert {"1438", "051026_01", "281026"} <= set(bills)
    for b in bills.values():
        posted = [p for p in lg.postings if p.ref == f"bill:{b['number']}" and p.account == b["account"]]
        assert len(posted) == 1 and posted[0].date == b["cost_date"] and posted[0].amount == b["amount"]
    owed = sum((x["owed"] for x in bill_rows(lg)), Decimal(0))
    assert owed == -lg.balance("800", lg.period_end)
    pj = next(x for x in bill_rows(lg) if x["number"] == "051026_01")   # R10 000 after discount, paid by the founders
    assert (pj["paid"], pj["owed"]) == (Decimal("10000"), Decimal("0"))


def test_cap_table_ties_to_the_books_and_the_register(lg):
    from sdbooks.reports import cap_table
    ct = cap_table(lg)
    assert sum(h["shares"] for h in ct["rows"]) == ct["issued"] == 100_000
    assert sum(h["pct"] for h in ct["rows"]) == 100
    assert ct["paid"] == ct["share_capital"]
    sec = secretary.registers()["securities"]
    assert ct["issued"] == sec["issued"] <= sec["authorised"]
    active = {c["holder"]: c["shares"] for c in sec["certificates"] if c["status"] == "active"}
    assert {h["name"]: h["shares"] for h in ct["rows"]} == active


@pytest.mark.parametrize("desc, amount, expected", [
    ("Payment Received: PAYSOFT PTY LTD Subscription", 500000, "970"),
    ("Mortgagemarket Commission Ref 1234", 8500, "210"),
    ("Lava Lamp Lab Invoice 12", -45000, "415"),
    ("Property24 Listing Fees", -3000, "300"),
    ("Lightstone Property Report", -250, "310"),
    ("Twilio Inc (Card 1234)", -900, "320"),
    ("PPRA Fidelity Fund Certificate", -14793, "411"),
    ("Google*ads123 (Card 1234)", -2000, "400"),
])
def test_rules(desc, amount, expected, lg):
    clf = Classifier(lg.accounts)
    ln = BankLine(date=lg.period_end, description=desc, amount=Decimal(str(amount)),
                  fee=Decimal(0), balance=Decimal(0))
    assert clf.classify("x", ln).account == expected


def test_claude_classification_is_stored_and_used(lg, monkeypatch, tmp_path):
    """Unmatched lines are asked once, stored in review/claude.yaml and reused on rebuild."""
    store = tmp_path / "claude.yaml"
    monkeypatch.setattr(ai, "STORE", store)
    monkeypatch.setattr(ai, "available", lambda: True)
    pending = [r for r in lg.bank_rows if r["source"] == "suspense"]
    if not pending:
        pytest.skip("no unmatched bank lines yet")
    calls = []

    class FakeMessages:
        def create(self, **kw):
            calls.append(kw)
            ids = [l["id"] for l in json.loads(kw["messages"][0]["content"].split("Classify these bank lines (amount < 0 is money out):\n")[1])]
            body = {"classifications": [{"id": i, "account": "429", "confidence": 0.6, "reason": "test"} for i in ids]}
            return SimpleNamespace(stop_reason="end_turn", model=kw["model"],
                                   content=[SimpleNamespace(type="text", text=json.dumps(body))])

    monkeypatch.setattr(ai, "_client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages())))
    assert ai.classify(lg) == len(pending)
    assert "Sold Direct" in calls[0]["system"]
    assert set(yaml.safe_load(store.read_text())) == {r["id"] for r in pending}
    assert ai.classify(lg) == 0


def test_invoice_numbers_run_from_sd_0001():
    from sdbooks import invoicing
    assert invoicing.next_number() == "SD-0001"


def test_invoice_lines_add_up():
    from sdbooks.invoicing import _lines
    spec = {"lines": [{"description": "a", "amount": 7552}, {"description": "b", "amount": -855.20},
                      {"description": "c", "quantity": 64, "unit_price": 150}]}
    assert sum(l["amount"] for l in _lines(spec)) == Decimal("16296.80")


def test_notes_have_no_unfilled_placeholders(lg):
    from sdbooks.reports import notes
    text = " ".join(x for _, x in notes(lg))
    assert "{" not in text and "}" not in text
    assert any(t == "Going concern" for t, _ in notes(lg))


# ------------------------------------------------------------------ the company secretary
def test_sa_public_holidays_and_business_days():
    h = secretary.public_holidays(2027)
    assert date(2027, 3, 26) in h and date(2027, 3, 29) in h        # Good Friday, Family Day 2027
    assert date(2027, 3, 22) in h                                    # Human Rights Day on a Sunday -> Monday
    assert secretary.add_business_days(date(2026, 12, 24), 1) == date(2026, 12, 28)   # skips 25, 26 (Sat), weekend
    assert secretary.add_business_days(date(2027, 3, 25), 1) == date(2027, 3, 30)    # over Easter 2027


def test_business_days_skip_christmas_and_day_of_goodwill():
    assert not secretary.is_business_day(date(2026, 12, 25))
    assert not secretary.is_business_day(date(2026, 12, 16))
    assert secretary.is_business_day(date(2026, 12, 17))


def test_calendar_loads_and_every_obligation_cites_its_law():
    items = secretary.load()
    assert items
    for it in items:
        assert it.law and it.owner and it.title, it.id
        assert it.due or it.trigger or it.status == "not_yet_applicable", it.id
        if it.recur and it.due:
            assert it.next_after(it.due) > it.due, it.id


def test_registers_are_consistent_apart_from_unsigned_resolutions():
    probs = secretary.register_checks(secretary.registers())
    assert all("drafted but not yet signed" in p or "Beneficial ownership" in p for p in probs), probs


def test_register_check_catches_more_shares_than_authorised():
    regs = {"securities": {"authorised": 1000, "issued": 1500,
                           "certificates": [{"holder": "A", "shares": 1500, "status": "active"}]}}
    assert any("only 1,000 authorised" in p for p in secretary.register_checks(regs))


def test_marking_an_annual_obligation_done_rolls_it_a_year(tmp_path, monkeypatch):
    cal = tmp_path / "calendar.yaml"
    cal.write_text(yaml.safe_dump({"obligations": [
        {"id": "afs", "title": "Annual financial statements", "area": "Companies Act", "law": "s30(1)",
         "owner": "Dean", "due": date(2027, 8, 31), "recur": {"every": "year"}},
        {"id": "once", "title": "Sign resolutions", "area": "Companies Act", "law": "s60",
         "owner": "Dean", "due": date(2026, 12, 4)},
    ]}, sort_keys=False))
    monkeypatch.setattr(secretary, "CAL", cal)
    assert "next due 31/08/2028" in secretary.mark_done("afs", date(2027, 8, 20), "drive-link")
    secretary.mark_done("once", date(2026, 12, 3))
    data = {o["id"]: o for o in yaml.safe_load(cal.read_text())["obligations"]}
    assert data["afs"]["due"] == date(2028, 8, 31) and data["afs"]["history"][0]["done"] == date(2027, 8, 20)
    assert data["once"]["status"] == "done"


def test_monthly_obligation_rolls_to_next_month_end_plus_business_days():
    it = secretary.Item(id="m", title="t", area="a", law="l", owner="o", due=date(2027, 1, 29),
                        recur={"every": "month", "business_days_after_month_end": 20})
    nxt = it.next_after(date(2027, 1, 29))
    assert nxt == secretary.add_business_days(date(2027, 1, 31), 20)


def test_digest_lists_overdue_items_first():
    text = secretary.digest(today=date(2026, 12, 10))
    assert text.index("## Overdue") < text.index("## Due in the next")
    assert "Sign" in text.split("## Due in the next")[0]          # the 4 December signing is late on the 10th


def test_sheet_rows_list_every_obligation_once():
    rows = secretary.sheet_rows()
    titles = [r[2] for r in rows[1:] if len(r) > 2 and r[2]]
    assert sorted(titles) == sorted(i.title for i in secretary.load())
    dated = [r for r in rows[1:] if r[0] and r[0][0].isdigit()]
    assert all(r[1].startswith('=IF(I') for r in dated)


def test_marking_done_keeps_the_calendar_comments(tmp_path, monkeypatch):
    cal = tmp_path / "calendar.yaml"
    cal.write_text(
        "# header comment\nobligations:\n"
        "  # ---- section one\n"
        "  - id: a\n    title: A\n    area: x\n    law: l\n    owner: o\n    due: 2027-01-29\n    recur: {every: year}\n"
        "  # ---- section two\n"
        "  - id: b\n    title: B\n    area: x\n    law: l\n    owner: o\n    due: 2027-02-26\n")
    monkeypatch.setattr(secretary, "CAL", cal)
    secretary.mark_done("a", date(2027, 1, 20), "link")
    text = cal.read_text()
    assert "# header comment" in text and "# ---- section one" in text and "# ---- section two" in text
    data = {o["id"]: o for o in yaml.safe_load(text)["obligations"]}
    assert data["a"]["due"] == date(2028, 1, 29) and data["a"]["evidence"] == "link"
    assert data["b"]["due"] == date(2027, 2, 26)
