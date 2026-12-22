"""The E00 deliverable chart: net LP against holding, with the subtraction shown.

Reads the written run artefacts and never recomputes PnL, so the picture cannot
disagree with the report.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402


def make_chart(
    run_dir: str = "data/e00_run",
    capital: int = 5000,
    out_path: str = "docs/e00_net_vs_hodl.png",
) -> Path:
    run = Path(run_dir)
    equity = pd.read_csv(run / f"equity_{capital}.csv")
    doc = json.loads((run / "e00.json").read_text())
    summary = next(
        row
        for row in doc["results"]
        if row["label"].startswith(f"${capital:,}") and row["label"].endswith("x1.0")
    )
    equity["date"] = pd.to_datetime(equity["day"], unit="s", utc=True)
    capital_usd = float(summary["capital"])
    lp = 100 * equity["equity_lp"] / capital_usd
    hold = 100 * equity["equity_hold"] / capital_usd
    same = 100 * equity["equity_hold_same"] / capital_usd

    fig, ax = plt.subplots(figsize=(11, 6.2), dpi=150)
    ax.plot(equity["date"], hold, color="#6b7280", lw=1.8, label="HODL 50/50")
    ax.plot(
        equity["date"],
        same,
        color="#9ca3af",
        lw=1.1,
        ls="--",
        label="HODL, LP's entry basket",
    )
    ax.plot(equity["date"], lp, color="#1d4ed8", lw=2.2, label="Net LP (after all costs)")
    ax.axhline(100, color="#111827", lw=0.8, alpha=0.5)
    ax.fill_between(
        equity["date"], lp, hold, where=lp >= hold, color="#1d4ed8", alpha=0.12
    )
    ax.fill_between(
        equity["date"], lp, hold, where=lp < hold, color="#dc2626", alpha=0.12
    )

    ax.set_ylabel("value, index (entry = 100)")
    ax.set_xlabel("")
    ax.grid(alpha=0.25, lw=0.6)
    ax.legend(loc="lower left", frameon=False, fontsize=9)

    title = (
        f"E00 · Base WETH/USDC 0.05% · ±2σ trailing-30d · boundary rebalance + 24 h "
        f"· ${capital_usd:,.0f}"
    )
    ax.set_title(title, fontsize=11, loc="left", pad=12)

    fees, il = summary["fees"], summary["il"]
    decomposition = (
        f"fees +${fees:,.0f}   IL −${il:,.0f}   gas −${summary['gas']:.2f}   "
        f"swap −${summary['swap_cost']:,.2f}   →  excess ${summary['excess']:,.0f} "
        f"({summary['excess_pp']:+.2f} pp)   ·  rebalances {summary['rebalances']}   ·  "
        f"90% CI {summary['ci_low']:+.1f} to {summary['ci_high']:+.1f} pp"
    )
    fig.text(
        0.012,
        0.018,
        decomposition,
        fontsize=9,
        family="monospace",
        bbox=dict(boxstyle="round,pad=0.4", facecolor="white", edgecolor="#d1d5db"),
    )

    ax2 = ax.twinx()
    ax2.plot(equity["date"], equity["price"], color="#b45309", lw=0.9, alpha=0.55)
    ax2.set_ylabel("WETH price (USDC, right axis)", color="#b45309", fontsize=9)
    ax2.tick_params(axis="y", colors="#b45309", labelsize=8)
    ax2.grid(False)

    fig.subplots_adjust(left=0.07, right=0.92, top=0.9, bottom=0.18)
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(target)
    plt.close(fig)
    return target
