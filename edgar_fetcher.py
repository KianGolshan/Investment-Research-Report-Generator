"""
edgar_fetcher.py
Fetches and extracts SEC 10-K filings via edgartools.  Two-step API:
  1. search_filings(ticker)          → list of filing metadata dicts
  2. extract_filing_text(accession)  → str (XBRL financials + targeted sections)

Performance features:
  - use_local_storage caches filings locally (~5s first fetch → 0s on subsequent)
  - TenK structured extraction sends only relevant sections to Claude (~120K chars)
    instead of the full markdown (~400K chars), yielding faster and higher-quality analysis
  - Single filing.obj() call provides both XBRL statements and section text
"""

import os
from datetime import datetime

from edgar import Company, get_by_accession_number, set_identity, use_local_storage

# SEC-required identity (must be set before any request)
_identity = os.getenv("EDGAR_IDENTITY", "FinancialReportGenerator reports@example.com")
set_identity(_identity)

# Cache filings to disk — huge perf win: re-fetches go from ~5s to ~0s
use_local_storage(True)

MAX_CHARS = 400_000  # fallback cap for non-TenK path

# Markers used to locate financial statements in raw markdown (fallback path only)
_FIN_MARKERS = [
    "item 8.",
    "item 8 ",
    "financial statements and supplementary data",
    "consolidated statements of operations",
    "consolidated statements of income",
    "consolidated statements of earnings",
    "consolidated balance sheets",
    "consolidated statements of financial position",
    "consolidated statements of cash flows",
]

# Max chars per qualitative section (keeps total well within Claude's context)
_SECTION_MAX = 80_000

# Module-level caches — persist across Streamlit reruns in the same process/session.
# _filing_cache: avoids the ~4.5s re-fetch from EDGAR for the same accession number.
# _text_cache:   avoids re-parsing TenK sections on repeat "Generate Report" clicks.
_filing_cache: dict = {}
_text_cache:   dict = {}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def search_filings(ticker: str) -> list[dict]:
    ticker = ticker.upper().strip()

    try:
        company = Company(ticker)
    except Exception as exc:
        raise ValueError(f"Ticker '{ticker}' not found in SEC EDGAR.") from exc

    if not company:
        raise ValueError(f"Ticker '{ticker}' not found in SEC EDGAR.")

    try:
        filings_obj = company.get_filings(form="10-K")
    except Exception as exc:
        raise ValueError(f"Could not retrieve filings for '{ticker}': {exc}") from exc

    recent = list(filings_obj)[:4]
    if not recent:
        raise ValueError(f"No 10-K filings found for '{ticker}'.")

    results = []
    for filing in recent:
        # period_of_report is a string like "2025-09-27"; filing_date is datetime.date
        period_of_report = filing.period_of_report or ""
        filing_date      = filing.filing_date

        try:
            period_date = datetime.strptime(period_of_report, "%Y-%m-%d").date()
            period_str  = period_date.strftime("%Y%m%d")
            period_fmt  = period_date.strftime("%B %d, %Y")
            fy          = str(period_date.year)
        except (ValueError, TypeError):
            period_str = ""
            period_fmt = "Unknown"
            fy         = ""

        if filing_date:
            filed_fmt = filing_date.strftime("%b %Y")
        else:
            filed_fmt = "Unknown"

        label = f"FY {fy}  —  Year ended {period_fmt}" if fy else period_fmt
        if filed_fmt != "Unknown":
            label += f"  (Filed {filed_fmt})"

        results.append({
            "accession_id":     filing.accession_number,
            "period":           period_str,
            "period_formatted": period_fmt,
            "filed_formatted":  filed_fmt,
            "fiscal_year":      fy,
            "label":            label,
            "company_name":     company.name,
            "cik":              str(company.cik),
            "filing_url":       filing.url,
        })

    return results


def extract_filing_text(accession_number: str) -> str:
    """Return filing content optimised for Claude analysis.

    Fast path (TenK): assembles XBRL financials + targeted qualitative sections
    (Business, Risk Factors, MD&A, Governance) — ~120K chars total.

    Fallback path: full markdown, truncated to MAX_CHARS with financial-statement
    splicing to ensure financials are always included.

    Both the filing object and the extracted text are cached in memory for the
    lifetime of the process, so repeat calls are instant.
    """
    if accession_number in _text_cache:
        return _text_cache[accession_number]

    if accession_number in _filing_cache:
        filing = _filing_cache[accession_number]
    else:
        try:
            filing = get_by_accession_number(accession_number)
        except Exception as exc:
            raise ValueError(
                f"Could not retrieve filing '{accession_number}' from SEC EDGAR: {exc}"
            ) from exc
        if filing is None:
            raise ValueError(f"Filing '{accession_number}' not found in SEC EDGAR.")
        _filing_cache[accession_number] = filing

    # Fast path: TenK structured extraction
    text = _extract_tenk_text(filing)

    if not text:
        # Fallback: full markdown with XBRL prepended
        xbrl_block = _extract_xbrl_block_from_filing(filing)
        body = ""
        try:
            body = filing.markdown() or ""
        except Exception:
            pass
        if not body:
            try:
                body = filing.text() or ""
            except Exception:
                pass
        if not body:
            raise ValueError("Could not extract readable text from this filing.")
        body = _truncate(body)
        text = (xbrl_block + "\n\n" + body) if xbrl_block else body

    _text_cache[accession_number] = text
    return text


# ---------------------------------------------------------------------------
# TenK structured extraction (fast path)
# ---------------------------------------------------------------------------

def _extract_tenk_text(filing) -> str:
    """Use filing.obj() (TenK) to extract XBRL statements + targeted sections.
    Returns empty string if TenK is unavailable (non-standard filer, error).
    """
    try:
        tenk = filing.obj()
        if tenk is None:
            return ""
    except Exception:
        return ""

    # XBRL financial statements (exact numbers, directly from TenK)
    xbrl_block = _extract_xbrl_from_tenk(tenk)

    # Targeted qualitative sections — only what Claude actually needs
    section_specs = [
        ("business",                      "ITEM 1 — BUSINESS"),
        ("risk_factors",                  "ITEM 1A — RISK FACTORS"),
        ("management_discussion",         "ITEM 7 — MD&A"),
        ("directors_officers_and_governance", "ITEM 10 — DIRECTORS, OFFICERS & GOVERNANCE"),
    ]

    section_parts = []
    for attr, label in section_specs:
        try:
            content = getattr(tenk, attr, None)
            if content and isinstance(content, str) and len(content) > 200:
                # Cap each section individually so no single item dominates
                section_parts.append(f"=== {label} ===\n{content[:_SECTION_MAX]}")
        except Exception:
            continue

    if not xbrl_block and not section_parts:
        return ""

    parts = []
    if xbrl_block:
        parts.append(xbrl_block)
    parts.extend(section_parts)
    return "\n\n".join(parts)


def _extract_xbrl_from_tenk(tenk) -> str:
    """Render XBRL financial statements directly from the TenK object.
    TenK exposes income_statement, balance_sheet, cash_flow_statement as
    Statement objects — no separate xbrl() call required.
    """
    statement_attrs = [
        ("income_statement",    "INCOME STATEMENT"),
        ("balance_sheet",       "BALANCE SHEET"),
        ("cash_flow_statement", "CASH FLOW STATEMENT"),
    ]

    sections = []
    for attr, _label in statement_attrs:
        try:
            stmt = getattr(tenk, attr, None)
            if stmt:
                rendered = str(stmt)
                if rendered and len(rendered) > 100:
                    sections.append(rendered)
        except Exception:
            continue

    if not sections:
        return ""

    header = (
        "=== VERIFIED XBRL FINANCIALS ===\n"
        "Exact figures extracted from the filing's structured XBRL data. "
        "Use these numbers verbatim for all financial metrics.\n"
    )
    return header + "\n\n".join(sections) + "\n=== END XBRL FINANCIALS ==="


# ---------------------------------------------------------------------------
# Fallback XBRL extraction (used when TenK is unavailable)
# ---------------------------------------------------------------------------

def _extract_xbrl_block_from_filing(filing) -> str:
    """Fallback: extract XBRL via filing.xbrl() when filing.obj() is unavailable."""
    try:
        xbrl = filing.xbrl()
        if xbrl is None:
            return ""
    except Exception:
        return ""

    sections = []
    for stmt_type in ("IncomeStatement", "BalanceSheet", "CashFlowStatement"):
        try:
            meta = xbrl.get_statement_by_type(stmt_type)
            if not meta:
                continue
            role = meta.get("role")
            rendered = xbrl.render_statement(role)
            if rendered:
                sections.append(str(rendered))
        except Exception:
            continue

    if not sections:
        return ""

    header = (
        "=== VERIFIED XBRL FINANCIALS ===\n"
        "Exact figures extracted from the filing's structured XBRL data. "
        "Use these numbers verbatim for all financial metrics.\n"
    )
    return header + "\n\n".join(sections) + "\n=== END XBRL FINANCIALS ==="


# ---------------------------------------------------------------------------
# Markdown fallback truncation
# ---------------------------------------------------------------------------

def _truncate(text: str, max_chars: int = MAX_CHARS) -> str:
    """Return up to max_chars of the filing, always including the financial
    statements section even when it appears deep in a large document.

    Strategy:
    1. If text fits within max_chars, return it as-is.
    2. Locate the financial statements section using common section headers.
    3. Allocate the first 40% of the budget to front matter and the remaining
       60% starting from the financial statements section.
    4. If no financial section is found, fall back to simple head-truncation.
    """
    if len(text) <= max_chars:
        return text

    text_lower = text.lower()

    fin_start = -1
    for marker in _FIN_MARKERS:
        idx = text_lower.find(marker)
        min_pos = len(text) // 20  # skip table-of-contents hits in first 5%
        if idx > min_pos:
            fin_start = max(0, idx - 300)
            break

    if fin_start > 0:
        front_budget = int(max_chars * 0.40)
        fin_budget   = max_chars - front_budget
        front_text   = text[:front_budget]
        fin_text     = text[fin_start : fin_start + fin_budget]

        if fin_start > front_budget:
            skipped = fin_start - front_budget
            return (
                front_text
                + f"\n\n[... {skipped:,} characters omitted — financial statements follow ...]\n\n"
                + fin_text
                + "\n\n[Filing truncated — front matter + financial statements shown]"
            )

    clip     = text[:max_chars]
    boundary = clip.rfind("\n\n")
    if boundary > max_chars * 0.90:
        clip = clip[:boundary]
    return clip + "\n\n[Filing truncated — showing first portion for analysis]"
