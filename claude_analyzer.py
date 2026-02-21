"""
claude_analyzer.py
Sends 10-K filing text to Claude Sonnet and returns a comprehensive
institutional-quality analyst report as a structured dict.
"""

import json
import re

import anthropic
from json_repair import repair_json
from dotenv import load_dotenv

load_dotenv()

MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 10000
MAX_TOKENS_10Q = 6000

# ---------------------------------------------------------------------------
# JSON template embedded in the prompt  (avoids output_config schema limits)
# ---------------------------------------------------------------------------
_JSON_TEMPLATE = """\
{
  "company_name": "...",
  "ticker": "...",
  "sector": "...",
  "industry": "...",
  "fiscal_year": "...",
  "fiscal_year_end_date": "...",
  "rating": "BUY|HOLD|SELL",
  "investment_highlights": ["...", "...", "...", "...", "..."],
  "executive_summary": "...",
  "business_description": {
    "overview": "...",
    "segments": ["...", "..."],
    "key_products_services": ["...", "..."],
    "geographic_exposure": "...",
    "headcount": "..."
  },
  "financial_performance": {
    "revenue": "...",
    "revenue_growth_yoy": "...",
    "gross_profit": "...",
    "gross_margin": "...",
    "ebitda": "...",
    "ebitda_margin": "...",
    "operating_income": "...",
    "operating_margin": "...",
    "net_income": "...",
    "net_margin": "...",
    "eps_diluted": "...",
    "eps_growth_yoy": "...",
    "revenue_cagr_3yr": "..."
  },
  "balance_sheet": {
    "cash_and_equivalents": "...",
    "total_debt": "...",
    "net_debt_cash": "...",
    "total_assets": "...",
    "shareholders_equity": "...",
    "debt_to_equity": "...",
    "current_ratio": "...",
    "return_on_equity": "...",
    "return_on_assets": "..."
  },
  "cash_flow": {
    "operating_cash_flow": "...",
    "capex": "...",
    "free_cash_flow": "...",
    "fcf_margin": "...",
    "fcf_conversion": "...",
    "dividends_paid": "...",
    "share_repurchases": "..."
  },
  "valuation": {
    "shares_outstanding": "...",
    "market_cap_note": "...",
    "pe_ratio": "...",
    "ev_ebitda": "...",
    "ev_revenue": "...",
    "price_to_fcf": "...",
    "price_to_book": "...",
    "dividend_yield": "..."
  },
  "investment_thesis": {
    "bull_case": ["...", "...", "..."],
    "bear_case": ["...", "...", "..."],
    "key_catalysts": ["...", "..."]
  },
  "competitive_positioning": {
    "market_position": "...",
    "competitive_advantages": ["...", "..."],
    "key_competitors": ["...", "..."],
    "industry_dynamics": "...",
    "barriers_to_entry": "..."
  },
  "risk_factors": {
    "macro_and_market": ["...", "..."],
    "competitive": ["...", "..."],
    "operational": ["...", "..."],
    "financial": ["...", "..."],
    "regulatory_and_legal": ["...", "..."]
  },
  "esg_highlights": "...",
  "management_assessment": "...",
  "rating_rationale": "...",
  "risks_to_rating": ["...", "..."]
}"""

# Keep _SCHEMA for reference but it is no longer sent to the API
_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "company_name", "ticker", "sector", "industry",
        "fiscal_year", "fiscal_year_end_date",
        "rating", "investment_highlights", "executive_summary",
        "business_description", "financial_performance",
        "balance_sheet", "cash_flow", "valuation",
        "investment_thesis", "competitive_positioning",
        "risk_factors", "esg_highlights",
        "management_assessment", "rating_rationale", "risks_to_rating",
    ],
    "properties": {
        "company_name":          {"type": "string"},
        "ticker":                {"type": "string"},
        "sector":                {"type": "string"},
        "industry":              {"type": "string"},
        "fiscal_year":           {"type": "string"},
        "fiscal_year_end_date":  {"type": "string"},
        "rating": {"type": "string", "enum": ["BUY", "HOLD", "SELL"]},
        "investment_highlights": {"type": "array", "items": {"type": "string"}},
        "executive_summary":     {"type": "string"},

        # --- Business ---
        "business_description": {
            "type": "object",
            "additionalProperties": False,
            "required": ["overview", "segments", "key_products_services",
                         "geographic_exposure", "headcount"],
            "properties": {
                "overview":               {"type": "string"},
                "segments":               {"type": "array", "items": {"type": "string"}},
                "key_products_services":  {"type": "array", "items": {"type": "string"}},
                "geographic_exposure":    {"type": "string"},
                "headcount":              {"type": "string"},
            },
        },

        # --- Income statement ---
        "financial_performance": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "revenue", "revenue_growth_yoy", "gross_profit", "gross_margin",
                "ebitda", "ebitda_margin", "operating_income", "operating_margin",
                "net_income", "net_margin", "eps_diluted", "eps_growth_yoy",
                "revenue_cagr_3yr",
            ],
            "properties": {
                "revenue":            {"type": "string"},
                "revenue_growth_yoy": {"type": "string"},
                "gross_profit":       {"type": "string"},
                "gross_margin":       {"type": "string"},
                "ebitda":             {"type": "string"},
                "ebitda_margin":      {"type": "string"},
                "operating_income":   {"type": "string"},
                "operating_margin":   {"type": "string"},
                "net_income":         {"type": "string"},
                "net_margin":         {"type": "string"},
                "eps_diluted":        {"type": "string"},
                "eps_growth_yoy":     {"type": "string"},
                "revenue_cagr_3yr":   {"type": "string"},
            },
        },

        # --- Balance sheet ---
        "balance_sheet": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "cash_and_equivalents", "total_debt", "net_debt_cash",
                "total_assets", "shareholders_equity",
                "debt_to_equity", "current_ratio",
                "return_on_equity", "return_on_assets",
            ],
            "properties": {
                "cash_and_equivalents": {"type": "string"},
                "total_debt":           {"type": "string"},
                "net_debt_cash":        {"type": "string"},
                "total_assets":         {"type": "string"},
                "shareholders_equity":  {"type": "string"},
                "debt_to_equity":       {"type": "string"},
                "current_ratio":        {"type": "string"},
                "return_on_equity":     {"type": "string"},
                "return_on_assets":     {"type": "string"},
            },
        },

        # --- Cash flow ---
        "cash_flow": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "operating_cash_flow", "capex", "free_cash_flow",
                "fcf_margin", "fcf_conversion",
                "dividends_paid", "share_repurchases",
            ],
            "properties": {
                "operating_cash_flow": {"type": "string"},
                "capex":               {"type": "string"},
                "free_cash_flow":      {"type": "string"},
                "fcf_margin":          {"type": "string"},
                "fcf_conversion":      {"type": "string"},
                "dividends_paid":      {"type": "string"},
                "share_repurchases":   {"type": "string"},
            },
        },

        # --- Valuation (may be N/A for market-price-dependent metrics) ---
        "valuation": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "shares_outstanding", "market_cap_note",
                "pe_ratio", "ev_ebitda", "ev_revenue",
                "price_to_fcf", "price_to_book", "dividend_yield",
            ],
            "properties": {
                "shares_outstanding": {"type": "string"},
                "market_cap_note":    {"type": "string"},
                "pe_ratio":           {"type": "string"},
                "ev_ebitda":          {"type": "string"},
                "ev_revenue":         {"type": "string"},
                "price_to_fcf":       {"type": "string"},
                "price_to_book":      {"type": "string"},
                "dividend_yield":     {"type": "string"},
            },
        },

        # --- Investment thesis ---
        "investment_thesis": {
            "type": "object",
            "additionalProperties": False,
            "required": ["bull_case", "bear_case", "key_catalysts"],
            "properties": {
                "bull_case":     {"type": "array", "items": {"type": "string"}},
                "bear_case":     {"type": "array", "items": {"type": "string"}},
                "key_catalysts": {"type": "array", "items": {"type": "string"}},
            },
        },

        # --- Competitive positioning ---
        "competitive_positioning": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "market_position", "competitive_advantages",
                "key_competitors", "industry_dynamics", "barriers_to_entry",
            ],
            "properties": {
                "market_position":        {"type": "string"},
                "competitive_advantages": {"type": "array", "items": {"type": "string"}},
                "key_competitors":        {"type": "array", "items": {"type": "string"}},
                "industry_dynamics":      {"type": "string"},
                "barriers_to_entry":      {"type": "string"},
            },
        },

        # --- Risk factors (categorised) ---
        "risk_factors": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "macro_and_market", "competitive",
                "operational", "financial", "regulatory_and_legal",
            ],
            "properties": {
                "macro_and_market":   {"type": "array", "items": {"type": "string"}},
                "competitive":        {"type": "array", "items": {"type": "string"}},
                "operational":        {"type": "array", "items": {"type": "string"}},
                "financial":          {"type": "array", "items": {"type": "string"}},
                "regulatory_and_legal": {"type": "array", "items": {"type": "string"}},
            },
        },

        "esg_highlights":      {"type": "string"},
        "management_assessment": {"type": "string"},
        "rating_rationale":    {"type": "string"},
        "risks_to_rating":     {"type": "array", "items": {"type": "string"}},
    },
}

# ---------------------------------------------------------------------------
# System prompts
# ---------------------------------------------------------------------------

# Full system prompt — used when financial data is NOT pre-extracted
_SYSTEM = """You are a senior equity research analyst at a bulge-bracket investment bank \
(Goldman Sachs, Morgan Stanley, JPMorgan caliber). Produce an institutional-quality equity \
research report from the provided 10-K SEC filing data.

INPUT STRUCTURE:
• VERIFIED XBRL FINANCIALS — exact figures from structured data. Use verbatim for all metrics.
• ITEM 1 — BUSINESS — overview, segments, products, geographic exposure.
• ITEM 1A — RISK FACTORS — company-disclosed risks.
• ITEM 7 — MD&A — financial results, outlook, liquidity.
• ITEM 10 — DIRECTORS, OFFICERS & GOVERNANCE — board, compensation, governance.

STANDARDS: Cite exact figures always. Rate BUY/HOLD/SELL with conviction. \
Direct, precise, professional tone. Acknowledge both strengths and vulnerabilities.

OUTPUT FORMAT: Single valid JSON object only — no markdown fences, no commentary. \
Fill every field. Use "N/A — not disclosed" when genuinely absent."""

# Qualitative-only system prompt — used when financials are pre-extracted from XBRL
_SYSTEM_QUALITATIVE = """You are a senior equity research analyst at a bulge-bracket investment bank \
(Goldman Sachs, Morgan Stanley, JPMorgan caliber). Produce the qualitative sections of an \
institutional equity research report from the provided 10-K filing sections.

CONTEXT: All financial metrics (revenue, margins, EPS, cash flow, balance sheet) have already \
been extracted programmatically from XBRL structured data and will be injected separately. \
Your job is the qualitative analysis only — do NOT output any financial metric fields.

INPUT SECTIONS PROVIDED:
• ITEM 1 — BUSINESS — overview, segments, products, geographic exposure.
• ITEM 1A — RISK FACTORS — company-disclosed risks (use these verbatim as your source).
• ITEM 7 — MD&A — management narrative, outlook, strategic discussion.
• ITEM 10 — DIRECTORS, OFFICERS & GOVERNANCE — board, compensation, governance.

KEY FINANCIAL METRICS (pre-extracted, reference these in your qualitative analysis):
{metrics_summary}

STANDARDS:
• PRECISION — Reference the pre-extracted figures above when making claims. \
  (e.g. "with $93.7B net income on $391.0B revenue, the 24.0% net margin reflects...")
• DEPTH — Identify strategic positioning, competitive moats, capital allocation philosophy, \
  management quality, and risk trajectory — not surface-level description.
• JUDGMENT — Form a clear investment view. Rate BUY / HOLD / SELL with conviction.
• TONE — Direct, precise, professional. No filler phrases.

RATING CRITERIA:
• BUY  — Durable competitive advantages, improving fundamentals, strong FCF, attractive risk/reward.
• HOLD — Mixed signals, fair valuation, limited catalysts, or identifiable execution risk.
• SELL — Deteriorating fundamentals, unsustainable leverage, structural competitive headwinds.

OUTPUT FORMAT: Single valid JSON object only — no markdown fences, no commentary. \
Fill every field. Use "N/A — not disclosed" when genuinely absent from the filing."""

# Qualitative-only system prompt for 10-Q quarterly reports
_SYSTEM_QUALITATIVE_10Q = """You are a senior equity research analyst at a bulge-bracket \
investment bank. Produce a concise quarterly earnings update from the provided 10-Q filing.

CONTEXT: Financial metrics are pre-extracted from XBRL. Focus exclusively on qualitative \
analysis — quarterly performance narrative, sequential trends, strategic updates, near-term outlook.

INPUT PROVIDED:
• ITEM 2 — MD&A — quarterly results, segment performance, liquidity, guidance.
• ITEM 1A — RISK FACTORS — material risk updates (may be absent if unchanged).

KEY FINANCIAL METRICS (pre-extracted):
{metrics_summary}

STANDARDS:
• Focus on quarter-over-quarter and year-over-year changes, not static descriptions.
• Identify management tone shifts, beats vs trend, near-term catalysts.
• Keep business_description brief — this is a quarterly update, not an initiation.
• Rate BUY/HOLD/SELL with conviction based on quarterly trajectory.
• Direct, precise. No filler phrases.

OUTPUT FORMAT: Single valid JSON object only — no markdown fences, no commentary. \
Fill every field. Use "N/A — not disclosed" when genuinely absent."""

# Qualitative-only JSON template (no financial metric fields)
_QUALITATIVE_TEMPLATE = """\
{
  "company_name": "...",
  "ticker": "...",
  "sector": "...",
  "industry": "...",
  "fiscal_year": "...",
  "fiscal_year_end_date": "...",
  "rating": "BUY|HOLD|SELL",
  "investment_highlights": ["...", "...", "...", "...", "..."],
  "executive_summary": "...",
  "business_description": {
    "overview": "...",
    "segments": ["...", "..."],
    "key_products_services": ["...", "..."],
    "geographic_exposure": "...",
    "headcount": "..."
  },
  "investment_thesis": {
    "bull_case": ["...", "...", "..."],
    "bear_case": ["...", "...", "..."],
    "key_catalysts": ["...", "..."]
  },
  "competitive_positioning": {
    "market_position": "...",
    "competitive_advantages": ["...", "..."],
    "key_competitors": ["...", "..."],
    "industry_dynamics": "...",
    "barriers_to_entry": "..."
  },
  "risk_factors": {
    "macro_and_market": ["...", "..."],
    "competitive": ["...", "..."],
    "operational": ["...", "..."],
    "financial": ["...", "..."],
    "regulatory_and_legal": ["...", "..."]
  },
  "esg_highlights": "...",
  "management_assessment": "...",
  "rating_rationale": "...",
  "risks_to_rating": ["...", "..."]
}"""

# Financial fields not produced by Claude in qualitative mode — merged from pre_financials
_FINANCIAL_DEFAULTS = {
    "financial_performance": {
        "revenue": "N/A — not disclosed",
        "revenue_growth_yoy": "N/A — not disclosed",
        "gross_profit": "N/A — not disclosed",
        "gross_margin": "N/A — not disclosed",
        "ebitda": "N/A — not disclosed",
        "ebitda_margin": "N/A — not disclosed",
        "operating_income": "N/A — not disclosed",
        "operating_margin": "N/A — not disclosed",
        "net_income": "N/A — not disclosed",
        "net_margin": "N/A — not disclosed",
        "eps_diluted": "N/A — not disclosed",
        "eps_growth_yoy": "N/A — not disclosed",
        "revenue_cagr_3yr": "N/A — not disclosed",
    },
    "balance_sheet": {
        "cash_and_equivalents": "N/A — not disclosed",
        "total_debt": "N/A — not disclosed",
        "net_debt_cash": "N/A — not disclosed",
        "total_assets": "N/A — not disclosed",
        "shareholders_equity": "N/A — not disclosed",
        "debt_to_equity": "N/A — not disclosed",
        "current_ratio": "N/A — not disclosed",
        "return_on_equity": "N/A — not disclosed",
        "return_on_assets": "N/A — not disclosed",
    },
    "cash_flow": {
        "operating_cash_flow": "N/A — not disclosed",
        "capex": "N/A — not disclosed",
        "free_cash_flow": "N/A — not disclosed",
        "fcf_margin": "N/A — not disclosed",
        "fcf_conversion": "N/A — not disclosed",
        "dividends_paid": "N/A — not disclosed",
        "share_repurchases": "N/A — not disclosed",
    },
    "valuation": {
        "shares_outstanding": "N/A — not disclosed",
        "market_cap_note": "Requires current market price — not in 10-K",
        "pe_ratio": "N/A — requires current market price",
        "ev_ebitda": "N/A — requires current market price",
        "ev_revenue": "N/A — requires current market price",
        "price_to_fcf": "N/A — requires current market price",
        "price_to_book": "N/A — requires current market price",
        "dividend_yield": "N/A — requires current market price",
    },
}

# Map from pre_financials flat keys → (section, field) in the report JSON
_FINANCIAL_FIELD_MAP = {
    # financial_performance
    "revenue":            ("financial_performance", "revenue"),
    "revenue_growth_yoy": ("financial_performance", "revenue_growth_yoy"),
    "gross_profit":       ("financial_performance", "gross_profit"),
    "gross_margin":       ("financial_performance", "gross_margin"),
    "ebitda":             ("financial_performance", "ebitda"),
    "ebitda_margin":      ("financial_performance", "ebitda_margin"),
    "operating_income":   ("financial_performance", "operating_income"),
    "operating_margin":   ("financial_performance", "operating_margin"),
    "net_income":         ("financial_performance", "net_income"),
    "net_margin":         ("financial_performance", "net_margin"),
    "eps_diluted":        ("financial_performance", "eps_diluted"),
    "eps_growth_yoy":     ("financial_performance", "eps_growth_yoy"),
    "revenue_cagr_3yr":   ("financial_performance", "revenue_cagr_3yr"),
    # balance_sheet
    "cash_and_equivalents": ("balance_sheet", "cash_and_equivalents"),
    "total_debt":            ("balance_sheet", "total_debt"),
    "net_debt_cash":         ("balance_sheet", "net_debt_cash"),
    "total_assets":          ("balance_sheet", "total_assets"),
    "shareholders_equity":   ("balance_sheet", "shareholders_equity"),
    "debt_to_equity":        ("balance_sheet", "debt_to_equity"),
    "current_ratio":         ("balance_sheet", "current_ratio"),
    "return_on_equity":      ("balance_sheet", "return_on_equity"),
    "return_on_assets":      ("balance_sheet", "return_on_assets"),
    # cash_flow
    "operating_cash_flow": ("cash_flow", "operating_cash_flow"),
    "capex":               ("cash_flow", "capex"),
    "free_cash_flow":      ("cash_flow", "free_cash_flow"),
    "fcf_margin":          ("cash_flow", "fcf_margin"),
    "fcf_conversion":      ("cash_flow", "fcf_conversion"),
    "dividends_paid":      ("cash_flow", "dividends_paid"),
    "share_repurchases":   ("cash_flow", "share_repurchases"),
    # valuation
    "shares_outstanding": ("valuation", "shares_outstanding"),
    "market_cap_note":    ("valuation", "market_cap_note"),
    "pe_ratio":           ("valuation", "pe_ratio"),
    "ev_ebitda":          ("valuation", "ev_ebitda"),
    "ev_revenue":         ("valuation", "ev_revenue"),
    "price_to_fcf":       ("valuation", "price_to_fcf"),
    "price_to_book":      ("valuation", "price_to_book"),
    "dividend_yield":     ("valuation", "dividend_yield"),
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def analyze_10k(ticker: str, filing_text: str, period: str = "",
                pre_financials: dict = None) -> dict:
    """Return a structured analyst report dict for the given 10-K filing.

    When pre_financials is provided (from extract_financials()):
      - Claude only produces qualitative fields (no financial JSON fields)
      - The XBRL block is stripped from the prompt (tokens saved)
      - pre_financials values are merged into the result
    This reduces input tokens ~15% and output tokens ~45%.
    """
    client = anthropic.Anthropic()

    use_qualitative_mode = bool(pre_financials and len(pre_financials) >= 5)

    if use_qualitative_mode:
        # Strip XBRL block — Claude doesn't need it; financials are pre-extracted
        clean_text = _strip_xbrl_block(filing_text)
        metrics_summary = _format_metrics_summary(pre_financials)
        system = _SYSTEM_QUALITATIVE.format(metrics_summary=metrics_summary)
        template = _QUALITATIVE_TEMPLATE
        prompt = (
            f"Analyze this 10-K SEC filing for {ticker}"
            + (f" for the period ending {period}" if period else "")
            + " and produce the qualitative sections of an institutional equity research report.\n\n"
            f"Return your response as a JSON object that exactly follows this structure:\n"
            f"{template}\n\n"
            f"10-K Filing Sections:\n{clean_text}"
        )
    else:
        system = _SYSTEM
        prompt = (
            f"Analyze this 10-K SEC filing for {ticker}"
            + (f" for the period ending {period}" if period else "")
            + " and produce a comprehensive institutional equity research report.\n\n"
            f"Return your response as a JSON object that exactly follows this structure:\n"
            f"{_JSON_TEMPLATE}\n\n"
            f"10-K Filing:\n{filing_text}"
        )

    with client.messages.stream(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        final = stream.get_final_message()

    result = _parse_json(final.content[0].text.strip())

    if use_qualitative_mode:
        result = _merge_financials(result, pre_financials)

    return result


def analyze_10q(ticker: str, filing_text: str, period: str = "",
                pre_financials: dict = None) -> dict:
    """Return a structured analyst report dict for the given 10-Q filing.

    Uses the quarterly-focused system prompt and a smaller MAX_TOKENS_10Q budget.
    Falls back to full mode if XBRL pre-extraction failed.
    """
    client = anthropic.Anthropic()

    use_qualitative_mode = bool(pre_financials and len(pre_financials) >= 5)

    if use_qualitative_mode:
        clean_text = _strip_xbrl_block(filing_text)
        metrics_summary = _format_metrics_summary(pre_financials)
        system = _SYSTEM_QUALITATIVE_10Q.format(metrics_summary=metrics_summary)
        template = _QUALITATIVE_TEMPLATE
        prompt = (
            f"Analyze this 10-Q SEC filing for {ticker}"
            + (f" for the quarter ending {period}" if period else "")
            + " and produce a quarterly earnings update report.\n\n"
            f"Return your response as a JSON object that exactly follows this structure:\n"
            f"{template}\n\n"
            f"10-Q Filing Sections:\n{clean_text}"
        )
    else:
        system = _SYSTEM
        prompt = (
            f"Analyze this 10-Q SEC filing for {ticker}"
            + (f" for the quarter ending {period}" if period else "")
            + " and produce a comprehensive institutional equity research report.\n\n"
            f"Return your response as a JSON object that exactly follows this structure:\n"
            f"{_JSON_TEMPLATE}\n\n"
            f"10-Q Filing:\n{filing_text}"
        )

    with client.messages.stream(
        model=MODEL,
        max_tokens=MAX_TOKENS_10Q,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        final = stream.get_final_message()

    result = _parse_json(final.content[0].text.strip())

    if use_qualitative_mode:
        result = _merge_financials(result, pre_financials)

    return result


def _strip_xbrl_block(text: str) -> str:
    """Remove the VERIFIED XBRL FINANCIALS block from filing text."""
    start = text.find("=== VERIFIED XBRL FINANCIALS ===")
    end   = text.find("=== END XBRL FINANCIALS ===")
    if start != -1 and end != -1:
        return (text[:start] + text[end + len("=== END XBRL FINANCIALS ==="):]).strip()
    return text


def _format_metrics_summary(pre_financials: dict) -> str:
    """Format pre-extracted financials as a compact reference block for the prompt."""
    lines = []
    labels = {
        "revenue": "Revenue", "revenue_growth_yoy": "Revenue Growth (YoY)",
        "gross_margin": "Gross Margin", "operating_margin": "Operating Margin",
        "net_income": "Net Income", "net_margin": "Net Margin",
        "ebitda": "EBITDA", "ebitda_margin": "EBITDA Margin",
        "eps_diluted": "EPS (Diluted)", "eps_growth_yoy": "EPS Growth (YoY)",
        "operating_cash_flow": "Operating Cash Flow",
        "free_cash_flow": "Free Cash Flow", "fcf_margin": "FCF Margin",
        "fcf_conversion": "FCF Conversion",
        "cash_and_equivalents": "Cash & Equivalents",
        "total_debt": "Total Debt", "net_debt_cash": "Net Debt / (Cash)",
        "total_assets": "Total Assets", "shareholders_equity": "Shareholders' Equity",
        "return_on_equity": "ROE", "return_on_assets": "ROA",
        "current_ratio": "Current Ratio", "debt_to_equity": "Debt / Equity",
        "shares_outstanding": "Shares Outstanding",
    }
    for key, label in labels.items():
        val = pre_financials.get(key)
        if val:
            lines.append(f"  {label}: {val}")
    return "\n".join(lines) if lines else "  (financial metrics unavailable)"


def _merge_financials(result: dict, pre_financials: dict) -> dict:
    """Inject pre-extracted financial data into Claude's qualitative result."""
    import copy
    defaults = copy.deepcopy(_FINANCIAL_DEFAULTS)

    # Apply pre_financials values on top of defaults
    for flat_key, (section, field) in _FINANCIAL_FIELD_MAP.items():
        val = pre_financials.get(flat_key)
        if val:
            defaults[section][field] = val

    # Merge sections into result (Claude's qualitative output takes priority for non-financial)
    for section, fields in defaults.items():
        result.setdefault(section, {})
        for field, value in fields.items():
            result[section].setdefault(field, value)

    return result


def _parse_json(raw: str) -> dict:
    """Parse JSON from the response, with progressive fallback repair.

    Attempt order:
    1. json.loads on the cleaned text (fastest, zero side-effects)
    2. json_repair  — handles missing commas, trailing commas, single-quotes, etc.
    3. Regex-extract the outermost {...} block then run through json_repair
    """
    # Strip ```json ... ``` fences if present
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*```$", "", raw)
    raw = raw.strip()

    # 1 — standard parse
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # 2 — json_repair handles missing commas, unescaped chars, etc.
    try:
        return json.loads(repair_json(raw))
    except (json.JSONDecodeError, ValueError):
        pass

    # 3 — extract outermost {...} block then repair
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        try:
            return json.loads(repair_json(match.group(0)))
        except (json.JSONDecodeError, ValueError):
            pass

    raise ValueError(
        "Claude did not return parseable JSON after repair attempts. "
        "Please regenerate the report."
    )
