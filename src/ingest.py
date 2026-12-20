"""Fetch, decode, and cache Uniswap v3 events to Parquet.

Implements docs/DATA_CONTRACT.md §3–§7: chunked `eth_getLogs`, block-timestamp
alignment, decimal-string big integers, per-snapshot manifest.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd

from .events import POOL_EVENT_SPECS, EventSpec, decode_log
from .pools import PoolMeta, get_pool_meta, price_from_sqrt
from .rpc import Rpc

DEFAULT_CHUNK = 1_000
BIG_FIELDS = {
    "sqrt_price_x96",
    "liquidity",
    "amount",
    "amount0",
    "amount1",
    "paid0",
    "paid1",
    "token_id",
}


def _code_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "uncommitted"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_logs_chunked(
    rpc: Rpc,
    address: str,
    spec: EventSpec,
    from_block: int,
    to_block: int,
    chunk: int = DEFAULT_CHUNK,
) -> list[dict]:
    logs: list[dict] = []
    for start in range(from_block, to_block + 1, chunk):
        end = min(start + chunk - 1, to_block)
        logs.extend(rpc.get_logs(address, [spec.topic], start, end))
    return logs


def _stringify(rows: Iterable[dict]) -> list[dict]:
    out: list[dict] = []
    for row in rows:
        item = dict(row)
        for field in BIG_FIELDS:
            if field in item and item[field] is not None:
                item[field] = str(item[field])
        out.append(item)
    return out


def _to_int(value) -> int:
    if isinstance(value, str):
        return int(value)
    if pd.isna(value):
        return 0
    return int(value)


def build_swaps(rows: list[dict], meta: PoolMeta) -> pd.DataFrame:
    """Normalized swap table with human price and input-side fees."""
    swaps = [dict(row) for row in rows if row["event_type"] == "Swap"]
    for row in swaps:
        row["price"] = price_from_sqrt(
            _to_int(row["sqrt_price_x96"]), meta.decimals0, meta.decimals1
        )
        amount0 = _to_int(row["amount0"])
        amount1 = _to_int(row["amount1"])
        raw_fee0 = amount0 * meta.fee / 1e6 if amount0 > 0 else 0.0
        raw_fee1 = amount1 * meta.fee / 1e6 if amount1 > 0 else 0.0
        row["fee0"] = raw_fee0 / (10**meta.decimals0)
        row["fee1"] = raw_fee1 / (10**meta.decimals1)
    frame = pd.DataFrame(_stringify(swaps))
    if not frame.empty:
        frame = frame.sort_values(["block_number", "log_index"]).reset_index(drop=True)
    return frame


def ingest_pool(
    rpc: Rpc,
    chain: str,
    pool: str,
    from_block: int,
    to_block: int,
    out_root: str | Path = "data",
    chunk: int = DEFAULT_CHUNK,
) -> dict:
    meta = get_pool_meta(rpc, chain, pool)
    to_block_header = rpc.get_block(to_block)

    raw_by_event: dict[str, list[dict]] = {}
    all_rows: list[dict] = []
    for spec in POOL_EVENT_SPECS:
        logs = fetch_logs_chunked(rpc, pool, spec, from_block, to_block, chunk)
        rows = [decode_log(log, spec) for log in logs]
        raw_by_event[spec.name] = rows
        all_rows.extend(rows)

    if all_rows:
        missing = {
            row["block_number"]
            for row in all_rows
            if "block_timestamp" not in row
        }
        timestamps = rpc.get_block_timestamps(missing) if missing else {}
        for row in all_rows:
            if "block_timestamp" not in row:
                row["block_timestamp"] = timestamps[row["block_number"]]
        all_rows.sort(key=lambda r: (r["block_number"], r["log_index"]))

    # Deduplicate on the contract's key.
    seen: set[tuple] = set()
    deduped: list[dict] = []
    for row in all_rows:
        key = (row["tx_hash"], row["log_index"], row["event_type"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    all_rows = deduped

    root = Path(out_root)
    raw_dir = root / "raw" / chain / pool
    norm_dir = root / "norm" / chain / pool
    raw_dir.mkdir(parents=True, exist_ok=True)
    norm_dir.mkdir(parents=True, exist_ok=True)

    files: dict[str, str] = {}
    for name, rows in raw_by_event.items():
        path = raw_dir / f"{name.lower()}.parquet"
        pd.DataFrame(_stringify(rows)).to_parquet(path, index=False)
        files[f"raw/{name.lower()}.parquet"] = str(path)

    events_path = norm_dir / "events.parquet"
    pd.DataFrame(_stringify(all_rows)).to_parquet(events_path, index=False)
    files["norm/events.parquet"] = str(events_path)

    swaps_path = norm_dir / "swaps.parquet"
    build_swaps(all_rows, meta).to_parquet(swaps_path, index=False)
    files["norm/swaps.parquet"] = str(swaps_path)

    meta_path = norm_dir / "meta.json"
    meta_doc = {
        "chain": chain,
        "pool": pool,
        "token0": meta.token0,
        "token1": meta.token1,
        "decimals0": meta.decimals0,
        "decimals1": meta.decimals1,
        "fee": meta.fee,
        "tick_spacing": meta.tick_spacing,
        "from_block": from_block,
        "to_block": to_block,
        "to_block_hash": to_block_header["hash"],
        "rpc": rpc.url,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "code_commit": _code_commit(),
        "event_counts": {name: len(rows) for name, rows in raw_by_event.items()},
    }
    meta_path.write_text(json.dumps(meta_doc, indent=2) + "\n")

    snapshot = {
        **meta_doc,
        "files": {rel: _sha256(Path(abs_path)) for rel, abs_path in files.items()},
    }
    manifest_path = root / "manifest.json"
    manifest = {"snapshots": []}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
    snapshots = [
        item
        for item in manifest.get("snapshots", [])
        if not (
            item.get("chain") == chain
            and item.get("pool") == pool
            and item.get("from_block") == from_block
            and item.get("to_block") == to_block
        )
    ]
    snapshots.append(snapshot)
    manifest_path.write_text(
        json.dumps({"snapshots": snapshots}, indent=2) + "\n"
    )
    return snapshot


def load_events(path: str | Path) -> list[dict]:
    frame = pd.read_parquet(path)
    rows = frame.to_dict(orient="records")
    for row in rows:
        for field in BIG_FIELDS:
            if field in row and not pd.isna(row[field]):
                row[field] = _to_int(row[field])
        for field in ("block_number", "log_index", "tick", "tick_lower", "tick_upper"):
            if field in row and not pd.isna(row[field]):
                row[field] = int(row[field])
    return rows


def load_swaps(path: str | Path) -> list[dict]:
    frame = pd.read_parquet(path)
    rows = frame.to_dict(orient="records")
    for row in rows:
        for field in ("sqrt_price_x96", "liquidity", "amount0", "amount1"):
            if field in row and not pd.isna(row[field]):
                row[field] = _to_int(row[field])
        for field in ("block_number", "log_index", "tick"):
            if field in row and not pd.isna(row[field]):
                row[field] = int(row[field])
    return rows
