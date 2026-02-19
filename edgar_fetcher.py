"""
edgar_fetcher.py
Downloads and parses SEC 10-K filings.  Designed to be called in two steps:
  1. search_filings(ticker, download_dir)  → list of filing metadata dicts
  2. extract_filing_text(filing_dir)       → str (cleaned 10-K body text)
The download_dir must be managed by the caller (store in session_state, clean up on ticker change).
"""

import re
from datetime import datetime
from pathlib import Path
from typing import Optional

import requests
from bs4 import BeautifulSoup
from sec_edgar_downloader import Downloader

MAX_CHARS = 400_000  # ~100 K tokens — large enough to capture financial statements deep in 10-K

# Text markers used to locate financial statements inside a filing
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

_EDGAR_HEADERS = {
    "User-Agent": "FinancialReportGenerator reports@example.com",
    "Accept-Encoding": "gzip, deflate",
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def search_filings(ticker: str, download_dir: str) -> list[dict]:
    ticker = ticker.upper().strip()

    # ── 1. Fetch authoritative metadata from EDGAR ──────────────────────────
    cik, company_name, api_meta = _edgar_api_metadata(ticker)

    # ── 2. Download filing documents via sec-edgar-downloader ───────────────
    dl = Downloader("FinancialReportGenerator", "reports@example.com", download_dir)
    try:
        num = dl.get("10-K", ticker, limit=4)
    except Exception as exc:
        raise ValueError(f"Failed to download filings for '{ticker}': {exc}") from exc

    if num == 0:
        raise ValueError(
            f"No 10-K filings downloaded for '{ticker}'. "
            "Verify the ticker is correct and listed on a US exchange."
        )

    base = Path(download_dir) / "sec-edgar-filings" / ticker / "10-K"
    if not base.exists():
        raise ValueError(f"Filing directory not found for '{ticker}'.")

    accession_dirs = sorted([d for d in base.iterdir() if d.is_dir()], reverse=True)

    # ── 3. Combine downloaded dirs with API metadata ─────────────────────────
    filings = []
    for acc_dir in accession_dirs:
        dir_name = acc_dir.name  # e.g. "0000320193-24-000123"

        # Match by accession number (API returns same dash-separated format)
        meta = next((m for m in api_meta if m["accession"] == dir_name), None)
        if meta:
            period_str = meta["period"]  # YYYYMMDD
            filed_str  = meta["filed"]   # YYYYMMDD
        else:
            # Fallback: try parsing local file header
            hdr = _read_filing_header(acc_dir)
            period_str = hdr.get("period", "")
            filed_str  = hdr.get("filed", "")

        fy         = _extract_year(period_str)
        period_fmt = _format_date(period_str)
        filed_fmt  = _format_date(filed_str, short=True)

        label = f"FY {fy}  —  Year ended {period_fmt}" if fy else period_fmt
        if filed_fmt != "Unknown":
            label += f"  (Filed {filed_fmt})"

        # Build direct link to EDGAR filing index
        accession_nodash = dir_name.replace("-", "")
        filing_url = (
            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession_nodash}/"
        )

        filings.append({
            "accession_id":     dir_name,
            "period":           period_str,
            "period_formatted": period_fmt,
            "filed_formatted":  filed_fmt,
            "fiscal_year":      fy or "",
            "label":            label,
            "directory":        str(acc_dir),
            "company_name":     company_name,
            "cik":              cik,
            "filing_url":       filing_url,
        })

    return filings


# ---------------------------------------------------------------------------
# EDGAR REST API helpers
# ---------------------------------------------------------------------------

def _edgar_api_metadata(ticker: str) -> tuple[str, str, list[dict]]:
    # Step 1: ticker → CIK
    try:
        resp = requests.get(
            "https://www.sec.gov/files/company_tickers.json",
            headers=_EDGAR_HEADERS, timeout=10,
        )
        resp.raise_for_status()
    except Exception as exc:
        raise ValueError(f"Could not reach SEC EDGAR: {exc}") from exc

    cik = None
    for entry in resp.json().values():
        if entry.get("ticker", "").upper() == ticker.upper():
            cik = str(entry["cik_str"])
            break
    if not cik:
        raise ValueError(f"Ticker '{ticker}' not found in SEC EDGAR.")

    # Step 2: CIK → submission metadata
    try:
        resp = requests.get(
            f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json",
            headers=_EDGAR_HEADERS, timeout=10,
        )
        resp.raise_for_status()
    except Exception as exc:
        raise ValueError(f"Could not fetch EDGAR submissions for CIK {cik}: {exc}") from exc

    data        = resp.json()
    company_name = data.get("name", "")
    recent      = data.get("filings", {}).get("recent", {})
    forms        = recent.get("form", [])
    # FIX: The EDGAR API uses "reportDate", not "periodOfReport"
    periods      = recent.get("reportDate", [])
    filed_dates  = recent.get("filingDate", [])
    accessions   = recent.get("accessionNumber", [])

    results = []
    for form, period, filed, accnum in zip(forms, periods, filed_dates, accessions):
        if form == "10-K":
            results.append({
                "accession": accnum,                       # "XXXXXXXXXX-YY-ZZZZZZ"
                "period":    period.replace("-", ""),      # "YYYYMMDD"
                "filed":     filed.replace("-", ""),       # "YYYYMMDD"
            })
        if len(results) >= 4:
            break

    return cik, company_name, results


# ---------------------------------------------------------------------------
# Internal file-parsing helpers (fallback only)
# ---------------------------------------------------------------------------

def _read_filing_header(directory: Path) -> dict:
    full_sub = directory / "full-submission.txt"
    if not full_sub.exists():
        return {}
    try:
        with open(full_sub, "r", encoding="utf-8", errors="ignore") as f:
            header = f.read(8192)

        def _find(pattern: str) -> str:
            m = re.search(pattern, header)
            return m.group(1).strip() if m else ""

        # FIX: Use the correct header field names from SEC EDGAR full-submission.txt format.
        # The actual format is:
        #   CONFORMED PERIOD OF REPORT:\t20240928
        #   FILED AS OF DATE:\t\t20241101
        # The old patterns used XML-style tags (<PERIOD-OF-REPORT>) which do not appear
        # in the actual file.
        return {
            "period": _find(r"CONFORMED PERIOD OF REPORT:\s+(\d{8})"),
            "filed":  _find(r"FILED AS OF DATE:\s+(\d{8})"),
            "company_name": _find(r"CONFORMED NAME:\s+(.+)"),
        }
    except Exception:
        return {}


def _format_date(date_str: str, short: bool = False) -> str:
    if not date_str or len(date_str) != 8:
        return "Unknown"
    try:
        dt = datetime.strptime(date_str, "%Y%m%d")
        return dt.strftime("%b %Y") if short else dt.strftime("%B %d, %Y")
    except ValueError:
        return date_str


def _extract_year(period_str: str) -> Optional[str]:
    return period_str[:4] if len(period_str) >= 4 else None


def _extract_text(directory: Path) -> str:
    all_files = [f for f in directory.iterdir() if f.is_file()]

    html_files = sorted(
        [
            f for f in all_files
            if f.suffix.lower() in {".htm", ".html"}
            and not any(x in f.name.lower() for x in ("ex-", "_ex", "exhibit", "index", "r1.", "r2.", "r3."))
        ],
        key=lambda f: f.stat().st_size,
        reverse=True,
    )
    for hf in html_files:
        text = _html_to_text(hf)
        if len(text) > 5_000:
            return _truncate(text)

    full_sub = directory / "full-submission.txt"
    if full_sub.exists():
        text = _parse_full_submission(full_sub)
        if text:
            return _truncate(text)

    for tf in sorted([f for f in all_files if f.suffix.lower() == ".txt"],
                     key=lambda f: f.stat().st_size, reverse=True):
        text = _html_to_text(tf)
        if len(text) > 5_000:
            return _truncate(text)

    return ""


def extract_filing_text(filing_dir: str) -> str:
    text = _extract_text(Path(filing_dir))
    if not text:
        raise ValueError("Could not extract readable text from this filing.")
    return text


def _html_to_text(filepath: Path) -> str:
    try:
        raw = filepath.read_text(encoding="utf-8", errors="ignore")
        if "<html" in raw[:2000].lower():
            soup = BeautifulSoup(raw, "lxml")
            for tag in soup(["script", "style", "meta", "link", "noscript"]):
                tag.decompose()
            text = soup.get_text(separator="\n", strip=True)
        else:
            text = raw
        return re.sub(r"\n{3,}", "\n\n", text).strip()
    except Exception:
        return ""


def _parse_full_submission(filepath: Path) -> str:
    try:
        content = filepath.read_text(encoding="utf-8", errors="ignore")
        for match in re.finditer(
            r"<DOCUMENT>\s*<TYPE>10-K.*?<TEXT>(.*?)</TEXT>",
            content,
            re.DOTALL | re.IGNORECASE,
        ):
            raw = match.group(1).strip()
            if "<html" in raw[:500].lower():
                soup = BeautifulSoup(raw, "lxml")
                for tag in soup(["script", "style", "meta", "link"]):
                    tag.decompose()
                return re.sub(r"\n{3,}", "\n\n", soup.get_text(separator="\n", strip=True))
            return re.sub(r"\n{3,}", "\n\n", raw).strip()
    except Exception:
        return ""
    return ""


def _truncate(text: str, max_chars: int = MAX_CHARS) -> str:
    """Return up to max_chars of the filing, always including the financial
    statements section even when it appears deep in a large document.

    Strategy:
    1. If text fits within max_chars, return it as-is.
    2. Otherwise, locate the financial statements section using common headers.
    3. Allocate the first 40% of the budget to front matter (business/risk) and
       the remaining 60% starting from the financial statements section.
    4. If no financial section is found, fall back to a simple head-truncation.
    """
    if len(text) <= max_chars:
        return text

    text_lower = text.lower()

    # Search for the financial statements section
    fin_start = -1
    for marker in _FIN_MARKERS:
        idx = text_lower.find(marker)
        # Skip hits in the first 5 % of text (likely table-of-contents mentions)
        min_pos = len(text) // 20
        if idx > min_pos:
            fin_start = max(0, idx - 300)   # include a little context before the header
            break

    if fin_start > 0:
        front_budget = int(max_chars * 0.40)
        fin_budget   = max_chars - front_budget

        front_text = text[:front_budget]
        fin_text   = text[fin_start : fin_start + fin_budget]

        if fin_start > front_budget:
            # Financial statements fall outside the front portion — splice them in
            skipped = fin_start - front_budget
            return (
                front_text
                + f"\n\n[... {skipped:,} characters of middle filing omitted"
                f" — financial statements follow ...]\n\n"
                + fin_text
                + "\n\n[Filing truncated — front matter + financial statements shown]"
            )
        # Financial statements are already inside the front portion; just truncate normally

    # Fallback: simple head truncation, break on a paragraph boundary
    clip = text[:max_chars]
    boundary = clip.rfind("\n\n")
    if boundary > max_chars * 0.90:
        clip = clip[:boundary]
    return clip + "\n\n[Filing truncated — showing first portion for analysis]"
