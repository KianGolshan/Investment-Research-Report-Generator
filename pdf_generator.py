"""
pdf_generator.py
Generates an investment-bank quality equity research PDF report.
Layout inspired by Goldman Sachs / Morgan Stanley equity research notes.
"""

import io
from datetime import datetime

from reportlab.lib.colors import HexColor, white, black
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# ---------------------------------------------------------------------------
# Brand palette  (GS-inspired deep navy + gold)
# ---------------------------------------------------------------------------
_NAVY       = HexColor("#0a1628")
_NAVY_MID   = HexColor("#0d2137")
_NAVY_LIGHT = HexColor("#1e3a5f")
_GOLD       = HexColor("#c9a84c")
_GOLD_LIGHT = HexColor("#f0e4b8")

_BUY_FG  = HexColor("#14532d"); _BUY_BG  = HexColor("#dcfce7"); _BUY_BAR  = HexColor("#16a34a")
_HOLD_FG = HexColor("#78350f"); _HOLD_BG = HexColor("#fef9c3"); _HOLD_BAR = HexColor("#d97706")
_SELL_FG = HexColor("#7f1d1d"); _SELL_BG = HexColor("#fee2e2"); _SELL_BAR = HexColor("#dc2626")

_BODY      = HexColor("#1e293b")
_MUTED     = HexColor("#64748b")
_BORDER    = HexColor("#cbd5e1")
_ROW_ALT   = HexColor("#f8fafc")
_SECTION_BG = HexColor("#f1f5f9")

PAGE_W = letter[0] - 1.6 * inch   # usable width


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_pdf(report: dict, filing_url: str = "") -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.8 * inch,
        rightMargin=0.8 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        title=f"{report.get('ticker', '')} Equity Research — {report.get('fiscal_year', '')}",
        author="Equity Research | Financial Report Generator",
    )
    styles = _build_styles()
    doc.build(
        _build_story(report, styles, filing_url=filing_url),
        onFirstPage=_draw_header_footer,
        onLaterPages=_draw_header_footer,
    )
    buf.seek(0)
    return buf.read()


# ---------------------------------------------------------------------------
# Page decorator (header bar + footer)
# ---------------------------------------------------------------------------

def _draw_header_footer(canvas, doc):
    canvas.saveState()
    w, h = letter

    # Top navy stripe
    canvas.setFillColor(_NAVY)
    canvas.rect(0, h - 28, w, 28, fill=1, stroke=0)

    # "EQUITY RESEARCH" left
    canvas.setFont("Helvetica-Bold", 7.5)
    canvas.setFillColor(_GOLD)
    canvas.drawString(0.8 * inch, h - 18, "EQUITY RESEARCH")

    # Date right
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(HexColor("#94a3b8"))
    date_str = datetime.now().strftime("%B %d, %Y")
    canvas.drawRightString(w - 0.8 * inch, h - 18, date_str)

    # Bottom footer
    canvas.setFillColor(_MUTED)
    canvas.setFont("Helvetica", 6.5)
    disclaimer = (
        "This report is AI-generated from public SEC EDGAR filings for informational purposes only. "
        "Not investment advice. Past performance is not indicative of future results."
    )
    canvas.drawCentredString(w / 2, 0.4 * inch, disclaimer)
    canvas.setFillColor(_BORDER)
    canvas.line(0.8 * inch, 0.55 * inch, w - 0.8 * inch, 0.55 * inch)

    canvas.restoreState()


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

def _build_styles() -> dict:
    return {
        # Cover
        "cover_company": ParagraphStyle(
            "CoverCompany", fontSize=22, fontName="Helvetica-Bold",
            textColor=white, leading=28, spaceAfter=0, alignment=TA_LEFT,
        ),
        "cover_meta": ParagraphStyle(
            "CoverMeta", fontSize=10, fontName="Helvetica",
            textColor=HexColor("#94a3b8"), leading=14, spaceAfter=0, alignment=TA_LEFT,
        ),
        "cover_sector": ParagraphStyle(
            "CoverSector", fontSize=9, fontName="Helvetica",
            textColor=_GOLD, leading=13, spaceAfter=0, alignment=TA_LEFT,
        ),
        # Section
        "section_head": ParagraphStyle(
            "SectionHead", fontSize=10.5, fontName="Helvetica-Bold",
            textColor=_NAVY, spaceBefore=10, spaceAfter=5,
        ),
        "subsection_head": ParagraphStyle(
            "SubHead", fontSize=9, fontName="Helvetica-Bold",
            textColor=_NAVY_LIGHT, spaceBefore=6, spaceAfter=3,
        ),
        # Body text
        "body": ParagraphStyle(
            "Body", fontSize=9, fontName="Helvetica",
            textColor=_BODY, leading=13.5, spaceAfter=4, alignment=TA_JUSTIFY,
        ),
        "bullet": ParagraphStyle(
            "Bullet", fontSize=9, fontName="Helvetica",
            textColor=_BODY, leading=13, spaceAfter=3, leftIndent=10,
        ),
        "highlight_bullet": ParagraphStyle(
            "HBullet", fontSize=9.5, fontName="Helvetica",
            textColor=_BODY, leading=13.5, spaceAfter=4, leftIndent=10,
        ),
        # Table
        "tbl_header": ParagraphStyle(
            "TblH", fontSize=7.5, fontName="Helvetica-Bold",
            textColor=white, alignment=TA_LEFT,
        ),
        "tbl_label": ParagraphStyle(
            "TblL", fontSize=8.5, fontName="Helvetica",
            textColor=_BODY,
        ),
        "tbl_value": ParagraphStyle(
            "TblV", fontSize=8.5, fontName="Helvetica-Bold",
            textColor=_BODY, alignment=TA_RIGHT,
        ),
        # Rating
        "rating_big": ParagraphStyle(
            "RatingBig", fontSize=18, fontName="Helvetica-Bold",
            alignment=TA_CENTER, spaceAfter=4,
        ),
        "rating_sub": ParagraphStyle(
            "RatingSub", fontSize=9, fontName="Helvetica",
            textColor=_BODY, leading=13.5, alignment=TA_JUSTIFY,
        ),
        "disclaimer": ParagraphStyle(
            "Disc", fontSize=7, fontName="Helvetica-Oblique",
            textColor=_MUTED, alignment=TA_CENTER,
        ),
    }


# ---------------------------------------------------------------------------
# Story builder
# ---------------------------------------------------------------------------

def _build_story(report: dict, st: dict, filing_url: str = "") -> list:
    story = []

    # 1. Cover banner
    story.extend(_cover(report, st))
    story.append(Spacer(1, 0.15 * inch))

    # 2. Investment highlights + financial snapshot (side by side)
    story.extend(_highlights_and_snapshot(report, st))
    story.append(Spacer(1, 0.12 * inch))

    # 3. Executive summary
    story.extend(_text_section("Executive Summary", report.get("executive_summary", "N/A"), st))
    story.append(Spacer(1, 0.1 * inch))

    # 4. Business description
    story.extend(_business_section(report.get("business_description", {}), st))
    story.append(Spacer(1, 0.1 * inch))

    # 5. Financial deep-dive (P&L + Balance Sheet + Cash Flow tables)
    story.extend(_financials_section(report, st))
    story.append(Spacer(1, 0.1 * inch))

    # 6. Investment thesis (bull / bear / catalysts)
    story.extend(_thesis_section(report.get("investment_thesis", {}), st))
    story.append(Spacer(1, 0.1 * inch))

    # 7. Competitive positioning
    story.extend(_competitive_section(report.get("competitive_positioning", {}), st))
    story.append(Spacer(1, 0.1 * inch))

    # 8. Risk factors
    story.extend(_risks_section(report.get("risk_factors", {}), st))
    story.append(Spacer(1, 0.1 * inch))

    # 9. ESG + Management
    story.extend(_esg_mgmt_section(report, st))
    story.append(Spacer(1, 0.1 * inch))

    # 10. Rating card
    story.extend(_rating_section(report, st))

    # 11. Source footnote
    if filing_url:
        story.extend(_source_footnote(report, st, filing_url))

    return story


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def _hr(color=_BORDER) -> HRFlowable:
    return HRFlowable(width="100%", thickness=0.5, color=color, spaceAfter=6)


def _section_header(title: str, st: dict) -> list:
    """Navy left-bar section header."""
    bar = Table([[""]], colWidths=[3], rowHeights=[14])
    bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), _NAVY)]))
    label = Paragraph(title.upper(), st["section_head"])
    row = Table([[bar, label]], colWidths=[10, PAGE_W - 10])
    row.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return [row, _hr()]


def _text_section(title: str, body: str, st: dict) -> list:
    return [*_section_header(title, st), Paragraph(body, st["body"])]


def _cover(report: dict, st: dict) -> list:
    ticker  = report.get("ticker", "")
    company = report.get("company_name", "Unknown")
    fy      = report.get("fiscal_year", "")
    sector  = report.get("sector", "")
    industry = report.get("industry", "")
    fy_end  = report.get("fiscal_year_end_date", "")
    rating  = report.get("rating", "HOLD")

    rating_colors = {
        "BUY": (_BUY_FG, _BUY_BG, "BUY"),
        "SELL": (_SELL_FG, _SELL_BG, "SELL"),
        "HOLD": (_HOLD_FG, _HOLD_BG, "HOLD"),
    }
    rfg, rbg, rlabel = rating_colors.get(rating, (_HOLD_FG, _HOLD_BG, "HOLD"))

    # Rating badge cell
    badge_style = ParagraphStyle(
        "Badge", fontSize=13, fontName="Helvetica-Bold",
        textColor=rfg, alignment=TA_CENTER,
    )
    badge_sub = ParagraphStyle(
        "BadgeSub", fontSize=7.5, fontName="Helvetica",
        textColor=rfg, alignment=TA_CENTER,
    )
    badge_tbl = Table(
        [[Paragraph(rlabel, badge_style)], [Paragraph("RATING", badge_sub)]],
        colWidths=[1.1 * inch],
    )
    badge_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), rbg),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("BOX", (0, 0), (-1, -1), 1, HexColor("#e2e8f0")),
    ]))

    # Left text block
    text_rows = [
        [Paragraph(f"{company}  ({ticker})", st["cover_company"])],
        [Paragraph(f"{sector}  ·  {industry}", st["cover_sector"])],
        [Paragraph(f"Fiscal Year {fy}  ·  Year ended {fy_end}", st["cover_meta"])],
    ]
    text_tbl = Table(text_rows, colWidths=[PAGE_W - 1.4 * inch])
    text_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (0, 0), 16),       # company name: 16pt top
        ("BOTTOMPADDING", (0, 0), (0, 0), 6),      # company name: 6pt bottom
        ("TOPPADDING", (0, 1), (0, 1), 4),         # sector: 4pt top
        ("BOTTOMPADDING", (0, 1), (0, 1), 4),      # sector: 4pt bottom
        ("TOPPADDING", (0, 2), (0, 2), 4),         # meta: 4pt top
        ("BOTTOMPADDING", (0, 2), (0, 2), 16),     # meta: 16pt bottom
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
    ]))

    # Combine text + badge
    cover_tbl = Table(
        [[text_tbl, badge_tbl]],
        colWidths=[PAGE_W - 1.4 * inch, 1.4 * inch],
    )
    cover_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _NAVY),
        ("VALIGN", (0, 0), (0, 0), "TOP"),    # text block: top-align
        ("VALIGN", (1, 0), (1, 0), "MIDDLE"),  # badge: center vertically
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    return [cover_tbl]


def _highlights_and_snapshot(report: dict, st: dict) -> list:
    """Investment highlights (full-width, multi-row) + key financials table.

    Previously used a single 1-row outer Table which ReportLab cannot split
    across pages, causing LayoutError when content exceeded the frame height.
    Now renders as stacked independent flowables so page-breaks work freely.
    """
    highlights = report.get("investment_highlights", [])
    fp = report.get("financial_performance", {})
    result = []

    # --- Investment Highlights (full-width, multi-row → splittable) ---
    hl_head_style = ParagraphStyle(
        "HLHead", fontSize=8, fontName="Helvetica-Bold",
        textColor=_NAVY, spaceAfter=6,
    )
    hl_rows = [[Paragraph("INVESTMENT HIGHLIGHTS", hl_head_style)]]
    for h in highlights:
        hl_rows.append([Paragraph(f"▸  {h}", st["highlight_bullet"])])

    hl_tbl = Table(hl_rows, colWidths=[PAGE_W])
    hl_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _GOLD_LIGHT),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("BOX", (0, 0), (-1, -1), 1.5, _GOLD),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, _GOLD),
    ]))
    result.append(hl_tbl)
    result.append(Spacer(1, 8))

    # --- Key Financials Snapshot (full-width 2-col table) ---
    snap_items = [
        ("Revenue",               fp.get("revenue", "N/A")),
        ("Revenue Growth (YoY)",  fp.get("revenue_growth_yoy", "N/A")),
        ("Gross Margin",          fp.get("gross_margin", "N/A")),
        ("EBITDA Margin",         fp.get("ebitda_margin", "N/A")),
        ("Net Income",            fp.get("net_income", "N/A")),
        ("EPS (Diluted)",         fp.get("eps_diluted", "N/A")),
        ("Free Cash Flow",        fp.get("free_cash_flow", "N/A")),
    ]
    snap_head_style = ParagraphStyle(
        "SnapH", fontSize=8, fontName="Helvetica-Bold", textColor=white,
    )
    snap_rows = [[Paragraph("KEY FINANCIALS", snap_head_style),
                  Paragraph("", snap_head_style)]]
    for label, value in snap_items:
        snap_rows.append([
            Paragraph(label, st["tbl_label"]),
            Paragraph(str(value), st["tbl_value"]),
        ])

    snap_style = [
        ("BACKGROUND", (0, 0), (-1, 0), _NAVY_LIGHT),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]
    for i in range(1, len(snap_rows)):
        if i % 2 == 0:
            snap_style.append(("BACKGROUND", (0, i), (-1, i), _ROW_ALT))

    snap_tbl = Table(snap_rows, colWidths=[PAGE_W * 0.6, PAGE_W * 0.4])
    snap_tbl.setStyle(TableStyle(snap_style))
    result.append(snap_tbl)

    return result


def _business_section(bd: dict, st: dict) -> list:
    items = [*_section_header("Business Description", st)]
    items.append(Paragraph(bd.get("overview", "N/A"), st["body"]))

    # Segments, Products, Geography in a 3-col summary box
    segs  = "\n".join(f"• {s}" for s in bd.get("segments", []))
    prods = "\n".join(f"• {p}" for p in bd.get("key_products_services", []))
    geo   = bd.get("geographic_exposure", "N/A")
    headcount = bd.get("headcount", "N/A")

    def _box_cell(title, body_text):
        return [
            Paragraph(title, ParagraphStyle("bxt", fontSize=7.5, fontName="Helvetica-Bold",
                                             textColor=_NAVY, spaceAfter=4)),
            Paragraph(body_text, ParagraphStyle("bxb", fontSize=8.5, fontName="Helvetica",
                                                textColor=_BODY, leading=12)),
        ]

    box_data = [
        [_box_cell("BUSINESS SEGMENTS", segs or "N/A"),
         _box_cell("KEY PRODUCTS / SERVICES", prods or "N/A"),
         _box_cell("GEOGRAPHIC EXPOSURE", f"{geo}\n\n👥 Headcount: {headcount}")],
    ]
    col_w = PAGE_W / 3
    box = Table(box_data, colWidths=[col_w, col_w, col_w])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _SECTION_BG),
        ("BOX", (0, 0), (-1, -1), 0.5, _BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, _BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    items.append(Spacer(1, 6))
    items.append(box)
    return items


def _financials_section(report: dict, st: dict) -> list:
    items = [*_section_header("Financial Analysis", st)]

    fp = report.get("financial_performance", {})
    bs = report.get("balance_sheet", {})
    cf = report.get("cash_flow", {})
    val = report.get("valuation", {})

    def _tbl(title_row, rows, col_widths):
        data = [title_row] + rows
        tbl_style = [
            ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ]
        for i in range(1, len(data)):
            if i % 2 == 0:
                tbl_style.append(("BACKGROUND", (0, i), (-1, i), _ROW_ALT))
        t = Table(data, colWidths=col_widths)
        t.setStyle(TableStyle(tbl_style))
        return t

    def _row(label, value):
        return [
            Paragraph(label, st["tbl_label"]),
            Paragraph(str(value), st["tbl_value"]),
        ]

    c1 = PAGE_W * 0.55
    c2 = PAGE_W * 0.45

    # P&L table
    pl = _tbl(
        ["Income Statement", f"FY {report.get('fiscal_year', '')}"],
        [
            _row("Revenue", fp.get("revenue", "N/A")),
            _row("Revenue Growth (YoY)", fp.get("revenue_growth_yoy", "N/A")),
            _row("3-Year Revenue CAGR", fp.get("revenue_cagr_3yr", "N/A")),
            _row("Gross Profit", fp.get("gross_profit", "N/A")),
            _row("Gross Margin", fp.get("gross_margin", "N/A")),
            _row("EBITDA", fp.get("ebitda", "N/A")),
            _row("EBITDA Margin", fp.get("ebitda_margin", "N/A")),
            _row("Operating Income", fp.get("operating_income", "N/A")),
            _row("Operating Margin", fp.get("operating_margin", "N/A")),
            _row("Net Income", fp.get("net_income", "N/A")),
            _row("Net Margin", fp.get("net_margin", "N/A")),
            _row("EPS (Diluted)", fp.get("eps_diluted", "N/A")),
            _row("EPS Growth (YoY)", fp.get("eps_growth_yoy", "N/A")),
        ],
        [c1, c2],
    )

    # Balance sheet — full width so rows can wrap without overflow and table can split across pages
    bs_tbl = _tbl(
        ["Balance Sheet", ""],
        [
            _row("Cash & Equivalents", bs.get("cash_and_equivalents", "N/A")),
            _row("Total Debt", bs.get("total_debt", "N/A")),
            _row("Net Debt / (Cash)", bs.get("net_debt_cash", "N/A")),
            _row("Total Assets", bs.get("total_assets", "N/A")),
            _row("Shareholders' Equity", bs.get("shareholders_equity", "N/A")),
            _row("Debt / Equity", bs.get("debt_to_equity", "N/A")),
            _row("Current Ratio", bs.get("current_ratio", "N/A")),
            _row("Return on Equity", bs.get("return_on_equity", "N/A")),
            _row("Return on Assets", bs.get("return_on_assets", "N/A")),
        ],
        [c1, c2],
    )

    # Cash flow — full width, stacked below balance sheet
    cf_tbl = _tbl(
        ["Cash Flow", ""],
        [
            _row("Operating Cash Flow", cf.get("operating_cash_flow", "N/A")),
            _row("Capital Expenditures", cf.get("capex", "N/A")),
            _row("Free Cash Flow", cf.get("free_cash_flow", "N/A")),
            _row("FCF Margin", cf.get("fcf_margin", "N/A")),
            _row("FCF Conversion", cf.get("fcf_conversion", "N/A")),
            _row("Dividends Paid", cf.get("dividends_paid", "N/A")),
            _row("Share Repurchases", cf.get("share_repurchases", "N/A")),
        ],
        [c1, c2],
    )

    # Valuation note
    val_tbl = _tbl(
        ["Valuation Context", ""],
        [
            _row("Shares Outstanding", val.get("shares_outstanding", "N/A")),
            _row("Market Cap", val.get("market_cap_note", "N/A")),
            _row("P/E Ratio", val.get("pe_ratio", "N/A")),
            _row("EV / EBITDA", val.get("ev_ebitda", "N/A")),
            _row("EV / Revenue", val.get("ev_revenue", "N/A")),
            _row("Price / FCF", val.get("price_to_fcf", "N/A")),
            _row("Price / Book", val.get("price_to_book", "N/A")),
            _row("Dividend Yield", val.get("dividend_yield", "N/A")),
        ],
        [c1, c2],
    )

    items += [pl, Spacer(1, 8), bs_tbl, Spacer(1, 8), cf_tbl, Spacer(1, 8), val_tbl]
    return items


def _thesis_section(thesis: dict, st: dict) -> list:
    items = [*_section_header("Investment Thesis", st)]

    bull = thesis.get("bull_case", [])
    bear = thesis.get("bear_case", [])
    catalysts = thesis.get("key_catalysts", [])

    # Flat multi-row 2-col table — splittable across pages (avoids LayoutError)
    _bull_t = ParagraphStyle("BullT", fontSize=8.5, fontName="Helvetica-Bold", textColor=_BUY_FG)
    _bear_t = ParagraphStyle("BearT", fontSize=8.5, fontName="Helvetica-Bold", textColor=_SELL_FG)
    _side_b = ParagraphStyle("SideB", fontSize=8.5, fontName="Helvetica", textColor=_BODY, leading=13)
    _empty  = Paragraph("", _side_b)

    half = PAGE_W * 0.50
    side_rows = [[
        Paragraph("▲  BULL CASE", _bull_t),
        Paragraph("▼  BEAR CASE", _bear_t),
    ]]
    for i in range(max(len(bull), len(bear))):
        side_rows.append([
            Paragraph(f"▸  {bull[i]}", _side_b) if i < len(bull) else _empty,
            Paragraph(f"▸  {bear[i]}", _side_b) if i < len(bear) else _empty,
        ])

    sides = Table(side_rows, colWidths=[half, half])
    sides.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), _BUY_BG),
        ("BACKGROUND", (1, 0), (1, -1), _SELL_BG),
        ("BOX", (0, 0), (0, -1), 1, _BUY_BAR),
        ("BOX", (1, 0), (1, -1), 1, _SELL_BAR),
        ("TOPPADDING",    (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING",   (0, 0), (0, -1), 10),
        ("RIGHTPADDING",  (0, 0), (0, -1), 14),
        ("LEFTPADDING",   (1, 0), (1, -1), 14),
        ("RIGHTPADDING",  (1, 0), (1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))

    items.append(sides)

    # Catalysts
    if catalysts:
        items.append(Spacer(1, 8))
        items.append(Paragraph("Near-Term Catalysts", st["subsection_head"]))
        for c in catalysts:
            items.append(Paragraph(f"◆  {c}", st["bullet"]))

    return items


def _competitive_section(cp: dict, st: dict) -> list:
    items = [*_section_header("Competitive Positioning", st)]
    items.append(Paragraph(cp.get("market_position", "N/A"), st["body"]))

    adv = cp.get("competitive_advantages", [])
    comps = cp.get("key_competitors", [])

    if adv or comps:
        adv_text = "\n".join(f"• {a}" for a in adv) or "N/A"
        comp_text = ", ".join(comps) if comps else "N/A"
        box = Table(
            [[Paragraph("COMPETITIVE ADVANTAGES", ParagraphStyle("ca", fontSize=7.5, fontName="Helvetica-Bold", textColor=_NAVY, spaceAfter=4)),
              Paragraph("KEY COMPETITORS", ParagraphStyle("kc", fontSize=7.5, fontName="Helvetica-Bold", textColor=_NAVY, spaceAfter=4))],
             [Paragraph(adv_text, ParagraphStyle("avb", fontSize=8.5, fontName="Helvetica", textColor=_BODY, leading=12)),
              Paragraph(comp_text, ParagraphStyle("cpb", fontSize=8.5, fontName="Helvetica", textColor=_BODY, leading=12))]],
            colWidths=[PAGE_W * 0.55, PAGE_W * 0.45],
        )
        box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), _SECTION_BG),
            ("BOX", (0, 0), (-1, -1), 0.5, _BORDER),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, _BORDER),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        items.append(Spacer(1, 6))
        items.append(box)

    items.append(Spacer(1, 4))
    items.append(Paragraph("Industry Dynamics", st["subsection_head"]))
    items.append(Paragraph(cp.get("industry_dynamics", "N/A"), st["body"]))
    items.append(Paragraph("Barriers to Entry", st["subsection_head"]))
    items.append(Paragraph(cp.get("barriers_to_entry", "N/A"), st["body"]))

    return items


def _risks_section(rf: dict, st: dict) -> list:
    items = [*_section_header("Risk Factors", st)]

    categories = [
        ("Macro & Market Risk",      rf.get("macro_and_market", [])),
        ("Competitive Risk",         rf.get("competitive", [])),
        ("Operational Risk",         rf.get("operational", [])),
        ("Financial Risk",           rf.get("financial", [])),
        ("Regulatory & Legal Risk",  rf.get("regulatory_and_legal", [])),
    ]
    for cat_name, risks in categories:
        if risks:
            items.append(Paragraph(cat_name, st["subsection_head"]))
            for r in risks:
                items.append(Paragraph(f"• {r}", st["bullet"]))
            items.append(Spacer(1, 4))

    return items


def _esg_mgmt_section(report: dict, st: dict) -> list:
    esg  = report.get("esg_highlights", "N/A")
    mgmt = report.get("management_assessment", "N/A")
    items = [*_section_header("ESG & Management", st)]

    # Use sequential layout (not a wide 1-row table) so long text can page-break.
    sub_head = ParagraphStyle(
        "EsgSubH", fontSize=7.5, fontName="Helvetica-Bold",
        textColor=_NAVY, spaceAfter=4,
    )
    sub_body = ParagraphStyle(
        "EsgBody", fontSize=8.5, fontName="Helvetica",
        textColor=_BODY, leading=12, alignment=TA_JUSTIFY,
    )
    items.append(Paragraph("ESG HIGHLIGHTS", sub_head))
    items.append(Paragraph(esg, sub_body))
    items.append(Spacer(1, 8))
    items.append(Paragraph("MANAGEMENT ASSESSMENT", sub_head))
    items.append(Paragraph(mgmt, sub_body))
    return items


def _rating_section(report: dict, st: dict) -> list:
    rating   = report.get("rating", "HOLD")
    rationale = report.get("rating_rationale", "N/A")
    risks_to = report.get("risks_to_rating", [])

    colors = {
        "BUY":  (_BUY_FG,  _BUY_BG,  _BUY_BAR,  "▲  BUY"),
        "SELL": (_SELL_FG, _SELL_BG, _SELL_BAR, "▼  SELL"),
        "HOLD": (_HOLD_FG, _HOLD_BG, _HOLD_BAR, "◆  HOLD"),
    }
    fg, bg, bar, label = colors.get(rating, colors["HOLD"])

    flag_style = ParagraphStyle("RFlag", fontSize=18, fontName="Helvetica-Bold",
                                textColor=fg, alignment=TA_CENTER, spaceAfter=4)
    body_style = ParagraphStyle("RBody", fontSize=9, fontName="Helvetica",
                                textColor=_BODY, leading=13.5, alignment=TA_JUSTIFY)

    inner = Table(
        [[Paragraph(label, flag_style)],
         [Paragraph(rationale, body_style)]],
        colWidths=[PAGE_W],
    )
    inner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ("LEFTPADDING", (0, 0), (-1, -1), 16),
        ("RIGHTPADDING", (0, 0), (-1, -1), 16),
        ("BOX", (0, 0), (-1, -1), 2, bar),
    ]))

    items = [*_section_header("Rating & Conviction", st), inner]

    if risks_to:
        items.append(Spacer(1, 8))
        items.append(Paragraph("Key Risks to Rating", st["subsection_head"]))
        for r in risks_to:
            items.append(Paragraph(f"• {r}", st["bullet"]))

    return items


def _source_footnote(report: dict, st: dict, filing_url: str) -> list:
    """Source attribution footnote appended at the end of the PDF."""
    company = report.get("company_name", "")
    ticker  = report.get("ticker", "")
    fy      = report.get("fiscal_year", "")
    fy_end  = report.get("fiscal_year_end_date", "")

    fn_style = ParagraphStyle(
        "Footnote", fontSize=7.5, fontName="Helvetica",
        textColor=_MUTED, leading=11, alignment=TA_LEFT,
    )
    fn_bold = ParagraphStyle(
        "FootnoteBold", fontSize=7.5, fontName="Helvetica-Bold",
        textColor=_MUTED, leading=11,
    )

    items = [
        Spacer(1, 0.15 * inch),
        _hr(_BORDER),
        Paragraph("SOURCE & DISCLOSURES", fn_bold),
        Spacer(1, 4),
        Paragraph(
            f"Data source: SEC EDGAR 10-K Annual Report — {company} ({ticker}), "
            f"Fiscal Year {fy}, Year ended {fy_end}.",
            fn_style,
        ),
        Paragraph(
            f"Filing URL: {filing_url}",
            fn_style,
        ),
        Spacer(1, 4),
        Paragraph(
            "This report was generated by an AI system (Claude Sonnet, Anthropic) from the "
            "public 10-K filing retrieved from SEC EDGAR. All figures are extracted from the "
            "filing; calculated metrics (FCF, Net Debt, margins) are derived per standard "
            "definitions. This document is for informational purposes only and does not "
            "constitute investment advice. Verify all figures against the primary filing before "
            "making any investment decision.",
            fn_style,
        ),
    ]
    return items
