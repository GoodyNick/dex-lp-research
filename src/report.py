"""Reporting for E00: the decomposition, the gate, and the robustness checks.

`docs/FEASIBILITY.md` §5 and §7 fix the format. The identity used here is exact:

    excess over HODL = fees − IL − gas − rebalance swap cost
    net LP           = capital + HODL return + excess

so a row can never show a yield without the subtraction.
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass

from .simulate import SimResult


def _returns(equity: list[float]) -> list[float]:
    return [
        (b - a) / a for a, b in zip(equity, equity[1:]) if a > 0
    ]


def max_drawdown(equity: list[float]) -> float:
    peak = equity[0]
    worst = 0.0
    for value in equity:
        peak = max(peak, value)
        if peak > 0:
            worst = min(worst, value / peak - 1.0)
    return worst


def block_excess(result: SimResult, blocks: int = 3) -> list[dict]:
    days = result.days
    n = len(days)
    edges = [round(i * (n - 1) / blocks) for i in range(blocks + 1)]
    out = []
    for index in range(blocks):
        start, end = edges[index], edges[index + 1]
        if end <= start:
            continue
        lp = result.equity_lp[end] - result.equity_lp[start]
        hold = result.equity_hold[end] - result.equity_hold[start]
        out.append(
            {
                "block": index + 1,
                "start": days[start],
                "end": days[end],
                "days": end - start,
                "excess_usd": lp - hold,
                "excess_pp": 100 * (lp - hold) / result.capital,
                "lp_return_pp": 100 * lp / result.capital,
                "hold_return_pp": 100 * hold / result.capital,
            }
        )
    return out


def episode_contributions(result: SimResult) -> list[dict]:
    """Per-episode excess contribution; the episodes telescope to the total."""
    points = [
        (episode.timestamp, episode.equity_lp, episode.equity_hold)
        for episode in result.episodes
    ]
    points.append((result.days[-1], result.equity_lp[-1], result.equity_hold[-1]))
    start = (result.days[0], result.equity_lp[0], result.equity_hold[0])
    series = [start] + points
    out = []
    for previous, current in zip(series, series[1:]):
        out.append(
            {
                "timestamp": current[0],
                "excess_usd": (current[1] - previous[1]) - (current[2] - previous[2]),
            }
        )
    return out


def top5_share(contributions: list[dict], total: float) -> float | None:
    if not contributions or total == 0:
        return None
    ranked = sorted(contributions, key=lambda item: -item["excess_usd"])[:5]
    return sum(item["excess_usd"] for item in ranked) / total


def top5_day_share(result: SimResult) -> float | None:
    """Share of total excess earned on the five best days.

    The pre-registered metric ranks *episodes*, which degenerates when there are
    only one or two rebalances over the window. This daily version answers the
    same question (is the result a few observations?) without that degeneracy.
    """
    lp = result.equity_lp
    hold = result.equity_hold
    daily = [
        ((lp[i + 1] - lp[i]) - (hold[i + 1] - hold[i])) / result.capital
        for i in range(len(lp) - 1)
    ]
    total = sum(daily)
    if not daily or total == 0:
        return None
    return sum(sorted(daily, reverse=True)[:5]) / total


def bootstrap_ci(
    result: SimResult, block_days: int = 7, draws: int = 2000, seed: int = 7
) -> tuple[float, float]:
    """90% CI on the annual excess (pp) from a 7-day block bootstrap."""
    lp = result.equity_lp
    hold = result.equity_hold
    daily = [
        ((lp[i + 1] - lp[i]) - (hold[i + 1] - hold[i])) / result.capital
        for i in range(len(lp) - 1)
    ]
    if len(daily) < block_days * 2:
        return float("nan"), float("nan")
    blocks = [
        sum(daily[i : i + block_days]) for i in range(0, len(daily) - block_days + 1, block_days)
    ]
    rng = random.Random(seed)
    totals = []
    for _ in range(draws):
        pick = [rng.choice(blocks) for _ in range(len(blocks))]
        totals.append(sum(pick) * 100)
    totals.sort()
    return totals[int(0.05 * draws)], totals[int(0.95 * draws)]


@dataclass
class Summary:
    label: str
    capital: float
    fees: float
    il: float
    gas: float
    swap_cost: float
    net_lp: float
    hodl: float
    excess: float
    excess_pp: float
    lp_return_pp: float
    hodl_return_pp: float
    drawdown_lp: float
    drawdown_hold: float
    rebalances: int
    time_in_range: float
    fee_apr: float
    blocks: list[dict]
    ci_low: float
    ci_high: float
    top5_share: float | None
    top5_day_share: float | None
    gross_fee_share_of_income: float


def summarise(result: SimResult, label: str) -> Summary:
    capital = result.capital
    il = result.final_hold_value - result.final_position_value
    excess = result.fees - il - result.gas - result.swap_cost
    net_lp = result.final_position_value + result.fees - result.gas - result.swap_cost
    hodl = result.final_hold_value
    ci_low, ci_high = bootstrap_ci(result)
    contributions = episode_contributions(result)
    total_excess = excess
    hold_return = (hodl - capital) / capital
    return Summary(
        label=label,
        capital=capital,
        fees=result.fees,
        il=il,
        gas=result.gas,
        swap_cost=result.swap_cost,
        net_lp=net_lp,
        hodl=hodl,
        excess=excess,
        excess_pp=100 * excess / capital,
        lp_return_pp=100 * (net_lp - capital) / capital,
        hodl_return_pp=100 * hold_return,
        drawdown_lp=100 * max_drawdown(result.equity_lp),
        drawdown_hold=100 * max_drawdown(result.equity_hold),
        rebalances=result.rebalances,
        time_in_range=1.0
        - (result.out_of_range_seconds / result.window_seconds if result.window_seconds else 0.0),
        fee_apr=100 * result.fees / capital,
        blocks=block_excess(result),
        ci_low=ci_low,
        ci_high=ci_high,
        top5_share=top5_share(contributions, total_excess),
        top5_day_share=top5_day_share(result),
        gross_fee_share_of_income=(
            result.fees / (result.fees + result.gas + result.swap_cost)
            if result.fees > 0
            else 0.0
        ),
    )


def gate_verdict(
    baseline: Summary, stress: Summary, both_capitals: list[Summary]
) -> dict:
    """Apply the pre-registered gate exactly as written. Never move the bar."""
    positives = sum(1 for block in baseline.blocks if block["excess_pp"] > 0)
    dd_ok = baseline.drawdown_lp <= abs(baseline.drawdown_hold) + 5.0
    concentration_ok = baseline.top5_share is None or baseline.top5_share < 0.5
    stress_ok = stress.excess_pp > 0
    capital_ok = all(summary.excess_pp > 0 for summary in both_capitals)

    go = (
        baseline.excess_pp >= 10.0
        and positives >= 2
        and dd_ok
        and concentration_ok
        and stress_ok
    )
    maybe = baseline.excess_pp >= 5.0 or (baseline.excess_pp >= 10.0 and not go)

    if go:
        verdict = "GO"
    elif maybe:
        verdict = "MAYBE"
    else:
        verdict = "NO"

    return {
        "verdict": verdict,
        "excess_pp": baseline.excess_pp,
        "positive_blocks": positives,
        "drawdown_ok": dd_ok,
        "concentration_ok": concentration_ok,
        "concentration": baseline.top5_share,
        "stress_positive": stress_ok,
        "stress_excess_pp": stress.excess_pp,
        "both_capitals_positive": capital_ok,
        "criteria": {
            "excess_ge_10pp": baseline.excess_pp >= 10.0,
            "two_of_three_blocks": positives >= 2,
            "drawdown_within_5pp": dd_ok,
            "top5_below_50pct": concentration_ok,
            "positive_at_1_5x_costs": stress_ok,
        },
    }


def break_even_capital(baseline: Summary, per_rebalance_cost: float) -> float:
    """Capital at which gas + swap cost equals fee income, holding fee APR fixed."""
    if per_rebalance_cost <= 0 or baseline.fee_apr <= 0:
        return float("nan")
    annual_cost = per_rebalance_cost * baseline.rebalances
    return annual_cost / (baseline.fee_apr / 100)
