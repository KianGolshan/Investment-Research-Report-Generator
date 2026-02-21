# Financial Report Generator

An AI-powered equity research tool that fetches SEC filings directly from EDGAR and generates institutional-grade analyst reports — complete with structured financial data, qualitative analysis, a BUY/HOLD/SELL rating, and a downloadable PDF.

Built with [Claude Sonnet](https://www.anthropic.com/claude) (Anthropic), [edgartools](https://github.com/dgunning/edgartools), and [Streamlit](https://streamlit.io).

---

## What It Does

Enter any US stock ticker, select a filing type and period, and the app:

1. Fetches the **10-K** or **10-Q** filing directly from SEC EDGAR
2. Extracts structured financial data from **XBRL** — no AI number-hallucination
3. Sends targeted qualitative sections to **Claude Sonnet** for analysis
4. Returns a complete equity research report covering every standard section
5. Renders the report in a **tabbed web UI** and exports a **PDF** styled after Goldman Sachs / Morgan Stanley research notes

---

## Features

### Filing Support

- **10-K Annual Reports** — full annual analysis, up to 4 years of history, 3-year revenue CAGR, complete business and governance sections
- **10-Q Quarterly Reports** — fast quarterly earnings updates, up to 8 quarters of history (2 years), focused on MD&A and sequential trends
- **Filing-type toggle** in the sidebar — search results and session state reset automatically when switching between annual and quarterly

### Financial Data Extraction (XBRL — No AI Hallucination)

All financial metrics are extracted programmatically from XBRL structured data before Claude is called. This eliminates the risk of AI-hallucinated numbers entirely — Claude only handles the qualitative writing.

Metrics extracted directly from XBRL:

| Category | Metrics |
|---|---|
| **Income Statement** | Revenue, Revenue Growth YoY, Gross Profit, Gross Margin, EBITDA, EBITDA Margin, Operating Income, Operating Margin, Net Income, Net Margin, EPS (Diluted), EPS Growth YoY, 3-Year Revenue CAGR *(10-K only)* |
| **Cash Flow** | Operating Cash Flow, Capital Expenditures, Free Cash Flow, FCF Margin, FCF Conversion, Dividends Paid, Share Repurchases |
| **Balance Sheet** | Cash & Equivalents, Total Debt, Net Debt/(Cash), Total Assets, Shareholders' Equity, Debt/Equity, Current Ratio, Return on Equity, Return on Assets |
| **Valuation** | Shares Outstanding (diluted); market-price-dependent multiples noted as requiring current stock price |
| **Derived** | EBITDA (Operating Income + D&A), FCF (OCF − CapEx), Net Debt/Cash, all margin and ratio calculations |

### AI Qualitative Analysis (Claude Sonnet)

Claude handles only the qualitative sections — it receives the pre-extracted metrics as a reference block and writes with accurate figures, without re-extracting them from raw text.

**10-K input sections sent to Claude:**
- Item 1 — Business (overview, segments, products, geographic exposure)
- Item 1A — Risk Factors
- Item 7 — MD&A (financial narrative, outlook, strategic discussion)
- Item 10 — Directors, Officers & Governance

**10-Q input sections sent to Claude:**
- Part I Item 2 — MD&A (quarterly results, segment performance, liquidity)
- Part II Item 1A — Risk Factors (material updates; often absent if unchanged from prior filing)

### Report Sections

Every report covers all of the following:

| Section | Contents |
|---|---|
| **Investment Highlights** | 5 top-line bullet points summarizing the investment case |
| **Executive Summary** | Concise investment narrative with key financials woven in |
| **Business Description** | Overview, business segments, key products/services, geographic exposure, headcount |
| **Financial Performance** | Full income statement metrics with YoY growth and margins |
| **Balance Sheet** | Liquidity, leverage, and capital structure metrics |
| **Cash Flow** | Operating cash flow, free cash flow, dividends, buybacks |
| **Valuation Context** | Shares outstanding; market-price-dependent multiples flagged |
| **Investment Thesis** | Structured bull case, bear case, and near-term catalysts |
| **Competitive Positioning** | Market position, competitive advantages, key competitors, industry dynamics, barriers to entry |
| **Risk Factors** | Categorized across macro/market, competitive, operational, financial, regulatory/legal |
| **ESG Highlights** | Sustainability and governance disclosures from the filing |
| **Management Assessment** | Leadership quality and capital allocation evaluation |
| **Rating & Conviction** | BUY / HOLD / SELL with detailed rationale and key risks to the rating |

### Analyst Rating System

- **BUY** — Durable competitive advantages, improving fundamentals, strong FCF, attractive risk/reward
- **HOLD** — Mixed signals, fair valuation, limited catalysts, or identifiable execution risk
- **SELL** — Deteriorating fundamentals, unsustainable leverage, or structural competitive headwinds

### Web UI

- **5-tab layout** — Overview · Financials · Investment Thesis · Risk Factors · Competitive
- **KPI strip** — Revenue, Revenue Growth, Gross Margin, EBITDA Margin, EPS (Diluted), and Free Cash Flow displayed at the top of every report
- **Cover banner** — company name, sector, industry, ticker, period label, direct SEC EDGAR filing link, and color-coded rating badge
- **Financials tab audit link** — direct link to the source filing so every figure can be verified against the primary document
- **Color-coded rating** — green (BUY), amber (HOLD), red (SELL) throughout the UI

### Save & Compare

- **Save reports** — store any generated report with a custom name (saved as JSON to disk)
- **Load saved reports** — restore previously saved reports instantly without re-fetching from EDGAR or re-calling Claude
- **Delete saved reports** — manage your report library from the sidebar
- **Side-by-side comparison** — select any two saved reports and compare Income Statement, Balance Sheet, Cash Flow, and Ratings in a structured table view

### PDF Export

One-click PDF download styled after institutional equity research notes:

- Navy/gold color scheme (Goldman Sachs–inspired palette)
- Cover page with company name, ticker, sector, fiscal year, and color-coded rating badge
- Investment highlights in a gold-accent callout box
- Key financials snapshot table
- Full financial tables — Income Statement, Balance Sheet, Cash Flow, Valuation Context
- Bull/Bear case panels side-by-side
- Risk factors broken down by category
- ESG & Management section
- Rating & Conviction card with color-coded border
- Source attribution and SEC disclaimer footnote
- Page header (EQUITY RESEARCH + date) and AI disclaimer footer on every page

### Performance & Caching

- **Disk cache** (`edgartools` local storage) — first fetch ~5s, subsequent fetches near-instant
- **In-process module-level caches** — filing objects, structured objects (TenK/TenQ), extracted text, and financial metrics are all cached in memory for the duration of the Streamlit session; switching tabs or regenerating never re-fetches EDGAR
- **Cache keys include form type** — 10-K and 10-Q caches for the same accession number are stored independently

### Token Efficiency

The qualitative-only mode (active whenever XBRL extraction succeeds) significantly reduces API cost and latency:

| Filing | Input Text | Est. Input Tokens | Est. Output Tokens | Approx. Cost |
|---|---|---|---|---|
| 10-K | ~120K chars | ~27K tokens | ~10K tokens | ~$0.23 |
| 10-Q | ~18K chars | ~6K tokens | ~6K tokens | ~$0.10 |

10-Q reports are ~55% cheaper and noticeably faster than 10-K reports. In both cases, XBRL pre-extraction reduces output tokens by ~45% compared to having Claude extract financial figures itself.

---

## How It Works

```
Ticker + Form Type
      │
      ▼
SEC EDGAR (edgartools)
  ├── company.get_filings(form="10-K" | "10-Q")
  ├── filing.obj()  →  TenK / TenQ structured object
  │     ├── XBRL: income_statement, balance_sheet, cash_flow_statement
  │     └── Sections:
  │           10-K: business, risk_factors, MD&A, governance
  │           10-Q: get_item_with_part("I","2") MD&A, ("II","1A") Risk Factors
  │
  ├── extract_financials()  →  ~36 pre-computed metrics from XBRL DataFrames
  └── extract_filing_text()  →  targeted qualitative text only
            │
            ▼
      Claude Sonnet (Anthropic API)
        ├── System prompt: qualitative-only analyst role + pre-extracted metrics reference
        ├── Input: filing sections (~18K chars for 10-Q, ~120K for 10-K)
        └── Output: structured JSON (qualitative fields only)
            │
            ▼
      _merge_financials()
        └── inject XBRL-extracted figures into Claude's qualitative JSON
            │
            ▼
      Streamlit UI  +  ReportLab PDF
```

---

## Setup

### 1. Clone and install

```bash
git clone https://github.com/your-username/financial-report-generator.git
cd financial-report-generator
pip install -r requirements.txt
```

### 2. Configure API keys

Create a `.env` file in the project root:

```env
ANTHROPIC_API_KEY=your_anthropic_api_key_here
EDGAR_IDENTITY=Your Name your@email.com
```

- **`ANTHROPIC_API_KEY`** — get one at [console.anthropic.com](https://console.anthropic.com)
- **`EDGAR_IDENTITY`** — required by SEC EDGAR's fair access policy; any real name and email address. See [SEC developer FAQ](https://www.sec.gov/os/webmaster-faq#developers).

### 3. Run

```bash
streamlit run app.py
```

Open [http://localhost:8501](http://localhost:8501) in your browser.

---

## Usage

1. **Enter a ticker** in the sidebar — e.g. `AAPL`, `MSFT`, `NVDA`, `TSLA`
2. **Select filing type** — `10-K Annual` or `10-Q Quarterly`
3. **Click "Find Filings"** — fetches available periods from SEC EDGAR
4. **Select a period** from the dropdown (up to 4 annual or 8 quarterly periods)
5. **Click "Generate Report"** — three status steps show progress:
   - Extracting filing text
   - Pre-extracting financial metrics from XBRL
   - Analyzing with Claude Sonnet
6. **Browse the report** across 5 tabs in the web UI
7. **Download the PDF** with one click at the bottom of the page
8. **Save the report** using the expander at the top to store it for comparison later

---

## Project Structure

```
financial-report-generator/
├── app.py               # Streamlit UI — report display, save/compare, PDF download
├── claude_analyzer.py   # Claude API — analyze_10k(), analyze_10q(), JSON parsing
├── edgar_fetcher.py     # SEC EDGAR — search, XBRL extraction, text extraction
├── pdf_generator.py     # ReportLab PDF — institutional layout and styling
├── requirements.txt     # Python dependencies
├── .env                 # API keys (not committed)
└── saved_reports/       # Saved report JSON files (auto-created on first save)
```

---

## Dependencies

| Package | Version | Purpose |
|---|---|---|
| `anthropic` | ≥ 0.40.0 | Claude Sonnet API client |
| `streamlit` | ≥ 1.28.0 | Web UI framework |
| `edgartools` | ≥ 5.16.0 | SEC EDGAR filing retrieval and XBRL parsing |
| `reportlab` | ≥ 4.0.0 | PDF generation |
| `python-dotenv` | ≥ 1.0.0 | Environment variable loading |
| `json-repair` | ≥ 0.20.0 | Robust JSON parsing with progressive fallback repair |

Python 3.10+ recommended.

---

## Notes

- **Valuation multiples** (P/E, EV/EBITDA, Price/FCF, etc.) require a current stock price not present in SEC filings. These are flagged as "requires current market price" in both the UI and PDF.
- **XBRL availability** — XBRL structured data is available for the vast majority of US public company filings from 2009 onward. If XBRL extraction fails for a filing, the system falls back to full markdown text analysis via Claude.
- **Very large filings** — the fallback text path intelligently truncates to prioritize financial statements, so analysis remains meaningful even when the full filing exceeds context limits.
- **10-Q Risk Factors** — many 10-Q filings omit Item 1A with a note that risks are unchanged from the most recent 10-K. The tool handles this gracefully.

---

## Disclaimer

This tool generates AI-assisted research from public SEC filings for informational and educational purposes only. It does not constitute investment advice. All figures should be verified against the primary SEC filing before any investment decision. AI-generated analysis may contain errors or omissions.
