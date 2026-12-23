"""One pipeline for any pool: ingest if needed, simulate, gate, report.

`e00` and `report` are both thin wrappers over this module. The only difference
is that `report` may fetch missing data and renders a client-facing PDF.

Everything is cached under explicit directories so a rerun never re-fetches and a
client report can be regenerated from the same artefacts.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .daily import (
    DailySeries,
    build_daily_series,
    pre_window_closes,
    window_daily_closes,
)
from .gas import measure_gas, sample_tx_hashes, save_gas
from .pools import PoolMeta, get_pool_meta
from .report import break_even_capital, gate_verdict, summarise
from .rpc import Rpc
from .simulate import GasModel, SimConfig, collect_coords, simulate
from .snapshot import (
    Snapshot,
    capture_snapshot,
    detect_protocol_fee_schedule,
    load_snapshot,
    save_snapshot,
)
from .state import ProtocolFeeSchedule


@dataclass
class Request:
    rpc: Rpc
    chain: str
    pool: str
    from_block: int
    to_block: int
    out_dir: Path
    data_root: Path = Path("data")
    k: float = 2.0
    h_days: int = 30
    cooldown_hours: float = 24.0
    slippage_bps: float = 0.0
    sigma_days: int = 30
    capitals: tuple[float, ...] = (5_000.0, 50_000.0)
    stress: float = 1.5
    progress: bool = True
    swap_dir: Path | None = None
    state_dir: Path | None = None
    # None = detect from archive slot0 at prepare time (the safe default:
    # a mid-window protocol-fee switch must never go unmodelled).
    protocol_fee_schedule: ProtocolFeeSchedule | None = None

    @property
    def swap_root(self) -> Path:
        if self.swap_dir is not None:
            return self.swap_dir / "raw" / self.chain / self.pool / "rpc"
        return self.data_root / "ingest" / "swap" / "raw" / self.chain / self.pool / "rpc"

    @property
    def state_root(self) -> Path:
        if self.state_dir is not None:
            return self.state_dir / "raw" / self.chain / self.pool / "rpc"
        return self.data_root / "ingest" / "state" / "raw" / self.chain / self.pool / "rpc"

    @property
    def snapshot_root(self) -> Path:
        # `snapshot.py` appends "snapshot/" itself, so this is the data root.
        return self.data_root


@dataclass
class Context:
    meta: PoolMeta
    snapshot: Snapshot
    daily: DailySeries
    coords: set[int]
    swap_parts: list[Path]
    state_parts: list[Path]
    gas: GasModel
    entry: dict
    end: dict
    protocol_fee_schedule: ProtocolFeeSchedule = ()


def parts(root: Path) -> list[Path]:
    return sorted(root.glob("part_*.parquet"))


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def _sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def provenance(request: "Request", context: "Context") -> dict:
    """Everything a reader needs to reproduce or refute the numbers."""
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_commit": _git_commit(),
        "snapshot_block": context.snapshot.block,
        "swap_parts": len(context.swap_parts),
        "state_parts": len(context.state_parts),
        "swap_meta_sha256": _sha256(request.swap_root / "meta.json"),
        "state_meta_sha256": _sha256(request.state_root / "meta.json"),
    }


def ensure_snapshot(
    rpc: Rpc, chain: str, pool: str, block: int, root: Path, tick_spacing: int
) -> Snapshot:
    meta_path = root / "snapshot" / chain / pool / f"block_{block}.json"
    if meta_path.exists():
        return load_snapshot(str(root), chain, pool, block)
    snapshot = capture_snapshot(rpc, chain, pool, block, tick_spacing)
    save_snapshot(snapshot, str(root))
    return snapshot


def ensure_daily(
    rpc: Rpc,
    pool: str,
    meta: PoolMeta,
    entry: dict,
    out_dir: Path,
    swap_parts: list[Path],
    sigma_days: int,
) -> DailySeries:
    cache = out_dir / "daily.json"
    if cache.exists():
        doc = json.loads(cache.read_text())
        return DailySeries(
            days=[int(day) for day in doc["days"]],
            closes=[float(price) for price in doc["closes"]],
        )
    pre = pre_window_closes(
        rpc, pool, meta, entry["number"], entry["timestamp"], days=sigma_days
    )
    daily = build_daily_series(pre, window_daily_closes(swap_parts, meta))
    out_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"days": daily.days, "closes": daily.closes}) + "\n")
    return daily


def ensure_coords(out_dir: Path, state_parts: list[Path]) -> set[int]:
    cache = out_dir / "coords.json"
    if cache.exists():
        return {int(tick) for tick in json.loads(cache.read_text())}
    coords = collect_coords(state_parts)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(sorted(coords)) + "\n")
    return coords


def ensure_gas(
    rpc: Rpc,
    chain: str,
    data_root: Path,
    swap_parts: list[Path],
    state_parts: list[Path],
) -> GasModel:
    path = data_root / "gas" / f"{chain}.json"
    if not path.exists():
        samples = sample_tx_hashes(swap_parts, per_action=60)
        extra = sample_tx_hashes(state_parts, per_action=40)
        for action, hashes in extra.items():
            samples.setdefault(action, []).extend(hashes)
        save_gas(measure_gas(rpc, samples), str(data_root), chain)
    return GasModel.load(str(data_root), chain)


def prepare(request: Request) -> Context:
    rpc = request.rpc
    meta = get_pool_meta(rpc, request.chain, request.pool)
    entry = rpc.get_block(request.from_block)
    end = rpc.get_block(request.to_block)

    snapshot = ensure_snapshot(
        rpc,
        request.chain,
        request.pool,
        request.from_block,
        request.snapshot_root,
        meta.tick_spacing,
    )
    swap_parts = parts(request.swap_root)
    state_parts = parts(request.state_root)
    if not swap_parts or not state_parts:
        raise SystemExit(
            f"missing logs: {request.swap_root} or {request.state_root} has no parts; "
            "run with --ingest or point --data at an existing cache"
        )
    daily = ensure_daily(
        rpc,
        request.pool,
        meta,
        entry,
        request.out_dir,
        swap_parts,
        request.sigma_days,
    )
    coords = ensure_coords(request.out_dir, state_parts)
    gas = ensure_gas(rpc, request.chain, request.data_root, swap_parts, state_parts)
    schedule = request.protocol_fee_schedule
    if schedule is None:
        schedule = detect_protocol_fee_schedule(
            rpc, request.pool, request.from_block, request.to_block
        )
        if request.progress:
            print(f"protocol fee schedule: {schedule}", flush=True)
    return Context(
        meta=meta,
        snapshot=snapshot,
        daily=daily,
        coords=coords,
        swap_parts=swap_parts,
        state_parts=state_parts,
        gas=gas,
        entry=entry,
        end=end,
        protocol_fee_schedule=schedule,
    )


def _configs(request: Request):
    for capital in request.capitals:
        for stress in (1.0, request.stress):
            if capital != request.capitals[0] and stress != 1.0:
                continue
            yield capital, stress


def run(request: Request, context: Context) -> dict:
    request.out_dir.mkdir(parents=True, exist_ok=True)
    runs = []
    for capital, stress in _configs(request):
        config = SimConfig(
            meta=context.meta,
            capital=capital,
            k=request.k,
            h_days=request.h_days,
            cooldown_seconds=int(request.cooldown_hours * 3600),
            slippage_bps=request.slippage_bps,
            stress=stress,
            protocol_fee_schedule=context.protocol_fee_schedule,
        )
        if request.progress:
            print(f"running capital={capital:,.0f} stress={stress} ...", flush=True)
        result = simulate(
            config,
            context.snapshot,
            context.daily,
            context.swap_parts,
            context.state_parts,
            context.coords,
            context.gas,
            context.entry["timestamp"],
            context.end["timestamp"],
        )
        label = f"${capital:,.0f} x{stress}"
        runs.append((label, stress, summarise(result, label)))
        if stress == 1.0:
            pd.DataFrame(
                {
                    "day": result.days,
                    "equity_lp": result.equity_lp,
                    "equity_hold": result.equity_hold,
                    "equity_hold_same": result.equity_hold_same,
                    "price": result.prices,
                }
            ).to_csv(request.out_dir / f"equity_{int(capital)}.csv", index=False)
        if request.progress:
            print(f"  done: {label} excess {runs[-1][2].excess_pp:+.2f} pp", flush=True)

    base_capital = request.capitals[0]
    baseline = next(
        summary
        for _, stress, summary in runs
        if stress == 1.0 and summary.capital == base_capital
    )
    stress_summary = next(summary for _, stress, summary in runs if stress == request.stress)
    capitals = [summary for _, stress, summary in runs if stress == 1.0]
    gate = gate_verdict(baseline, stress_summary, capitals)
    per_rebalance = (
        (baseline.gas + baseline.swap_cost) / baseline.rebalances
        if baseline.rebalances
        else float("nan")
    )
    payload = {
        "config": {
            "pool": request.pool,
            "chain": request.chain,
            "fee": context.meta.fee,
            "k": request.k,
            "h_days": request.h_days,
            "cooldown_hours": request.cooldown_hours,
            "slippage_bps": request.slippage_bps,
            "from_block": request.from_block,
            "to_block": request.to_block,
            "entry_timestamp": context.entry["timestamp"],
            "end_timestamp": context.end["timestamp"],
            "entry_price": context.daily.price_at(context.entry["timestamp"]),
            "protocol_fee_schedule": [
                list(entry) for entry in context.protocol_fee_schedule
            ],
        },
        "results": [summary.__dict__ for _, _, summary in runs],
        "gate": gate,
        "break_even_capital": break_even_capital(baseline, per_rebalance),
        "provenance": provenance(request, context),
    }
    (request.out_dir / "e00.json").write_text(
        json.dumps(payload, indent=2, default=str) + "\n"
    )
    return payload
