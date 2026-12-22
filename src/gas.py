"""Measured Base L2 gas costs per LP action.

The plan requires *measured* gas, not an assumption: `docs/FEASIBILITY.md` §4.
This samples real transactions from the study window, reads their receipts, and
reports the median `gasUsed` per action plus the median effective gas price in
gwei. The USD cost is applied later as `gasUsed * gasPrice * ethPrice(block)`.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

import pandas as pd

from .rpc import Rpc

ACTION_FOR_EVENT = {
    "IncreaseLiquidity": "mint",
    "DecreaseLiquidity": "burn",
    "Collect": "collect",
    "Swap": "swap",
}


def sample_tx_hashes(
    parts: list[Path], per_action: int = 120, stride: int | None = None
) -> dict[str, list[str]]:
    """Spread the sample across the window instead of taking one contiguous run."""
    if not parts:
        return {}
    step = stride or max(1, len(parts) // 20)
    picked = parts[::step]
    buckets: dict[str, list[str]] = {}
    for part in picked:
        frame = pd.read_parquet(part, columns=["event_type", "tx_hash"])
        for event, action in ACTION_FOR_EVENT.items():
            rows = frame[frame.event_type == event]["tx_hash"]
            if rows.empty:
                continue
            bucket = buckets.setdefault(action, [])
            if len(bucket) >= per_action:
                continue
            take = rows.drop_duplicates().head(per_action - len(bucket))
            bucket.extend(take.tolist())
    return {k: v[:per_action] for k, v in buckets.items()}


def measure_gas(
    rpc: Rpc, samples: dict[str, list[str]], batch: int = 100
) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for action, hashes in samples.items():
        units: list[int] = []
        prices: list[int] = []
        for start in range(0, len(hashes), batch):
            chunk = hashes[start : start + batch]
            calls = [("eth_getTransactionReceipt", [tx]) for tx in chunk]
            for receipt in rpc.call_batch(calls):
                if not receipt:
                    continue
                used = int(receipt["gasUsed"], 16)
                price = receipt.get("effectiveGasPrice")
                units.append(used)
                if price:
                    prices.append(int(price, 16))
        if not units:
            continue
        out[action] = {
            "samples": len(units),
            "gas_used_median": int(statistics.median(units)),
            "gas_used_p90": int(sorted(units)[int(0.9 * (len(units) - 1))]),
            "gas_price_gwei_median": statistics.median(prices) / 1e9 if prices else None,
        }
    return out


def save_gas(payload: dict, root: str = "data", chain: str = "base") -> Path:
    path = Path(root) / "gas" / f"{chain}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return path


def load_gas(root: str = "data", chain: str = "base") -> dict:
    return json.loads((Path(root) / "gas" / f"{chain}.json").read_text())
