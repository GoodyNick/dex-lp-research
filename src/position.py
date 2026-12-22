"""Uniswap v3 position math.

Raw-unit formulas from the v3 whitepaper §6.29. `sqrt_price` here is
`sqrtPriceX96 / 2**96`, i.e. the raw ratio between token1 and token0 base units,
so token amounts come out in base units and only decimals are applied at the
pricing step. Using human prices inside these formulas is the classic way to get
a 10**12 error on a WETH/USDC pool.

Prices are USDC per WETH throughout the study (token0 = WETH, token1 = USDC).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from .pools import PoolMeta

MIN_TICK = -887272
MAX_TICK = 887272


def sqrt_at_tick(tick: int) -> float:
    """sqrt price at a tick, not scaled by 2**96."""
    return math.sqrt(1.0001**tick)


def tick_to_price(tick: int, decimals0: int, decimals1: int) -> float:
    """Human token1-per-token0 price at a tick."""
    return (1.0001**tick) * (10 ** (decimals0 - decimals1))


def price_to_tick(price: float, decimals0: int, decimals1: int) -> int:
    raw = price * (10 ** (decimals1 - decimals0))
    return math.floor(math.log(raw) / math.log(1.0001))


@dataclass(frozen=True)
class Position:
    lower: int
    upper: int
    liquidity: int

    @property
    def width_ticks(self) -> int:
        return self.upper - self.lower


def amounts_at(
    sqrt_price: float, lower: int, upper: int, liquidity: int
) -> tuple[float, float]:
    """Token amounts (base units) of a position at a given sqrt price."""
    if sqrt_price <= 0 or liquidity <= 0 or lower >= upper:
        return 0.0, 0.0
    sa = sqrt_at_tick(lower)
    sb = sqrt_at_tick(upper)
    if sqrt_price <= sa:
        return liquidity * (sb - sa) / (sa * sb), 0.0
    if sqrt_price >= sb:
        return 0.0, liquidity * (sb - sa)
    return (
        liquidity * (sb - sqrt_price) / (sqrt_price * sb),
        liquidity * (sqrt_price - sa),
    )


def value_usd(
    amount0: float,
    amount1: float,
    price: float,
    decimals0: int = 18,
    decimals1: int = 6,
) -> float:
    """USD value with token0 = WETH priced at `price` and token1 = USDC at 1."""
    return (amount0 / (10**decimals0)) * price + (amount1 / (10**decimals1))


def liquidity_for_capital(
    capital_usd: float,
    price: float,
    lower: int,
    upper: int,
    decimals0: int = 18,
    decimals1: int = 6,
) -> int:
    """Liquidity that makes the position worth `capital_usd` at `price`."""
    sqrt_price = price_to_sqrt(price, decimals0, decimals1)
    unit0, unit1 = amounts_at(sqrt_price, lower, upper, 1)
    per_liquidity = value_usd(unit0, unit1, price, decimals0, decimals1)
    if per_liquidity <= 0:
        raise ValueError("zero-value position; check the range")
    return int(capital_usd / per_liquidity)


def price_to_sqrt(price: float, decimals0: int = 18, decimals1: int = 6) -> float:
    raw = price * (10 ** (decimals1 - decimals0))
    return math.sqrt(raw)


def sqrt_to_price(sqrt_price: float, decimals0: int = 18, decimals1: int = 6) -> float:
    return (sqrt_price**2) * (10 ** (decimals0 - decimals1))


def position_value(
    position: Position, sqrt_price: float, price: float, meta: PoolMeta
) -> float:
    a0, a1 = amounts_at(sqrt_price, position.lower, position.upper, position.liquidity)
    return value_usd(a0, a1, price, meta.decimals0, meta.decimals1)


def log_range(price: float, sigma: float, k: float, tick_spacing: int) -> tuple[int, int]:
    """Symmetric-in-log range, snapped inward to the spacing grid."""
    lower = price * math.exp(-k * sigma)
    upper = price * math.exp(k * sigma)
    low_tick = price_to_tick(lower, 18, 6)
    high_tick = price_to_tick(upper, 18, 6)
    low_tick = math.ceil(low_tick / tick_spacing) * tick_spacing
    high_tick = math.floor(high_tick / tick_spacing) * tick_spacing
    if high_tick <= low_tick:
        raise ValueError("range collapsed; sigma too small for the tick spacing")
    return low_tick, high_tick


def log_returns(prices: Iterable[float]) -> list[float]:
    values = [p for p in prices if p > 0]
    return [math.log(b / a) for a, b in zip(values, values[1:])]


def stdev(values: list[float]) -> float:
    """Sample standard deviation (n-1)."""
    n = len(values)
    if n < 2:
        raise ValueError("need at least two observations")
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    return math.sqrt(var)
