"""Point-in-time state reconstruction and fee accrual.

Implements docs/DATA_CONTRACT.md §6 and §9. The Fenwick tree over compressed
ticks turns `Mint`/`Burn` deltas into active liquidity at any tick, so the
reconstruction can be checked against each `Swap.liquidity`.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from typing import Iterable

from .pools import PoolMeta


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


def _key(row: dict) -> tuple[int, int]:
    return int(row["block_number"]), int(row["log_index"])


def reconstruct_liquidity(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """Replay Mint/Burn and compare active liquidity with each Swap.

    Returns (swaps_with_reconstructed_liquidity, mismatches). A non-empty
    mismatch list is a stop condition per the data contract; for a window that
    does not start at pool creation, mismatches are expected and the caller
    must record that caveat.
    """
    coords: list[int] = []
    for row in events:
        if row["event_type"] in ("Mint", "Burn"):
            coords.extend([int(row["tick_lower"]), int(row["tick_upper"])])

    tree = Fenwick(coords)
    swaps: list[dict] = []
    mismatches: list[dict] = []

    for row in events:
        event_type = row["event_type"]
        if event_type == "Mint":
            tree.add(int(row["tick_lower"]), int(row["amount"]))
            tree.add(int(row["tick_upper"]), -int(row["amount"]))
        elif event_type == "Burn":
            tree.add(int(row["tick_lower"]), -int(row["amount"]))
            tree.add(int(row["tick_upper"]), int(row["amount"]))
        elif event_type == "Swap":
            tick = int(row["tick"])
            expected = tree.prefix(tick)
            enriched = dict(row)
            enriched["reconstructed_liquidity"] = expected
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
    return swaps, mismatches


def accrue_between(
    swaps: list[dict],
    lower: int,
    upper: int,
    liquidity: int,
    after: tuple[int, int],
    upto: tuple[int, int],
) -> tuple[float, float]:
    """Fees (human units) earned by a position between two event keys."""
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


def validate_positions(
    events: list[dict],
    swaps: list[dict],
    meta: PoolMeta,
    max_positions: int = 10,
    tolerance: float = 0.005,
) -> list[dict]:
    """Replay real LP positions and compare accrued fees with `Collect`.

    Only positions whose lifecycle starts with a `Mint` inside the ingested
    window are eligible; anything minted earlier is skipped because its
    liquidity history is incomplete.
    """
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
                fee0, fee1 = accrue_between(
                    swaps, lower, upper, liquidity, cursor, here
                )
                accrued0 += fee0
                accrued1 += fee1
                amount = int(row["amount"])
                liquidity += amount if event_type == "Mint" else -amount
                if event_type == "Burn":
                    # Burned principal is credited to tokensOwed and is paid out
                    # by the following Collect; it is not a fee.
                    principal0 += int(row["amount0"]) / (10**meta.decimals0)
                    principal1 += int(row["amount1"]) / (10**meta.decimals1)
                cursor = here
            elif event_type == "Collect":
                fee0, fee1 = accrue_between(
                    swaps, lower, upper, liquidity, cursor, here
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
