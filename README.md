# Financial Report Generator

An AI-powered equity research tool that fetches SEC 10-K filings from EDGAR and generates institutional-quality analyst reports using Claude Sonnet.

---

## What It Does

Enter any US stock ticker, select a fiscal year, and the app:

1. **Fetches** the 10-K annual filing directly from SEC EDGAR
2. **Analyzes** the full filing text with Claude Sonnet (Anthropic)
3. **Generates** a structured equity research report with a BUY / HOLD / SELL rating
4. **Exports** a professionally formatted PDF research note

The output is modeled after Goldman Sachs / Morgan Stanley equity research notes — precise figures, no filler language, with a clear investment thesis.

---

## Features

- **SEC EDGAR integration** — Searches and downloads up to 4 years of 10-K filings for any US-listed company
- **AI analysis** — Claude Sonnet extracts and calculates financials (revenue, margins, FCF, EPS, ROIC, net debt) directly from the filing
- **Structured report** — Covers income statement, balance sheet, cash flow, valuation context, investment thesis (bull/bear/catalysts), competitive positioning, risk factors by category, ESG, and management assessment
- **BUY / HOLD / SELL rating** — Backed by explicit rationale drawn from the filing
- **PDF export** — Downloadable research note with navy/gold investment-bank styling
- **Save & compare** — Save reports locally and run side-by-side comparisons of two companies or fiscal years
- **Multi-year support** — Analyze any of the last 4 available 10-K filings per ticker

---

## Tech Stack

| Component | Library |
|---|---|
| UI | Streamlit |
| AI analysis | Anthropic Claude Sonnet (`claude-sonnet-4-6`) |
| SEC data | `sec-edgar-downloader` + EDGAR REST API |
| HTML parsing | BeautifulSoup4 + lxml |
| PDF generation | ReportLab |
| JSON repair | `json-repair` |

---

## Setup

**1. Clone the repository**
```bash
git clone https://github.com/YOUR_USERNAME/financial-report-generator.git
cd financial-report-generator
```

**2. Install dependencies**
```bash
pip install -r requirements.txt
```

**3. Add your Anthropic API key**

Create a `.env` file in the project root:
```
ANTHROPIC_API_KEY=your_key_here
```

Get a key at [console.anthropic.com](https://console.anthropic.com).

**4. Run the app**
```bash
streamlit run app.py
```

The app opens at `http://localhost:8501`.

---

## Usage

1. Enter a ticker symbol in the sidebar (e.g. `AAPL`, `NVDA`, `TSLA`)
2. Click **Find Filings** — the app fetches available 10-K filings from SEC EDGAR
3. Select a fiscal year from the dropdown
4. Click **Generate Report** — Claude analyzes the filing (~30–60 seconds)
5. Browse the report across five tabs: Overview, Financials, Investment Thesis, Risk Factors, Competitive
6. Download the PDF or save the report for later comparison

---

## Project Structure

```
financial-report-generator/
├── app.py               # Streamlit UI — report display, save/compare, PDF download
├── claude_analyzer.py   # Sends 10-K text to Claude, parses structured JSON response
├── edgar_fetcher.py     # Downloads and extracts text from SEC EDGAR 10-K filings
├── pdf_generator.py     # Builds the ReportLab PDF research note
├── requirements.txt
└── .env                 # Not committed — contains ANTHROPIC_API_KEY
```

---

## Limitations

- Valuation multiples (P/E, EV/EBITDA) requiring current stock price are marked as requiring market data — the 10-K does not include real-time prices
- Very large 10-K filings are intelligently truncated to fit within Claude's context window, prioritizing the financial statements section
- Analysis quality depends on the completeness of the SEC filing itself

---

## Disclaimer

This tool is for informational and educational purposes only. Reports are AI-generated from public filings and do not constitute investment advice. Always verify figures against the primary SEC filing before making any investment decision.
