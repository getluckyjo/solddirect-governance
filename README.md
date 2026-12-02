# Sold Direct - books and company secretary

Private repository for Sold Direct (Pty) Ltd: the management accounts, built from the bank
statements, and the company secretary that tracks every statutory and investor obligation.

## Setup

```bash
pip install -r requirements.txt
python3 -m sdbooks build --no-ai     # books, reports, website and governance status
python3 -m pytest -q                 # the checks
```

Invoices and the PDF reports need node and Playwright (Chromium).

## The company secretary

```bash
python3 -m sdbooks secretary                 # print the digest and write reports/governance.md
python3 -m sdbooks secretary --days 90       # look further ahead
python3 -m sdbooks secretary done afs --on 2027-08-20 --evidence <drive link>
```

- `secretary/calendar.yaml`: every obligation (Companies Act, CIPC, SARS, PPRA, FICA, POPIA,
  PAIA, B-BBEE and the Paysoft agreements), with the law, owner, due date and recurrence.
  Deadlines count South African business days and public holidays.
- `secretary/registers/`: securities, directors, beneficial owners, resolutions, meetings.
  Names and dates only; the signed documents live in the company records folder in Drive.
- The digest lists what is overdue, what is due soon, anything inconsistent in the registers,
  and what is waiting on a trigger.

## Every month

1. Drop the Capitec and Paysoft statements (PDF) into `inbox/`.
2. Commit and push. The Books action files them, rebuilds the accounts and the website, runs
   the checks and commits the result.
3. Read `review/to-check.csv` and answer the questions it raises.

## How the books work

- Statements are parsed and each one is proven against its own running balance.
- Lines are classified by `config/rules.yaml`, then by `review/overrides.yaml`, then (with an
  `ANTHROPIC_API_KEY`) by Claude; anything still unknown goes to Suspense (850) for review.
- Double-entry ledger from the opening balances (nil on incorporation), the bank lines, the
  journals in `journals/` and the bills in `config/bills.yaml`.
- Ledger cash must equal the statement balance at every month-end, and the balance sheet must
  balance.
- Reports: `reports/<FY>/<YYYY-MM>/` (markdown, Excel, HTML, CSV) and `reports/latest.*`.

## The website

`site/` is a static site behind a password (`site/middleware.js`). Create a Vercel project with
`site` as its root directory and set the environment variable `SITE_PASSWORD`. Only `site/` is
deployed; statements and config are never served.

## GitHub secrets (Settings > Secrets > Actions)

- `STATEMENT_PASSWORDS`: the passwords for protected statements, comma separated.
- `ANTHROPIC_API_KEY` (optional): lets Claude classify lines no rule matched.

## Folders

| Folder | What |
|---|---|
| `config/` | company, chart of accounts, rules, bills, cap table, notes |
| `journals/` | manual journals (founder-paid costs, adjustments) |
| `opening/` | opening balances |
| `inbox/`, `statements/` | new and filed bank statements |
| `review/` | lines to check, overrides, stored classifications |
| `sales/` | invoice register, specs and PDFs |
| `secretary/` | compliance calendar and statutory registers |
| `reports/` | generated accounts and `governance.md` |
| `site/` | the password-protected website |
| `sdbooks/` | the code |
| `tests/` | the checks |
