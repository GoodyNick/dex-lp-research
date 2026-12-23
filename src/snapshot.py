"""Window-start pool state captured from archive `eth_call`.

Implements the point-in-time requirement of docs/DATA_CONTRACT.md §6: a position
opened at the window start must see the pool as it was at that block, not a state
rebuilt from events that begin at the same block. `Initialize` is outside the
study window, so the starting tick distribution cannot come from logs at all.

The snapshot is self-checking: `slot0.liquidity` must equal the prefix sum of
`liquidityNet` over all initialized ticks at or below the current tick.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd

from .rpc import Rpc

SELECTOR_SLOT0 = "0x3850c7bd"
SELECTOR_LIQUIDITY = "0x1a686502"
SELECTOR_TICK_BITMAP = "0x5339c296"
SELECTOR_TICKS = "0xf30dba93"

MIN_TICK = -887272
MAX_TICK = 887272
BATCH = 100


@dataclass(frozen=True)
class TickInfo:
    tick: int
    liquidity_gross: int
    liquidity_net: int
    fee_growth_outside0: int
    fee_growth_outside1: int
    initialized: bool


@dataclass
class Snapshot:
    chain: str
    pool: str
    block: int
    tick_spacing: int
    sqrt_price_x96: int
    tick: int
    liquidity: int
    words: dict[int, int]
    ticks: list[TickInfo]
    fee_protocol0: int = 0
    fee_protocol1: int = 0

    def active_from_ticks(self) -> int:
        """Liquidity implied by the tick deltas at `self.tick`."""
        total = 0
        for info in self.ticks:
            if info.tick <= self.tick:
                total += info.liquidity_net
        return total


def _word(value: str, index: int = 0) -> str:
    start = 2 + 64 * index
    word = value[start : start + 64]
    if len(word) != 64:
        raise ValueError(f"short ABI word {index} in {value[:80]}")
    return word


def _uint(value: str, index: int = 0) -> int:
    return int(_word(value, index), 16)


def _int(value: str, index: int = 0) -> int:
    raw = _uint(value, index)
    return raw - 2**256 if raw >= 2**255 else raw


def _encode_signed(value: int) -> str:
    return format(value % (2**256), "064x")


def _call_at(to: str, data: str, block: int) -> tuple[str, list]:
    return ("eth_call", [{"to": to, "data": data}, hex(block)])


def word_range(tick_spacing: int) -> range:
    """tickBitmap words covering the whole valid tick range."""
    low = (MIN_TICK // tick_spacing) >> 8
    high = (MAX_TICK // tick_spacing) >> 8
    return range(low, high + 1)


def fetch_slot0(rpc: Rpc, pool: str, block: int) -> tuple[int, int]:
    result = rpc.call("eth_call", _call_at(pool, SELECTOR_SLOT0, block)[1])
    return _uint(result, 0), _int(result, 1)


def fetch_fee_protocol(rpc: Rpc, pool: str, block: int) -> tuple[int, int]:
    """(feeProtocol0, feeProtocol1) denominators from slot0 word 5.

    0 = protocol fee off; otherwise the protocol takes 1/denominator of swap
    fees on that side. Must be recorded at window start AND end: it can switch
    mid-window (E00 pool: 0x00 -> 0x44 at block 43,005,493).
    """
    result = rpc.call("eth_call", _call_at(pool, SELECTOR_SLOT0, block)[1])
    packed = _uint(result, 5)
    return packed & 0x0F, packed >> 4


def detect_protocol_fee_schedule(
    rpc: Rpc, pool: str, from_block: int, to_block: int
) -> tuple[tuple[int, int, int], ...]:
    """Protocol-fee schedule over a window, from archive `slot0` reads.

    Reads `feeProtocol` at both ends; if they differ, binary-searches each
    switch block (recursively, so multiple switches are found). A switch that
    toggles on and back off to the same value inside the window would be
    missed by endpoint comparison — check `SetFeeProtocol` logs if that is a
    concern for a given pool. Requires an archive RPC.
    """
    start = fetch_fee_protocol(rpc, pool, from_block)
    end = fetch_fee_protocol(rpc, pool, to_block)
    schedule: list[tuple[int, int, int]] = [(from_block, start[0], start[1])]

    def search(lo: int, lo_value: tuple[int, int], hi: int, hi_value: tuple[int, int]):
        # Invariant: feeProtocol(lo) == lo_value, feeProtocol(hi) == hi_value,
        # lo_value != hi_value. Find the first block carrying a new value.
        while hi - lo > 1:
            mid = (lo + hi) // 2
            value = fetch_fee_protocol(rpc, pool, mid)
            if value == lo_value:
                lo = mid
            else:
                hi, hi_value = mid, value
        schedule.append((hi, hi_value[0], hi_value[1]))
        if hi_value != end:
            search(hi, hi_value, to_block, end)

    if start != end:
        search(from_block, start, to_block, end)
    return tuple(schedule)


def fetch_liquidity(rpc: Rpc, pool: str, block: int) -> int:
    return _uint(rpc.call("eth_call", _call_at(pool, SELECTOR_LIQUIDITY, block)[1]))


def scan_bitmap(
    rpc: Rpc, pool: str, block: int, words: Iterable[int], batch: int = BATCH
) -> dict[int, int]:
    """Read every tickBitmap word; words are returned as unsigned 256-bit ints."""
    items = list(words)
    out: dict[int, int] = {}
    for start in range(0, len(items), batch):
        chunk = items[start : start + batch]
        calls = [
            _call_at(pool, SELECTOR_TICK_BITMAP + _encode_signed(word), block)
            for word in chunk
        ]
        for word, result in zip(chunk, rpc.call_batch(calls)):
            out[word] = _uint(result) if result and result != "0x" else 0
    return out


def ticks_from_words(words: dict[int, int], tick_spacing: int) -> list[int]:
    ticks: list[int] = []
    for word, bits in words.items():
        if not bits:
            continue
        for bit in range(256):
            if (bits >> bit) & 1:
                ticks.append(((word << 8) + bit) * tick_spacing)
    return sorted(ticks)


def fetch_ticks(
    rpc: Rpc, pool: str, block: int, ticks: Iterable[int], batch: int = BATCH
) -> list[TickInfo]:
    items = list(ticks)
    out: list[TickInfo] = []
    for start in range(0, len(items), batch):
        chunk = items[start : start + batch]
        calls = [
            _call_at(pool, SELECTOR_TICKS + _encode_signed(tick), block)
            for tick in chunk
        ]
        for tick, result in zip(chunk, rpc.call_batch(calls)):
            if not result or result == "0x":
                continue
            out.append(
                TickInfo(
                    tick=tick,
                    liquidity_gross=_uint(result, 0),
                    liquidity_net=_int(result, 1),
                    fee_growth_outside0=_uint(result, 2),
                    fee_growth_outside1=_uint(result, 3),
                    initialized=_uint(result, 7) != 0,
                )
            )
    return out


def capture_snapshot(
    rpc: Rpc,
    chain: str,
    pool: str,
    block: int,
    tick_spacing: int,
    batch: int = BATCH,
) -> Snapshot:
    sqrt_price_x96, tick = fetch_slot0(rpc, pool, block)
    fee_protocol0, fee_protocol1 = fetch_fee_protocol(rpc, pool, block)
    liquidity = fetch_liquidity(rpc, pool, block)
    words = scan_bitmap(rpc, pool, block, word_range(tick_spacing), batch=batch)
    ticks = fetch_ticks(
        rpc, pool, block, ticks_from_words(words, tick_spacing), batch=batch
    )
    return Snapshot(
        chain=chain,
        pool=pool,
        block=block,
        tick_spacing=tick_spacing,
        sqrt_price_x96=sqrt_price_x96,
        tick=tick,
        liquidity=liquidity,
        words=words,
        ticks=ticks,
        fee_protocol0=fee_protocol0,
        fee_protocol1=fee_protocol1,
    )


def snapshot_paths(root: str, chain: str, pool: str, block: int) -> tuple[Path, Path]:
    folder = Path(root) / "snapshot" / chain / pool
    return folder / f"block_{block}.json", folder / f"ticks_{block}.parquet"


def save_snapshot(snapshot: Snapshot, root: str = "data") -> tuple[Path, Path]:
    meta_path, ticks_path = snapshot_paths(
        root, snapshot.chain, snapshot.pool, snapshot.block
    )
    meta_path.parent.mkdir(parents=True, exist_ok=True)

    frame = pd.DataFrame(
        [
            {
                "tick": info.tick,
                "liquidity_gross": str(info.liquidity_gross),
                "liquidity_net": str(info.liquidity_net),
                "fee_growth_outside0": str(info.fee_growth_outside0),
                "fee_growth_outside1": str(info.fee_growth_outside1),
                "initialized": info.initialized,
            }
            for info in snapshot.ticks
        ]
    )
    ticks_path.unlink(missing_ok=True)
    frame.to_parquet(ticks_path, index=False)

    payload = {
        "chain": snapshot.chain,
        "pool": snapshot.pool,
        "block": snapshot.block,
        "tick_spacing": snapshot.tick_spacing,
        "sqrt_price_x96": str(snapshot.sqrt_price_x96),
        "tick": snapshot.tick,
        "liquidity": str(snapshot.liquidity),
        "fee_protocol0": snapshot.fee_protocol0,
        "fee_protocol1": snapshot.fee_protocol1,
        "initialized_ticks": len(snapshot.ticks),
        "nonzero_bitmap_words": sum(1 for value in snapshot.words.values() if value),
        "liquidity_from_ticks": str(snapshot.active_from_ticks()),
        "liquidity_matches": snapshot.active_from_ticks() == snapshot.liquidity,
        "ticks_file": ticks_path.name,
    }
    meta_path.write_text(json.dumps(payload, indent=2) + "\n")
    return meta_path, ticks_path


def load_snapshot(root: str, chain: str, pool: str, block: int) -> Snapshot:
    meta_path, ticks_path = snapshot_paths(root, chain, pool, block)
    doc = json.loads(meta_path.read_text())
    frame = pd.read_parquet(ticks_path)
    ticks = [
        TickInfo(
            tick=int(row.tick),
            liquidity_gross=int(row.liquidity_gross),
            liquidity_net=int(row.liquidity_net),
            fee_growth_outside0=int(row.fee_growth_outside0),
            fee_growth_outside1=int(row.fee_growth_outside1),
            initialized=bool(row.initialized),
        )
        for row in frame.itertuples()
    ]
    return Snapshot(
        chain=doc["chain"],
        pool=doc["pool"],
        block=int(doc["block"]),
        tick_spacing=int(doc["tick_spacing"]),
        sqrt_price_x96=int(doc["sqrt_price_x96"]),
        tick=int(doc["tick"]),
        liquidity=int(doc["liquidity"]),
        words={},
        ticks=ticks,
        fee_protocol0=int(doc.get("fee_protocol0", 0)),
        fee_protocol1=int(doc.get("fee_protocol1", 0)),
    )
