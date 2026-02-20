# CLAUDE.md — Project & Library Reference

## Project: Financial Report Generator
Streamlit app that fetches SEC 10-K filings and generates institutional equity research reports via Claude Sonnet. Outputs a structured JSON report and a ReportLab PDF.

**Files:**
- `app.py` — Streamlit UI (report display, save/compare, PDF download)
- `claude_analyzer.py` — Sends 10-K text to Claude, parses JSON response
- `edgar_fetcher.py` — SEC EDGAR filing retrieval and text extraction
- `pdf_generator.py` — ReportLab PDF generation
- `requirements.txt` — Dependencies

---

## edgartools — Reference Guide

**Version:** 5.16.2+ | **Install:** `pip install edgartools` | **License:** MIT

### Identity Setup (Required — SEC rule)
```python
from edgar import set_identity
set_identity("Name email@domain.com")
# OR via env var: EDGAR_IDENTITY="Name email@domain.com"
```
Must be set before any EDGAR requests. SEC requires a user-agent identity.

---

### Core Pattern
```python
from edgar import Company

company = Company("AAPL")       # ticker or CIK int
filing  = company.latest_tenk  # most recent 10-K
filing  = company.latest_tenq  # most recent 10-Q
```

---

### Getting Filings
```python
# All 10-K filings for a company
filings = company.get_filings(form="10-K")

# Specific year
filings = company.get_filings(form="10-K", year=2024)

# Date range
filings = company.get_filings(filing_date="2024-01-01:2024-12-31")

# Cross-company search (1 req per quarter)
from edgar import get_filings
filings = get_filings(year=2024, quarter=1, form="10-K")

# By accession number
from edgar import get_by_accession_number
filing = get_by_accession_number("0000320193-24-000123")
```

**Filtering kwargs:** `form`, `year`, `quarter`, `filing_date`, `amendments`, `is_xbrl`, `is_inline_xbrl`

---

### Filing Content Access
```python
filing.text()       # plain text — fast, no formatting
filing.markdown()   # LLM-optimized markdown — BEST for AI input
filing.html()       # raw HTML
filing.xml()        # raw XML/SGML

# Form-specific structured object
tenk = filing.obj() # returns TenK, TenQ, EightK, ThirteenF, etc.

# Attachments/exhibits
filing.documents    # Attachments collection
filing.attachments  # same
```

**Key insight:** `filing.markdown()` strips boilerplate, preserves structure. Much cleaner than manual BeautifulSoup extraction for LLM input.

---

### XBRL Financial Statements (Structured Numbers)
```python
xbrl = filing.xbrl()

# Returns pandas DataFrames
xbrl.balance_sheet()
xbrl.income_statement()
xbrl.cash_flow_statement()

# List what statements are available
xbrl.list_statement_definitions()

# Get specific statement
xbrl.get_statement("Statement of operations")

# Raw fact query
xbrl.get_facts(concept="NetIncomeLoss", period="2024-12-31")

# Multi-period stitching (for trend analysis)
from edgar import XBRLS
xbrls = XBRLS([f.xbrl() for f in filings])
xbrls.income_statements()   # all periods combined
xbrls.balance_sheets()
```

**Key insight:** XBRL gives exact numbers directly from the filing — eliminates AI hallucination risk on financial metrics. Not all filings have XBRL (older ones may not). Always guard with try/except.

---

### Filing Metadata
```python
filing.accession_number
filing.cik
filing.company_name
filing.form_type
filing.filing_date     # datetime
filing.report_date     # period end date
filing.period_date     # same as report_date
filing.url             # EDGAR filing index URL
filing.document_url    # primary document URL
```

### Company Metadata
```python
company.name
company.cik
company.ticker
company.exchange
company.industry
company.sic_code
company.fiscal_year_end
company.shares_outstanding
```

---

### Insider Trading & Ownership
```python
# Form 4 — insider transactions
from edgar import get_insider_transaction_filings
insider_filings = get_insider_transaction_filings(form="4", year=2024)
form4 = filing.obj()
for txn in form4.transactions:
    txn.owner, txn.shares, txn.price, txn.transaction_type  # "B"/"S"/"X"

# 13F — institutional holdings
from edgar import get_portfolio_holding_filings
thirteenf = filing.obj()
for h in thirteenf.holdings:
    h.name_of_issuer, h.cusip, h.shares, h.value
```

---

### Rate Limiting & Performance
```python
from edgar import set_rate_limit, use_local_storage

set_rate_limit(9)           # SEC max is 10/sec; 9 is safe default
use_local_storage(True)     # Cache filings locally — big perf win on re-runs
```

**Company-specific `get_filings()` = 1 HTTP request** (very efficient).
**Cross-company `get_filings()` = 1 request per quarter** (4 for a full year).

---

### Error Handling Patterns
```python
from edgar import Company
from edgar.exceptions import CompanyNotFoundError  # if available

try:
    company = Company(ticker)
except Exception:
    raise ValueError(f"Ticker '{ticker}' not found in SEC EDGAR")

# XBRL may not exist for all filings
try:
    xbrl = filing.xbrl()
    bs = xbrl.balance_sheet()
except Exception:
    bs = None  # fall back to text extraction
```

---

### MCP Integration (for future Claude Desktop use)
```bash
pip install "edgartools[ai]"
```
Five MCP tools: `edgar_company`, `edgar_search`, `edgar_filing`, `edgar_compare`, `edgar_ownership`.
Add to Claude Desktop config with `EDGAR_IDENTITY` env var.

---

### edgartools vs sec-edgar-downloader (quick reference)

| Need | Use |
|---|---|
| Just download raw filing files | sec-edgar-downloader |
| Clean text for LLM input | `edgartools` — `filing.markdown()` |
| Exact financial figures (no AI extraction) | `edgartools` — `filing.xbrl()` |
| Structured form data (TenK sections, 13F holdings, Form 4) | `edgartools` — `filing.obj()` |
| Cross-company search by date/quarter | `edgartools` — `get_filings()` |

---

### Common Gotchas
1. **Identity must be set before any request** — otherwise SEC returns 403
2. **XBRL not available on all filings** — older filings, some smaller companies; always try/except
3. **`filing.obj()` returns None** if form type isn't recognized — check before use
4. **Rate limit is per-process** — if running parallel workers, divide by worker count
5. **`company.latest_tenk`** returns the most recent 10-K; use `get_filings(form="10-K")` to get a list
6. **`filing.markdown()`** can be slow on very large filings — consider truncating for LLM context windows
