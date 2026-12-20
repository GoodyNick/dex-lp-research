"""Pool metadata, factory resolution, and price conversion."""

from __future__ import annotations

from dataclasses import dataclass

from .rpc import Rpc

BASE_FACTORY = "0x33128a8fC17869897dcE68Ed026d694621f6FDfD"
ARBITRUM_FACTORY = "0x1F98431c8aD98523631AE4a59f267346ea31F984"

SELECTOR_TOKEN0 = "0x0dfe1681"
SELECTOR_TOKEN1 = "0xd21220a7"
SELECTOR_FEE = "0xddca3f43"
SELECTOR_TICK_SPACING = "0xd0c93a7c"
SELECTOR_DECIMALS = "0x313ce567"
SELECTOR_GET_POOL = "0x1698ee82"

ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"


@dataclass(frozen=True)
class PoolMeta:
    chain: str
    address: str
    token0: str
    token1: str
    fee: int
    tick_spacing: int
    decimals0: int
    decimals1: int

    @property
    def fee_fraction(self) -> float:
        return self.fee / 1e6

    @property
    def is_weth_usdc(self) -> bool:
        # WETH is token0 and USDC is token1 on these pools.
        return self.decimals0 == 18 and self.decimals1 == 6


def _word_uint(value: str) -> int:
    return int(value, 16) if value and value != "0x" else 0


def _word_address(value: str) -> str:
    return "0x" + value[-40:]


def get_pool_meta(rpc: Rpc, chain: str, pool: str) -> PoolMeta:
    token0 = _word_address(rpc.eth_call(pool, SELECTOR_TOKEN0))
    token1 = _word_address(rpc.eth_call(pool, SELECTOR_TOKEN1))
    fee = _word_uint(rpc.eth_call(pool, SELECTOR_FEE))
    tick_spacing = _word_uint(rpc.eth_call(pool, SELECTOR_TICK_SPACING))
    decimals0 = _word_uint(rpc.eth_call(token0, SELECTOR_DECIMALS))
    decimals1 = _word_uint(rpc.eth_call(token1, SELECTOR_DECIMALS))
    if not token0 or not token1:
        raise ValueError(f"{pool} did not return token addresses")
    return PoolMeta(
        chain=chain,
        address=pool,
        token0=token0,
        token1=token1,
        fee=fee,
        tick_spacing=tick_spacing,
        decimals0=decimals0,
        decimals1=decimals1,
    )


def resolve_pool(
    rpc: Rpc, factory: str, token0: str, token1: str, fee: int
) -> str | None:
    data = (
        SELECTOR_GET_POOL
        + token0[2:].rjust(64, "0")
        + token1[2:].rjust(64, "0")
        + format(fee, "064x")
    )
    result = rpc.eth_call(factory, data)
    if not result or result == "0x":
        return None
    address = _word_address(result)
    return None if address == ZERO_ADDRESS else address


def price_from_sqrt(sqrt_price_x96: int, decimals0: int, decimals1: int) -> float:
    """token1 per token0 in human units, from v3's sqrtPriceX96."""
    raw = (sqrt_price_x96 / (2**96)) ** 2
    return raw * (10 ** (decimals0 - decimals1))


def price_to_tick(price: float) -> int:
    """Floor tick for a human price of token0 in token1."""
    import math

    return math.floor(math.log(price) / math.log(1.0001))
