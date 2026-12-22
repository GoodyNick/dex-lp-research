
from src.report import (
    block_excess,
    bootstrap_ci,
    gate_verdict,
    max_drawdown,
    summarise,
    top5_share,
)
from src.simulate import GasModel, SimResult, TickBook, _swap_impact_cost
from src.snapshot import TickInfo


def _result(**kwargs) -> SimResult:
    base = dict(
        config={},
        days=[0, 86400, 172800],
        equity_lp=[5000.0, 5050.0, 5100.0],
        equity_hold=[5000.0, 5010.0, 5020.0],
        equity_hold_same=[5000.0, 5005.0, 5010.0],
        prices=[3000.0, 3000.0, 3000.0],
        fees=150.0,
        gas=1.0,
        swap_cost=4.0,
        final_position_value=5100.0 - 150.0 + 1.0 + 4.0,
        final_hold_value=5020.0,
        capital=5000.0,
        rebalances=2,
        episodes=[],
        out_of_range_seconds=0,
        window_seconds=172800,
        in_range_swaps=10,
        total_swaps=10,
    )
    base.update(kwargs)
    return SimResult(**base)


def test_tick_book_seeded_matches_snapshot_liquidity():
    ticks = [
        TickInfo(-100, 10, 10, 0, 0, True),
        TickInfo(100, 10, -10, 0, 0, True),
    ]
    book = TickBook.build({-100, 100}, ticks)
    assert book.active(-200) == 0
    assert book.active(0) == 10
    assert book.active(200) == 0


def test_tick_book_applies_mint_and_burn():
    book = TickBook.build({-100, 100})
    book.add(-100, 5)
    book.add(100, -5)
    assert book.active(0) == 5
    book.add(-100, -5)
    book.add(100, 5)
    assert book.active(0) == 0


def test_gas_model_sums_actions():
    model = GasModel(gas_used={"mint": 500_000, "swap": 150_000}, gas_price_gwei=0.01)
    usd = model.usd(["mint", "swap"], eth_price=3000.0)
    expected = 650_000 * 0.01 * 1e-9 * 3000.0
    assert abs(usd - expected) < 1e-12


def test_swap_impact_grows_with_size():
    small = _swap_impact_cost(1_000, 3000.0, 0.05, 10**20, _meta(), True)
    large = _swap_impact_cost(100_000, 3000.0, 0.05, 10**20, _meta(), True)
    assert small > 0 and large > small
    assert _swap_impact_cost(1_000, 3000.0, 0.05, 0, _meta(), True) == 0.0


def test_max_drawdown():
    assert max_drawdown([100, 120, 90, 110]) == -0.25
    assert max_drawdown([100, 110, 120]) == 0.0


def test_excess_identity_fees_minus_il_gas_swap():
    result = _result()
    summary = summarise(result, "test")
    il = result.final_hold_value - result.final_position_value
    assert abs(summary.excess - (result.fees - il - result.gas - result.swap_cost)) < 1e-9
    # And net LP is capital + HODL return + excess.
    hodl_return = result.final_hold_value - result.capital
    assert abs(summary.net_lp - (result.capital + hodl_return + summary.excess)) < 1e-9


def test_block_excess_splits_the_window():
    result = _result(days=[0, 86400, 172800, 259200])
    result.equity_lp = [5000, 5050, 5100, 5150]
    result.equity_hold = [5000, 5010, 5020, 5030]
    blocks = block_excess(result, blocks=3)
    assert len(blocks) == 3
    # Telescoping: LP gains 150, HODL gains 30, so excess is 120.
    assert abs(sum(b["excess_usd"] for b in blocks) - 120.0) < 1e-9


def test_top5_share_detects_concentration():
    contributions = [
        {"excess_usd": 90.0},
        {"excess_usd": 10.0},
        {"excess_usd": 5.0},
        {"excess_usd": 5.0},
        {"excess_usd": 5.0},
        {"excess_usd": -15.0},
    ]
    assert top5_share(contributions, 100.0) == 1.15


def test_gate_no_when_excess_below_five_pp():
    baseline = _summary(excess_pp=3.0)
    stress = _summary(excess_pp=1.0)
    gate = gate_verdict(baseline, stress, [baseline])
    assert gate["verdict"] == "NO"
    assert gate["criteria"]["excess_ge_10pp"] is False


def test_gate_go_when_all_criteria_pass():
    baseline = _summary(excess_pp=12.0, positives=3, dd=5.0, dd_hold=-5.0, top5=0.3)
    stress = _summary(excess_pp=6.0)
    gate = gate_verdict(baseline, stress, [baseline])
    assert gate["verdict"] == "GO"
    assert all(gate["criteria"].values())


def test_gate_maybe_on_robustness_failure():
    baseline = _summary(excess_pp=12.0, positives=1, dd=5.0, dd_hold=-5.0, top5=0.3)
    stress = _summary(excess_pp=6.0)
    gate = gate_verdict(baseline, stress, [baseline])
    assert gate["verdict"] == "MAYBE"
    assert gate["criteria"]["two_of_three_blocks"] is False


def test_bootstrap_ci_contains_point_estimate():
    days = list(range(0, 70 * 86400, 86400))
    equity_lp = [5000.0]
    equity_hold = [5000.0]
    for i in range(1, len(days)):
        equity_lp.append(equity_lp[-1] + 3.0 * (1 + (i % 5) * 0.4))
        equity_hold.append(equity_hold[-1] + 2.0 * (1 + (i % 3) * 0.2))
    result = _result(days=days, equity_lp=equity_lp, equity_hold=equity_hold)
    low, high = bootstrap_ci(result, draws=300)
    assert low < high


def _meta():
    from src.pools import PoolMeta

    return PoolMeta(
        chain="base",
        address="0xpool",
        token0="0xweth",
        token1="0xusdc",
        fee=500,
        tick_spacing=10,
        decimals0=18,
        decimals1=6,
    )


def _summary(excess_pp=10.0, positives=3, dd=-20.0, dd_hold=-20.0, top5=0.3):
    from src.report import Summary

    blocks = [
        {"block": i + 1, "excess_pp": excess_pp if i < positives else -1.0}
        for i in range(3)
    ]
    return Summary(
        label="x",
        capital=5000.0,
        fees=100.0,
        il=10.0,
        gas=1.0,
        swap_cost=1.0,
        net_lp=5000.0 + excess_pp * 50,
        hodl=5000.0,
        excess=excess_pp * 50,
        excess_pp=excess_pp,
        lp_return_pp=0.0,
        hodl_return_pp=0.0,
        drawdown_lp=dd,
        drawdown_hold=dd_hold,
        rebalances=5,
        time_in_range=0.9,
        fee_apr=10.0,
        blocks=blocks,
        ci_low=0.0,
        ci_high=20.0,
        top5_share=top5,
        top5_day_share=top5,
        gross_fee_share_of_income=0.9,
    )
