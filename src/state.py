"""Point-in-time state reconstruction and fee accrual.

Implements docs/DATA_CONTRACT.md §6 and §9. The Fenwick tree over compressed
ticks turns `Mint`/`Burn` deltas into active liquidity at any tick, so the
reconstruction can be checked against each `Swap.liquidity`.

Fee accrual walks each swap across tick boundaries (see `walk_swap_fees`), which
is required because a swap can earn fees while crossing a position's range and
end outside it. The older per-swap, post-swap-tick share is retained only as
`accrue_between` for regression tests; it is not used for results.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from typing import Iterable

from .pools import PoolMeta

# A protocol-fee schedule: sorted (from_block, feeProtocol0, feeProtocol1)
# entries. Denominators are Uniswap v3 `slot0.feeProtocol` nibbles: 0 = off,
# otherwise the protocol takes 1/denominator of swap fees on that side. The
# schedule can switch mid-window (E00 pool: 0x00 -> 0x44 at block 43,005,493),
# so a single window-level value is not enough; see docs/DECISIONS.md
# 2026-12-23.
ProtocolFeeSchedule = tuple[tuple[int, int, int], ...]


def protocol_fee_denominator(
    schedule: ProtocolFeeSchedule, block: int, zero_for_one: bool
) -> int:
    """Denominator in force at `block` for the input-token side (0 = off)."""
    denominator = 0
    for from_block, denom0, denom1 in schedule:
        if block < from_block:
            break
        denominator = denom0 if zero_for_one else denom1
    return denominator


class Fenwick:
    """Prefix sums over a fixed set of tick coordinates."""

    def __init__(self, coords: Iterable[int]):
        self.coords = sorted(set(coords))
        self.n = len(self.coords)
        self.tree = [0] * (self.n + 1)

    def _index(self, tick: int) -> int:
        return bisect_left(self.coords, tick) + 1

    def add(self, tick: int, delta: int) -> None:
        index = self._index(tick)
        while index <= self.n:
            self.tree[index] += delta
            index += index & -index

    def prefix(self, tick: int) -> int:
        """Sum of deltas at coordinates <= tick."""
        index = bisect_right(self.coords, tick)
        total = 0
        while index > 0:
            total += self.tree[index]
            index -= index & -index
        return total


@dataclass
class TickState:
    """Mutable tick liquidity reconstruction."""

    coords: list[int]
    tree: Fenwick
    deltas: dict[int, int] = field(default_factory=dict)

    @classmethod
    def build(
        cls, events: Iterable[dict], seed: Iterable[tuple[int, int]] = ()
    ) -> "TickState":
        coords: list[int] = []
        for row in events:
            if row["event_type"] in ("Mint", "Burn"):
                coords.extend(
                    [int(row["tick_lower"]), int(row["tick_upper"])]
                )
        seed = list(seed)
        coords.extend(tick for tick, _ in seed)
        tree = Fenwick(coords)
        state = cls(tree.coords, tree)
        for tick, delta in seed:
            if delta:
                state._add(tick, delta)
        return state

    def apply(self, row: dict) -> None:
        event_type = row["event_type"]
        if event_type not in ("Mint", "Burn"):
            return
        amount = int(row["amount"])
        lower = int(row["tick_lower"])
        upper = int(row["tick_upper"])
        if event_type == "Mint":
            self._add(lower, amount)
            self._add(upper, -amount)
        else:
            self._add(lower, -amount)
            self._add(upper, amount)

    def _add(self, tick: int, delta: int) -> None:
        self.tree.add(tick, delta)
        self.deltas[tick] = self.deltas.get(tick, 0) + delta

    def active(self, tick: int) -> int:
        return self.tree.prefix(tick)


def tick_to_sqrt(tick: int) -> float:
    """Sqrt price at a tick, **not** scaled by 2^96."""
    return math.sqrt(1.0001**tick)


def _step_down(bounds: list[int], lower: int, upper: int, tick: int) -> int | None:
    """Largest boundary <= tick, considering the position's own edges."""
    best: int | None = None
    index = bisect_right(bounds, tick) - 1
    if index >= 0:
        best = bounds[index]
    for edge in (lower, upper):
        if edge <= tick and (best is None or edge > best):
            best = edge
    return best


def _step_up(bounds: list[int], lower: int, upper: int, tick: int) -> int | None:
    """Smallest boundary > tick, considering the position's own edges."""
    best: int | None = None
    index = bisect_right(bounds, tick)
    if index < len(bounds):
        best = bounds[index]
    for edge in (lower, upper):
        if edge > tick and (best is None or edge < best):
            best = edge
    return best


def _key(row: dict) -> tuple[int, int]:
    return int(row["block_number"]), int(row["log_index"])


def reconstruct_liquidity(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """Replay Mint/Burn and compare active liquidity with each Swap.

    Each swap is enriched with `sqrt_price_before` and `tick_before`, taken from
    the preceding `Initialize`/`Swap`, so fee accrual can walk the price path.
    """
    state = TickState.build(events)
    swaps: list[dict] = []
    mismatches: list[dict] = []
    prev_sqrt: float | None = None
    prev_tick: int | None = None

    for row in events:
        event_type = row["event_type"]
        if event_type == "Initialize":
            prev_sqrt = float(row["sqrt_price_x96"]) / (2**96)
            prev_tick = int(row["tick"])
        elif event_type in ("Mint", "Burn"):
            state.apply(row)
        elif event_type == "Swap":
            tick = int(row["tick"])
            expected = state.active(tick)
            enriched = dict(row)
            enriched["reconstructed_liquidity"] = expected
            enriched["sqrt_price_before"] = prev_sqrt
            enriched["tick_before"] = prev_tick
            swaps.append(enriched)
            if expected != int(row["liquidity"]):
                mismatches.append(
                    {
                        "block_number": int(row["block_number"]),
                        "log_index": int(row["log_index"]),
                        "tick": tick,
                        "event_liquidity": int(row["liquidity"]),
                        "reconstructed": expected,
                    }
                )
            prev_sqrt = float(row["sqrt_price_x96"]) / (2**96)
            prev_tick = tick
    return swaps, mismatches


def walk_swap_fees(
    pre_sqrt: float | None,
    post_sqrt: float,
    tick_before: int | None,
    state: TickState,
    lower: int,
    upper: int,
    liquidity: int,
    gross_in: int,
    zero_for_one: bool,
    decimal_in: int,
    include_position: bool = False,
    boundaries: list[int] | None = None,
    protocol_fee_denominator: int = 0,
) -> float:
    """Fee (human units of the input token) earned by one position in one swap.

    The swap is split at initialized ticks and at the position's own boundaries.
    For each segment the historical market liquidity sets the price path; the
    position's share is `L_pos / (L_market + L_pos)` when `include_position` is
    true (simulated position), or `L_pos / L_market` for a real position whose
    liquidity is already in the tree.

    `boundaries` lets a caller pass an already-sorted tick list (the simulator
    does this on every swap, where rebuilding the sorted set would dominate).
    """
    if (
        liquidity <= 0
        or gross_in <= 0
        or pre_sqrt is None
        or tick_before is None
    ):
        return 0.0
    if zero_for_one and post_sqrt >= pre_sqrt:
        return 0.0
    if not zero_for_one and post_sqrt <= pre_sqrt:
        return 0.0

    if boundaries is None:
        bounds = sorted(set(state.coords) | {lower, upper})
    else:
        bounds = boundaries
    sqrt_p = float(pre_sqrt)
    sqrt_t = float(post_sqrt)
    tick = int(tick_before)
    segments: list[tuple[int, int, float]] = []

    for _ in range(len(bounds) + 4):
        if zero_for_one:
            next_tick = _step_down(bounds, lower, upper, tick)
            if next_tick == tick:
                # The current tick is initialized, so its lower boundary is at
                # or below the current price. Only skip when the price is
                # exactly on the boundary; otherwise step to it with the
                # current liquidity, then cross.
                sqrt_boundary = tick_to_sqrt(tick)
                if abs(sqrt_p - sqrt_boundary) <= 1e-12 * max(sqrt_p, 1e-30):
                    tick -= 1
                    continue
            if next_tick is None:
                sqrt_next, cross = sqrt_t, False
            else:
                sqrt_boundary = tick_to_sqrt(next_tick)
                if sqrt_boundary <= sqrt_t:
                    sqrt_next, cross = sqrt_t, False
                else:
                    sqrt_next, cross = sqrt_boundary, True
            market_l = state.active(tick)
            if market_l <= 0:
                break
            net_in = market_l * (sqrt_p - sqrt_next) / (sqrt_p * sqrt_next)
            segments.append((tick, market_l, net_in))
            sqrt_p = sqrt_next
            if not cross:
                break
            tick = next_tick - 1
        else:
            next_tick = _step_up(bounds, lower, upper, tick)
            if next_tick is None:
                sqrt_next, cross = sqrt_t, False
            else:
                sqrt_boundary = tick_to_sqrt(next_tick)
                if sqrt_boundary >= sqrt_t:
                    sqrt_next, cross = sqrt_t, False
                else:
                    sqrt_next, cross = sqrt_boundary, True
            market_l = state.active(tick)
            if market_l <= 0:
                break
            net_in = market_l * (sqrt_next - sqrt_p)
            segments.append((tick, market_l, net_in))
            sqrt_p = sqrt_next
            if not cross:
                break
            tick = next_tick

    total_net = sum(segment[2] for segment in segments)
    if total_net <= 0:
        return 0.0
    fee_total = float(gross_in) - total_net
    if protocol_fee_denominator:
        # Uniswap v3 protocol fee: 1/denominator of swap fees goes to the
        # protocol, not to LPs (slot0.feeProtocol; 0 = off). Omitting this
        # overstates LP fees by denominator/(denominator-1) — the 4/3 factor
        # found in docs/DECISIONS.md (2026-12-23).
        fee_total *= 1.0 - 1.0 / protocol_fee_denominator
    if fee_total <= 0:
        return 0.0
    if fee_total > gross_in:
        fee_total = float(gross_in)

    fee = 0.0
    for seg_tick, market_l, net_in in segments:
        in_range = lower <= seg_tick < upper
        if not in_range:
            continue
        active = market_l + (liquidity if include_position else 0)
        if active <= 0:
            continue
        share = min(1.0, liquidity / active)
        fee += fee_total * (net_in / total_net) * share
    return fee / (10**decimal_in)


def accrue_position_exact(
    events: list[dict],
    lower: int,
    upper: int,
    liquidity: int,
    after: tuple[int, int],
    upto: tuple[int, int],
    meta: PoolMeta,
    include_position: bool = False,
    seed: Iterable[tuple[int, int]] = (),
    protocol_fee_schedule: ProtocolFeeSchedule = (),
) -> tuple[float, float]:
    """Fees (human units) earned between two event keys, tick-walked.

    `seed` carries the tick liquidity that existed *before* the first event, so a
    replay that starts mid-history (a window slice) still walks each swap with
    the correct market liquidity.
    """
    fee0 = 0.0
    fee1 = 0.0
    if liquidity <= 0:
        return fee0, fee1

    state = TickState.build(events, seed)
    prev_sqrt: float | None = None
    prev_tick: int | None = None

    for row in events:
        key = _key(row)
        if key > upto:
            break
        event_type = row["event_type"]
        if event_type == "Initialize":
            prev_sqrt = float(row["sqrt_price_x96"]) / (2**96)
            prev_tick = int(row["tick"])
        elif event_type in ("Mint", "Burn"):
            state.apply(row)
        elif event_type == "Swap":
            if key <= after or prev_sqrt is None or prev_tick is None:
                prev_sqrt = float(row["sqrt_price_x96"]) / (2**96)
                prev_tick = int(row["tick"])
                continue
            zero_for_one = int(row["amount0"]) > 0
            gross_in = int(row["amount0"]) if zero_for_one else int(row["amount1"])
            fee = walk_swap_fees(
                prev_sqrt,
                float(row["sqrt_price_x96"]) / (2**96),
                prev_tick,
                state,
                lower,
                upper,
                liquidity,
                gross_in,
                zero_for_one,
                meta.decimals0 if zero_for_one else meta.decimals1,
                include_position=include_position,
                protocol_fee_denominator=protocol_fee_denominator(
                    protocol_fee_schedule, int(row["block_number"]), zero_for_one
                ),
            )
            if zero_for_one:
                fee0 += fee
            else:
                fee1 += fee
            prev_sqrt = float(row["sqrt_price_x96"]) / (2**96)
            prev_tick = int(row["tick"])
    return fee0, fee1


def accrue_between(
    swaps: list[dict],
    lower: int,
    upper: int,
    liquidity: int,
    after: tuple[int, int],
    upto: tuple[int, int],
) -> tuple[float, float]:
    """Provisional per-swap, post-swap-tick share. Regression test only.

    This is the method that failed real-position validation (2/5). Do not use
    it for a result; see `accrue_position_exact`.
    """
    fee0 = 0.0
    fee1 = 0.0
    if liquidity <= 0:
        return fee0, fee1
    for swap in swaps:
        key = _key(swap)
        if key <= after:
            continue
        if key > upto:
            break
        active = int(swap["liquidity"])
        if active <= 0:
            continue
        tick = int(swap["tick"])
        if lower <= tick < upper:
            share = liquidity / active
            fee0 += float(swap["fee0"]) * share
            fee1 += float(swap["fee1"]) * share
    return fee0, fee1


def _close(computed: float, claimed: float, tolerance: float = 0.005) -> bool:
    return abs(computed - claimed) <= max(tolerance * abs(claimed), 1e-6)


def _match_ticks(
    pool_events: list[dict], nfpm_events: list[dict]
) -> dict[int, tuple[int, int]]:
    """Map NFPM tokenId -> (tickLower, tickUpper) via the matching pool Mint.

    The NFPM IncreaseLiquidity event and the pool Mint event are emitted in the
    same transaction with the same liquidity and deposited amounts. Two NFTs can
    share the NFPM owner and ticks, so the transaction match is what separates
    them.
    """
    mints_by_tx: dict[str, list[dict]] = {}
    for row in pool_events:
        if row["event_type"] == "Mint":
            mints_by_tx.setdefault(row["tx_hash"], []).append(row)

    used: set[int] = set()
    ticks: dict[int, tuple[int, int]] = {}
    for row in sorted(nfpm_events, key=_key):
        if row["event_type"] != "IncreaseLiquidity":
            continue
        token_id = int(row["token_id"])
        if token_id in ticks:
            continue
        candidates = mints_by_tx.get(row["tx_hash"], [])
        exact = [
            mint
            for mint in candidates
            if id(mint) not in used
            and int(mint["amount"]) == int(row["liquidity"])
            and int(mint["amount0"]) == int(row["amount0"])
            and int(mint["amount1"]) == int(row["amount1"])
        ]
        if not exact:
            exact = [
                mint
                for mint in candidates
                if id(mint) not in used
                and int(mint["amount"]) == int(row["liquidity"])
            ]
        if exact:
            mint = exact[0]
            ticks[token_id] = (int(mint["tick_lower"]), int(mint["tick_upper"]))
            used.add(id(mint))
    return ticks


def validate_tokens(
    pool_events: list[dict],
    nfpm_events: list[dict],
    meta: PoolMeta,
    max_positions: int = 10,
    tolerance: float = 0.005,
    seed: Iterable[tuple[int, int]] = (),
    require_closed: bool = False,
    protocol_fee_schedule: ProtocolFeeSchedule = (),
) -> list[dict]:
    """Validate real positions per NFPM `tokenId`.

    This avoids the `(owner, ticks)` grouping bug: the NFPM owns every NFT, and
    several tokenIds can share the same ticks.

    `max_positions` also caps how many positions are replayed: each replay walks
    the whole event list, so on a month of real data this must not run over every
    tokenId in the pool.
    """
    ticks = _match_ticks(pool_events, nfpm_events)
    groups: dict[int, list[dict]] = {}
    for row in nfpm_events:
        if row["event_type"] in ("IncreaseLiquidity", "DecreaseLiquidity", "Collect"):
            groups.setdefault(int(row["token_id"]), []).append(row)

    results: list[dict] = []
    for token_id, rows in groups.items():
        if len(results) >= max_positions:
            break
        rows.sort(key=_key)
        if rows[0]["event_type"] != "IncreaseLiquidity":
            continue
        if token_id not in ticks:
            continue
        if not any(row["event_type"] == "Collect" for row in rows):
            continue

        # When the replay starts mid-history, only positions opened *and* closed
        # inside the slice can be reconciled: one that predates it carries fees
        # the replay never saw, and its Collect would include them.
        if require_closed:
            remaining = 0
            closed = False
            for row in rows:
                if row["event_type"] == "IncreaseLiquidity":
                    remaining += int(row["liquidity"])
                elif row["event_type"] == "DecreaseLiquidity":
                    remaining -= int(row["liquidity"])
                    closed = closed or remaining == 0
            if remaining != 0 or not closed:
                continue

        lower, upper = ticks[token_id]
        liquidity = 0
        cursor = (-1, -1)
        accrued0 = 0.0
        accrued1 = 0.0
        principal0 = 0.0
        principal1 = 0.0
        claims: list[dict] = []

        for row in rows:
            event_type = row["event_type"]
            here = _key(row)
            if event_type == "IncreaseLiquidity":
                fee0, fee1 = accrue_position_exact(
                    pool_events, lower, upper, liquidity, cursor, here, meta, seed=seed,
                    protocol_fee_schedule=protocol_fee_schedule,
                )
                accrued0 += fee0
                accrued1 += fee1
                liquidity += int(row["liquidity"])
                cursor = here
            elif event_type == "DecreaseLiquidity":
                fee0, fee1 = accrue_position_exact(
                    pool_events, lower, upper, liquidity, cursor, here, meta, seed=seed,
                    protocol_fee_schedule=protocol_fee_schedule,
                )
                accrued0 += fee0
                accrued1 += fee1
                liquidity -= int(row["liquidity"])
                principal0 += int(row["amount0"]) / (10**meta.decimals0)
                principal1 += int(row["amount1"]) / (10**meta.decimals1)
                cursor = here
            elif event_type == "Collect":
                fee0, fee1 = accrue_position_exact(
                    pool_events, lower, upper, liquidity, cursor, here, meta, seed=seed,
                    protocol_fee_schedule=protocol_fee_schedule,
                )
                accrued0 += fee0
                accrued1 += fee1
                claimed0 = int(row["amount0"]) / (10**meta.decimals0) - principal0
                claimed1 = int(row["amount1"]) / (10**meta.decimals1) - principal1
                claims.append(
                    {
                        "block_number": int(row["block_number"]),
                        "computed0": accrued0,
                        "claimed0": claimed0,
                        "computed1": accrued1,
                        "claimed1": claimed1,
                        "ok": _close(accrued0, claimed0, tolerance)
                        and _close(accrued1, claimed1, tolerance),
                    }
                )
                accrued0 = 0.0
                accrued1 = 0.0
                principal0 = 0.0
                principal1 = 0.0
                cursor = here
            if liquidity < 0:
                break

        if not claims:
            continue
        results.append(
            {
                "token_id": token_id,
                "tick_lower": lower,
                "tick_upper": upper,
                "claims": claims,
                "ok": all(claim["ok"] for claim in claims),
            }
        )

    results.sort(key=lambda item: -sum(c["claimed0"] for c in item["claims"]))
    return results[:max_positions]



def validate_positions(
    events: list[dict],
    swaps: list[dict],
    meta: PoolMeta,
    max_positions: int = 10,
    tolerance: float = 0.005,
    protocol_fee_schedule: ProtocolFeeSchedule = (),
) -> list[dict]:
    """Replay real LP positions and compare accrued fees with `Collect`.

    `swaps` is accepted for API compatibility but unused; accrual is tick-walked
    from `events`. Only positions whose lifecycle starts with a `Mint` inside the
    ingested window are eligible.
    """
    del swaps  # exact accrual replays the events instead
    groups: dict[tuple[str, int, int], list[dict]] = {}
    for row in events:
        if row["event_type"] not in ("Mint", "Burn", "Collect"):
            continue
        key = (row["owner"], int(row["tick_lower"]), int(row["tick_upper"]))
        groups.setdefault(key, []).append(row)

    results: list[dict] = []
    for key, rows in groups.items():
        rows.sort(key=_key)
        if rows[0]["event_type"] != "Mint":
            continue
        if not any(row["event_type"] == "Collect" for row in rows):
            continue

        owner, lower, upper = key
        liquidity = 0
        cursor = (-1, -1)
        accrued0 = 0.0
        accrued1 = 0.0
        principal0 = 0.0
        principal1 = 0.0
        claims: list[dict] = []

        for row in rows:
            event_type = row["event_type"]
            here = _key(row)
            if event_type in ("Mint", "Burn"):
                fee0, fee1 = accrue_position_exact(
                    events, lower, upper, liquidity, cursor, here, meta,
                    protocol_fee_schedule=protocol_fee_schedule,
                )
                accrued0 += fee0
                accrued1 += fee1
                amount = int(row["amount"])
                liquidity += amount if event_type == "Mint" else -amount
                if event_type == "Burn":
                    principal0 += int(row["amount0"]) / (10**meta.decimals0)
                    principal1 += int(row["amount1"]) / (10**meta.decimals1)
                cursor = here
            elif event_type == "Collect":
                fee0, fee1 = accrue_position_exact(
                    events, lower, upper, liquidity, cursor, here, meta,
                    protocol_fee_schedule=protocol_fee_schedule,
                )
                accrued0 += fee0
                accrued1 += fee1
                claimed0 = int(row["amount0"]) / (10**meta.decimals0) - principal0
                claimed1 = int(row["amount1"]) / (10**meta.decimals1) - principal1
                claims.append(
                    {
                        "block_number": int(row["block_number"]),
                        "computed0": accrued0,
                        "claimed0": claimed0,
                        "computed1": accrued1,
                        "claimed1": claimed1,
                        "ok": _close(accrued0, claimed0, tolerance)
                        and _close(accrued1, claimed1, tolerance),
                    }
                )
                accrued0 = 0.0
                accrued1 = 0.0
                principal0 = 0.0
                principal1 = 0.0
                cursor = here
            if liquidity < 0:
                break

        if not claims:
            continue
        results.append(
            {
                "owner": owner,
                "tick_lower": lower,
                "tick_upper": upper,
                "claims": claims,
                "ok": all(claim["ok"] for claim in claims),
            }
        )

    results.sort(key=lambda item: -sum(c["claimed0"] for c in item["claims"]))
    return results[:max_positions]
