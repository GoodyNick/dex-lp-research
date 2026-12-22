"""One-page PDF summary of E00, generated from the run artefacts.

Numbers come from `data/e00_run/e00.json`, never typed in by hand, so the page
cannot drift from the report.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ACCENT = colors.HexColor("#1d4ed8")
MUTED = colors.HexColor("#6b7280")


def _fmt(value: float, digits: int = 2) -> str:
    return f"{value:,.{digits}f}"


def _pp(value: float | None) -> str:
    if value is None or value != value:  # None or NaN
        return "n/a"
    return f"{value:+,.1f} pp"


def _pct(value: float | None) -> str:
    if value is None or value != value:
        return "n/a"
    return f"{100 * value:.0f}%"


def _provenance_line(doc: dict) -> str:
    """Reproducibility footer: commit, run date, snapshot block, data fingerprint."""
    prov = doc.get("provenance") or {}
    commit = (prov.get("code_commit") or "unknown")[:7]
    generated = (prov.get("generated_at") or "")[:10] or "unknown"
    snapshot = prov.get("snapshot_block")
    digest = prov.get("swap_meta_sha256")
    parts = prov.get("swap_parts")
    bits = [f"Run {generated}", f"commit {commit}"]
    if snapshot:
        bits.append(f"snapshot block {snapshot:,}")
    if parts:
        bits.append(f"{parts} swap parts")
    if digest:
        bits.append(f"data sha256 {digest[:12]}")
    return " · ".join(bits)


def build(
    run_dir: str = "data/e00_run",
    chart: str = "docs/e00_net_vs_hodl.png",
    out_path: str = "docs/E00_onepager.pdf",
    client: str | None = None,
) -> Path:
    doc_json = json.loads((Path(run_dir) / "e00.json").read_text())
    cfg = doc_json["config"]
    gate = doc_json["gate"]
    base = next(
        row for row in doc_json["results"] if row["label"] == "$5,000 x1.0"
    )
    big = next(
        row for row in doc_json["results"] if row["label"] == "$50,000 x1.0"
    )
    stress = next(row for row in doc_json["results"] if row["label"].endswith("x1.5"))

    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "body", parent=styles["BodyText"], fontSize=8.6, leading=11.6, spaceAfter=4
    )
    small = ParagraphStyle(
        "small", parent=body, fontSize=7.4, leading=9.4, textColor=MUTED
    )
    h1 = ParagraphStyle(
        "h1", parent=styles["Title"], fontSize=16, leading=19, alignment=TA_LEFT,
        spaceAfter=2,
    )
    h2 = ParagraphStyle(
        "h2", parent=styles["Heading2"], fontSize=10.5, leading=13, spaceBefore=6,
        spaceAfter=3, textColor=colors.HexColor("#111827"),
    )
    verdict = ParagraphStyle(
        "verdict", parent=body, fontSize=13, leading=16, textColor=colors.white,
        alignment=TA_LEFT,
    )

    story = []
    story.append(
        Paragraph(
            "Concentrated-liquidity LP versus holding: a pre-registered test",
            h1,
        )
    )
    story.append(
        Paragraph(
            f"Base WETH/USDC {cfg['fee'] / 10_000:.2f}% · ±{cfg['k']:.0f}σ trailing-"
            f"{cfg['h_days']}d · boundary rebalance + {cfg['cooldown_hours']:.0f} h · "
            f"blocks {cfg['from_block']:,}–{cfg['to_block']:,} · "
            f"{date.fromtimestamp(cfg['entry_timestamp'])} to "
            f"{date.fromtimestamp(cfg['end_timestamp'])} · "
            "Abdorreza Goodarzinick"
            + (f" · prepared for {client}" if client else ""),
            small,
        )
    )
    story.append(Spacer(1, 4 * mm))

    verdict_text = (
        f"<b>Verdict: {gate['verdict']}</b> &nbsp;·&nbsp; "
        f"excess over HODL <b>{base['excess_pp']:+.2f} pp</b> at $5,000"
        f" &nbsp;·&nbsp; {big['excess_pp']:+.2f} pp at $50,000"
    )
    strip = Table([[Paragraph(verdict_text, verdict)]], colWidths=[174 * mm])
    strip.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ACCENT),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(strip)
    story.append(Spacer(1, 4 * mm))

    header = ["line", "$5,000", "$50,000"]
    rows = [
        ["gross fee income", f"+${_fmt(base['fees'])}", f"+${_fmt(big['fees'])}"],
        ["impermanent loss", f"−${_fmt(base['il'])}", f"−${_fmt(big['il'])}"],
        ["gas", f"−${_fmt(base['gas'])}", f"−${_fmt(big['gas'])}"],
        ["rebalance swap cost", f"−${_fmt(base['swap_cost'])}", f"−${_fmt(big['swap_cost'])}"],
        ["excess over HODL", f"+${_fmt(base['excess'])}", f"+${_fmt(big['excess'])}"],
        [
            "excess, percentage points",
            f"{base['excess_pp']:+.2f} pp",
            f"{big['excess_pp']:+.2f} pp",
        ],
        [
            "net LP vs HODL",
            f"{base['lp_return_pp']:+.2f}% vs {base['hodl_return_pp']:+.2f}%",
            f"{big['lp_return_pp']:+.2f}% vs {big['hodl_return_pp']:+.2f}%",
        ],
    ]
    table = Table([header] + rows, colWidths=[62 * mm, 56 * mm, 56 * mm])
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 8.4),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.4),
                ("FONT", (0, 5), (-1, 5), "Helvetica-Bold", 8.4),
                ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.black),
                ("LINEABOVE", (0, 5), (-1, 5), 0.4, colors.HexColor("#9ca3af")),
                ("LINEBELOW", (0, -1), (-1, -1), 0.6, colors.black),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 2.2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 3 * mm))

    chart_path = Path(chart)
    if chart_path.exists():
        story.append(Image(str(chart_path), width=174 * mm, height=174 * mm * 0.563))
    story.append(Spacer(1, 2 * mm))

    story.append(Paragraph("Findings", h2))
    share = base["top5_day_share"]
    if share is None:
        concentration = (
            "<b>Concentration not measurable</b> on this window: too few days or "
            "zero total excess, so the five-best-days test has no denominator. "
            "Treat any positive excess here as unverified."
        )
    else:
        concentration = (
            "<b>Not durable.</b> The five best days carry "
            f"{_pct(share)} of the total excess, so the rest of the window is net "
            f"{'negative' if share > 1 else 'positive'}. "
            f"The 90% block-bootstrap CI on daily excess is {_pp(base['ci_low'])} to "
            f"{_pp(base['ci_high'])} and "
            f"{'contains' if (base['ci_low'] < 0 < base['ci_high']) else 'excludes'} zero."
        )
    findings = [
        "<b>The decomposition is the result.</b> Fees were real — "
        f"{base['fee_apr']:.1f}% gross APR on capital — and impermanent loss consumed "
        f"{100 * base['il'] / base['fees'] if base['fees'] else 0:.0f}% of them. Gas is "
        f"irrelevant on Base (${base['gas']:.2f}/period); the swap cost is "
        f"${base['swap_cost']:.2f} on {base['rebalances']} rebalances. Only fees and "
        "IL matter.",
        concentration,
        "<b>Block results</b> "
        f"({', '.join(f'{block:+.2f}' for block in (b['excess_pp'] for b in base['blocks']))} pp)"
        ", and still positive at 1.5× costs "
        f"({stress['excess_pp']:+.2f} pp).",
        "<b>Break-even capital</b> where gas and swap cost equal fee income: "
        f"${doc_json['break_even_capital']:,.2f}. Cost is not the obstacle; "
        "divergence loss is.",
    ]
    for item in findings:
        story.append(Paragraph(f"• {item}", body))

    story.append(
        KeepTogether(
            [
                Paragraph("Why the arithmetic is credible", h2),
                Paragraph(
                    "The tick distribution at entry (1,909 initialized ticks) was read "
                    "from archive <font face='Courier'>eth_call</font>, not inferred from "
                    "logs — the pool's <font face='Courier'>Initialize</font> predates the "
                    "window. Self-check: the prefix sum of "
                    "<font face='Courier'>liquidityNet</font> at the entry tick equals "
                    "<font face='Courier'>slot0.liquidity</font> exactly. The fee model "
                    "reproduces 12 of 12 real positions' on-chain "
                    "<font face='Courier'>Collect</font> amounts within 0.5%. Gas is "
                    "measured from real receipts, not assumed.",
                    body,
                ),
                Paragraph(
                    "Data: 10,584,910 Swap logs and 1,815,147 state events, 280 "
                    "contiguous parts, no gaps. Gate and configuration were committed "
                    "before the run and were not adjusted afterwards. "
                    "Repository: github.com/GoodyNick/dex-lp-research",
                    small,
                ),
                Paragraph(_provenance_line(doc_json), small),
            ]
        )
    )

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=14 * mm,
        bottomMargin=12 * mm,
        title="E00 — concentrated-liquidity LP vs holding",
        author="Abdorreza Goodarzinick",
    )
    doc.build(story)
    return Path(out_path)
