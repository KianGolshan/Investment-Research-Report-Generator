"""
app.py — Financial Report Generator
Sleek, investment-bank quality Streamlit front-end.
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from claude_analyzer import analyze_10k, analyze_10q
from edgar_fetcher import extract_filing_text, extract_financials, search_filings
from pdf_generator import generate_pdf

load_dotenv()

# ---------------------------------------------------------------------------
# Saved reports persistence
# ---------------------------------------------------------------------------

SAVED_DIR = Path("saved_reports")
SAVED_DIR.mkdir(exist_ok=True)


def _save_report(name: str, report: dict, filing_url: str) -> str:
    slug = re.sub(r"[^\w\-]", "_", name)[:40]
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{slug}_{ts}.json"
    payload = {
        "name":       name,
        "saved_at":   datetime.now().isoformat(),
        "ticker":     report.get("ticker", ""),
        "fiscal_year": report.get("fiscal_year", ""),
        "filing_url": filing_url,
        "report":     report,
    }
    with open(SAVED_DIR / filename, "w") as fh:
        json.dump(payload, fh, indent=2)
    return filename


def _load_all_saved() -> list[dict]:
    out = []
    for fp in sorted(SAVED_DIR.glob("*.json"),
                     key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            with open(fp) as fh:
                data = json.load(fh)
                data["_filename"] = fp.name
                out.append(data)
        except Exception:
            pass
    return out


def _delete_saved(filename: str):
    path = SAVED_DIR / filename
    if path.exists():
        path.unlink()


# ---------------------------------------------------------------------------
# Page config & CSS
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Equity Research | Financial Report Generator",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
/* ── Sidebar ─────────────────────────────────────────────── */
section[data-testid="stSidebar"] > div:first-child {
    background: #0a1628;
    border-right: 1px solid #1e3a5f;
}
section[data-testid="stSidebar"] .stMarkdown,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] span,
section[data-testid="stSidebar"] div {
    color: #e2e8f0 !important;
}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    color: #ffffff !important;
}
section[data-testid="stSidebar"] .stTextInput input {
    background: #1e3a5f !important;
    border: 1px solid #2d4f7c !important;
    color: #ffffff !important;
    border-radius: 4px;
}
section[data-testid="stSidebar"] .stSelectbox > div > div {
    background: #1e3a5f !important;
    border: 1px solid #2d4f7c !important;
    color: #ffffff !important;
}
section[data-testid="stSidebar"] .stButton > button {
    background: #c9a84c !important;
    color: #0a1628 !important;
    font-weight: 700;
    border: none;
    border-radius: 4px;
}
section[data-testid="stSidebar"] .stButton > button:hover {
    background: #d4b96a !important;
}

/* ── Main content ───────────────────────────────────────── */
.main { background: #f8fafc; }

.cover-banner {
    background: linear-gradient(135deg, #0a1628 0%, #0d2137 60%, #1a3a5c 100%);
    border-radius: 6px;
    padding: 28px 32px 24px 32px;
    margin-bottom: 20px;
}
.cover-company { font-size: 26px; font-weight: 800; color: #ffffff; margin: 0; }
.cover-sub { font-size: 13px; color: #94a3b8; margin-top: 4px; }
.cover-sector { font-size: 12px; color: #c9a84c; margin-top: 6px; letter-spacing: 0.5px; }

.rating-buy  { background:#dcfce7; color:#14532d; border:1.5px solid #16a34a; }
.rating-hold { background:#fef9c3; color:#78350f; border:1.5px solid #d97706; }
.rating-sell { background:#fee2e2; color:#7f1d1d; border:1.5px solid #dc2626; }
.rating-badge {
    display:inline-block; padding:6px 20px; border-radius:4px;
    font-size:15px; font-weight:800; letter-spacing:1px;
}

.kpi-card {
    background:#ffffff; border:1px solid #e2e8f0; border-radius:6px;
    padding:14px 18px; border-top: 3px solid #0a1628;
}
.kpi-label {
    font-size:10px; font-weight:700; color:#64748b;
    text-transform:uppercase; letter-spacing:0.8px; margin-bottom:5px;
}
.kpi-value { font-size:18px; font-weight:800; color:#0a1628; }

.section-card {
    background:#ffffff; border:1px solid #e2e8f0; border-radius:6px;
    padding:22px 24px; margin-bottom:14px;
}
.section-title {
    font-size:13px; font-weight:700; color:#0a1628;
    text-transform:uppercase; letter-spacing:0.8px;
    border-left:3px solid #c9a84c; padding-left:10px;
    margin-bottom:12px;
}
.divider { border:none; border-top:1px solid #e2e8f0; margin:16px 0; }

.bull-point { color:#14532d; }
.bear-point { color:#7f1d1d; }
.catalyst-point { color:#0a1628; }

.risk-cat-header {
    font-size:11px; font-weight:700; color:#0a1628;
    text-transform:uppercase; letter-spacing:0.6px;
    background:#f1f5f9; padding:6px 10px; border-radius:4px;
    margin-bottom:6px; margin-top:10px;
}
.sidebar-divider {
    border: none; border-top: 1px solid #1e3a5f; margin: 16px 0;
}
.source-footnote {
    font-size:11px; color:#94a3b8; padding:10px 0 4px 0;
    border-top: 1px solid #e2e8f0; margin-top:16px;
}
.compare-header {
    background:#f1f5f9; border-radius:6px; padding:10px 14px;
    font-size:12px; font-weight:700; color:#0a1628;
    text-transform:uppercase; letter-spacing:0.6px; margin-bottom:8px;
}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _kpi(label: str, value: str) -> str:
    return (
        f'<div class="kpi-card">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div>'
        f'</div>'
    )


def _section(title: str) -> str:
    return f'<div class="section-title">{title}</div>'


def _rating_badge(rating: str) -> str:
    cls  = {"BUY": "rating-buy", "SELL": "rating-sell"}.get(rating, "rating-hold")
    icon = {"BUY": "▲", "SELL": "▼"}.get(rating, "◆")
    return f'<span class="rating-badge {cls}">{icon} {rating}</span>'


def _bullet_list(items: list, css_class: str = "", prefix: str = "•") -> str:
    if not items:
        return "<p style='color:#64748b'>N/A</p>"
    rows = "".join(
        f'<li class="{css_class}" style="margin-bottom:6px">{prefix} {item}</li>'
        for item in items
    )
    return f'<ul style="list-style:none;padding-left:0;margin:0">{rows}</ul>'


def _metric_row(rows: list) -> str:
    """rows = list of (label, value) tuples"""
    trs = "".join(
        f"""<tr>
              <td style="padding:7px 12px;font-size:13px;color:#475569;width:55%">{l}</td>
              <td style="padding:7px 12px;font-size:13px;font-weight:700;color:#0a1628;text-align:right">{v}</td>
            </tr>"""
        for l, v in rows
    )
    return (
        f'<table style="width:100%;border-collapse:collapse;'
        f'border:1px solid #e2e8f0;border-radius:6px;overflow:hidden">'
        f'<tbody>{trs}</tbody></table>'
    )


def _escape_html(text: str) -> str:
    """Escape $ signs for use inside unsafe_allow_html=True markdown strings."""
    return text.replace("$", "&#36;")


def _esc(text: str) -> str:
    """Escape $ signs for use in regular st.markdown() / st.write() calls."""
    return str(text).replace("$", r"\$")


def _source_footnote_html(filing_url: str, company: str, fy: str,
                          form_type: str = "10-K") -> str:
    if not filing_url:
        return ""
    period_label = f"FY{fy}" if form_type == "10-K" else f"Q ended {fy}"
    return (
        f'<div class="source-footnote">'
        f'📂 <strong>Source:</strong> '
        f'<a href="{filing_url}" target="_blank" style="color:#c9a84c">'
        f'SEC EDGAR {form_type} Filing — {company}, {period_label}</a>'
        f' &nbsp;·&nbsp; AI analysis via Claude Sonnet'
        f'</div>'
    )


def _compare_metric(label: str, v1: str, v2: str) -> str:
    return (
        f'<tr>'
        f'<td style="padding:6px 10px;font-size:12px;color:#475569;width:40%">{label}</td>'
        f'<td style="padding:6px 10px;font-size:12px;font-weight:700;color:#0a1628;text-align:right;width:30%">{v1}</td>'
        f'<td style="padding:6px 10px;font-size:12px;font-weight:700;color:#0a1628;text-align:right;width:30%">{v2}</td>'
        f'</tr>'
    )


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.markdown("""
        <div style="padding:8px 0 4px 0">
          <p style="font-size:11px;letter-spacing:2px;color:#c9a84c;margin:0;font-weight:700">
            EQUITY RESEARCH
          </p>
          <p style="font-size:19px;font-weight:800;color:#ffffff;margin:4px 0 0 0;line-height:1.2">
            Financial Report<br>Generator
          </p>
        </div>
    """, unsafe_allow_html=True)

    st.markdown('<hr class="sidebar-divider">', unsafe_allow_html=True)

    if not os.getenv("ANTHROPIC_API_KEY"):
        st.error("ANTHROPIC_API_KEY not set in .env", icon="🔑")
        st.stop()

    ticker_input = st.text_input(
        "TICKER SYMBOL",
        placeholder="e.g. AAPL, MSFT, NVDA",
        max_chars=10,
    ).upper().strip()

    filing_type_label = st.radio(
        "FILING TYPE",
        options=["📄  10-K  Annual", "📋  10-Q  Quarterly"],
        horizontal=True,
    )
    form = "10-K" if "10-K" in filing_type_label else "10-Q"

    search_btn = st.button("🔍  Find Filings", use_container_width=True)

    # Handle search
    if search_btn and ticker_input:
        ticker_changed = st.session_state.get("search_ticker") != ticker_input
        form_changed   = st.session_state.get("search_form")   != form
        if ticker_changed or form_changed:
            for key in ["filings_meta", "report_data", "pdf_bytes",
                        "search_ticker", "search_form", "selected_period_idx",
                        "filing_url", "report_form_type"]:
                st.session_state.pop(key, None)

        if "filings_meta" not in st.session_state:
            with st.spinner("Searching SEC EDGAR…"):
                try:
                    filings = search_filings(ticker_input, form=form)
                    st.session_state.filings_meta   = filings
                    st.session_state.search_ticker  = ticker_input
                    st.session_state.search_form    = form
                except ValueError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"Unexpected error: {exc}")

    # Period selector (shown after search)
    if "filings_meta" in st.session_state:
        meta    = st.session_state.filings_meta
        co_name = meta[0].get("company_name", "") if meta else ""
        if co_name:
            st.markdown(f"""
                <p style="font-size:11px;color:#94a3b8;margin:12px 0 2px 0;font-weight:600">
                  COMPANY FOUND
                </p>
                <p style="font-size:14px;color:#ffffff;margin:0;font-weight:700">{co_name}</p>
            """, unsafe_allow_html=True)

        st.markdown('<hr class="sidebar-divider">', unsafe_allow_html=True)
        st.markdown('<p style="font-size:11px;color:#94a3b8;margin:0 0 4px 0;font-weight:600">REPORTING PERIOD</p>',
                    unsafe_allow_html=True)

        labels       = [f["label"] for f in meta]
        selected_idx = st.selectbox(
            "Period",
            options=range(len(labels)),
            format_func=lambda i: labels[i],
            label_visibility="collapsed",
        )

        generate_btn = st.button("📊  Generate Report", use_container_width=True)

        if generate_btn:
            selected       = meta[selected_idx]
            period_display = selected.get("period_formatted", "")
            form_type      = selected.get("form_type", "10-K")

            if st.session_state.get("report_period") != selected["accession_id"]:
                st.session_state.pop("report_data", None)
                st.session_state.pop("pdf_bytes", None)

            if "report_data" not in st.session_state:
                with st.status("Generating institutional report…", expanded=True) as status:
                    try:
                        st.write(f"📥 Extracting {form_type} filing text…")
                        text = extract_filing_text(selected["accession_id"], form_type=form_type)

                        st.write("📊 Pre-extracting financial metrics from XBRL + share price…")
                        pre_financials = extract_financials(
                            selected["accession_id"],
                            ticker=st.session_state.search_ticker,
                            period_str=selected["period"],
                        )

                        mode = "qualitative-only" if len(pre_financials) >= 5 else "full"
                        st.write(f"🤖 Analyzing with Claude Sonnet ({form_type}, {mode} mode)…")
                        if form_type == "10-Q":
                            report = analyze_10q(
                                ticker=st.session_state.search_ticker,
                                filing_text=text,
                                period=period_display,
                                pre_financials=pre_financials,
                            )
                        else:
                            report = analyze_10k(
                                ticker=st.session_state.search_ticker,
                                filing_text=text,
                                period=period_display,
                                pre_financials=pre_financials,
                            )
                        st.session_state.report_data      = report
                        st.session_state.report_period    = selected["accession_id"]
                        st.session_state.filing_url       = selected.get("filing_url", "")
                        st.session_state.report_form_type = form_type
                        st.session_state.pop("pdf_bytes", None)
                        status.update(label="✅ Report ready", state="complete", expanded=False)
                    except ValueError as exc:
                        status.update(label="Failed", state="error", expanded=True)
                        st.error(str(exc))
                    except Exception as exc:
                        status.update(label="Error", state="error", expanded=True)
                        st.error(f"Unexpected error: {exc}")

    # ── Saved Reports ───────────────────────────────────────────
    st.markdown('<hr class="sidebar-divider">', unsafe_allow_html=True)
    saved_list = _load_all_saved()

    with st.expander(f"📁  Saved Reports  ({len(saved_list)})", expanded=False):
        if not saved_list:
            st.markdown('<p style="font-size:12px;color:#64748b">No saved reports yet.</p>',
                        unsafe_allow_html=True)
        else:
            for sr in saved_list:
                label = f"{sr['name']}  ({sr['ticker']} FY{sr['fiscal_year']})"
                c1, c2, c3 = st.columns([6, 2, 2])
                with c1:
                    st.markdown(f'<p style="font-size:11px;color:#e2e8f0;margin:4px 0">{label}</p>',
                                unsafe_allow_html=True)
                with c2:
                    if st.button("Load", key=f"load_{sr['_filename']}"):
                        st.session_state.report_data  = sr["report"]
                        st.session_state.filing_url   = sr.get("filing_url", "")
                        st.session_state.search_ticker = sr["ticker"]
                        st.session_state.pop("pdf_bytes", None)
                        st.rerun()
                with c3:
                    if st.button("Del", key=f"del_{sr['_filename']}"):
                        _delete_saved(sr["_filename"])
                        st.rerun()

            # Compare: pick two saved reports
            st.markdown('<hr style="border-color:#1e3a5f;margin:10px 0">', unsafe_allow_html=True)
            st.markdown('<p style="font-size:11px;color:#94a3b8;font-weight:600">COMPARE TWO REPORTS</p>',
                        unsafe_allow_html=True)
            compare_labels = [f"{sr['name']} ({sr['ticker']} FY{sr['fiscal_year']})"
                              for sr in saved_list]
            sel_a = st.selectbox("Report A", range(len(saved_list)),
                                 format_func=lambda i: compare_labels[i],
                                 key="cmp_a", label_visibility="collapsed")
            sel_b = st.selectbox("Report B", range(len(saved_list)),
                                 format_func=lambda i: compare_labels[i],
                                 key="cmp_b", label_visibility="collapsed")
            if st.button("⚖️  Compare", use_container_width=True, key="do_compare"):
                st.session_state.compare_a = saved_list[sel_a]
                st.session_state.compare_b = saved_list[sel_b]
                st.rerun()

    st.markdown('<hr class="sidebar-divider">', unsafe_allow_html=True)
    st.markdown("""
        <p style="font-size:10px;color:#475569;line-height:1.6">
          Source data: SEC EDGAR public filings.<br>
          AI analysis: Claude Sonnet via Anthropic API.<br>
          For informational purposes only.
        </p>
    """, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Compare view (takes priority when active)
# ---------------------------------------------------------------------------

if "compare_a" in st.session_state and "compare_b" in st.session_state:
    ca = st.session_state.compare_a
    cb = st.session_state.compare_b
    ra = ca["report"]
    rb = cb["report"]

    st.markdown(f"""
        <div class="cover-banner">
          <div style="font-size:11px;color:#c9a84c;font-weight:700;letter-spacing:1px;margin:0">
            REPORT COMPARISON
          </div>
          <div style="font-size:20px;font-weight:800;color:#ffffff;margin:6px 0 0 0">
            {ca['name']}  vs  {cb['name']}
          </div>
        </div>
    """, unsafe_allow_html=True)

    col_exit = st.columns([8, 2])[1]
    with col_exit:
        if st.button("✕  Exit Compare"):
            del st.session_state["compare_a"]
            del st.session_state["compare_b"]
            st.rerun()

    def _cmp_tbl(header_a: str, header_b: str, rows: list) -> str:
        head = (
            f'<tr style="background:#0a1628;color:#ffffff">'
            f'<th style="padding:8px 10px;text-align:left;font-size:12px">Metric</th>'
            f'<th style="padding:8px 10px;text-align:right;font-size:12px">{header_a}</th>'
            f'<th style="padding:8px 10px;text-align:right;font-size:12px">{header_b}</th>'
            f'</tr>'
        )
        body = "".join(_compare_metric(l, va, vb) for l, va, vb in rows)
        return (
            f'<table style="width:100%;border-collapse:collapse;'
            f'border:1px solid #e2e8f0;border-radius:6px;overflow:hidden">'
            f'<thead>{head}</thead><tbody>{body}</tbody></table>'
        )

    ha = f"{ra.get('ticker','')} FY{ra.get('fiscal_year','')}"
    hb = f"{rb.get('ticker','')} FY{rb.get('fiscal_year','')}"

    fpa = ra.get("financial_performance", {})
    fpb = rb.get("financial_performance", {})
    bsa = ra.get("balance_sheet", {})
    bsb = rb.get("balance_sheet", {})
    cfa = ra.get("cash_flow", {})
    cfb = rb.get("cash_flow", {})

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Income Statement"), unsafe_allow_html=True)
    st.markdown(_cmp_tbl(ha, hb, [
        ("Revenue",                fpa.get("revenue","N/A"),          fpb.get("revenue","N/A")),
        ("Revenue Growth (YoY)",   fpa.get("revenue_growth_yoy","N/A"), fpb.get("revenue_growth_yoy","N/A")),
        ("Gross Margin",           fpa.get("gross_margin","N/A"),      fpb.get("gross_margin","N/A")),
        ("EBITDA Margin",          fpa.get("ebitda_margin","N/A"),     fpb.get("ebitda_margin","N/A")),
        ("Operating Margin",       fpa.get("operating_margin","N/A"),  fpb.get("operating_margin","N/A")),
        ("Net Income",             fpa.get("net_income","N/A"),        fpb.get("net_income","N/A")),
        ("Net Margin",             fpa.get("net_margin","N/A"),        fpb.get("net_margin","N/A")),
        ("EPS (Diluted)",          fpa.get("eps_diluted","N/A"),       fpb.get("eps_diluted","N/A")),
        ("EPS Growth (YoY)",       fpa.get("eps_growth_yoy","N/A"),    fpb.get("eps_growth_yoy","N/A")),
        ("3-Year Revenue CAGR",    fpa.get("revenue_cagr_3yr","N/A"),  fpb.get("revenue_cagr_3yr","N/A")),
    ]), unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.markdown(_section("Balance Sheet"), unsafe_allow_html=True)
        st.markdown(_cmp_tbl(ha, hb, [
            ("Cash & Equivalents", bsa.get("cash_and_equivalents","N/A"), bsb.get("cash_and_equivalents","N/A")),
            ("Total Debt",         bsa.get("total_debt","N/A"),           bsb.get("total_debt","N/A")),
            ("Net Debt/(Cash)",    bsa.get("net_debt_cash","N/A"),        bsb.get("net_debt_cash","N/A")),
            ("Return on Equity",   bsa.get("return_on_equity","N/A"),     bsb.get("return_on_equity","N/A")),
        ]), unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    with c2:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.markdown(_section("Cash Flow"), unsafe_allow_html=True)
        st.markdown(_cmp_tbl(ha, hb, [
            ("Operating Cash Flow", cfa.get("operating_cash_flow","N/A"), cfb.get("operating_cash_flow","N/A")),
            ("Free Cash Flow",      cfa.get("free_cash_flow","N/A"),      cfb.get("free_cash_flow","N/A")),
            ("FCF Margin",          cfa.get("fcf_margin","N/A"),          cfb.get("fcf_margin","N/A")),
            ("FCF Conversion",      cfa.get("fcf_conversion","N/A"),      cfb.get("fcf_conversion","N/A")),
        ]), unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    # Ratings side by side
    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Ratings & Rationale"), unsafe_allow_html=True)
    rc1, rc2 = st.columns(2)
    for col, rep, hdr in [(rc1, ra, ha), (rc2, rb, hb)]:
        with col:
            rating = rep.get("rating","HOLD")
            badge  = _rating_badge(rating)
            st.markdown(f"**{hdr}** &nbsp; {badge}", unsafe_allow_html=True)
            st.markdown(f"<p style='font-size:13px;color:#475569;margin-top:8px'>{rep.get('rating_rationale','N/A')}</p>",
                        unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    st.stop()


# ---------------------------------------------------------------------------
# Main panel — landing state
# ---------------------------------------------------------------------------

if "report_data" not in st.session_state:
    st.markdown("""
        <div style="text-align:center;padding:80px 20px">
          <p style="font-size:48px;margin:0">📈</p>
          <h2 style="color:#0a1628;font-size:26px;margin:16px 0 8px 0;font-weight:800">
            Institutional Equity Research
          </h2>
          <p style="color:#64748b;font-size:15px;max-width:480px;margin:0 auto">
            Enter a US stock ticker in the sidebar to fetch the latest 10-K filings
            from SEC EDGAR and generate a Goldman Sachs–caliber analyst report.
          </p>
        </div>
    """, unsafe_allow_html=True)
    st.stop()


# ---------------------------------------------------------------------------
# Report display
# ---------------------------------------------------------------------------

report      = st.session_state.report_data
filing_url  = st.session_state.get("filing_url", "")
form_type   = st.session_state.get("report_form_type", "10-K")

ticker   = report.get("ticker", "")
company  = report.get("company_name", "")
fy       = report.get("fiscal_year", "")
fy_end   = report.get("fiscal_year_end_date", "")
sector   = report.get("sector", "")
industry = report.get("industry", "")
rating   = report.get("rating", "HOLD")

# ── Cover banner ────────────────────────────────────────────────────────────
badge_html   = _rating_badge(rating)
period_label = "Fiscal Year" if form_type == "10-K" else "Quarter ended"
filing_link  = (
    f'<a href="{filing_url}" target="_blank" '
    f'style="color:#c9a84c;font-size:11px;text-decoration:underline">📂 SEC EDGAR {form_type} Filing</a>'
    if filing_url else ""
)
st.markdown(f"""
    <div class="cover-banner">
      <div style="display:flex;justify-content:space-between;align-items:flex-start">
        <div>
          <div class="cover-company">{company}</div>
          <div class="cover-sector">{sector.upper()}  ·  {industry.upper()}</div>
          <div class="cover-sub">
            Ticker: {ticker}  ·  {period_label} {fy}  ·  Period: {fy_end}
          </div>
          {f'<div style="margin-top:8px">{filing_link}</div>' if filing_link else ""}
        </div>
        <div style="text-align:right;padding-top:6px">
          {badge_html}
          <div style="font-size:10px;color:#64748b;margin-top:6px">ANALYST RATING</div>
        </div>
      </div>
    </div>
""", unsafe_allow_html=True)

# ── Save / name this report ─────────────────────────────────────────────────
with st.expander("💾  Save this report", expanded=False):
    sc1, sc2 = st.columns([4, 1])
    with sc1:
        default_name = f"{ticker} FY{fy} — {datetime.now().strftime('%b %d %Y')}"
        report_name = st.text_input("Report name", value=default_name, label_visibility="collapsed")
    with sc2:
        if st.button("Save", use_container_width=True):
            fname = _save_report(report_name, report, filing_url)
            st.success(f"Saved as `{fname}`")

# ── KPI strip ───────────────────────────────────────────────────────────────
fp = report.get("financial_performance", {})
cf = report.get("cash_flow", {})
kpis = [
    ("Revenue",      fp.get("revenue", "N/A")),
    ("Rev. Growth",  fp.get("revenue_growth_yoy", "N/A")),
    ("Gross Margin", fp.get("gross_margin", "N/A")),
    ("EBITDA Margin",fp.get("ebitda_margin", "N/A")),
    ("EPS (Diluted)",fp.get("eps_diluted", "N/A")),
    ("Free Cash Flow",cf.get("free_cash_flow", "N/A")),
]
cols = st.columns(len(kpis))
for col, (label, value) in zip(cols, kpis):
    with col:
        st.markdown(_kpi(label, value), unsafe_allow_html=True)

st.markdown("<div style='height:18px'></div>", unsafe_allow_html=True)

# ── Tabs ────────────────────────────────────────────────────────────────────
tab_overview, tab_financials, tab_thesis, tab_risks, tab_competitive = st.tabs([
    "📋  Overview",
    "📊  Financials",
    "💡  Investment Thesis",
    "⚠️  Risk Factors",
    "🏆  Competitive",
])

_footnote = _source_footnote_html(filing_url, company, fy, form_type=form_type)


# ═══════════════════════════════════════════════════════════════
# TAB 1 — OVERVIEW
# ═══════════════════════════════════════════════════════════════
with tab_overview:
    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Investment Highlights"), unsafe_allow_html=True)
    highlights = report.get("investment_highlights", [])
    for h in highlights:
        st.markdown(f"▸ &nbsp; {_escape_html(h)}", unsafe_allow_html=True)
        st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Executive Summary"), unsafe_allow_html=True)
    st.markdown(_esc(report.get("executive_summary", "N/A")))
    st.markdown("</div>", unsafe_allow_html=True)

    bd = report.get("business_description", {})
    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Business Description"), unsafe_allow_html=True)
    st.markdown(_esc(bd.get("overview", "N/A")))
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Business Segments**")
        for s in bd.get("segments", []):
            st.markdown(f"• {_esc(s)}")
    with c2:
        st.markdown("**Key Products / Services**")
        for p in bd.get("key_products_services", []):
            st.markdown(f"• {_esc(p)}")
    with c3:
        st.markdown("**Geographic Exposure**")
        st.markdown(_esc(bd.get("geographic_exposure", "N/A")))
        st.markdown(f"**Headcount:** {_esc(bd.get('headcount', 'N/A'))}")
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Rating Rationale"), unsafe_allow_html=True)
    _rationale = _esc(report.get("rating_rationale", "N/A"))
    if rating == "BUY":
        st.success(f"**▲ BUY**  \n{_rationale}")
    elif rating == "SELL":
        st.error(f"**▼ SELL**  \n{_rationale}")
    else:
        st.warning(f"**◆ HOLD**  \n{_rationale}")
    st.markdown("</div>", unsafe_allow_html=True)

    if _footnote:
        st.markdown(_footnote, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════
# TAB 2 — FINANCIALS
# ═══════════════════════════════════════════════════════════════
with tab_financials:
    fp  = report.get("financial_performance", {})
    bs  = report.get("balance_sheet", {})
    cf  = report.get("cash_flow", {})
    val = report.get("valuation", {})

    if filing_url:
        st.info(
            f"📂 **Audit figures against the source filing:** "
            f"[SEC EDGAR {form_type} → {company} FY{fy}]({filing_url})  \n"
            f"All figures are extracted directly from the financial statements in the {form_type}. "
            f"Search for the metric name in the filing to locate the exact table.",
            icon=None,
        )

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Income Statement"), unsafe_allow_html=True)
    st.markdown(_metric_row([
        ("Revenue",                fp.get("revenue", "N/A")),
        ("Revenue Growth (YoY)",   fp.get("revenue_growth_yoy", "N/A")),
        ("3-Year Revenue CAGR",    fp.get("revenue_cagr_3yr", "N/A")),
        ("Gross Profit",           fp.get("gross_profit", "N/A")),
        ("Gross Margin",           fp.get("gross_margin", "N/A")),
        ("EBITDA",                 fp.get("ebitda", "N/A")),
        ("EBITDA Margin",          fp.get("ebitda_margin", "N/A")),
        ("Operating Income",       fp.get("operating_income", "N/A")),
        ("Operating Margin",       fp.get("operating_margin", "N/A")),
        ("Net Income",             fp.get("net_income", "N/A")),
        ("Net Margin",             fp.get("net_margin", "N/A")),
        ("EPS (Diluted)",          fp.get("eps_diluted", "N/A")),
        ("EPS Growth (YoY)",       fp.get("eps_growth_yoy", "N/A")),
    ]), unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    col_bs, col_cf = st.columns(2)
    with col_bs:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.markdown(_section("Balance Sheet"), unsafe_allow_html=True)
        st.markdown(_metric_row([
            ("Cash & Equivalents",   bs.get("cash_and_equivalents", "N/A")),
            ("Total Debt",           bs.get("total_debt", "N/A")),
            ("Net Debt / (Cash)",    bs.get("net_debt_cash", "N/A")),
            ("Total Assets",         bs.get("total_assets", "N/A")),
            ("Shareholders' Equity", bs.get("shareholders_equity", "N/A")),
            ("Debt / Equity",        bs.get("debt_to_equity", "N/A")),
            ("Current Ratio",        bs.get("current_ratio", "N/A")),
            ("Return on Equity",     bs.get("return_on_equity", "N/A")),
            ("Return on Assets",     bs.get("return_on_assets", "N/A")),
        ]), unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    with col_cf:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.markdown(_section("Cash Flow"), unsafe_allow_html=True)
        st.markdown(_metric_row([
            ("Operating Cash Flow", cf.get("operating_cash_flow", "N/A")),
            ("Capital Expenditures", cf.get("capex", "N/A")),
            ("Free Cash Flow",       cf.get("free_cash_flow", "N/A")),
            ("FCF Margin",           cf.get("fcf_margin", "N/A")),
            ("FCF Conversion",       cf.get("fcf_conversion", "N/A")),
            ("Dividends Paid",       cf.get("dividends_paid", "N/A")),
            ("Share Repurchases",    cf.get("share_repurchases", "N/A")),
        ]), unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Valuation Context"), unsafe_allow_html=True)
    st.caption("Market-price-dependent multiples require current stock price not in the 10-K.")
    st.markdown(_metric_row([
        ("Shares Outstanding", val.get("shares_outstanding", "N/A")),
        ("Market Cap",         val.get("market_cap_note", "N/A")),
        ("P/E Ratio",          val.get("pe_ratio", "N/A")),
        ("EV / EBITDA",        val.get("ev_ebitda", "N/A")),
        ("EV / Revenue",       val.get("ev_revenue", "N/A")),
        ("Price / FCF",        val.get("price_to_fcf", "N/A")),
        ("Price / Book",       val.get("price_to_book", "N/A")),
        ("Dividend Yield",     val.get("dividend_yield", "N/A")),
    ]), unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    if _footnote:
        st.markdown(_footnote, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════
# TAB 3 — INVESTMENT THESIS
# ═══════════════════════════════════════════════════════════════
with tab_thesis:
    thesis = report.get("investment_thesis", {})

    col_bull, col_bear = st.columns(2)
    with col_bull:
        st.markdown("""
            <div style="background:#f0fdf4;border:1.5px solid #16a34a;border-radius:6px;padding:18px 20px">
              <p style="font-size:12px;font-weight:800;color:#14532d;margin:0 0 10px 0;
                        text-transform:uppercase;letter-spacing:0.8px">▲ Bull Case</p>
        """, unsafe_allow_html=True)
        for point in thesis.get("bull_case", []):
            st.markdown(f'<p style="color:#14532d;margin:0 0 8px 0;font-size:14px">▸ &nbsp;{_escape_html(point)}</p>',
                        unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    with col_bear:
        st.markdown("""
            <div style="background:#fff5f5;border:1.5px solid #dc2626;border-radius:6px;padding:18px 20px">
              <p style="font-size:12px;font-weight:800;color:#7f1d1d;margin:0 0 10px 0;
                        text-transform:uppercase;letter-spacing:0.8px">▼ Bear Case</p>
        """, unsafe_allow_html=True)
        for point in thesis.get("bear_case", []):
            st.markdown(f'<p style="color:#7f1d1d;margin:0 0 8px 0;font-size:14px">▸ &nbsp;{_escape_html(point)}</p>',
                        unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Near-Term Catalysts"), unsafe_allow_html=True)
    for cat in thesis.get("key_catalysts", []):
        st.markdown(f"◆ &nbsp; {_escape_html(cat)}", unsafe_allow_html=True)
        st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    rtr = report.get("risks_to_rating", [])
    if rtr:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.markdown(_section("Key Risks to Rating"), unsafe_allow_html=True)
        for r in rtr:
            st.markdown(f"• {_esc(r)}")
        st.markdown("</div>", unsafe_allow_html=True)

    if _footnote:
        st.markdown(_footnote, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════
# TAB 4 — RISK FACTORS
# ═══════════════════════════════════════════════════════════════
with tab_risks:
    rf = report.get("risk_factors", {})
    categories = [
        ("Macro & Market Risk",     rf.get("macro_and_market", []),  "🌐"),
        ("Competitive Risk",        rf.get("competitive", []),       "⚔️"),
        ("Operational Risk",        rf.get("operational", []),       "⚙️"),
        ("Financial Risk",          rf.get("financial", []),         "💳"),
        ("Regulatory & Legal Risk", rf.get("regulatory_and_legal", []), "⚖️"),
    ]
    for cat_name, risks, icon in categories:
        if risks:
            with st.expander(f"{icon}  {cat_name}  ({len(risks)} items)", expanded=False):
                for r in risks:
                    st.markdown(f"• {_esc(r)}")

    if _footnote:
        st.markdown(_footnote, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════
# TAB 5 — COMPETITIVE
# ═══════════════════════════════════════════════════════════════
with tab_competitive:
    cp = report.get("competitive_positioning", {})

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Market Position"), unsafe_allow_html=True)
    st.markdown(_esc(cp.get("market_position", "N/A")))
    st.markdown("</div>", unsafe_allow_html=True)

    col_adv, col_comp = st.columns(2)
    with col_adv:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.markdown(_section("Competitive Advantages"), unsafe_allow_html=True)
        for adv in cp.get("competitive_advantages", []):
            st.markdown(f"✓ &nbsp; {_escape_html(adv)}", unsafe_allow_html=True)
            st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    with col_comp:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.markdown(_section("Key Competitors"), unsafe_allow_html=True)
        for comp in cp.get("key_competitors", []):
            st.markdown(f"• {_esc(comp)}")
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Industry Dynamics"), unsafe_allow_html=True)
    st.markdown(_esc(cp.get("industry_dynamics", "N/A")))
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.markdown(_section("Barriers to Entry"), unsafe_allow_html=True)
    st.markdown(_esc(cp.get("barriers_to_entry", "N/A")))
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    col_esg, col_mgmt = st.columns(2)
    with col_esg:
        st.markdown(_section("ESG Highlights"), unsafe_allow_html=True)
        st.markdown(_esc(report.get("esg_highlights", "N/A")))
    with col_mgmt:
        st.markdown(_section("Management Assessment"), unsafe_allow_html=True)
        st.markdown(_esc(report.get("management_assessment", "N/A")))
    st.markdown("</div>", unsafe_allow_html=True)

    if _footnote:
        st.markdown(_footnote, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# PDF download (cached) — pass filing_url through
# ---------------------------------------------------------------------------
st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)
if "pdf_bytes" not in st.session_state:
    st.session_state.pdf_bytes = generate_pdf(report, filing_url=filing_url)

display_ticker = st.session_state.get("search_ticker", "report")
st.download_button(
    label="📄  Download PDF Research Note",
    data=st.session_state.pdf_bytes,
    file_name=f"{display_ticker}_equity_research_{report.get('fiscal_year', '')}.pdf",
    mime="application/pdf",
    use_container_width=False,
)
