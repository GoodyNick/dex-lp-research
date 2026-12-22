"""Daily closes for the volatility signal.

The range width needs 30 daily log returns *before* entry, so the first month of
the study window cannot supply its own sigma. Ingesting a further 60 days of
swaps at ~200 blocks/s is impractical, and the signal only needs one price per
day, so this module asks for the last swap of each pre-window UTC day directly.

That is still point-in-time: each close is the pool's own price at or before that
day's end, never a later value.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .pools import PoolMeta, price_from_sqrt
from .rpc import Rpc

SECONDS_PER_DAY = 86_400


def day_start(timestamp: int) -> int:
    return timestamp - timestamp % SECONDS_PER_DAY


def block_at_timestamp(rpc: Rpc, target: int, guess_block: int) -> int:
    """Highest block whose timestamp is <= target, starting from a good guess.

    Base produces a block every 2 s, so `(timestamp - target) / 2` is almost
    exact and two or three probes are enough. The result is verified.
    """
    block = max(0, guess_block)
    for _ in range(8):
        current = rpc.get_block(block)["timestamp"]
        delta = current - target
        if delta == 0:
            return block
        if delta < 0:
            nxt = rpc.get_block(block + 1)["timestamp"]
            if nxt > target:
                return block
        step = max(1, abs(delta) // 2)
        block = block - step if delta > 0 else block + step
    return block


def last_swap_price(
    rpc: Rpc,
    pool: str,
    block: int,
    meta: PoolMeta,
    lookback: int = 40,
    topic0: str | None = None,
) -> tuple[float, int] | None:
    """Price at the last swap at or before `block`."""
    if topic0 is None:
        from .events import topic0 as derive

        topic0 = derive("Swap(address,address,int256,int256,uint160,uint128,int24)")
    logs = rpc.get_logs(pool, [topic0], max(0, block - lookback), block)
    if not logs:
        return None
    log = max(logs, key=lambda row: (int(row["blockNumber"], 16), int(row["logIndex"], 16)))
    data = log["data"][2:]
    sqrt_price_x96 = int(data[128:192], 16)
    price = price_from_sqrt(sqrt_price_x96, meta.decimals0, meta.decimals1)
    return price, int(log["blockNumber"], 16)


def pre_window_closes(
    rpc: Rpc,
    pool: str,
    meta: PoolMeta,
    entry_block: int,
    entry_timestamp: int,
    days: int = 30,
) -> dict[int, float]:
    """`days` daily closes ending the day before `entry_timestamp`."""
    closes: dict[int, float] = {}
    entry_day = day_start(entry_timestamp)
    guess = entry_block
    for offset in range(days, 0, -1):
        day = entry_day - offset * SECONDS_PER_DAY
        target = day + SECONDS_PER_DAY - 1
        block = block_at_timestamp(rpc, target, guess)
        found = last_swap_price(rpc, pool, block, meta)
        if found is None:
            continue
        price, used_block = found
        closes[day] = price
        guess = used_block
    return closes


def window_daily_closes(parts: list[Path], meta: PoolMeta) -> pd.DataFrame:
    """Last swap of each UTC day inside the study window."""
    last: dict[int, tuple[int, int, float]] = {}
    for part in parts:
        frame = pd.read_parquet(
            part,
            columns=["block_number", "log_index", "block_timestamp", "sqrt_price_x96"],
        )
        if frame.empty:
            continue
        frame = frame.assign(
            day=(frame.block_timestamp // SECONDS_PER_DAY) * SECONDS_PER_DAY
        )
        frame = frame.sort_values(["block_number", "log_index"]).groupby("day").tail(1)
        for row in frame.itertuples():
            key = int(row.day)
            current = last.get(key)
            if current is None or int(row.block_number) >= current[0]:
                last[key] = (int(row.block_number), int(row.log_index), float(row.sqrt_price_x96))
    rows = [
        {
            "day": day,
            "date": datetime.fromtimestamp(day, tz=timezone.utc).date(),
            "block_number": block,
            "price": price_from_sqrt(int(sqrt_price_x96), meta.decimals0, meta.decimals1),
        }
        for day, (block, _, sqrt_price_x96) in sorted(last.items())
    ]
    return pd.DataFrame(rows)


def trailing_sigma(closes: list[float], window: int = 30) -> float:
    """Std dev of the last `window` daily log returns."""
    series = closes[-(window + 1) :]
    returns = [
        math.log(b / a)
        for a, b in zip(series, series[1:])
        if a > 0 and b > 0
    ]
    if len(returns) < 2:
        raise ValueError("not enough closes for sigma")
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    return math.sqrt(var)


@dataclass
class DailySeries:
    days: list[int]
    closes: list[float]

    def sigma_at(self, timestamp: int, window: int = 30) -> float:
        """Sigma from closes strictly before `timestamp`'s UTC day."""
        cutoff = day_start(timestamp)
        usable = [p for d, p in zip(self.days, self.closes) if d < cutoff]
        return trailing_sigma(usable, window=window)

    def price_at(self, timestamp: int) -> float | None:
        cutoff = day_start(timestamp)
        value = None
        for day, price in zip(self.days, self.closes):
            if day <= cutoff:
                value = price
            else:
                break
        return value


def build_daily_series(
    pre: dict[int, float], window: pd.DataFrame
) -> DailySeries:
    merged: dict[int, float] = dict(pre)
    for row in window.itertuples():
        merged[int(row.day)] = float(row.price)
    days = sorted(merged)
    return DailySeries(days=days, closes=[merged[d] for d in days])


def next_day(timestamp: int) -> int:
    return day_start(timestamp) + SECONDS_PER_DAY


def days_between(start: int, end: int) -> int:
    return int((end - start) // SECONDS_PER_DAY)


def iso(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def add_days(timestamp: int, days: int) -> int:
    return timestamp + days * SECONDS_PER_DAY


__all__ = [
    "DailySeries",
    "SECONDS_PER_DAY",
    "add_days",
    "block_at_timestamp",
    "build_daily_series",
    "day_start",
    "days_between",
    "iso",
    "last_swap_price",
    "next_day",
    "pre_window_closes",
    "trailing_sigma",
    "window_daily_closes",
]
