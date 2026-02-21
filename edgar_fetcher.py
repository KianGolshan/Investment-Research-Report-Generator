"""
edgar_fetcher.py
Fetches and extracts SEC 10-K and 10-Q filings via edgartools.  Public API:
  1. search_filings(ticker, form)     → list of filing metadata dicts
  2. extract_filing_text(accession, form_type)  → str  (targeted sections for qualitative analysis)
  3. extract_financials(accession, form_type)   → dict (all financial fields pre-computed from XBRL)

Performance features:
  - use_local_storage: disk cache, ~5s first fetch → ~0s in-process
  - _filing_cache / _tenk_cache / _text_cache / _financials_cache: module-level in-memory
    caches that persist across Streamlit reruns within the same session
  - extract_financials() populates financial JSON fields directly from XBRL DataFrames,
    so Claude only handles qualitative analysis (smaller prompt + smaller output)
"""

import os
import re
from datetime import datetime

import pandas as pd
from edgar import Company, get_by_accession_number, set_identity, use_local_storage

# SEC-required identity
_identity = os.getenv("EDGAR_IDENTITY", "FinancialReportGenerator reports@example.com")
set_identity(_identity)

# Cache filings to disk — huge win: re-fetches go from ~5s to ~0s in-process
use_local_storage(True)

MAX_CHARS = 400_000  # fallback cap for non-TenK path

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

# Max chars per qualitative section sent to Claude
_SECTION_MAX = 80_000

# Module-level caches — persist for the lifetime of the process / Streamlit session
_filing_cache:     dict = {}
_tenk_cache:       dict = {}
_text_cache:       dict = {}
_financials_cache: dict = {}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def search_filings(ticker: str, form: str = "10-K") -> list[dict]:
    ticker = ticker.upper().strip()

    try:
        company = Company(ticker)
    except Exception as exc:
        raise ValueError(f"Ticker '{ticker}' not found in SEC EDGAR.") from exc

    if not company:
        raise ValueError(f"Ticker '{ticker}' not found in SEC EDGAR.")

    try:
        filings_obj = company.get_filings(form=form)
    except Exception as exc:
        raise ValueError(f"Could not retrieve filings for '{ticker}': {exc}") from exc

    limit = 4 if form == "10-K" else 8  # show 8 quarters (~2 years) for 10-Q
    recent = list(filings_obj)[:limit]
    if not recent:
        raise ValueError(f"No {form} filings found for '{ticker}'.")

    results = []
    for filing in recent:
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

        filed_fmt = filing_date.strftime("%b %Y") if filing_date else "Unknown"

        if form == "10-Q" and fy:
            q_label = _quarter_label(period_date)
            label = f"{q_label} FY{fy}  —  Period ended {period_fmt}"
        else:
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
            "form_type":        form,
        })

    return results


def _quarter_label(period_date) -> str:
    """Calendar-based quarter approximation from period end date."""
    m = period_date.month
    if m <= 3:
        return "Q1"
    if m <= 6:
        return "Q2"
    if m <= 9:
        return "Q3"
    return "Q4"


def extract_filing_text(accession_number: str, form_type: str = "10-K") -> str:
    """Return qualitative filing content for Claude (XBRL + targeted sections).

    The XBRL block is included as a fallback in case extract_financials() fails.
    When pre_financials are passed to analyze_10k/q(), that function strips the
    XBRL block before sending to Claude so tokens aren't wasted.

    Fast path (10-K): TenK structured sections (~120K chars).
    Fast path (10-Q): TenQ targeted sections (~30K chars).
    Fallback: full markdown truncated to MAX_CHARS.
    """
    cache_key = f"{accession_number}_{form_type}"
    if cache_key in _text_cache:
        return _text_cache[cache_key]

    filing = _get_filing(accession_number)
    obj    = _get_tenk(accession_number, filing)

    if form_type == "10-Q":
        text = _extract_tenq_text(obj) if obj else ""
    else:
        text = _extract_tenk_text(obj) if obj else ""

    if not text:
        # Fallback: full markdown with XBRL prepended
        xbrl_block = _extract_xbrl_from_tenk(obj) if obj else _extract_xbrl_from_filing(filing)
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

    _text_cache[cache_key] = text
    return text


def extract_financials(accession_number: str, form_type: str = "10-K") -> dict:
    """Extract all financial metrics from XBRL DataFrames.

    Returns a dict of pre-formatted display strings matching the financial
    fields in the JSON report template.  Falls back gracefully — any field
    that can't be extracted is simply omitted (caller fills with N/A).

    This eliminates the need for Claude to extract financial figures,
    reducing both input tokens (no XBRL in prompt) and output tokens
    (no financial JSON fields to generate).
    """
    cache_key = f"{accession_number}_{form_type}"
    if cache_key in _financials_cache:
        return _financials_cache[cache_key]

    filing = _get_filing(accession_number)
    tenk   = _get_tenk(accession_number, filing)

    if not tenk:
        return {}

    out: dict = {}

    try:
        # ── Income Statement ────────────────────────────────────────────────
        is_df = tenk.income_statement.to_dataframe()
        dcols = _date_cols(is_df)
        if dcols:
            cur  = dcols[0]
            prev = dcols[1] if len(dcols) > 1 else None
            yr3  = dcols[2] if len(dcols) > 2 else None

            rev   = _val(is_df, cur,  label="net sales",   concepts=["Revenue"])
            rev_p = _val(is_df, prev, label="net sales",   concepts=["Revenue"]) if prev else None
            rev_3 = _val(is_df, yr3,  label="net sales",   concepts=["Revenue"]) if yr3  else None
            gp    = _val(is_df, cur,  label="gross margin", concepts=["GrossProfit"])
            oi    = _val(is_df, cur,  label="operating income", concepts=["OperatingIncomeLoss"])
            ni    = _val(is_df, cur,  label="net income",   concepts=["NetIncome"])
            ni_p  = _val(is_df, prev, label="net income",   concepts=["NetIncome"]) if prev else None
            eps_d   = _val(is_df, cur,  label="diluted (in dollars per share)")
            eps_d_p = _val(is_df, prev, label="diluted (in dollars per share)") if prev else None

            if rev:           out["revenue"]           = _fmt(rev)
            if rev and rev_p: out["revenue_growth_yoy"] = _pct((rev - rev_p) / abs(rev_p))
            if gp:            out["gross_profit"]       = _fmt(gp)
            if gp and rev:    out["gross_margin"]       = _pct(gp / rev)
            if oi:            out["operating_income"]   = _fmt(oi)
            if oi and rev:    out["operating_margin"]   = _pct(oi / rev)
            if ni:            out["net_income"]         = _fmt(ni)
            if ni and rev:    out["net_margin"]         = _pct(ni / rev)
            if eps_d is not None:
                out["eps_diluted"] = f"${eps_d:.2f}"
            if eps_d is not None and eps_d_p:
                out["eps_growth_yoy"] = _pct((eps_d - eps_d_p) / abs(eps_d_p))
            if form_type == "10-K" and rev and rev_3:
                out["revenue_cagr_3yr"] = _pct((rev / rev_3) ** 0.5 - 1)
    except Exception:
        pass

    try:
        # ── Cash Flow Statement ─────────────────────────────────────────────
        cf_df = tenk.cash_flow_statement.to_dataframe()
        dcols_cf = _date_cols(cf_df)
        if dcols_cf:
            cfc = dcols_cf[0]
            ocf    = _val(cf_df, cfc, label="cash generated by operating activities")
            capex  = _val(cf_df, cfc, label="payments for acquisition of property",
                          concepts=["CapitalExpenses"])
            da     = _val(cf_df, cfc, label="depreciation and amortization",
                          concepts=["DepreciationExpense"])
            divs   = _val(cf_df, cfc, label="payments for dividends")
            buybacks = _val(cf_df, cfc, label="repurchases of common stock")

            if ocf:   out["operating_cash_flow"] = _fmt(ocf)
            if capex: out["capex"]               = _fmt(capex)
            if divs:  out["dividends_paid"]      = _fmt(divs)
            if buybacks: out["share_repurchases"] = _fmt(buybacks)

            if ocf and capex:
                fcf = ocf - capex
                out["free_cash_flow"] = _fmt(fcf)
                rev = out.get("revenue")
                ni  = out.get("net_income")
                # Re-fetch raw values for ratio calculation
                rev_raw = _val(tenk.income_statement.to_dataframe(),
                               _date_cols(tenk.income_statement.to_dataframe())[0],
                               label="net sales", concepts=["Revenue"])
                ni_raw  = _val(tenk.income_statement.to_dataframe(),
                               _date_cols(tenk.income_statement.to_dataframe())[0],
                               label="net income", concepts=["NetIncome"])
                if rev_raw: out["fcf_margin"]      = _pct(fcf / rev_raw)
                if ni_raw and ni_raw != 0:
                    out["fcf_conversion"] = _pct(fcf / ni_raw)

            # EBITDA = Operating Income + D&A
            oi_raw = _val(tenk.income_statement.to_dataframe(),
                          _date_cols(tenk.income_statement.to_dataframe())[0],
                          label="operating income", concepts=["OperatingIncomeLoss"])
            rev_raw = _val(tenk.income_statement.to_dataframe(),
                           _date_cols(tenk.income_statement.to_dataframe())[0],
                           label="net sales", concepts=["Revenue"])
            if oi_raw and da:
                ebitda = oi_raw + da
                out["ebitda"] = _fmt(ebitda)
                if rev_raw: out["ebitda_margin"] = _pct(ebitda / rev_raw)
    except Exception:
        pass

    try:
        # ── Balance Sheet ───────────────────────────────────────────────────
        bs_df = tenk.balance_sheet.to_dataframe()
        dcols_bs = _date_cols(bs_df)
        if dcols_bs:
            bsc = dcols_bs[0]
            cash      = _val(bs_df, bsc, label="cash and cash equivalents")
            assets    = _val(bs_df, bsc, label="total assets",              concepts=["Assets"])
            equity    = _val(bs_df, bsc, label="total shareholders' equity", concepts=["AllEquityBalance"])
            cur_assets = _val(bs_df, bsc, label="total current assets",     concepts=["CurrentAssetsTotal"])
            cur_liab   = _val(bs_df, bsc, label="total current liabilities", concepts=["CurrentLiabilitiesTotal"])

            # Total debt: sum all ShortTermDebt + LongTermDebt rows (non-dimension)
            nd = bs_df[bs_df["dimension"] == False] if "dimension" in bs_df.columns else bs_df
            debt_rows  = nd[nd["standard_concept"].isin(["ShortTermDebt", "LongTermDebt"])]
            total_debt = float(debt_rows[bsc].sum()) if not debt_rows.empty else None

            if cash:       out["cash_and_equivalents"] = _fmt(cash)
            if assets:     out["total_assets"]          = _fmt(assets)
            if equity:     out["shareholders_equity"]   = _fmt(equity)
            if total_debt: out["total_debt"]            = _fmt(total_debt)

            if total_debt and cash:
                nd_val = total_debt - cash
                out["net_debt_cash"] = (
                    f"Net Cash ${abs(nd_val)/1e9:.1f}B" if nd_val < 0
                    else f"Net Debt ${nd_val/1e9:.1f}B"
                )

            if cur_assets and cur_liab and cur_liab != 0:
                out["current_ratio"] = f"{cur_assets / cur_liab:.2f}x"

            if total_debt and equity and equity != 0:
                out["debt_to_equity"] = f"{total_debt / abs(equity):.2f}x"

            ni_raw = _val(tenk.income_statement.to_dataframe(),
                          _date_cols(tenk.income_statement.to_dataframe())[0],
                          label="net income", concepts=["NetIncome"])
            if ni_raw and equity and equity != 0:
                out["return_on_equity"] = _pct(ni_raw / abs(equity))
            if ni_raw and assets:
                out["return_on_assets"] = _pct(ni_raw / assets)
    except Exception:
        pass

    try:
        # ── Valuation (market-price-dependent) ─────────────────────────────
        fm = tenk.financials.get_financial_metrics()
        shares_d = fm.get("shares_outstanding_diluted")
        if shares_d:
            out["shares_outstanding"] = f"{shares_d / 1e6:,.0f}M shares (diluted)"
        out["market_cap_note"] = "Requires current market price — not in 10-K"
        out["pe_ratio"]        = "N/A — requires current market price"
        out["ev_ebitda"]       = "N/A — requires current market price"
        out["ev_revenue"]      = "N/A — requires current market price"
        out["price_to_fcf"]    = "N/A — requires current market price"
        out["price_to_book"]   = "N/A — requires current market price"
        out["dividend_yield"]  = "N/A — requires current market price"
    except Exception:
        pass

    _financials_cache[cache_key] = out
    return out


# ---------------------------------------------------------------------------
# Internal: caching helpers
# ---------------------------------------------------------------------------

def _get_filing(accession_number: str):
    if accession_number in _filing_cache:
        return _filing_cache[accession_number]
    try:
        filing = get_by_accession_number(accession_number)
    except Exception as exc:
        raise ValueError(
            f"Could not retrieve filing '{accession_number}' from SEC EDGAR: {exc}"
        ) from exc
    if filing is None:
        raise ValueError(f"Filing '{accession_number}' not found in SEC EDGAR.")
    _filing_cache[accession_number] = filing
    return filing


def _get_tenk(accession_number: str, filing):
    if accession_number in _tenk_cache:
        return _tenk_cache[accession_number]
    try:
        tenk = filing.obj()
    except Exception:
        tenk = None
    _tenk_cache[accession_number] = tenk
    return tenk


# ---------------------------------------------------------------------------
# Internal: TenQ text extraction (fast path)
# ---------------------------------------------------------------------------

_SECTION_CAPS_10Q = {
    "management_discussion": 20_000,
    "risk_factors":          10_000,
}


def _extract_tenq_text(obj) -> str:
    """Targeted qualitative sections from TenQ object via get_item_with_part().

    10-Q structure:
      - Part I, Item 2 → MD&A (quarterly results, segment performance, liquidity)
      - Part II, Item 1A → Risk Factors (material updates; often absent if unchanged)

    ~30K chars vs ~83K for 10-K — ~64% fewer input tokens.
    """
    if obj is None:
        return ""

    section_specs = [
        (("I",  "2"),  "ITEM 2 — MD&A",          _SECTION_CAPS_10Q["management_discussion"]),
        (("II", "1A"), "ITEM 1A — RISK FACTORS",  _SECTION_CAPS_10Q["risk_factors"]),
    ]

    parts = []
    for (part, item), label, cap in section_specs:
        try:
            content = obj.get_item_with_part(part, item)
            if content and isinstance(content, str) and len(content) > 100:
                parts.append(f"=== {label} ===\n{content[:cap]}")
        except Exception:
            continue

    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Internal: TenK text extraction (fast path)
# ---------------------------------------------------------------------------

def _extract_tenk_text(tenk) -> str:
    """XBRL block + targeted qualitative sections from TenK object."""
    if tenk is None:
        return ""

    xbrl_block = _extract_xbrl_from_tenk(tenk)

    section_specs = [
        ("business",                          "ITEM 1 — BUSINESS"),
        ("risk_factors",                      "ITEM 1A — RISK FACTORS"),
        ("management_discussion",             "ITEM 7 — MD&A"),
        ("directors_officers_and_governance", "ITEM 10 — DIRECTORS, OFFICERS & GOVERNANCE"),
    ]

    parts = []
    if xbrl_block:
        parts.append(xbrl_block)

    for attr, label in section_specs:
        try:
            content = getattr(tenk, attr, None)
            if content and isinstance(content, str) and len(content) > 200:
                parts.append(f"=== {label} ===\n{content[:_SECTION_MAX]}")
        except Exception:
            continue

    return "\n\n".join(parts)


def _extract_xbrl_from_tenk(tenk) -> str:
    if tenk is None:
        return ""
    sections = []
    for attr in ("income_statement", "balance_sheet", "cash_flow_statement"):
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
        "Exact figures from structured XBRL data — included as reference.\n"
    )
    return header + "\n\n".join(sections) + "\n=== END XBRL FINANCIALS ==="


def _extract_xbrl_from_filing(filing) -> str:
    """Fallback when TenK is unavailable."""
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
            rendered = xbrl.render_statement(meta.get("role"))
            if rendered:
                sections.append(str(rendered))
        except Exception:
            continue
    if not sections:
        return ""
    header = (
        "=== VERIFIED XBRL FINANCIALS ===\n"
        "Exact figures from structured XBRL data — included as reference.\n"
    )
    return header + "\n\n".join(sections) + "\n=== END XBRL FINANCIALS ==="


# ---------------------------------------------------------------------------
# Internal: DataFrame helpers
# ---------------------------------------------------------------------------

_DATE_PAT = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _date_cols(df: pd.DataFrame) -> list[str]:
    """Return date-like column names sorted descending (most recent first)."""
    cols = [c for c in df.columns if _DATE_PAT.match(str(c))]
    return sorted(cols, reverse=True)


def _val(df: pd.DataFrame, col, label: str = None,
         concepts: list[str] = None) -> float | None:
    """Find first matching non-dimension numeric value in a DataFrame column.

    Searches by standard_concept first (exact match), then by label (substring).
    Skips dimension/breakdown rows to avoid double-counting segment data.
    """
    if col is None or col not in df.columns:
        return None

    nd = df[df["dimension"] == False] if "dimension" in df.columns else df

    if concepts:
        for c in concepts:
            mask = nd.get("standard_concept", pd.Series(dtype=str)).astype(str) \
                     .str.lower() == c.lower()
            sub = nd.loc[mask, col].dropna()
            if not sub.empty:
                try:
                    return float(sub.iloc[0])
                except (ValueError, TypeError):
                    pass

    if label:
        mask = (nd.get("label", pd.Series(dtype=str))
                  .astype(str).str.lower()
                  .str.contains(label.lower(), na=False, regex=False))
        sub = nd.loc[mask, col].dropna()
        if not sub.empty:
            try:
                return float(sub.iloc[0])
            except (ValueError, TypeError):
                pass

    return None


def _fmt(v: float) -> str:
    """Format a raw dollar float as a human-readable string."""
    if v is None:
        return "N/A — not disclosed"
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1e12:
        return f"{sign}${a / 1e12:.2f}T"
    if a >= 1e9:
        return f"{sign}${a / 1e9:.2f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:.1f}M"
    return f"{sign}${a:,.0f}"


def _pct(v: float) -> str:
    """Format a ratio as a percentage string with sign."""
    if v is None:
        return "N/A"
    sign = "+" if v >= 0 else ""
    return f"{sign}{v * 100:.1f}%"


# ---------------------------------------------------------------------------
# Internal: markdown fallback truncation
# ---------------------------------------------------------------------------

def _truncate(text: str, max_chars: int = MAX_CHARS) -> str:
    if len(text) <= max_chars:
        return text

    text_lower = text.lower()
    fin_start = -1
    for marker in _FIN_MARKERS:
        idx = text_lower.find(marker)
        if idx > len(text) // 20:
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
