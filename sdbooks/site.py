"""The website: site/ is what Vercel serves (the password-protected management accounts).

site/middleware.js asks for the password (the Vercel env var SITE_PASSWORD) before any page.
Only site/ is deployed (the Vercel project's root directory), so statements and config are never served.
"""
from __future__ import annotations

from pathlib import Path

from .html_report import document
from .ledger import Ledger
from .reports import Figures, fy_label, write_excel

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


def write(years: list[tuple[Ledger, Path]]) -> list[Path]:
    """years: [(ledger, report folder)], the current year first. Returns the pages written."""
    fye = years[0][0].company.get("financial_year_end_month", 2)
    pages = []
    for i, (lg, _) in enumerate(years):
        fy = fy_label(lg.period_end, fye)
        href = "/" if i == 0 else f"/{fy.lower()}/"
        when = f"to {lg.period_end:%b %Y}" if i == 0 else "full year"
        pages.append((fy, href, f"{fy} · {when}"))
    (SITE / "downloads").mkdir(parents=True, exist_ok=True)
    written = []
    for (lg, out), (fy, href, _) in zip(years, pages):
        nav = [(label, h, h == href) for _, h, label in pages]
        xlsx = f"/downloads/{fy}-management-accounts.xlsx"
        # shareholders get the summary workbook; bank-line detail stays in reports/ for the books
        write_excel(lg, Figures(lg), SITE / xlsx.lstrip("/"), detail=False)
        path = SITE / href.strip("/") / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(document(lg, Figures(lg), fy, nav=nav, download=xlsx))
        written.append(path)
    return written
