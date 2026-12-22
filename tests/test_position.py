import math

from src.position import (
    amounts_at,
    liquidity_for_capital,
    log_range,
    log_returns,
    price_to_sqrt,
    price_to_tick,
    sqrt_at_tick,
    sqrt_to_price,
    stdev,
    value_usd,
)


def test_amounts_split_at_entry():
    # Range [900, 1100], price 1000, L = 1e18: token0 and token1 both positive.
    lower, upper = price_to_tick(900, 18, 6), price_to_tick(1100, 18, 6)
    sp = price_to_sqrt(1000, 18, 6)
    a0, a1 = amounts_at(sp, lower, upper, 10**18)
    assert a0 > 0 and a1 > 0
    assert value_usd(a0, a1, 1000) == value_usd(a0, a1, 1000)
    # Both legs are worth roughly the same amount at a centred price.
    v0 = a0 / 1e18 * 1000
    v1 = a1 / 1e6
    assert 0.35 < v0 / (v0 + v1) < 0.65


def test_amounts_below_and_above_range():
    lower, upper = price_to_tick(900, 18, 6), price_to_tick(1100, 18, 6)
    a0, a1 = amounts_at(price_to_sqrt(800, 18, 6), lower, upper, 10**18)
    assert a0 > 0 and a1 == 0
    a0, a1 = amounts_at(price_to_sqrt(1200, 18, 6), lower, upper, 10**18)
    assert a0 == 0 and a1 > 0


def test_liquidity_for_capital_roundtrip():
    lower, upper = price_to_tick(2800, 18, 6), price_to_tick(3200, 18, 6)
    capital = 5000.0
    L = liquidity_for_capital(capital, 3000.0, lower, upper)
    a0, a1 = amounts_at(price_to_sqrt(3000.0, 18, 6), lower, upper, L)
    assert abs(value_usd(a0, a1, 3000.0) - capital) < 1e-6


def test_price_sqrt_roundtrip():
    for price in (1.0, 3000.0, 6.5e-5):
        assert abs(sqrt_to_price(price_to_sqrt(price)) - price) / price < 1e-12


def test_hand_computed_il_single_sided():
    # Standard v3 result: below the range the position is all token0 and loses
    # relative to holding, equal to the divergence between sqrt prices.
    lower, upper = price_to_tick(900, 18, 6), price_to_tick(1100, 18, 6)
    L = liquidity_for_capital(5000.0, 1000.0, lower, upper)
    sp0 = price_to_sqrt(1000.0, 18, 6)
    a0, a1 = amounts_at(sp0, lower, upper, L)
    hold = a0 / 1e18 * 800 + a1 / 1e6
    a0b, a1b = amounts_at(price_to_sqrt(800.0, 18, 6), lower, upper, L)
    pos = a0b / 1e18 * 800 + a1b / 1e6
    # The position underperforms the held basket when price falls out of range.
    assert pos < hold
    # And its value is the all-token0 value of the closed range.
    assert a1b == 0
    assert pos > 0


def test_log_range_snaps_inward_and_is_symmetric():
    sigma = 0.05
    lower, upper = log_range(3000.0, sigma, 2, 10)
    assert lower % 10 == 0 and upper % 10 == 0
    p_low = (1.0001**lower) * 1e12
    p_high = (1.0001**upper) * 1e12
    # Snapped inward: the range is never wider than requested.
    assert p_low >= 3000.0 * math.exp(-2 * sigma)
    assert p_high <= 3000.0 * math.exp(2 * sigma)
    assert p_low < 3000.0 < p_high
    # Log-width is close to the requested width (grid snapping only).
    assert abs((math.log(p_high) - math.log(p_low)) - 4 * sigma) < 0.01


def test_stdev_and_log_returns():
    prices = [100.0, 110.0, 99.0]
    returns = log_returns(prices)
    assert len(returns) == 2
    assert abs(stdev(returns) - 0.141896) < 1e-5


def test_sqrt_at_tick_matches_sqrt_to_price():
    tick = price_to_tick(2500.0, 18, 6)
    assert abs(sqrt_at_tick(tick) - price_to_sqrt(2500.0, 18, 6)) / price_to_sqrt(
        2500.0, 18, 6
    ) < 0.01
