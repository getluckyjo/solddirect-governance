# Sold Direct - books and company secretary

Management accounts and statutory governance for Sold Direct (Pty) Ltd (2026/615735/07),
incorporated 3 August 2026, year-end the end of February. Python package `sdbooks`, ported from
the Get Lucky books (getluckyjo/accounting). Sole director: Dean Kruger. Shareholders: Dean
Kruger and Johannes le Roux (50% each; Paysoft (Pty) Ltd to subscribe for 15%). Johannes is
not a director.

This repository has two jobs:

1. **The books**: bank statements in, double-entry ledger, monthly management accounts out.
2. **The company secretary**: the compliance calendar, the statutory registers and the digest
   that keeps the directors and shareholders accountable under South African law.

## The company secretary ("what's due", "run the secretary", any governance question)

Start every governance conversation by running `python3 -m sdbooks secretary` and leading with
what is **overdue** and what is **due in the next 14 days**, with the owner and the law. Never
let an overdue item go unmentioned, whatever else the conversation is about.

- **Calendar**: `secretary/calendar.yaml` holds every obligation: what, the law it comes from,
  owner, next due date or trigger, and how it recurs. Each item cites its source. If you are not
  sure of a deadline, say so in `notes` and ask the accountant or check the regulator's site.
  Never invent a section number.
- **Done**: when an obligation is met, get the evidence first (the signed document or the
  regulator's confirmation, filed in the Drive company records folder), then run
  `python3 -m sdbooks secretary done <id> --on YYYY-MM-DD --evidence <drive link>`. Recurring
  items roll to their next due date and keep their history.
- **Triggers**: items with a `trigger` start on an event. When the event happens (a share
  issue, a new director, a first employee, turnover nearing the VAT threshold), give the item a
  `due` date at once and set its status to `open`.
- **Registers** (`secretary/registers/`): securities, directors, beneficial owners,
  resolutions and meetings. They hold names, numbers and dates only.
  - A share issue needs a board resolution (s38), payment received (s40), a certificate
    signed by two authorised people (s51(1)(c)) and the securities register updated the same
    day (s50). Keep `config/cap_table.yaml` equal to the active certificates (a test checks it).
  - Any change in who holds 5% or more, directly or indirectly, is filed with CIPC within 10
    business days (s56, Regulation 32A). Set `update_due` in `beneficial_owners.yaml`.
  - Director changes go to CIPC on CoR39 within 10 business days (s70(6)).
  - Resolutions are logged as `drafted`, then `signed` with the Drive link to the signed copy.
- **Reserved matters**: before drafting anything on the Paysoft reserved list (MOU clause 7:
  issuing shares or options, MOI or shareholders' agreement changes, new investors, borrowing
  or spending outside the budget, related-party deals, dividends and the rest), say that
  Paysoft's written approval is needed first.
- **Paysoft reporting** (MOU clause 8): monthly management accounts within 20 business days of
  month-end; the annual budget before the year starts; the AFS when approved.
- **Drive**: the company records folder is
  https://drive.google.com/drive/folders/1YksBtOSPzIB7eUTBloKC-aFtfhFd-1LO (in Dean's shared
  "SoldDirect." folder; numbered 01 Incorporation and MOI to 10 Contracts and partners). File each
  signed document there and put its link in the register or as the calendar item's evidence.
- **The sheet**: "Sold Direct - Compliance calendar" in that folder mirrors the calendar. After any
  calendar change, regenerate it: `python3 -m sdbooks secretary sheet` prints the rows; write them
  to `Calendar!A1` with USER_ENTERED (Sold Direct Google account), clearing old rows first.
- **Every month** (first business day): run the digest and draft one email to Dean and
  Johannes from `reports/governance.md` (format per the SoldDirect CLAUDE.md email rules).
  Draft only; Johannes sends.
- **Re-checking the law**: CIPC, SARS, the PPRA, the FIC and the Information Regulator change
  forms, portals and dates. When a source in the calendar publishes something new, update the
  item and say what changed.

## Monthly close ("run the monthly close")

1. File and build: `python3 -m sdbooks build` (statements in `inbox/` are filed first).
   Protected PDFs open with the account number via `STATEMENT_PASSWORDS`; if a statement stays
   LOCKED, ask the user for the password rather than guessing.
2. If statements are missing, check the Sold Direct mailbox for the Capitec and Paysoft
   statements or ask the user to upload them.
3. Supplier bills: any bill not paid in the month it belongs to goes in `config/bills.yaml`; the
   payment clears it automatically.
4. Costs the founders pay personally go in `journals/` with the receipts named in the memo,
   credited to their loan account (651 Johannes, 652 Dean).
5. Read `review/to-check.csv` and the Suspense lines (account 850). Recurring payee: add a
   rule to `config/rules.yaml`. One-off: add the line id to `review/overrides.yaml`. Unknown:
   leave it in Suspense and ask; never guess a loan account.
6. Rebuild, then `python3 -m pytest -q`. Every check must pass.
7. Commit and push to `main` (the Books action rebuilds; Vercel serves `site/`).
8. Tell the user revenue, net result and cash for the month and year to date, anything
   unusual, and the questions you need answered. Then run the secretary.

## Rules

- Never hand-edit anything in `reports/`; change config, rules, journals or the calendar and
  rebuild.
- Never post a statement that does not reconcile; it stays in `inbox/` with the reason.
- Never commit statement passwords (`config/secrets.local.yaml` is git-ignored).
- **Never put ID numbers, home addresses, bank account numbers or signatures in this
  repository.** Registers hold names only; the documents live in Drive.
- The website password is the Vercel env var `SITE_PASSWORD`. Never write it into the
  repository.
- Manual journals need a date, a memo that explains them, and `provisional: true` if they are
  estimates.
- Copy for anything a shareholder or investor reads follows the SoldDirect CLAUDE.md
  positioning rules (never anti-agent, never "AI").

## Still to set up

- Capitec business account: replace the placeholder suffix `0000` in `config/company.yaml`
  once it is open, and add the first statement.
- Paysoft client account: a parser for Paysoft's statement once we have a sample.
- Accountant: appoint one; confirm the policies marked "to confirm" in `config/company.yaml`
  (platform development expensed or capitalised; whether the costs Get Lucky paid are owed to
  Get Lucky or to Johannes).
- Vercel project for `site/` with `SITE_PASSWORD`.
