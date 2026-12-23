"""Event-driven LP simulation for E00.

Budget per `docs/FEASIBILITY.md` §4-5: fees accrue per swap from the tick walk,
fees are valued at accrual and held (no compounding), gas and rebalance swap cost
are tracked separately, and the benchmark is the entry basket held untouched.

Every number that leaves this module is post-subtraction; the decomposition is
fees − IL − gas − swap cost = excess over HODL.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

import pandas as pd

from .daily import DailySeries, day_start
from .position import (
    amounts_at,
    liquidity_for_capital,
    log_range,
    sqrt_to_price,
    value_usd,
)
from .pools import PoolMeta
from .snapshot import Snapshot, TickInfo
from .state import Fenwick, ProtocolFeeSchedule, protocol_fee_denominator, walk_swap_fees

APPROVE_GAS = 46_000
SWAP_EVENT = "Swap"


@dataclass
class TickBook:
    """Tick liquidity with O(log n) queries over a fixed coordinate set."""

    coords: list[int]
    tree: Fenwick
    deltas: dict[int, int] = field(default_factory=dict)

    @classmethod
    def build(
        cls, coords: Iterable[int], seed: Iterable[TickInfo] = ()
    ) -> "TickBook":
        unique = sorted(set(coords))
        tree = Fenwick(unique)
        book = cls(coords=unique, tree=tree)
        for info in seed:
            if info.initialized and info.liquidity_net:
                book.add(info.tick, info.liquidity_net)
        return book

    def add(self, tick: int, delta: int) -> None:
        if delta == 0:
            return
        self.tree.add(tick, delta)
        self.deltas[tick] = self.deltas.get(tick, 0) + delta

    def active(self, tick: int) -> int:
        return self.tree.prefix(tick)


def collect_coords(parts: list[Path]) -> set[int]:
    """Every tick boundary that appears in the window's Mint/Burn stream."""
    coords: set[int] = set()
    for part in parts:
        frame = pd.read_parquet(
            part, columns=["event_type", "tick_lower", "tick_upper"]
        )
        frame = frame[frame.event_type.isin(["Mint", "Burn"])]
        coords.update(frame.tick_lower.dropna().astype("int64").tolist())
        coords.update(frame.tick_upper.dropna().astype("int64").tolist())
    return coords


def iter_parts(
    swap_parts: list[Path], state_parts: list[Path]
) -> Iterator[pd.DataFrame]:
    """Merge swap and state streams for one 100k-block part at a time."""
    for swap_path, state_path in zip(swap_parts, state_parts):
        swaps = pd.read_parquet(
            swap_path,
            columns=[
                "block_number",
                "log_index",
                "block_timestamp",
                "sqrt_price_x96",
                "tick",
                "amount0",
                "amount1",
                "event_type",
            ],
        )
        state = pd.read_parquet(
            state_path,
            columns=[
                "block_number",
                "log_index",
                "block_timestamp",
                "event_type",
                "tick_lower",
                "tick_upper",
                "amount",
            ],
        )
        state = state[state.event_type.isin(["Mint", "Burn"])]
        if state.empty:
            yield swaps.sort_values(["block_number", "log_index"])
            continue
        merged = pd.concat([swaps, state], ignore_index=True)
        merged = merged.sort_values(["block_number", "log_index"], kind="stable")
        yield merged


@dataclass
class GasModel:
    gas_used: dict[str, int]
    gas_price_gwei: float

    def usd(self, actions: Iterable[str], eth_price: float) -> float:
        units = sum(self.gas_used[a] for a in actions)
        return units * self.gas_price_gwei * 1e-9 * eth_price

    @classmethod
    def load(cls, root: str = "data", chain: str = "base") -> "GasModel":
        payload = json.loads((Path(root) / "gas" / f"{chain}.json").read_text())
        used = {name: int(block["gas_used_median"]) for name, block in payload.items()}
        used.setdefault("approve", APPROVE_GAS)
        prices = [
            block["gas_price_gwei_median"]
            for block in payload.values()
            if block.get("gas_price_gwei_median")
        ]
        return cls(gas_used=used, gas_price_gwei=float(sum(prices) / len(prices)))


@dataclass
class SimConfig:
    meta: PoolMeta
    capital: float = 5_000.0
    k: float = 2.0
    h_days: int = 30
    cooldown_seconds: int = 86_400
    slippage_bps: float = 0.0
    stress: float = 1.0
    protocol_fee_schedule: ProtocolFeeSchedule = ()


@dataclass
class Episode:
    index: int
    block: int
    timestamp: int
    price: float
    lower: int
    upper: int
    liquidity: int
    equity_lp: float
    equity_hold: float
    fees: float
    gas: float
    swap_cost: float
    out_of_range_seconds: int = 0


@dataclass
class SimResult:
    config: dict
    days: list[int]
    equity_lp: list[float]
    equity_hold: list[float]
    equity_hold_same: list[float]
    prices: list[float]
    fees: float
    gas: float
    swap_cost: float
    final_position_value: float
    final_hold_value: float
    capital: float
    rebalances: int
    episodes: list[Episode]
    out_of_range_seconds: int
    window_seconds: int
    in_range_swaps: int
    total_swaps: int


def _target_basket(
    sqrt_price: float, price: float, lower: int, upper: int, capital: float, meta: PoolMeta
) -> tuple[int, float, float]:
    """Liquidity and token amounts for `capital` in a range centred at `price`."""
    liquidity = liquidity_for_capital(
        max(capital, 1.0), price, lower, upper, meta.decimals0, meta.decimals1
    )
    a0, a1 = amounts_at(sqrt_price, lower, upper, liquidity)
    return liquidity, a0, a1


def _swap_impact_cost(
    notional_usd: float,
    price: float,
    sqrt_price: float,
    market_liquidity: int,
    meta: PoolMeta,
    zero_for_one: bool,
) -> float:
    """Half-spread cost of trading `notional_usd` against the pool's live depth.

    Single-span v3 approximation: the swap moves the price until the constant
    product over the current tick range absorbs the input. Cost is measured
    against the mid price, so half of the excursion is charged.
    """
    if notional_usd <= 0 or market_liquidity <= 0:
        return 0.0
    if zero_for_one:
        token_in = meta.decimals0
        net_in = notional_usd * (10**token_in) / price
        inv = 1.0 / sqrt_price + net_in / market_liquidity
        sqrt_after = 1.0 / inv
    else:
        token_in = meta.decimals1
        net_in = notional_usd * (10**token_in)
        sqrt_after = sqrt_price + net_in / market_liquidity
    move = abs(sqrt_after - sqrt_price) / sqrt_price
    move = min(move, 0.2)  # a 40% price excursion is not a model, it is a warning
    return notional_usd * move / 2.0


def simulate(
    config: SimConfig,
    snapshot: Snapshot,
    daily: DailySeries,
    swap_parts: list[Path],
    state_parts: list[Path],
    coords: set[int],
    gas: GasModel,
    entry_timestamp: int,
    end_timestamp: int,
) -> SimResult:
    meta = config.meta
    seed = snapshot.ticks
    book = TickBook.build(coords | {info.tick for info in seed}, seed)

    entry_sqrt = snapshot.sqrt_price_x96 / 2**96
    entry_price = sqrt_to_price(entry_sqrt, meta.decimals0, meta.decimals1)
    sigma = daily.sigma_at(entry_timestamp) * math.sqrt(config.h_days)
    lower, upper = log_range(entry_price, sigma, config.k, meta.tick_spacing)
    liquidity, amount0, amount1 = _target_basket(
        entry_sqrt, entry_price, lower, upper, config.capital, meta
    )

    # Primary benchmark: 50/50 by USD at entry. Secondary: the LP's own basket.
    hold0 = config.capital * 0.5 / entry_price  # WETH
    hold1 = config.capital * 0.5  # USDC
    same0 = amount0 / (10**meta.decimals0)
    same1 = amount1 / (10**meta.decimals1)

    fees = 0.0
    gas_usd = gas.usd(["approve"], entry_price) * config.stress
    swap_cost = 0.0
    rebalances = 0
    episodes: list[Episode] = []
    in_range_swaps = 0
    total_swaps = 0
    out_of_range_seconds = 0

    prev_sqrt: float | None = entry_sqrt
    prev_tick: int | None = snapshot.tick
    pending_trigger_block: int | None = None
    last_rebalance_ts = entry_timestamp
    last_ts = entry_timestamp
    last_in_range_ts = entry_timestamp

    days: list[int] = []
    equity_lp: list[float] = []
    equity_hold: list[float] = []
    equity_same: list[float] = []
    prices: list[float] = []

    def mark(timestamp: int, sqrt_price: float, price: float) -> None:
        a0, a1 = amounts_at(sqrt_price, lower, upper, liquidity)
        pos = value_usd(a0, a1, price, meta.decimals0, meta.decimals1)
        day = day_start(timestamp)
        lp = pos + fees - gas_usd - swap_cost
        hold = hold0 * price + hold1
        same = same0 * price + same1
        if days and days[-1] == day:
            equity_lp[-1] = lp
            equity_hold[-1] = hold
            equity_same[-1] = same
            prices[-1] = price
            return
        days.append(day)
        equity_lp.append(lp)
        equity_hold.append(hold)
        equity_same.append(same)
        prices.append(price)

    def rebalance(
        block: int, timestamp: int, sqrt_price: float, price: float, tick: int
    ) -> None:
        nonlocal liquidity, lower, upper, fees, gas_usd, swap_cost, rebalances
        nonlocal hold0, hold1, same0, same1, last_rebalance_ts, prev_sqrt, prev_tick

        a0, a1 = amounts_at(sqrt_price, lower, upper, liquidity)
        value_now = value_usd(a0, a1, price, meta.decimals0, meta.decimals1)

        sigma_now = daily.sigma_at(timestamp) * math.sqrt(config.h_days)
        new_lower, new_upper = log_range(price, sigma_now, config.k, meta.tick_spacing)

        market_liquidity = book.active(tick)
        cost_gas = gas.usd(["collect", "burn", "mint"], price) * config.stress
        gas_usd += cost_gas

        # Solve for the new position, charging the swap on the amount moved.
        capital = value_now
        for _ in range(2):
            new_liquidity, t0, t1 = _target_basket(
                sqrt_price, price, new_lower, new_upper, capital, meta
            )
            notional = abs(t0 - a0) / (10**meta.decimals0) * price
            zero_for_one = t0 > a0
            impact = _swap_impact_cost(
                notional, price, sqrt_price, market_liquidity, meta, zero_for_one
            )
            cost_swap = notional * meta.fee_fraction + impact
            cost_swap += notional * config.slippage_bps / 10_000
            cost_swap += gas.usd(["swap"], price) * config.stress
            capital = value_now - cost_swap

        swap_cost += cost_swap
        gas_usd += gas.usd(["swap"], price) * config.stress

        liquidity, lower, upper = new_liquidity, new_lower, new_upper
        last_rebalance_ts = timestamp

        # Benchmark basket is fixed at entry; the LP position resets its basis.
        a0n, a1n = amounts_at(sqrt_price, new_lower, new_upper, liquidity)
        rebalances += 1
        episodes.append(
            Episode(
                index=rebalances,
                block=block,
                timestamp=timestamp,
                price=price,
                lower=new_lower,
                upper=new_upper,
                liquidity=liquidity,
                equity_lp=value_usd(a0n, a1n, price, meta.decimals0, meta.decimals1)
                + fees
                - gas_usd
                - swap_cost,
                equity_hold=hold0 * price + hold1,
                fees=fees,
                gas=gas_usd,
                swap_cost=swap_cost,
            )
        )
        prev_sqrt, prev_tick = sqrt_price, tick

    for frame in iter_parts(swap_parts, state_parts):
        for row in frame.itertuples():
            timestamp = int(row.block_timestamp)
            if row.event_type == SWAP_EVENT:
                block = int(row.block_number)
                sqrt_price = int(row.sqrt_price_x96) / 2**96
                price = sqrt_to_price(sqrt_price, meta.decimals0, meta.decimals1)
                tick = int(row.tick)
                total_swaps += 1

                # A range exit at block N executes at the first swap of N+1.
                if pending_trigger_block is not None and block > pending_trigger_block:
                    if timestamp - last_rebalance_ts >= config.cooldown_seconds:
                        rebalance(block, timestamp, sqrt_price, price, tick)
                    pending_trigger_block = None
                    in_range_swaps += 1
                    prev_sqrt, prev_tick = sqrt_price, tick
                    last_ts = timestamp
                    continue

                if prev_sqrt is not None and prev_tick is not None and liquidity > 0:
                    zero_for_one = int(row.amount0) > 0
                    gross_in = int(row.amount0) if zero_for_one else int(row.amount1)
                    in_range = lower <= tick < upper or lower <= prev_tick < upper
                    if in_range and gross_in > 0:
                        fee_token = walk_swap_fees(
                            prev_sqrt,
                            sqrt_price,
                            prev_tick,
                            book,
                            lower,
                            upper,
                            liquidity,
                            gross_in,
                            zero_for_one,
                            meta.decimals0 if zero_for_one else meta.decimals1,
                            include_position=True,
                            boundaries=book.coords,
                            protocol_fee_denominator=protocol_fee_denominator(
                                config.protocol_fee_schedule, block, zero_for_one
                            ),
                        )
                        fees += fee_token * (price if zero_for_one else 1.0)

                if lower <= tick < upper:
                    in_range_swaps += 1
                    last_in_range_ts = timestamp
                elif timestamp - last_rebalance_ts >= config.cooldown_seconds:
                    pending_trigger_block = block

                prev_sqrt, prev_tick = sqrt_price, tick
            else:
                tick_lower = int(row.tick_lower)
                tick_upper = int(row.tick_upper)
                amount = int(row.amount)
                if row.event_type == "Mint":
                    book.add(tick_lower, amount)
                    book.add(tick_upper, -amount)
                else:
                    book.add(tick_lower, -amount)
                    book.add(tick_upper, amount)

            if timestamp > last_ts:
                if prev_tick is None or not (lower <= prev_tick < upper):
                    out_of_range_seconds += timestamp - last_ts
                if day_start(timestamp) > day_start(last_ts):
                    mark(
                        last_ts,
                        prev_sqrt or entry_sqrt,
                        sqrt_to_price(prev_sqrt or entry_sqrt, meta.decimals0, meta.decimals1),
                    )
                last_ts = timestamp

    # Final mark at the end of the window.
    final_sqrt = prev_sqrt or entry_sqrt
    final_price = sqrt_to_price(final_sqrt, meta.decimals0, meta.decimals1)
    a0, a1 = amounts_at(final_sqrt, lower, upper, liquidity)
    final_position = value_usd(a0, a1, final_price, meta.decimals0, meta.decimals1)
    mark(end_timestamp, final_sqrt, final_price)

    window_seconds = int(end_timestamp - entry_timestamp)
    return SimResult(
        config={
            "pool": meta.address,
            "chain": meta.chain,
            "fee": meta.fee,
            "capital": config.capital,
            "k": config.k,
            "h_days": config.h_days,
            "cooldown_seconds": config.cooldown_seconds,
            "slippage_bps": config.slippage_bps,
            "stress": config.stress,
            "protocol_fee_schedule": [
                list(entry) for entry in config.protocol_fee_schedule
            ],
            "entry_price": entry_price,
            "entry_sigma_daily": daily.sigma_at(entry_timestamp),
            "range_sigma": sigma,
            "final_lower": lower,
            "final_upper": upper,
        },
        days=days,
        equity_lp=equity_lp,
        equity_hold=equity_hold,
        equity_hold_same=equity_same,
        prices=prices,
        fees=fees,
        gas=gas_usd,
        swap_cost=swap_cost,
        final_position_value=final_position,
        final_hold_value=hold0 * final_price + hold1,
        capital=config.capital,
        rebalances=rebalances,
        episodes=episodes,
        out_of_range_seconds=out_of_range_seconds,
        window_seconds=window_seconds,
        in_range_swaps=in_range_swaps,
        total_swaps=total_swaps,
    )
