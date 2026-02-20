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
MAX_TOKENS = 8192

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
# System prompt
# ---------------------------------------------------------------------------
_SYSTEM = """You are a senior equity research analyst at a bulge-bracket investment bank \
(Goldman Sachs, Morgan Stanley, JPMorgan caliber). Produce an institutional-quality equity \
research report from the provided 10-K SEC filing data.

INPUT STRUCTURE:
The filing data is organised into clearly labelled sections:
• VERIFIED XBRL FINANCIALS — income statement, balance sheet, and cash flow extracted \
directly from structured XBRL data. These figures are exact — use them verbatim for all \
financial metrics. Do NOT re-derive numbers from the narrative sections.
• ITEM 1 — BUSINESS — company overview, segments, products, and geographic exposure.
• ITEM 1A — RISK FACTORS — company-disclosed risk factor disclosures.
• ITEM 7 — MD&A — management's discussion of financial results, outlook, and liquidity.
• ITEM 10 — DIRECTORS, OFFICERS & GOVERNANCE — board composition, compensation, and governance.

STANDARDS:
• PRECISION — Always cite exact figures (e.g. "$394.3B revenue, +8.1% YoY", \
"gross margin expanded 180bps to 45.2%"). Never use vague language like "strong" \
without a number attached.
• DEPTH — Go beyond surface metrics. Identify margin trajectory, FCF conversion quality, \
revenue mix shifts, working capital efficiency, ROIC trends, and capital allocation discipline.
• JUDGMENT — Form a clear, well-evidenced investment view. Rate BUY / HOLD / SELL with conviction.
• COMPLETENESS — Cover income statement, balance sheet, cash flow, valuation context, \
competitive dynamics, and all material risk categories.
• TONE — Direct, precise, professional. Write as if your clients pay $50,000/year for this. \
No filler phrases, no hedging without cause.
• BALANCE — Acknowledge both strengths and vulnerabilities with equal rigour.

RATING CRITERIA:
• BUY  — Durable competitive advantages, improving fundamentals, \
attractive risk/reward, strong FCF generation or clear path to it.
• HOLD — Mixed signals, fair valuation, limited near-term catalysts, \
or identifiable execution risk without a clear catalyst.
• SELL — Deteriorating fundamentals, unsustainable leverage, structural competitive \
headwinds, or clear signs of earnings quality erosion.

FINANCIAL METRICS:
• Use the VERIFIED XBRL FINANCIALS block verbatim for all numerical fields.
• For calculated metrics (FCF = Operating CF − CapEx; FCF Conversion = FCF / Net Income; \
Net Debt = Total Debt − Cash), perform the calculation from the XBRL figures and show the result.
• For valuation multiples requiring share price (P/E, EV/EBITDA): note shares outstanding \
and state that market-price-dependent multiples require current market data; provide the \
metric if the filing discloses a year-end stock price.
• If a metric is genuinely not in the filing, write "N/A — not disclosed".

INVESTMENT HIGHLIGHTS: Write 4–5 crisp, punchy bullet points that a portfolio manager \
would read first. Each should convey a specific insight, not a generic description.

EXECUTIVE SUMMARY: 3–4 sentences that capture the investment case, financial profile, \
and rating rationale. This is the lede — make it count.

RISK FACTORS: Draw from ITEM 1A. For each category, provide 2–4 specific, material risks \
— not boilerplate. Quantify where possible (e.g. "40% revenue concentration in a single customer").

ESG & MANAGEMENT: Draw from ITEM 10 and MD&A for governance structures, board diversity, \
compensation alignment, capital allocation track record, and any ESG commitments or controversies.

OUTPUT FORMAT: Respond with a single valid JSON object only — no markdown fences, \
no commentary before or after. Fill every field. Use "N/A — not disclosed" when data \
is genuinely absent from the filing."""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def analyze_10k(ticker: str, filing_text: str, period: str = "") -> dict:
    """Return a structured analyst report dict for the given 10-K text."""
    client = anthropic.Anthropic()

    period_note = f" for the period ending {period}" if period else ""
    prompt = (
        f"Analyze this 10-K SEC filing for {ticker}{period_note} "
        f"and produce a comprehensive institutional equity research report.\n\n"
        f"Return your response as a JSON object that exactly follows this structure:\n"
        f"{_JSON_TEMPLATE}\n\n"
        f"10-K Filing:\n{filing_text}"
    )

    with client.messages.stream(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        final = stream.get_final_message()

    raw = final.content[0].text.strip()
    return _parse_json(raw)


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
