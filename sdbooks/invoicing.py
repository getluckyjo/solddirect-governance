"""Issue Sold Direct invoices: next number, branded A4 PDF, and an entry in the register
(sales/invoices.yaml) so the invoice is income in the books and its payment clears it.

    python3 -m sdbooks invoice sales/drafts/<spec>.yaml            # issue it
    python3 -m sdbooks invoice sales/drafts/<spec>.yaml --preview  # PDF only, nothing recorded

Spec (YAML):
    customer: elgc                      # key in sales/customers.yaml
    date: 2026-11-30                    # optional, default today
    due_days: 7                         # optional
    earned: 2026-10-31                  # optional: the period it bills for ended earlier
    subtitle: Seller fee · 12 Main Road, Sea Point
    your_ref: Seller reference
    lines:
      - {description: ..., detail: ..., amount: 1234.00}
      - {description: ..., quantity: 64, unit_price: 150}
    note: {title: The 90/10 split, text: ...}          # optional panel beside the totals
    table: {title: ..., columns: [...], rows: [[...], ...], total: [...]}   # optional
    thanks: Thank you. 
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
from datetime import date, timedelta
from decimal import Decimal
from html import escape
from pathlib import Path

import yaml

from . import ROOT

ASSETS = Path(__file__).resolve().parent / "assets"
CENT = Decimal("0.01")


def money(x: Decimal) -> str:
    x = Decimal(x).quantize(CENT)
    s = f"R{abs(x):,.2f}"
    return ("−" + s) if x < 0 else s


def _b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode()


def next_number() -> str:
    cfg = yaml.safe_load((ROOT / "config" / "company.yaml").read_text())["invoicing"]
    reg = yaml.safe_load((ROOT / "sales" / "invoices.yaml").read_text()) or {}
    nums = [int(m.group(1)) for i in reg.get("invoices", [])
            if (m := re.match(re.escape(cfg["prefix"]) + r"(\d+)$", i["number"]))]
    floor = int(re.sub(r"\D", "", cfg.get("next_after", "0")) or 0)
    return f"{cfg['prefix']}{max(nums + [floor]) + 1:0{cfg['digits']}d}"


def _lines(spec) -> list[dict]:
    out = []
    for ln in spec["lines"]:
        if "amount" in ln:
            amt = Decimal(str(ln["amount"]))
        else:
            amt = Decimal(str(ln["quantity"])) * Decimal(str(ln["unit_price"]))
            ln.setdefault("detail", f"{ln['quantity']} × {money(Decimal(str(ln['unit_price'])))}")
        out.append({**ln, "amount": amt.quantize(CENT)})
    return out


def render_html(number: str, spec: dict, customer: dict, company: dict) -> str:
    inv = company["invoicing"]
    bank = inv["bank"]
    lines = _lines(spec)
    total = sum((l["amount"] for l in lines), Decimal(0))
    issued = spec["date"]
    due = issued + timedelta(days=int(spec.get("due_days", inv["default_due_days"])))
    ref = f"{customer['ref']} {number}" if customer.get("ref") else number
    font = _b64(ASSETS / "BricolageGrotesque-normal.woff2")
    body_font = _b64(ASSETS / "InclusiveSans-normal.woff2")
    logo = _b64(ASSETS / "logo-white.svg")

    rows = "".join(
        f'<div class="line"><span class="n">{i}</span><div class="d"><b>{escape(l["description"])}</b>'
        f'{"<p>" + escape(str(l["detail"])) + "</p>" if l.get("detail") else ""}</div>'
        f'<span class="a{" neg" if l["amount"] < 0 else ""}">{money(l["amount"])}</span></div>'
        for i, l in enumerate(lines, 1))
    note = spec.get("note")
    note_html = (f'<div class="note"><h4>{escape(note["title"])}</h4><p>{escape(note["text"])}</p></div>'
                 if note else "<div></div>")
    table = spec.get("table")
    table_html = ""
    if table:
        head = "".join(f"<th>{escape(str(c))}</th>" for c in table["columns"])
        body = "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in row) + "</tr>" for row in table["rows"])
        foot = ("<tr class='t'>" + "".join(f"<td>{escape(str(c))}</td>" for c in table["total"]) + "</tr>") if table.get("total") else ""
        table_html = f'<div><h3>{escape(table["title"])}</h3><table class="grid"><thead><tr>{head}</tr></thead><tbody>{body}{foot}</tbody></table></div>'
    bill = []
    if customer.get("attn"):
        bill.append(f"Attn: {escape(customer['attn'])}")
    contact = " · ".join(x for x in [customer.get("email"), customer.get("place")] if x)
    if contact:
        bill.append(escape(contact))
    if spec.get("your_ref"):
        bill.append(f"Your ref: {escape(spec['your_ref'])}")

    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{number}</title>
<style>
@font-face {{ font-family: "Bricolage Grotesque"; font-weight: 400 800; src: url(data:font/woff2;base64,{font}) format("woff2"); }}
@font-face {{ font-family: "Inclusive Sans"; font-weight: 400; src: url(data:font/woff2;base64,{body_font}) format("woff2"); }}
@page {{ size: A4; margin: 0; }}
:root {{ --forest:#0b172b; --night:#070f1d; --lime:#36b44a; --ink:#1c2433; --muted:#5b6678; --line:#dde3ea; --bone:#f1f6f2;
  --display:"Bricolage Grotesque","Helvetica Neue",Arial,sans-serif; --body:"Inclusive Sans",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }}
* {{ box-sizing: border-box; }}
html, body {{ margin:0; width:210mm; height:297mm; }}
body {{ display:flex; flex-direction:column; }}
.wrap {{ flex:1; }}
body {{ font-family:var(--body); color:var(--ink); font-size:9.5pt; line-height:1.45; position:relative; background:#fff; -webkit-print-color-adjust:exact; print-color-adjust:exact; }}
.top {{ background:var(--forest); color:#fff; padding:7mm 12mm 5.5mm; display:flex; justify-content:space-between; border-bottom:2.2mm solid var(--lime); }}
.top img {{ height:11mm; }}
.right {{ text-align:right; }}
h1 {{ font-family:var(--display); color:var(--lime); font-size:40pt; line-height:.9; margin:0; letter-spacing:.02em; }}
.sub {{ font-size:7pt; letter-spacing:.22em; text-transform:uppercase; margin:2mm 0 4mm; opacity:.9; }}
.meta {{ display:grid; grid-template-columns:auto auto; gap:1mm 7mm; justify-content:end; font-size:8.5pt; }}
.meta span:nth-child(odd) {{ font-size:6.5pt; letter-spacing:.18em; text-transform:uppercase; opacity:.75; align-self:center; }}
.meta span:nth-child(even) {{ font-weight:600; }}
.wrap {{ padding:5mm 12mm 0; }}
.parties {{ display:grid; grid-template-columns:1fr 1fr; gap:10mm; padding-bottom:4mm; border-bottom:1px solid var(--line); }}
.lbl {{ font-size:6.5pt; letter-spacing:.2em; text-transform:uppercase; color:var(--muted); margin-bottom:2mm; font-weight:600; }}
.parties b {{ font-size:10.5pt; display:block; margin-bottom:1mm; }}
.parties div div {{ color:#2b3546; }}
.head {{ display:flex; justify-content:space-between; padding:3mm 0 1.5mm 8mm; font-size:6.5pt; letter-spacing:.2em; text-transform:uppercase; color:var(--muted); font-weight:600; border-bottom:1.5px solid var(--ink); }}
.line {{ display:grid; grid-template-columns:8mm 1fr auto; gap:0 4mm; padding:2.4mm 0; border-bottom:1px solid var(--line); }}
.line .n {{ font-family:var(--display); color:var(--forest); font-size:13pt; line-height:1; }}
.line b {{ font-size:10pt; }} .line p {{ margin:1mm 0 0; color:var(--muted); font-size:8.3pt; }}
.line .a {{ font-weight:700; font-size:10pt; white-space:nowrap; }} .neg {{ color:#a3322a; }}
.sum {{ display:grid; grid-template-columns:1fr 78mm; gap:8mm; margin-top:4mm; align-items:start; }}
.note {{ background:var(--bone); border-radius:3mm; padding:4mm 5mm; font-size:8.3pt; }}
.note h4 {{ margin:0 0 1.5mm; font-size:6.5pt; letter-spacing:.2em; text-transform:uppercase; color:var(--muted); }}
.note p {{ margin:0; }}
.totals div {{ display:flex; justify-content:space-between; padding:1.6mm 0; border-bottom:1px solid var(--line); }}
.due {{ background:var(--forest); color:#fff; border-radius:3mm; margin-top:3mm; padding:3.5mm 5mm; display:flex; justify-content:space-between; align-items:center; border-bottom:none !important; }}
.due small {{ display:block; font-size:6.5pt; letter-spacing:.2em; text-transform:uppercase; opacity:.8; }}
.due strong {{ font-family:var(--display); color:var(--lime); font-size:24pt; line-height:1; }}
.lower {{ display:grid; grid-template-columns:1fr 70mm; gap:8mm; margin-top:4.5mm; align-items:start; }}
h3 {{ font-family:var(--display); font-size:14pt; margin:0 0 2mm; text-transform:uppercase; }}
table.grid {{ width:100%; border-collapse:collapse; font-size:7.3pt; font-variant-numeric:tabular-nums; }}
.grid th {{ font-size:6pt; letter-spacing:.16em; text-transform:uppercase; color:var(--muted); text-align:right; padding:1.2mm 1mm; border-bottom:1.5px solid var(--ink); }}
.grid td {{ text-align:right; padding:.55mm 1mm; border-bottom:1px solid var(--line); }}
.grid th:first-child, .grid td:first-child {{ text-align:left; }} .grid tr.t td {{ font-weight:700; border-top:1.5px solid var(--ink); }}
.eft {{ border:1px solid var(--line); border-top:1.2mm solid var(--forest); border-radius:3mm; padding:4mm 5mm; font-size:8pt; }}
.eft div {{ display:flex; justify-content:space-between; padding:1mm 0; }} .eft div span:last-child {{ font-weight:700; }}
.eft p {{ margin:3mm 0 0; padding-top:3mm; border-top:1px solid var(--line); color:var(--muted); }}
.thanks {{ margin:3mm 12mm 4mm; font-family:var(--display); font-size:17pt; text-transform:uppercase; }}
.foot {{ background:var(--night); color:#c9d2de; font-size:7pt; padding:4mm 12mm; display:flex; justify-content:space-between; }}
.foot b {{ color:#fff; }} .foot span:last-child {{ color:var(--lime); }}
</style></head><body>
<div class="top"><img src="data:image/svg+xml;base64,{logo}" alt="Sold Direct">
  <div class="right"><h1>Invoice</h1><div class="sub">{escape(spec.get("subtitle", ""))}</div>
  <div class="meta"><span>Invoice no.</span><span>{number}</span><span>Date</span><span>{issued.day} {issued:%B %Y}</span>
  <span>Due</span><span>{due.day} {due:%B %Y}</span></div></div></div>
<div class="wrap">
  <div class="parties">
    <div><div class="lbl">From</div><b>{escape(company["company"])}</b><div>Reg. no. {escape(company["registration"])}<br>
      {escape(inv["address"])}<br>{escape(inv["email"])} · {escape(inv["phone"])}</div></div>
    <div><div class="lbl">Bill to</div><b>{escape(customer["name"])}</b><div>{"<br>".join(bill)}</div></div>
  </div>
  <div class="head"><span>Description</span><span>Amount</span></div>
  {rows}
  <div class="sum">{note_html}
    <div class="totals"><div><span>Subtotal</span><b>{money(total)}</b></div>
      <div><span>VAT ({escape(inv["vat"])})</span><b>R0.00</b></div>
      <div class="due"><span><small>Amount due</small>by {due.day} {due:%b %Y}</span><strong>{money(total)}</strong></div></div>
  </div>
  <div class="lower">{table_html or "<div></div>"}
    <div class="eft"><div class="lbl">Pay by EFT</div>
      <div><span>Account name</span><span>{escape(bank["account_name"])}</span></div>
      <div><span>Bank</span><span>{escape(bank["bank"])}</span></div>
      <div><span>Account no.</span><span>{escape(bank["account_number"])}</span></div>
      <div><span>Branch code</span><span>{escape(bank["branch_code"])}</span></div>
      <div><span>SWIFT</span><span>{escape(bank["swift"])}</span></div>
      <div><span>Reference</span><span>{escape(ref)}</span></div>
      <p>Please send proof of payment to <b>{escape(inv["email"])}</b>.</p></div>
  </div>
</div>
<div class="thanks">{escape(spec.get("thanks", "Thank you. "))}</div>
<div class="foot"><span><b>{escape(company["company"])}</b> · Reg. {escape(company["registration"])} · {escape(inv["address"])}</span>
  <span>{escape(inv["website"])}</span></div>
</body></html>"""


def _pdf(html_path: Path, pdf_path: Path) -> str:
    env = dict(os.environ)
    try:
        root = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True, check=True).stdout.strip()
        env["NODE_PATH"] = root + (os.pathsep + env["NODE_PATH"] if env.get("NODE_PATH") else "")
    except Exception:
        pass
    res = subprocess.run(["node", str(ASSETS / "render_pdf.js"), str(html_path.resolve()), str(pdf_path.resolve())],
                         capture_output=True, text=True, env=env)
    if res.returncode != 0:
        raise RuntimeError(f"PDF render failed (needs node + playwright): {res.stderr.strip()[:300]}")
    return res.stdout.strip()


def issue(spec_path: Path, preview: bool = False, reissue: str | None = None) -> dict:
    """Issue the next invoice from a spec, or render a DRAFT (preview), or re-render an invoice
    already issued under its own number (reissue, e.g. a corrected due date): its PDF is replaced
    and its entry in sales/invoices.yaml is rewritten in place."""
    company = yaml.safe_load((ROOT / "config" / "company.yaml").read_text())
    customers = yaml.safe_load((ROOT / "sales" / "customers.yaml").read_text()) or {}
    spec = yaml.safe_load(Path(spec_path).read_text())
    key = spec["customer"]
    if key not in customers:
        raise ValueError(f"customer '{key}' is not in sales/customers.yaml")
    customer = customers[key]
    spec["date"] = spec.get("date") or date.today()
    register = (ROOT / "sales" / "invoices.yaml").read_text()
    if reissue and f"- number: {reissue}\n" not in register:
        raise ValueError(f"{reissue} is not in sales/invoices.yaml - issue it first")
    number = "DRAFT" if preview else (reissue or next_number())
    lines = _lines(spec)
    total = sum((l["amount"] for l in lines), Decimal(0))
    slug = re.sub(r"[^A-Za-z0-9]+", "-", customer["name"]).strip("-")
    out_dir = ROOT / "sales" / ("drafts" if preview else "pdf")
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / f"{number}-{slug}.html"
    pdf_path = out_dir / f"{number}-{slug}.pdf"
    html_path.write_text(render_html(number, spec, customer, company))
    fit = _pdf(html_path, pdf_path)
    if not preview:
        html_path.unlink()  # the PDF is the record
        due = spec["date"] + timedelta(days=int(spec.get("due_days", company["invoicing"]["default_due_days"])))
        entry = {
            "number": number, "date": spec["date"], "due": due, "customer": customer["name"],
            "amount": float(total), "account": str(spec.get("account", customer.get("account", "230"))),
            "match": customer.get("match", re.escape(customer["name"].lower())),
            "description": spec.get("subtitle") or lines[0]["description"],
            "source": f"issued by the books ({pdf_path.relative_to(ROOT)})",
        }
        if spec.get("earned"):
            entry["earned"] = spec["earned"]
        block = yaml.safe_dump([entry], sort_keys=False, allow_unicode=True)
        block = "".join("  " + ln + "\n" for ln in block.splitlines())
        if reissue:  # replace the existing entry, keep everything else in the register as it is
            start = register.index(f"  - number: {reissue}\n")
            end = register.find("\n  - number:", start + 1)
            end = len(register) if end == -1 else end + 1
            (ROOT / "sales" / "invoices.yaml").write_text(register[:start] + block + register[end:])
        else:
            with open(ROOT / "sales" / "invoices.yaml", "a") as fh:
                fh.write(block)
    return {"number": number, "total": total, "pdf": pdf_path, "fit": fit}
