"""Command line.

    python3 -m sdbooks build      file new statements from inbox/, classify, post, write reports
                               and the website in site/
    python3 -m sdbooks status     show what the statements cover and anything that needs attention
    python3 -m sdbooks inbox      only file new statements from inbox/
    python3 -m sdbooks invoice <spec.yaml> [--preview]   issue an invoice (see sdbooks/invoicing.py)
    python3 -m sdbooks invoice <spec.yaml> --reissue SD-0001   correct an issued invoice, same number
    python3 -m sdbooks secretary [--days 60]  the governance digest (reports/governance.md)
    python3 -m sdbooks secretary done <id> [--on YYYY-MM-DD] [--evidence <link>]
"""
from __future__ import annotations

import argparse
import sys

import yaml

from . import ROOT, ai, bank, ledger, reports, secretary, site


def _file_inbox() -> list[str]:
    cfg = yaml.safe_load((ROOT / "config" / "company.yaml").read_text())
    return bank.file_inbox({a["suffix"]: a["folder"] for a in cfg["bank_accounts"]})


def cmd_build(args) -> int:
    for m in _file_inbox():
        print(m)
    lg = ledger.build()
    if not args.no_ai:
        pending = sum(1 for r in lg.bank_rows if r["source"] == "suspense")
        if pending and ai.available():
            n = ai.classify(lg)
            print(f"Claude classified {n} of {pending} lines no rule matched")
            if n:
                lg = ledger.build()
        elif pending:
            print(f"{pending} lines matched no rule (set ANTHROPIC_API_KEY to let Claude classify them)")
    out = reports.write_all(lg)
    years = [(lg, out)]
    for page in site.write(years):
        print(f"Website page: {page.relative_to(ROOT)}")
    gov = secretary.write()
    print(f"Governance status: {gov.relative_to(ROOT)}")
    h = reports.headline(lg, reports.Figures(lg))
    print(f"\nManagement accounts to {lg.period_end}: {out.relative_to(ROOT)}")
    print(f"  revenue YTD R{h['revenue']:,.0f}   net result YTD R{h['net']:,.0f}   cash R{h['cash']:,.0f}")
    print(f"  {len(lg.review)} lines to check (review/to-check.csv), {len(lg.warnings)} warnings")
    for w in lg.warnings:
        print(f"  ! {w}")
    return 0


def cmd_status(args) -> int:
    for folder, h in bank.load_all().items():
        cov = ", ".join(f"{a} to {b}" for a, b in h.covered)
        print(f"{folder}: {len(h.statements)} statements, {len(h.lines)} lines, covers {cov}")
        for b in h.breaks:
            print(f"  gap {b}")
    return 0


def cmd_inbox(args) -> int:
    for m in _file_inbox() or ["inbox/ is empty"]:
        print(m)
    return 0


def cmd_invoice(args) -> int:
    from . import invoicing

    res = invoicing.issue(args.spec, preview=args.preview, reissue=args.reissue)
    what = "Preview" if args.preview else ("Reissued" if args.reissue else "Issued")
    print(f"{what} {res['number']}: R{res['total']:,.2f} -> {res['pdf'].relative_to(ROOT)} ({res['fit']})")
    if not args.preview:
        print("Recorded in sales/invoices.yaml; run `python3 -m sdbooks build` to update the accounts.")
    return 0


def cmd_secretary(args) -> int:
    from datetime import date
    if args.action == "done":
        on = date.fromisoformat(args.on) if args.on else date.today()
        print(secretary.mark_done(args.id, on, args.evidence or ""))
        return 0
    if args.action == "sheet":
        import json
        print(json.dumps(secretary.sheet_rows()))
        return 0
    path = secretary.write(horizon=args.days)
    print(path.read_text())
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="sdbooks", description="Sold Direct books and company secretary")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--no-ai", action="store_true", help="do not ask Claude about unmatched lines")
    sub.add_parser("status")
    sub.add_parser("inbox")
    inv = sub.add_parser("invoice")
    inv.add_argument("spec", help="invoice spec YAML (see sales/templates/)")
    inv.add_argument("--preview", action="store_true", help="render a DRAFT pdf without recording it")
    inv.add_argument("--reissue", metavar="INV-NNNN", help="re-render an issued invoice under its own number")
    sec = sub.add_parser("secretary")
    sec.add_argument("action", nargs="?", choices=["done", "sheet"],
                     help="done: mark an obligation done; sheet: print the Drive sheet rows as JSON")
    sec.add_argument("id", nargs="?")
    sec.add_argument("--on", help="date it was done (default today)")
    sec.add_argument("--evidence", help="link to the filing or signed document")
    sec.add_argument("--days", type=int, default=60, help="how far ahead to look")
    args = p.parse_args(argv)
    return {"build": cmd_build, "status": cmd_status, "inbox": cmd_inbox, "invoice": cmd_invoice,
            "secretary": cmd_secretary}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
