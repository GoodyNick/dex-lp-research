"""In-window validation: does the fee model reproduce real `Collect` amounts?

The 2023 from-deployment snapshot validated the method. This validates it on the
period the E00 result is actually reported for, so the claim is "validated on
this data", not "validated elsewhere with the same code".

It reads the same 100k-block parts the simulator uses, plus the NFPM's events for
the same range.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .ingest import _to_int
from .pools import PoolMeta
from .state import ProtocolFeeSchedule, validate_tokens


def _part_range(path: Path) -> tuple[int, int]:
    _, start, end = path.stem.split("_")
    return int(start), int(end)


def resolve_parts_root(root: Path, chain: str, pool: str) -> Path:
    """Accept either the `.../rpc` directory or the ingestion root above it."""
    if list(root.glob("part_*.parquet")):
        return root
    nested = root / "raw" / chain / pool / "rpc"
    if list(nested.glob("part_*.parquet")):
        return nested
    raise SystemExit(f"no parts under {root} or {nested}")


def load_pool_events(
    swap_root: Path, state_root: Path, from_block: int, to_block: int
) -> list[dict]:
    """Merged, ordered pool events for the slice, as plain dicts."""
    state_parts = {_part_range(p): p for p in sorted(state_root.glob("part_*.parquet"))}
    rows: list[dict] = []
    for swap_path in sorted(swap_root.glob("part_*.parquet")):
        low, high = _part_range(swap_path)
        if high < from_block or low > to_block:
            continue
        state_path = state_parts.get((low, high))
        if state_path is None:
            continue
        swaps = pd.read_parquet(swap_path)
        state = pd.read_parquet(state_path)
        merged = pd.concat([swaps, state], ignore_index=True)
        merged = merged[
            (merged.block_number >= from_block) & (merged.block_number <= to_block)
        ]
        merged = merged.sort_values(["block_number", "log_index"], kind="stable")
        for row in merged.to_dict(orient="records"):
            for field in ("sqrt_price_x96", "liquidity", "amount", "amount0", "amount1"):
                if field in row and not pd.isna(row[field]):
                    row[field] = _to_int(row[field])
            for field in ("block_number", "log_index", "tick", "tick_lower", "tick_upper"):
                if field in row and not pd.isna(row[field]):
                    row[field] = int(row[field])
            rows.append(row)
    return rows


def load_nfpm_events(root: Path, from_block: int, to_block: int) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(root.glob("part_*.parquet")):
        low, high = _part_range(path)
        if high < from_block or low > to_block:
            continue
        frame = pd.read_parquet(path)
        frame = frame[
            (frame.block_number >= from_block) & (frame.block_number <= to_block)
        ]
        for row in frame.to_dict(orient="records"):
            for field in ("liquidity", "amount0", "amount1", "token_id"):
                if field in row and not pd.isna(row[field]):
                    row[field] = _to_int(row[field])
            for field in ("block_number", "log_index", "tick_lower", "tick_upper"):
                if field in row and not pd.isna(row[field]):
                    row[field] = int(row[field])
            rows.append(row)
    return rows


def snapshot_seed(snapshot) -> list[tuple[int, int]]:
    """Initial tick deltas from an archive snapshot, as `(tick, liquidityNet)`."""
    return [
        (info.tick, info.liquidity_net)
        for info in snapshot.ticks
        if info.initialized and info.liquidity_net
    ]


def validate_window(
    pool_events: list[dict],
    nfpm_events: list[dict],
    meta: PoolMeta,
    max_positions: int = 20,
    tolerance: float = 0.005,
    seed: list[tuple[int, int]] | None = None,
    protocol_fee_schedule: ProtocolFeeSchedule = (),
) -> list[dict]:
    return validate_tokens(
        pool_events,
        nfpm_events,
        meta,
        max_positions=max_positions,
        tolerance=tolerance,
        seed=seed or (),
        require_closed=bool(seed),
        protocol_fee_schedule=protocol_fee_schedule,
    )
