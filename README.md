# Equity Research Report Generator

> AI-powered equity research platform that transforms SEC EDGAR filings into institutional-quality analyst reports — with a multi-year Risk Factor Evolution Tracker.

Built with **[Claude Sonnet](https://www.anthropic.com/claude)** (Anthropic), **[edgartools](https://github.com/dgunning/edgartools)**, and **[Streamlit](https://streamlit.io)**.

---

## What It Does

Enter any US-listed stock ticker, select a filing type and period, and the platform:

1. Fetches the **10-K or 10-Q** filing directly from SEC EDGAR
2. Extracts structured financial data from **XBRL** — eliminating AI number-hallucination entirely
3. Sends targeted qualitative sections to **Claude Sonnet** for investment-grade analysis
4. Returns a complete equity research report across every standard institutional section
5. Renders the report in a **five-tab web UI** and exports a **formatted PDF** styled after Goldman Sachs and Morgan Stanley research notes

The **Risk Factor Evolution Tracker** goes further — analyzing how a company's disclosed risks have shifted across up to 10 years of annual filings, with year-over-year diffs, longitudinal theme tracking, and a category × year risk heatmap.

---

## Features

### 10-K Annual Reports

Full institutional research notes from annual filings, covering:

| Section | Contents |
|---|---|
| **Investment Highlights** | Five top-line bullets summarizing the investment case |
| **Executive Summary** | Investment narrative with key figures woven in |
| **Business Description** | Segments, key products and services, geographic exposure, headcount |
| **Income Statement** | Revenue, growth, gross/EBITDA/operating/net margins, EPS, 3-year CAGR |
| **Balance Sheet** | Cash, debt, net debt/cash, assets, equity, leverage and liquidity ratios |
| **Cash Flow** | Operating cash flow, capex, free cash flow, FCF margin, dividends, buybacks |
| **Valuation Context** | Shares outstanding; market-price-dependent multiples computed at fiscal year-end close |
| **Investment Thesis** | Structured bull case, bear case, and near-term catalysts |
| **Competitive Positioning** | Market position, competitive advantages, key competitors, industry dynamics, barriers to entry |
| **Risk Factors** | Categorized across Macro, Competitive, Operational, Financial, Regulatory |
| **ESG & Management** | Sustainability disclosures and leadership/capital allocation assessment |
| **Rating & Conviction** | BUY / HOLD / SELL with written rationale and key risks to the rating |

### 10-Q Quarterly Reports

Quarterly earnings updates focused on period-over-period narrative:

- MD&A analysis — sequential trends, management tone, guidance signals
- Risk factor updates — material changes from the prior 10-K
- Same financial structure as annual reports, tuned for quarterly cadence
- Up to 8 quarters of filing history (2 years)
- ~55% lower API cost than 10-K reports due to shorter input sections

### XBRL Financial Extraction — No AI Hallucination on Numbers

All financial metrics are extracted programmatically from XBRL structured data *before* Claude is called. Claude only writes qualitative prose — it never extracts numbers from raw text.

Metrics extracted directly from XBRL:

| Statement | Metrics |
|---|---|
| **Income Statement** | Revenue, Revenue Growth YoY, Gross Profit & Margin, EBITDA & Margin, Operating Income & Margin, Net Income & Margin, EPS (Diluted), EPS Growth YoY, 3-Year Revenue CAGR |
| **Cash Flow** | Operating Cash Flow, CapEx, Free Cash Flow, FCF Margin, FCF Conversion, Dividends Paid, Share Repurchases |
| **Balance Sheet** | Cash & Equivalents, Total Debt, Net Debt/(Cash), Total Assets, Shareholders' Equity, Debt/Equity, Current Ratio, Return on Equity, Return on Assets |
| **Valuation** | Diluted shares outstanding; P/E, EV/EBITDA, EV/Revenue, P/FCF, P/Book computed at fiscal year-end closing price via yfinance |

### Analyst Rating System

- **BUY** — Durable competitive advantages, improving fundamentals, strong free cash flow, attractive risk/reward
- **HOLD** — Mixed signals, fair valuation, limited near-term catalysts, or identifiable execution risk
- **SELL** — Deteriorating fundamentals, unsustainable leverage, or structural competitive headwinds

---

## Risk Factor Evolution Tracker

The most technically differentiated feature. Rather than reading a single year's risk factors in isolation, this module analyzes how a company's disclosed risks have shifted across up to 10 years of annual filings.

### Four-Panel Analysis

| Tab | What It Shows |
|---|---|
| **Summary** | Overall risk trajectory, year-by-year risk count breakdown, executive summary, and persistent risks present across all years |
| **Year-over-Year** | For any selected adjacent year pair: new risks added, risks removed, risks that escalated in severity, risks that de-escalated |
| **Themes** | Longitudinal patterns — emerging themes growing in prominence vs. fading themes receding over the period |
| **Heatmap** | Category × year risk intensity grid (1–4 scale) across all eight risk categories |

### Eight Risk Categories Tracked

- **Macro / Market** — interest rates, inflation, currency, recession risk
- **Regulatory / Legal** — regulation, litigation, enforcement, antitrust
- **Technology / Cyber** — cybersecurity, data privacy, AI risk, system failure
- **Competitive** — market share, pricing pressure, new entrants, disruption
- **Operational** — supply chain, talent, third-party dependencies, business continuity
- **Financial** — leverage, liquidity, covenant risk, capital access
- **Geopolitical** — sanctions, tariffs, trade policy, export controls
- **Climate / ESG** — environmental risk, sustainability mandates, weather exposure

### Token-Optimized Pipeline

Raw 10-K risk sections run 20,000–50,000 words each. The pipeline compresses this to ~100–200 words per year before Claude ever sees the data:

```
Raw 10-K risk text (20,000–50,000 words per year)
        │
        ▼  Local Python parsing — zero API cost
  Split into individual risk items (regex, 4 strategies)
  Extract title + first two sentences per item
  Keyword-classify into 8 categories
        │
        ▼  ~95% token reduction
  Compressed structured summary (~800 words per year)
        │
        ▼  Single batched Claude Sonnet call (all years at once)
  Full evolution analysis: YoY diffs + themes + heatmap
        │
        ▼  Disk cache (risk_cache/)
  All subsequent views: $0.00
```

**Estimated API cost for a 5-year analysis: ~$0.04–0.06 on the first run.** Every subsequent run for the same ticker reads from disk cache instantly at zero additional cost.

The local compression step uses four parsing strategies in priority order — markdown bold headers, ALL-CAPS lines, numbered items, and paragraph fallback — to robustly handle the formatting variation across companies and filing years.

---

## Save, Compare, and Export

- **Save reports** — name and persist any generated report to disk as JSON
- **Load saved reports** — restore any prior report without re-fetching EDGAR or re-calling Claude
- **Side-by-side comparison** — select any two saved reports and compare Income Statement, Balance Sheet, Cash Flow metrics, and analyst ratings in a structured table
- **PDF export** — download any report as a formatted research note (navy/gold institutional design, cover page, full financial tables, bull/bear panels, rating card, source attribution)

---

## Architecture

```
app.py
  Streamlit UI — sidebar, five-tab report view, compare view,
  risk evolution view (four tabs), PDF download

edgar_fetcher.py
  SEC EDGAR integration via edgartools
  ├── search_filings()        list available filing periods
  ├── extract_filing_text()   targeted section extraction (Item 1, 1A, 7, 10)
  └── extract_financials()    XBRL → ~36 pre-computed financial metrics

claude_analyzer.py
  Anthropic Claude API
  ├── analyze_10k()    annual report synthesis (qualitative-only mode)
  └── analyze_10q()    quarterly update synthesis

risk_tracker.py
  Risk Factor Evolution Tracker
  ├── fetch_and_compress_risk_factors()   local extraction and compression, disk-cached
  └── analyze_risk_evolution()            single batched Sonnet call, disk-cached

pdf_generator.py
  ReportLab PDF — institutional layout, Goldman Sachs–inspired palette
```

**Data flow for a standard report:**

```
Ticker + Filing Type
        │
        ▼
  SEC EDGAR (edgartools)
    company.get_filings() → period list
    filing.obj()          → TenK / TenQ structured object
      ├── XBRL statements  → extract_financials() → ~36 metrics
      └── Narrative sections → extract_filing_text() → qualitative text
        │
        ▼
  Claude Sonnet
    Input:  qualitative sections + pre-extracted metrics as reference
    Output: structured JSON (qualitative fields only)
        │
        ▼
  _merge_financials()
    Inject XBRL figures into Claude's qualitative output
        │
        ▼
  Streamlit UI + ReportLab PDF
```

---

## Performance and Caching

| Layer | Mechanism | Effect |
|---|---|---|
| **EDGAR file cache** | edgartools `use_local_storage(True)` | First fetch ~5–15s; subsequent fetches from disk, near-instant |
| **TenK/TenQ object cache** | Module-level dict keyed by accession number | Parsed filing objects reused across all interactions in a session |
| **Text and financials cache** | Module-level dicts in `edgar_fetcher.py` | Switching tabs or regenerating never re-fetches EDGAR |
| **Risk compression cache** | Disk JSON in `risk_cache/` keyed by ticker + year + content hash | Per-year compression computed once; invalidates automatically when filing content changes |
| **Risk analysis cache** | Disk JSON in `risk_cache/` keyed by ticker + year labels + risk counts | Full evolution analysis costs $0 to re-display after the first run |

**Token efficiency (qualitative-only mode):**

| Filing | Est. Input Tokens | Est. Output Tokens | Approx. Cost |
|---|---|---|---|
| 10-K Annual | ~27,000 | ~10,000 | ~$0.23 |
| 10-Q Quarterly | ~6,000 | ~6,000 | ~$0.10 |
| Risk Tracker (5-year) | ~5,000–8,000 | ~3,000–4,000 | ~$0.04–0.06 |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Web UI | Streamlit |
| AI Analysis | Claude Sonnet 4 (Anthropic) |
| SEC Data | edgartools — EDGAR API wrapper with XBRL parsing |
| Historical Prices | yfinance |
| PDF Export | ReportLab |
| JSON Parsing | json-repair — progressive fallback repair for robust output handling |

---

## Setup

### Prerequisites

- Python 3.11+
- An Anthropic API key — [console.anthropic.com](https://console.anthropic.com)

### Installation

```bash
git clone https://github.com/KianGolshan/Investment-Research-Report-Generator.git
cd Investment-Research-Report-Generator
pip install -r requirements.txt
```

### Configuration

Create a `.env` file in the project root:

```env
ANTHROPIC_API_KEY=your_anthropic_api_key_here
EDGAR_IDENTITY=Your Name your@email.com
```

`EDGAR_IDENTITY` is required by the SEC's fair access policy and sets the `User-Agent` header on all EDGAR requests. Use your real name and email. See the [SEC developer FAQ](https://www.sec.gov/os/webmaster-faq#developers).

### Run

```bash
streamlit run app.py
```

The app opens at [http://localhost:8501](http://localhost:8501).

---

## Usage

### Generating a Report

1. Enter a US stock ticker in the sidebar — e.g. `AAPL`, `MSFT`, `NVDA`, `JPM`
2. Select filing type: **10-K Annual** or **10-Q Quarterly**
3. Click **Find Filings** — the app queries EDGAR and lists available periods
4. Select a reporting period from the dropdown (up to 4 annual or 8 quarterly)
5. Click **Generate Report** — three progress steps run automatically:
   - Extracting filing text from EDGAR
   - Pre-extracting financial metrics from XBRL
   - Analyzing qualitative sections with Claude Sonnet
6. Navigate the five tabs: Overview, Financials, Investment Thesis, Risk Factors, Competitive
7. Save the report for future comparison, or download the PDF

### Risk Factor Evolution Tracker

1. Expand **📊 Risk Evolution Tracker** in the sidebar
2. Enter a ticker and select years to analyze (2–10)
3. Click **Analyze Risk Evolution**
   - First run: fetches and parses filings, compresses locally, calls Claude once, caches everything to disk
   - Subsequent runs: loads instantly from disk, no API calls
4. Navigate the four tabs: Summary, Year-over-Year, Themes, Heatmap
5. On the Year-over-Year tab, use the dropdown to select any adjacent year pair

---

## Project Structure

```
Investment-Research-Report-Generator/
├── app.py                  Streamlit application — all UI logic
├── edgar_fetcher.py        SEC EDGAR data layer — search, XBRL, text extraction
├── claude_analyzer.py      Claude API integration — prompts, JSON parsing, merging
├── risk_tracker.py         Risk evolution tracker — compression, analysis, caching
├── pdf_generator.py        PDF report generation — layout and styling
├── requirements.txt        Python dependencies
├── .env                    API keys (not committed)
├── saved_reports/          Persisted report JSON files (auto-created)
└── risk_cache/             Cached risk factor extractions and analysis (auto-created)
```

---

## Dependencies

| Package | Version | Purpose |
|---|---|---|
| `anthropic` | ≥ 0.40.0 | Claude Sonnet API client |
| `streamlit` | ≥ 1.28.0 | Web application framework |
| `edgartools` | ≥ 5.16.0 | SEC EDGAR filing retrieval and XBRL parsing |
| `reportlab` | ≥ 4.0.0 | PDF generation and layout |
| `python-dotenv` | ≥ 1.0.0 | Environment variable management |
| `json-repair` | ≥ 0.20.0 | Robust JSON parsing with progressive fallback |
| `yfinance` | ≥ 0.2.0 | Historical stock price retrieval |

---

## Notes

- **Valuation multiples** that depend on a current stock price (P/E, EV/EBITDA, P/FCF, P/Book, dividend yield) are computed using the actual closing price at fiscal year-end via yfinance. If price data is unavailable for a historical date, these fields are flagged accordingly.
- **XBRL availability** — structured XBRL data is available for the vast majority of US public company filings from 2009 onward. If extraction fails, the system falls back to full markdown text analysis.
- **Very large filings** — the fallback path intelligently splits and prioritizes financial statements within context limits.
- **10-Q Risk Factors** — many quarterly filings omit Item 1A with a note that risks are unchanged from the most recent 10-K. The tool handles this gracefully.
- **Risk Tracker EDGAR parsing** — `filing.obj()` deserializes the full HTML filing, which can take 2–10 seconds per filing on first access. After the first run, parsed objects are held in a module-level cache for the session lifetime. Disk caching means the extracted and compressed risk data is never recomputed for the same filing content.

---

## Disclaimer

This tool generates AI-assisted analysis from public SEC EDGAR filings for informational and educational purposes only. It does not constitute investment advice. All figures are sourced from official SEC filings; calculated metrics are derived using standard financial definitions. Verify all figures against the primary filing before making any investment decision.

---

*Source data: [SEC EDGAR](https://www.sec.gov/cgi-bin/browse-edgar) public filings. AI analysis: [Claude](https://www.anthropic.com/claude) by Anthropic.*
