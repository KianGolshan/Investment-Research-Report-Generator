"""
risk_tracker.py — 10-K Risk Factor Evolution Tracker

Data layer for fetching, compressing, and analyzing how a company's risk factors
have evolved across multiple years of 10-K filings.

Token optimization philosophy:
  1. Extract first, then analyze — never send raw 10-K text to Claude.
  2. One batched Sonnet call for all years beats N per-year calls.
  3. Structured local compression before any API call (~95% token reduction).
  4. Disk cache everything — analyzed tickers cost $0 to re-display.
  5. Haiku for deduplication, Sonnet only for the final synthesis call.
  6. Cache keys are deterministic: {ticker}_{fy}_{content_hash}.json

Public API:
  fetch_and_compress_risk_factors(ticker, num_years) -> dict[str, dict]
  analyze_risk_evolution(ticker, compressed_years) -> dict
"""

import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from edgar import Company, set_identity, use_local_storage
from json_repair import repair_json

load_dotenv()

# SEC-required identity (reuses same env var as edgar_fetcher)
_identity = os.getenv("EDGAR_IDENTITY", "FinancialReportGenerator reports@example.com")
set_identity(_identity)
use_local_storage(True)

# Disk cache directory
CACHE_DIR = Path("risk_cache")
CACHE_DIR.mkdir(exist_ok=True)

# Claude models
_HAIKU_MODEL  = "claude-haiku-4-5-20251001"
_SONNET_MODEL = "claude-sonnet-4-6"

# Module-level TenK object cache — persists for the lifetime of the Streamlit process.
# Avoids re-parsing the same filing on every interaction within a session.
_tenk_obj_cache: dict = {}

# ---------------------------------------------------------------------------
# Risk category taxonomy — pure keyword matching, zero API cost
# ---------------------------------------------------------------------------

RISK_CATEGORIES = {
    "Macro/Market": [
        "interest rate", "inflation", "recession", "gdp", "economic downturn",
        "currency", "foreign exchange", "fx risk", "market volatility", "credit market",
    ],
    "Regulatory/Legal": [
        "regulation", "compliance", "legal", "litigation", "lawsuit", "sec ",
        "ftc", "gdpr", "antitrust", "regulatory", "enforcement", "penalty",
        "government action", "legislation",
    ],
    "Technology/Cyber": [
        "cybersecurity", "cyber", "data breach", "hacking", "ransomware",
        "artificial intelligence", " ai ", "machine learning", "technology",
        "system failure", "outage", "data privacy", "data security",
    ],
    "Competitive": [
        "competition", "competitor", "market share", "pricing pressure",
        "substitute", "competitive landscape", "new entrant", "disrupt",
    ],
    "Operational": [
        "supply chain", "manufacturing", "operations", "talent", "employee",
        "key personnel", "workforce", "labor", "vendor", "third-party",
        "execution risk", "business continuity",
    ],
    "Financial": [
        "debt", "liquidity", "credit", "cash flow", "leverage", "covenant",
        "refinanc", "interest expense", "capital market", "funding", "solvency",
        "impairment", "goodwill",
    ],
    "Geopolitical": [
        "geopolitical", "war", "conflict", "sanctions", "tariff", "trade war",
        "china", "russia", "export control", "political instability",
        "international trade",
    ],
    "Climate/ESG": [
        "climate", "environmental", "esg", "carbon", "sustainability",
        "weather", "natural disaster", "flood", "wildfire", "greenhouse",
    ],
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def fetch_and_compress_risk_factors(ticker: str, num_years: int = 5) -> dict:
    """Fetch and compress risk factor sections for the most recent num_years 10-K filings.

    All processing is local — zero API calls unless Haiku deduplication is needed
    for an unusually verbose filer (>60 parsed risk items in a single year).

    Returns:
        dict keyed by fiscal year label (e.g. "FY2024"), each value is a
        compressed dict from _compress_risk_text_locally().
        Sorted most-recent-last (chronological order for analysis).
    """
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
        raise ValueError(f"Could not retrieve 10-K filings for '{ticker}': {exc}") from exc

    recent = list(filings_obj)[:num_years]
    if not recent:
        raise ValueError(f"No 10-K filings found for '{ticker}'.")

    result: dict = {}

    for i, filing in enumerate(recent):
        # Parse fiscal year from period_of_report
        period = filing.period_of_report or ""
        try:
            fy = str(datetime.strptime(period, "%Y-%m-%d").year)
        except (ValueError, TypeError):
            fy = f"Filing{i + 1}"
        fy_label = f"FY{fy}"

        # Extract risk_factors text — use module-level cache to avoid re-parsing
        # filing.obj() deserializes the full HTML filing; this is the primary bottleneck.
        # With use_local_storage(True), the file is local after the first run, but
        # deserialization still takes 2-10s per filing without a cache.
        raw_text = ""
        try:
            acc = getattr(filing, "accession_number", None) or str(i)
            if acc in _tenk_obj_cache:
                tenk = _tenk_obj_cache[acc]
            else:
                tenk = filing.obj()
                _tenk_obj_cache[acc] = tenk
            if tenk is not None:
                raw_text = getattr(tenk, "risk_factors", None) or ""
        except Exception:
            pass

        if not raw_text or len(raw_text) < 200:
            continue

        # Deterministic cache key: ticker + fy + hash of first 10K chars
        content_hash = hashlib.md5(raw_text[:10_000].encode()).hexdigest()[:8]
        cache_path = CACHE_DIR / f"{ticker}_{fy_label}_{content_hash}.json"

        if cache_path.exists():
            try:
                with open(cache_path) as fh:
                    result[fy_label] = json.load(fh)
                continue
            except Exception:
                pass

        # Local compression — pure Python, zero API cost
        compressed = _compress_risk_text_locally(raw_text)
        compressed["fiscal_year"] = fy_label

        # Optional Haiku deduplication for unusually large risk sections (>60 items)
        total_items = sum(len(v) for v in compressed["categories"].values())
        if total_items > 60:
            compressed = _haiku_compress_if_needed(compressed, ticker=ticker, max_items=55)

        # Write to disk cache
        try:
            with open(cache_path, "w") as fh:
                json.dump(compressed, fh, indent=2)
        except Exception:
            pass

        result[fy_label] = compressed

    if not result:
        raise ValueError(
            f"Could not extract risk factor text from any of the {len(recent)} "
            f"10-K filings found for '{ticker}'. The filings may not have structured "
            f"risk factor sections."
        )

    # Return in chronological order (oldest first) for the analysis prompt
    return dict(sorted(result.items()))


def analyze_risk_evolution(ticker: str, compressed_years: dict) -> dict:
    """Run a single Claude Sonnet call to analyze risk factor evolution across all years.

    Makes one batched API call with compressed data for all years (~4K–10K tokens input).
    Returns complete analysis: yoy_diffs + longitudinal themes + heatmap.
    Fully disk-cached — re-running the same ticker costs $0.

    Estimated cost: ~$0.04–0.06 for a 5-year analysis (first run only).
    """
    years_sorted = sorted(compressed_years.keys())

    # Deterministic cache key based on ticker + year labels + risk counts
    cache_key_data = {k: compressed_years[k].get("total_risk_count", 0) for k in years_sorted}
    years_hash = hashlib.md5(
        (ticker + json.dumps(cache_key_data, sort_keys=True)).encode()
    ).hexdigest()[:8]
    cache_path = CACHE_DIR / f"{ticker}_analysis_{years_hash}.json"

    if cache_path.exists():
        try:
            with open(cache_path) as fh:
                return json.load(fh)
        except Exception:
            pass

    # Build compressed input text for Claude — 8 items/category max, 100-char summaries
    _cat_list = list(RISK_CATEGORIES.keys())
    n_cats    = len(_cat_list)
    n_years   = len(years_sorted)

    sections = []
    for fy in years_sorted:
        data = compressed_years[fy]
        lines = [f"=== {fy} ({data.get('total_risk_count', '?')} risks) ==="]
        for cat, items in data.get("categories", {}).items():
            if not items:
                continue
            lines.append(f"[{cat}]")
            for item in items[:8]:  # 8 per category keeps tokens tight
                summary = item.get("summary", "")[:100]
                lines.append(f"  • {item['title']}: {summary}")
        sections.append("\n".join(lines))

    all_years_text = "\n\n".join(sections)

    # Build YoY transition pairs
    yoy_pairs = [
        f"{years_sorted[i]}_to_{years_sorted[i + 1]}"
        for i in range(n_years - 1)
    ]

    # Build the heatmap example row (correct list comprehension — no aliasing)
    _example_row = "[" + ", ".join(["1"] * n_years) + "]"
    _cat_rows    = "\n".join(
        f'    {_example_row}   // row {i}: {cat}'
        for i, cat in enumerate(_cat_list)
    )

    # Build the yoy_diffs keys block for the prompt
    _yoy_keys_block = "\n".join(f'    "{p}": {{...}}' for p in yoy_pairs) if yoy_pairs else '    "N/A": {"note": "only 1 year"}'

    prompt = f"""Analyze {n_years} years of pre-compressed 10-K risk factor data for {ticker}.

YEARS: {', '.join(years_sorted)}
YOY PAIRS: {', '.join(yoy_pairs) if yoy_pairs else 'none'}

RISK DATA (title: first ~1 sentence per item):
{all_years_text}

Return a single JSON object with exactly two top-level keys: "yoy_diffs" and "longitudinal".

YOY_DIFFS — one key per adjacent year pair:
{_yoy_keys_block}

Each pair object must contain:
  "new_risks": 3–5 risks first appearing in the newer year. Each item: {{"title": "...", "summary": "...", "category": "..."}}
  "removed_risks": 3–5 risks dropped in the newer year. Same shape.
  "escalated_risks": 3–5 risks that materially grew in scope. Each item: {{"title": "...", "what_changed": "...", "category": "..."}}
  "de_escalated_risks": 3–5 risks that materially shrank. Same shape as escalated.
  "unchanged_count": integer — estimated count of unchanged risks
  "risk_trajectory": exactly one of: "INCREASING", "STABLE", "DECREASING"

LONGITUDINAL — one object with:
  "emerging_themes": 2–4 themes growing in prominence. Each: {{"theme": "...", "description": "..."}}
  "fading_themes": 2–4 themes receding. Same shape.
  "persistent_risks": list of 3–6 risk title strings present in nearly all years
  "overall_trajectory": exactly one of: "INCREASING", "STABLE", "DECREASING"
  "executive_summary": 2–3 sentence narrative of the overall risk trajectory
  "heatmap": object with:
    "categories": {json.dumps(_cat_list)}
    "years": {json.dumps(years_sorted)}
    "scores": 2D array — {n_cats} rows × {n_years} columns of integers 1–4.
      1=minimal, 2=moderate, 3=significant, 4=critical.
      Row i corresponds to category i in the categories list above.
      Column j corresponds to year j in the years list above.
      Every row must be independent — do NOT copy rows.
      Required shape (replace 1s with your actual scores):
{_cat_rows}

Return ONLY valid JSON. No markdown fences, no commentary."""

    client = anthropic.Anthropic()
    response = client.messages.create(
        model=_SONNET_MODEL,
        max_tokens=4000,
        temperature=0,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = response.content[0].text.strip()
    result = _parse_json(raw)

    # Write to disk cache
    try:
        with open(cache_path, "w") as fh:
            json.dump(result, fh, indent=2)
    except Exception:
        pass

    return result


# ---------------------------------------------------------------------------
# Local compression — pure Python, zero API cost
# ---------------------------------------------------------------------------

def _compress_risk_text_locally(raw_text: str) -> dict:
    """Compress raw risk factor text into a structured summary.

    Reduces a 20K–50K word risk section to ~800–1,200 words of structured data.
    Typical token reduction: ~95%.

    Returns:
        {
          "fiscal_year": "",          # filled in by caller
          "total_risk_count": int,
          "categories": {str: [{"title": str, "summary": str}]},
          "raw_titles": [str],
        }
    """
    risk_items = _split_risk_items(raw_text)

    categorized: dict = {cat: [] for cat in RISK_CATEGORIES}
    categorized["Other"] = []
    raw_titles: list = []

    for item in risk_items:
        title = item["title"]
        body  = item["body"]

        # First 2 sentences capture "what is this risk" + key exposure
        sentences = _split_sentences(body)
        summary   = " ".join(sentences[:2]).strip()

        category = _categorize_risk(title + " " + summary[:200])
        raw_titles.append(title)
        categorized[category].append({"title": title, "summary": summary})

    # Drop empty categories
    categories = {k: v for k, v in categorized.items() if v}

    return {
        "fiscal_year": "",
        "total_risk_count": len(risk_items),
        "categories": categories,
        "raw_titles": raw_titles,
    }


def _split_risk_items(text: str) -> list[dict]:
    """Split risk factor text into individual risk items.

    Tries four strategies in priority order, returning on first success:
    1. Markdown **Bold** headers (edgartools often produces these)
    2. ALL-CAPS header lines
    3. Numbered items (1., 2., I., II.)
    4. Paragraph splitting fallback
    """
    # Strategy 1: Markdown **Bold** or __underline__ headers
    bold_pat = re.compile(r'\*\*([^*\n]{5,150})\*\*|__([^_\n]{5,150})__', re.MULTILINE)
    bold_matches = list(bold_pat.finditer(text))
    if len(bold_matches) >= 3:
        items = []
        for i, m in enumerate(bold_matches):
            title = (m.group(1) or m.group(2)).strip()
            # Skip headers that are clearly table-of-contents style (very short, all numbers)
            if len(title) < 8:
                continue
            start = m.end()
            end   = bold_matches[i + 1].start() if i + 1 < len(bold_matches) else len(text)
            body  = text[start:end].strip()
            # Strip any nested bold markers from body
            body  = re.sub(r'\*\*.*?\*\*|__.*?__', ' ', body, flags=re.DOTALL).strip()
            if len(body) > 30:
                items.append({"title": title, "body": body[:2_000]})
        if len(items) >= 3:
            return items

    # Strategy 2: ALL-CAPS header lines (≥10 chars, mostly uppercase)
    allcaps_pat = re.compile(
        r'^([A-Z][A-Z\s,/\-\'\.]{9,130})$',
        re.MULTILINE,
    )
    allcaps_matches = list(allcaps_pat.finditer(text))
    if len(allcaps_matches) >= 3:
        items = []
        for i, m in enumerate(allcaps_matches):
            title = m.group(1).strip().title()
            start = m.end()
            end   = allcaps_matches[i + 1].start() if i + 1 < len(allcaps_matches) else len(text)
            body  = text[start:end].strip()
            if len(body) > 30:
                items.append({"title": title, "body": body[:2_000]})
        if len(items) >= 3:
            return items

    # Strategy 3: Numbered items — "1.", "2.", Roman numerals "I.", "II.", "III."
    numbered_pat = re.compile(
        r'(?:^|\n)[ \t]*(?:\d{1,2}|[IVX]{1,5})\.\s+([^\n]{10,150})',
        re.MULTILINE,
    )
    numbered_matches = list(numbered_pat.finditer(text))
    if len(numbered_matches) >= 3:
        items = []
        for i, m in enumerate(numbered_matches):
            title = m.group(1).strip()
            start = m.end()
            end   = numbered_matches[i + 1].start() if i + 1 < len(numbered_matches) else len(text)
            body  = text[start:end].strip()
            if len(body) > 30:
                items.append({"title": title, "body": body[:2_000]})
        if len(items) >= 3:
            return items

    # Strategy 4: Paragraph fallback — treat each paragraph as a risk item
    paragraphs = re.split(r'\n\s*\n', text)
    items = []
    for para in paragraphs:
        para = para.strip()
        if len(para) < 80:
            continue
        lines = para.split("\n")
        title = lines[0].strip()[:150]
        body  = " ".join(lines[1:]).strip() if len(lines) > 1 else para[:300]
        if title and len(body) > 20:
            items.append({"title": title, "body": body[:2_000]})

    return items or [{"title": "Risk Factors Overview", "body": text[:2_000]}]


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences using punctuation boundaries."""
    # Split on '. ', '! ', '? ' followed by an uppercase letter
    raw = re.split(r'(?<=[.!?])\s+(?=[A-Z])', text)
    return [s.strip() for s in raw if len(s.strip()) > 10]


def _categorize_risk(text: str) -> str:
    """Assign the best-matching risk category via keyword scoring."""
    text_lower = text.lower()
    best_cat   = "Other"
    best_score = 0

    for category, keywords in RISK_CATEGORIES.items():
        score = sum(1 for kw in keywords if kw in text_lower)
        if score > best_score:
            best_score = score
            best_cat   = category

    return best_cat


# ---------------------------------------------------------------------------
# Optional Haiku pre-compression for large filers (>60 risk items)
# ---------------------------------------------------------------------------

def _haiku_compress_if_needed(compressed: dict, ticker: str = "",
                               max_items: int = 55) -> dict:
    """Deduplicate near-identical risks using claude-haiku-4-5.

    Only called when a year has >60 parsed risk items (rare — AAPL, META, etc.).
    Prevents token blowout on the main Sonnet call.
    Intermediate result is disk-cached.
    """
    all_items = []
    for cat, items in compressed["categories"].items():
        for item in items:
            all_items.append({**item, "_category": cat})

    if len(all_items) <= max_items:
        return compressed

    fy = compressed.get("fiscal_year", "")

    # Check cache
    items_hash = hashlib.md5(
        json.dumps([i["title"] for i in all_items]).encode()
    ).hexdigest()[:8]
    haiku_cache = CACHE_DIR / f"haiku_{ticker}_{fy}_{items_hash}.json"

    if haiku_cache.exists():
        try:
            with open(haiku_cache) as fh:
                deduped = json.load(fh)
            return _rebuild_from_deduped(compressed, deduped)
        except Exception:
            pass

    # Build compact prompt — titles + first 100 chars of summary only
    items_text = "\n".join(
        f"{i + 1}. [{item['_category']}] {item['title']}: "
        f"{item.get('summary', '')[:100]}"
        for i, item in enumerate(all_items)
    )

    prompt = (
        f"Below are {len(all_items)} risk factor items from a single 10-K filing. "
        f"Many may be near-duplicates or sub-items of the same underlying risk.\n\n"
        f"Deduplicate and merge near-identical risks, keeping the most informative "
        f"version. Return at most {max_items} canonical items as a JSON array.\n"
        f'Each item: {{"title": "str", "summary": "str", "_category": "str"}}\n\n'
        f"Risk items:\n{items_text}\n\n"
        f"Return only the JSON array."
    )

    client = anthropic.Anthropic()
    try:
        resp = client.messages.create(
            model=_HAIKU_MODEL,
            max_tokens=2_500,
            messages=[{"role": "user", "content": prompt}],
        )
        raw    = resp.content[0].text.strip()
        deduped = json.loads(_parse_json_array(raw))

        # Cache
        try:
            with open(haiku_cache, "w") as fh:
                json.dump(deduped, fh)
        except Exception:
            pass

        return _rebuild_from_deduped(compressed, deduped)

    except Exception:
        # Fallback: simple truncation if Haiku fails
        new_cats: dict = {}
        count = 0
        for cat, items in compressed["categories"].items():
            for item in items:
                if count >= max_items:
                    break
                new_cats.setdefault(cat, []).append(item)
                count += 1
            if count >= max_items:
                break
        compressed["categories"] = new_cats
        compressed["total_risk_count"] = count
        return compressed


def _rebuild_from_deduped(original: dict, deduped: list) -> dict:
    """Rebuild a compressed dict from a Haiku-deduped item list."""
    new_cats: dict = {}
    for item in deduped:
        cat = item.pop("_category", "Other")
        new_cats.setdefault(cat, []).append({"title": item.get("title", ""),
                                              "summary": item.get("summary", "")})
    result = dict(original)
    result["categories"]       = new_cats
    result["total_risk_count"] = len(deduped)
    return result


# ---------------------------------------------------------------------------
# JSON parsing helpers
# ---------------------------------------------------------------------------

def _parse_json(raw: str) -> dict:
    """Parse JSON with fallback repair."""
    raw = re.sub(r'^```(?:json)?\s*', '', raw, flags=re.IGNORECASE)
    raw = re.sub(r'\s*```$', '', raw).strip()

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    try:
        return json.loads(repair_json(raw))
    except (json.JSONDecodeError, ValueError):
        pass

    match = re.search(r'\{.*\}', raw, re.DOTALL)
    if match:
        try:
            return json.loads(repair_json(match.group(0)))
        except (json.JSONDecodeError, ValueError):
            pass

    raise ValueError("Claude did not return parseable JSON.")


def _parse_json_array(raw: str) -> str:
    """Extract and return a JSON array string from raw text."""
    raw = re.sub(r'^```(?:json)?\s*', '', raw, flags=re.IGNORECASE)
    raw = re.sub(r'\s*```$', '', raw).strip()
    match = re.search(r'\[.*\]', raw, re.DOTALL)
    if match:
        return match.group(0)
    return raw
