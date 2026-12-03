"""The company secretary: the compliance calendar, the statutory registers and the digest that
keeps the directors and shareholders accountable.

    python3 -m sdbooks secretary              write reports/governance.md and print the digest
    python3 -m sdbooks secretary --days 60    look further ahead (default 60 days)
    python3 -m sdbooks secretary done <id> [--on 2027-08-20] [--evidence <link>]
                                              mark an obligation done and roll it to its next due date

Sources:
    secretary/calendar.yaml      every obligation: what, law, owner, next due date and how it recurs
    secretary/registers/*.yaml   securities, directors, beneficial owners, resolutions, meetings
Signed documents live in the company records folder in Google Drive; the registers link to them.
Never put ID numbers or home addresses in this repository.
"""
from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import ROOT

SEC = ROOT / "secretary"
CAL = SEC / "calendar.yaml"
REG = SEC / "registers"
OUT = ROOT / "reports" / "governance.md"


# ---------------------------------------------------------------- South African business days
def _easter(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(y, month, day)


def public_holidays(y: int) -> set[date]:
    """Public Holidays Act 36 of 1994: fixed days, plus the Monday after any that falls on a Sunday."""
    fixed = [(1, 1), (3, 21), (4, 27), (5, 1), (6, 16), (8, 9), (9, 24), (12, 16), (12, 25), (12, 26)]
    days = {date(y, m, d) for m, d in fixed}
    days |= {d + timedelta(days=1) for d in list(days) if d.weekday() == 6}
    e = _easter(y)
    days |= {e - timedelta(days=2), e + timedelta(days=1)}          # Good Friday, Family Day
    return days


def is_business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in public_holidays(d.year)


def add_business_days(d: date, n: int) -> date:
    """The nth business day after d (d itself not counted)."""
    while n > 0:
        d += timedelta(days=1)
        if is_business_day(d):
            n -= 1
    return d


def _month_end(y: int, m: int) -> date:
    return date(y, m, _cal.monthrange(y, m)[1])


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, _cal.monthrange(y, m)[1]))


# ---------------------------------------------------------------- the calendar
@dataclass
class Item:
    id: str
    title: str
    area: str
    law: str
    owner: str
    due: date | None = None
    recur: dict = field(default_factory=dict)
    trigger: str = ""
    action: str = ""
    status: str = "open"            # open | done | not_yet_applicable
    evidence: str = ""
    source: str = ""                # where the obligation is published (URL), so it can be re-checked
    notes: str = ""
    history: list = field(default_factory=list)

    def next_after(self, done_on: date) -> date | None:
        nxt = self._next_raw()
        if nxt and (self.recur or {}).get("roll") == "back":
            while not is_business_day(nxt):          # a deadline on a weekend or holiday moves to the business day before
                nxt -= timedelta(days=1)
        return nxt

    def _next_raw(self) -> date | None:
        """The next due date once this cycle is done, from `recur`:
            {every: year}                          same day next year
            {every: year, business_days_after: N}  N business days after the next anniversary (`anchor`)
            {every: month, business_days_after_month_end: N}
            {every: quarter}                       three months on
            {every: months, n: 6}                  n months on
            {every: fixed_dates, dates: [{month: 8, day: 31}, ...]}
        Add roll: back to move a date that falls on a weekend or public holiday to the business day before.
        """
        r = self.recur or {}
        every = r.get("every")
        if not every or self.due is None:
            return None
        if every == "year" and "business_days_after" in r:
            anchor = r["anchor"]
            y = self.due.year + 1
            nxt = date(y, anchor.month, anchor.day)
            return add_business_days(nxt, int(r["business_days_after"]))
        if every == "year":
            return _add_months(self.due, 12)
        if every == "month" and "business_days_after_month_end" in r:
            # the due date serves the month end before it; the next one serves the following month end
            served = self.due.replace(day=1) - timedelta(days=1)
            ny, nm = _next_ym(served.year, served.month)
            return add_business_days(_month_end(ny, nm), int(r["business_days_after_month_end"]))
        if every == "quarter":
            return _add_months(self.due, 3)
        if every == "months":
            return _add_months(self.due, int(r.get("n", 1)))
        if every == "fixed_dates":
            # e.g. provisional tax: [{month: 8, day: 31}, {month: 2, day: 28}]
            cands = []
            for y in (self.due.year, self.due.year + 1):
                for p in r["dates"]:
                    day = min(int(p["day"]), _cal.monthrange(y, int(p["month"]))[1])
                    cands.append(date(y, int(p["month"]), day))
            # compare with the unrolled date, so a deadline already moved back to Friday is not picked again
            return min(c for c in cands if c > self.due + timedelta(days=3))
        raise ValueError(f"secretary/calendar.yaml {self.id}: unknown recur {r}")


def _next_ym(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


def load() -> list[Item]:
    data = yaml.safe_load(CAL.read_text()) or {}
    items = []
    for raw in data.get("obligations", []):
        extra = set(raw) - set(Item.__dataclass_fields__)
        if extra:
            raise ValueError(f"secretary/calendar.yaml {raw.get('id')}: unexpected {sorted(extra)}")
        items.append(Item(**raw))
    ids = [i.id for i in items]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise ValueError(f"secretary/calendar.yaml: duplicate ids {sorted(dup)}")
    return items


def registers() -> dict:
    return {f.stem: yaml.safe_load(f.read_text()) or {} for f in sorted(REG.glob("*.yaml"))}


# ---------------------------------------------------------------- status and digest
def bucket(it: Item, today: date, horizon: int) -> str:
    if it.status == "done" and not it.recur:
        return "done"
    if it.status == "not_yet_applicable":
        return "watch"
    if it.due is None:
        return "watch"
    if it.due < today:
        return "overdue"
    if it.due <= today + timedelta(days=horizon):
        return "due"
    return "later"


def register_checks(regs: dict) -> list[str]:
    """Problems in the registers the secretary must fix (empty list = all consistent)."""
    out = []
    sec = regs.get("securities", {})
    auth = int(sec.get("authorised", 0))
    holdings = {}
    for c in sec.get("certificates", []):
        if c.get("status") == "active":
            holdings[c["holder"]] = holdings.get(c["holder"], 0) + int(c["shares"])
    issued = sum(holdings.values())
    if issued != int(sec.get("issued", issued)):
        out.append(f"Securities register: active certificates add to {issued:,} shares, the register says {int(sec['issued']):,}.")
    if auth and issued > auth:
        out.append(f"Securities register: {issued:,} shares issued but only {auth:,} authorised.")
    for r in regs.get("resolutions", {}).get("resolutions", []):
        if r.get("status") == "drafted":
            out.append(f"Resolution {r['number']} ({r['title']}) is drafted but not yet signed.")
        if r.get("status") == "signed" and not r.get("evidence"):
            out.append(f"Resolution {r['number']} is signed but the signed copy is not linked (file it in Drive).")
    bo = regs.get("beneficial_owners", {})
    if bo.get("update_due"):
        out.append(f"Beneficial ownership: update to file with CIPC by {bo['update_due']} ({bo.get('update_reason', '')}).")
    return out


def digest(today: date | None = None, horizon: int = 60) -> str:
    today = today or date.today()
    items = load()
    regs = registers()
    groups = {"overdue": [], "due": [], "watch": [], "later": [], "done": []}
    for it in items:
        groups[bucket(it, today, horizon)].append(it)
    for g in groups.values():
        g.sort(key=lambda i: (i.due or date.max, i.id))

    def row(it: Item) -> str:
        when = f"{it.due:%d/%m/%Y}" if it.due else "on trigger"
        days = f" ({(it.due - today).days} days)" if it.due and it.due >= today else (
            f" ({(today - it.due).days} days late)" if it.due else "")
        return f"| {when}{days} | **{it.title}** - {it.action or it.trigger} | {it.owner} | {it.law} |"


    L = [f"# Sold Direct - company secretary", "",
         f"_Status on {today:%d %B %Y}. From `secretary/calendar.yaml` and the registers; "
         "every obligation cites the law it comes from._", ""]
    head = "| Due | What | Who | Law |\n|---|---|---|---|"
    L += ["## Overdue", ""] + ([head] + [row(i) for i in groups["overdue"]] if groups["overdue"] else ["Nothing overdue."]) + [""]
    L += [f"## Due in the next {horizon} days", ""] + ([head] + [row(i) for i in groups["due"]] if groups["due"] else ["Nothing due."]) + [""]
    probs = register_checks(regs)
    L += ["## Registers", ""] + ([f"- {p}" for p in probs] if probs else ["All registers are consistent."]) + [""]
    sec = regs.get("securities", {})
    if sec:
        L += [f"Shares: {int(sec.get('issued', 0)):,} issued of {int(sec.get('authorised', 0)):,} authorised.", ""]
    L += ["## Watching (starts on a trigger)", ""] + ([f"- **{i.title}** - {i.trigger or i.notes or i.action} ({i.law})" for i in groups["watch"]] or ["Nothing."]) + [""]
    L += ["## Later", ""] + ([head] + [row(i) for i in groups["later"]] if groups["later"] else ["Nothing scheduled."]) + [""]
    return "\n".join(L)


def write(today: date | None = None, horizon: int = 60) -> Path:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(digest(today, horizon))
    return OUT


DRIVE = {
    "records": "https://drive.google.com/drive/folders/1YksBtOSPzIB7eUTBloKC-aFtfhFd-1LO",
    "sheet_id": "1kFRgHE7ICC0k8KKcVfJjrI54yQ5ZrKlwNTCX_d3fnIk",   # "Sold Direct - Compliance calendar", tab "Calendar"
}


def sheet_rows() -> list[list]:
    """The rows of the compliance calendar sheet in Drive (header first): dated items by due date,
    then the ones waiting on a trigger. Write them with USER_ENTERED into Calendar!A1 (the sheet's
    locale is en_GB, so DD/MM/YYYY dates parse as dates)."""
    every = {"year": "Every year", "quarter": "Every quarter", "month": "Every month", "fixed_dates": "Twice a year"}
    state = {"open": "Open", "done": "Done", "not_yet_applicable": "Waiting on trigger"}
    items = load()
    rows = [["Due", "Days left", "Obligation", "Area", "Owner", "What to do", "Law", "Recurs", "Status",
             "Evidence (Drive link)", "Source"]]
    for i in sorted([i for i in items if i.due], key=lambda i: (i.due, i.id)):
        d, n = i.due, len(rows) + 1
        rows.append([f"{d:%d/%m/%Y}", f'=IF(I{n}="Done","",DATE({d.year},{d.month},{d.day})-TODAY())', i.title, i.area,
                     i.owner, i.action, i.law, every.get((i.recur or {}).get("every"), "Once"), state[i.status],
                     i.evidence, i.source])
    for i in [i for i in items if not i.due]:
        rows.append(["On trigger", "", i.title, i.area, i.owner, f"{i.trigger} {i.action}".strip(), i.law,
                     every.get((i.recur or {}).get("every"), "Once"), state[i.status], i.evidence, i.source])
    rows.append([""] * 11)
    rows.append(["Kept in sync with secretary/calendar.yaml in getluckyjo/solddirect-governance. Update the calendar "
                 "there (or ask Claude to mark an item done); this sheet is regenerated from it."] + [""] * 10)
    return rows


def mark_done(item_id: str, on: date, evidence: str = "") -> str:
    """Record that an obligation was met and roll a recurring one to its next due date.
    Rewrites only that item's block in secretary/calendar.yaml, so the file's comments,
    section headings and order stay as they are."""
    import re

    text = CAL.read_text()
    data = yaml.safe_load(text)
    for raw in data["obligations"]:
        if raw["id"] != item_id:
            continue
        it = Item(**raw)
        raw.setdefault("history", []).append({"due": it.due, "done": on, **({"evidence": evidence} if evidence else {})})
        nxt = it.next_after(on)
        if nxt:
            raw["due"] = nxt
            raw["status"] = "open"
        else:
            raw["status"] = "done"
        if evidence:
            raw["evidence"] = evidence
        # the item's block: its "- id:" line and every line indented under it
        m = re.search(rf"^(?P<ind> *)- id: {re.escape(item_id)}\n(?:(?P=ind)  .*\n?)*", text, re.M)
        if not m:
            raise ValueError(f"secretary/calendar.yaml: could not find the block for {item_id}")
        block = yaml.safe_dump([raw], sort_keys=False, allow_unicode=True, width=110)
        block = "".join(m["ind"] + ln if ln.strip() else ln for ln in block.splitlines(True))
        CAL.write_text(text[:m.start()] + block + text[m.end():])
        return f"{item_id}: done on {on:%d/%m/%Y}" + (f"; next due {nxt:%d/%m/%Y}" if nxt else "")
    raise KeyError(item_id)
