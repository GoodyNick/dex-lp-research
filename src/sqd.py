"""SQD Portal ingestion for large block ranges.

SQD streams decoded EVM logs over arbitrary ranges in NDJSON. This replaces
thousands of chunked `eth_getLogs` calls when the public RPC endpoints are
rate-limited or filtered. Parts are written per event type and read in order.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from .events import POOL_EVENT_SPECS, EventSpec, decode_log
from .ingest import _code_commit, _sha256, _stringify

DATASET = "base-mainnet"
URL = f"https://portal.sqd.dev/datasets/{DATASET}/stream"
DEFAULT_EVENTS = ("Swap", "Mint", "Burn", "Flash")


def _decode_sqd_log(log: dict, header: dict, spec: EventSpec) -> dict:
    fake = {
        "blockNumber": hex(header["number"]),
        "blockHash": header.get("hash", ""),
        "transactionHash": log.get("transactionHash", ""),
        "logIndex": hex(log.get("logIndex", 0)),
        "topics": log["topics"],
        "data": log["data"],
    }
    if "timestamp" in header:
        fake["blockTimestamp"] = hex(header["timestamp"])
    return decode_log(fake, spec)


def ingest_sqd(
    pool: str,
    from_block: int,
    to_block: int,
    out_root: str | Path = "data",
    event_names: tuple[str, ...] = DEFAULT_EVENTS,
    batch_rows: int = 50_000,
    chunk_blocks: int = 100_000,
    max_retries: int = 6,
) -> dict:
    specs = [spec for spec in POOL_EVENT_SPECS if spec.name in event_names]
    if not specs:
        raise ValueError(f"no matching events in {event_names}")
    topic_map = {spec.topic: spec for spec in specs}
    filters = [{"address": [pool], "topic0": [spec.topic]} for spec in specs]

    out_dir = Path(out_root) / "raw" / "base" / pool / "sqd"
    out_dir.mkdir(parents=True, exist_ok=True)

    buffers: dict[str, list[dict]] = {spec.name: [] for spec in specs}
    part_index: dict[str, int] = {
        spec.name: len(list(out_dir.glob(f"{spec.name.lower()}_*.parquet")))
        for spec in specs
    }

    def flush(name: str) -> None:
        rows = buffers[name]
        if not rows:
            return
        frame = pd.DataFrame(_stringify(rows))
        part = out_dir / f"{name.lower()}_{part_index[name]:05d}.parquet"
        frame.to_parquet(part, index=False)
        part_index[name] += 1
        buffers[name] = []

    progress_path = out_dir / "progress.json"
    current = from_block
    last_block = from_block - 1
    if progress_path.exists():
        progress = json.loads(progress_path.read_text())
        if (
            progress.get("from_block") == from_block
            and progress.get("to_block") == to_block
        ):
            last_block = int(progress["last_block"])
            current = last_block + 1

    while current <= to_block:
        chunk_end = min(to_block, current + chunk_blocks - 1)
        body = {
            "type": "evm",
            "fromBlock": current,
            "toBlock": chunk_end,
            "fields": {
                "block": {"number": True, "timestamp": True, "hash": True},
                "log": {
                    "address": True,
                    "topics": True,
                    "data": True,
                    "transactionHash": True,
                    "logIndex": True,
                },
            },
            "logs": filters,
        }
        for attempt in range(max_retries):
            try:
                with requests.post(URL, json=body, stream=True, timeout=300) as response:
                    if response.status_code == 204:
                        current = to_block + 1
                        break
                    response.raise_for_status()
                    for line in response.iter_lines(decode_unicode=True):
                        if not line:
                            continue
                        block = json.loads(line)
                        header = block["header"]
                        last_block = int(header["number"])
                        for log in block.get("logs", []):
                            spec = topic_map.get(log["topics"][0])
                            if spec is None:
                                continue
                            row = _decode_sqd_log(log, header, spec)
                            buffers[spec.name].append(row)
                            if len(buffers[spec.name]) >= batch_rows:
                                flush(spec.name)
                break
            except Exception:
                if attempt == max_retries - 1:
                    raise
                time.sleep(min(30.0, 2**attempt))
        for spec in specs:
            flush(spec.name)
        progress_path.write_text(
            json.dumps(
                {
                    "from_block": from_block,
                    "to_block": to_block,
                    "last_block": last_block,
                }
            )
            + "\n"
        )
        if current > to_block:
            break
        if last_block < current:
            break
        current = last_block + 1

    for spec in specs:
        flush(spec.name)

    from pyarrow.parquet import ParquetFile

    parts = sorted(out_dir.glob("*.parquet"))
    counts = {
        spec.name: sum(
            ParquetFile(path).metadata.num_rows
            for path in out_dir.glob(f"{spec.name.lower()}_*.parquet")
        )
        for spec in specs
    }
    meta = {
        "chain": "base",
        "pool": pool,
        "source": "sqd",
        "dataset": DATASET,
        "from_block": from_block,
        "to_block": to_block,
        "last_block_seen": last_block,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "code_commit": _code_commit(),
        "event_counts": counts,
        "parts": {str(p.relative_to(out_dir)): _sha256(p) for p in parts},
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def iter_sqd_parts(
    pool: str, event: str, out_root: str | Path = "data"
) -> list[Path]:
    out_dir = Path(out_root) / "raw" / "base" / pool / "sqd"
    return sorted(out_dir.glob(f"{event.lower()}_*.parquet"))
