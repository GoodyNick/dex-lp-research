"""Parallel, resumable RPC ingestion for a large block range.

One `eth_getLogs` request per 1000-block chunk with all pool event topics
(`topics: [[t0, t1, ...]]`). Chunks are fetched concurrently, written in
100-chunk groups, and resumed from `progress.json`.
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from .events import POOL_EVENT_SPECS, decode_log
from .ingest import _code_commit, _sha256, _stringify

DEFAULT_EVENTS = ("Swap", "Mint", "Burn", "Flash", "Collect", "Initialize")
_local = threading.local()


def _session() -> requests.Session:
    session = getattr(_local, "session", None)
    if session is None:
        session = requests.Session()
        session.headers.update(
            {
                "Content-Type": "application/json",
                "User-Agent": "dex-lp-research/0.1",
            }
        )
        _local.session = session
    return session


def _write_json(path: Path, payload: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload) + "\n")
    tmp.replace(path)


def _fetch_chunk(
    url: str,
    pool: str,
    topics: list[str],
    start: int,
    end: int,
    max_retries: int = 6,
) -> list[dict]:
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "eth_getLogs",
        "params": [
            {
                "address": pool,
                "topics": [topics],
                "fromBlock": hex(start),
                "toBlock": hex(end),
            }
        ],
    }
    last: Exception | None = None
    for attempt in range(max_retries):
        try:
            response = _session().post(url, json=body, timeout=90)
            if response.status_code == 429:
                last = RuntimeError("HTTP 429 rate limit")
                time.sleep(int(response.headers.get("Retry-After", 5)))
                continue
            if response.status_code == 200:
                payload = response.json()
                if "result" in payload:
                    return payload["result"] or []
                last = RuntimeError(str(payload.get("error"))[:200])
            else:
                last = RuntimeError(f"HTTP {response.status_code}")
        except Exception as exc:
            last = exc
        time.sleep(min(30.0, 2**attempt))
    raise RuntimeError(f"chunk {start}-{end} failed: {last}")


def ingest_pool_parallel(
    url: str,
    pool: str,
    from_block: int,
    to_block: int,
    out_root: str | Path = "data",
    chunk: int = 1_000,
    workers: int = 16,
    group: int = 100,
    group_retries: int = 3,
    event_names: tuple[str, ...] = DEFAULT_EVENTS,
    specs_override: list | None = None,
) -> dict:
    specs = (
        specs_override
        if specs_override is not None
        else [spec for spec in POOL_EVENT_SPECS if spec.name in event_names]
    )
    topic_map = {spec.topic: spec for spec in specs}
    topics = list(topic_map)
    out_dir = Path(out_root) / "raw" / "base" / pool / "rpc"
    out_dir.mkdir(parents=True, exist_ok=True)

    progress_path = out_dir / "progress.json"
    last_done = from_block - 1
    if progress_path.exists():
        progress = json.loads(progress_path.read_text())
        if (
            progress.get("from_block") == from_block
            and progress.get("to_block") == to_block
        ):
            last_done = int(progress["last_block"])

    starts = list(range(last_done + 1, to_block + 1, chunk))
    counts: dict[str, int] = {spec.name: 0 for spec in specs}

    for offset in range(0, len(starts), group):
        batch = starts[offset : offset + group]
        end_block = min(batch[-1] + chunk - 1, to_block)
        group_counts: dict[str, int] = {name: 0 for name in counts}

        for attempt in range(group_retries):
            buffer: list[dict] = []
            group_counts = {name: 0 for name in counts}
            try:
                with ThreadPoolExecutor(max_workers=workers) as pool_exec:
                    futures = [
                        pool_exec.submit(
                            _fetch_chunk,
                            url,
                            pool,
                            topics,
                            start,
                            min(start + chunk - 1, to_block),
                        )
                        for start in batch
                    ]
                    for start, future in zip(batch, futures):
                        logs = future.result()
                        for log in logs:
                            spec = topic_map.get(log["topics"][0])
                            if spec is None:
                                continue
                            buffer.append(decode_log(log, spec))
                            group_counts[spec.name] += 1
                break
            except Exception:
                if attempt == group_retries - 1:
                    raise
                time.sleep(15.0 * (attempt + 1))

        if buffer:
            frame = pd.DataFrame(_stringify(buffer))
            part = out_dir / f"part_{batch[0]}_{end_block}.parquet"
            tmp = part.with_name(part.name + ".tmp")
            frame.to_parquet(tmp, index=False)
            tmp.replace(part)

        for name, value in group_counts.items():
            counts[name] += value
        last_done = end_block

        _write_json(
            progress_path,
            {
                "from_block": from_block,
                "to_block": to_block,
                "last_block": last_done,
            },
        )

    parts = sorted(out_dir.glob("part_*.parquet"))
    meta = {
        "chain": "base",
        "pool": pool,
        "source": "rpc-parallel",
        "rpc": url,
        "from_block": from_block,
        "to_block": to_block,
        "last_block_seen": last_done,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "code_commit": _code_commit(),
        "event_counts": counts,
        "parts": {str(p.relative_to(out_dir)): _sha256(p) for p in parts},
    }
    _write_json(out_dir / "meta.json", meta)
    return meta
