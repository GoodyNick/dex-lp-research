"""NonfungiblePositionManager event ingestion for per-tokenId validation.

The pool emits `Collect(owner, tickLower, tickUpper, ...)`, which cannot
distinguish two NFTs owned by the NFPM with the same ticks. The NFPM's own
events carry `tokenId`, so validation must use these.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .events import NFPM_EVENT_SPECS, decode_log
from .ingest import (
    BIG_FIELDS,
    DEFAULT_CHUNK,
    _code_commit,
    _sha256,
    _stringify,
    load_events,
)
from .rpc import Rpc

# Verified on Base; the Arbitrum deployment uses the canonical NFPM address.
NFPM = {
    "base": "0x03a520b32c04bf3beef7beb72e919cf822ed34f1",
    "arbitrum": "0xC36442b4a4522E871399CD717aBDD847Ab11FE88",
}


def ingest_nfpm(
    rpc: Rpc,
    chain: str,
    address: str,
    from_block: int,
    to_block: int,
    out_root: str | Path = "data",
    chunk: int = DEFAULT_CHUNK,
) -> dict:
    rows: list[dict] = []
    raw_by_event: dict[str, list[dict]] = {}
    for spec in NFPM_EVENT_SPECS:
        logs: list[dict] = []
        for start in range(from_block, to_block + 1, chunk):
            end = min(start + chunk - 1, to_block)
            logs.extend(rpc.get_logs(address, [spec.topic], start, end))
        decoded = [decode_log(log, spec) for log in logs]
        raw_by_event[spec.name] = decoded
        rows.extend(decoded)

    if rows:
        missing = {
            row["block_number"] for row in rows if "block_timestamp" not in row
        }
        timestamps = rpc.get_block_timestamps(missing) if missing else {}
        for row in rows:
            if "block_timestamp" not in row:
                row["block_timestamp"] = timestamps[row["block_number"]]
        rows.sort(key=lambda r: (r["block_number"], r["log_index"]))

    root = Path(out_root)
    raw_dir = root / "raw" / chain / "nfpm"
    norm_dir = root / "norm" / chain / "nfpm"
    raw_dir.mkdir(parents=True, exist_ok=True)
    norm_dir.mkdir(parents=True, exist_ok=True)

    files: dict[str, str] = {}
    for name, event_rows in raw_by_event.items():
        path = raw_dir / f"{name.lower()}.parquet"
        pd.DataFrame(_stringify(event_rows)).to_parquet(path, index=False)
        files[f"raw/{name.lower()}.parquet"] = str(path)

    events_path = norm_dir / "events.parquet"
    pd.DataFrame(_stringify(rows)).to_parquet(events_path, index=False)
    files["norm/events.parquet"] = str(events_path)

    meta_path = norm_dir / "meta.json"
    meta_doc = {
        "chain": chain,
        "nfpm": address,
        "from_block": from_block,
        "to_block": to_block,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "code_commit": _code_commit(),
        "event_counts": {name: len(event_rows) for name, event_rows in raw_by_event.items()},
        "files": {rel: _sha256(Path(abs_path)) for rel, abs_path in files.items()},
    }
    meta_path.write_text(json.dumps(meta_doc, indent=2) + "\n")
    return meta_doc


def load_nfpm(path: str | Path) -> list[dict]:
    return load_events(path)
