"""Command line entry points for Phase A.

Examples:

  python -m src.cli show-pool --pool 0xd0b5...
  python -m src.cli find-block --timestamp 2024-05-06T05:00:00Z
  python -m src.cli ingest --pool 0xd0b5... --from-block 14000000 --to-block 14020000
  python -m src.cli reconstruct --pool 0xd0b5...
  python -m src.cli ingest-nfpm --from-block 3620400 --to-block 3720400
  python -m src.cli validate-tokens --pool 0xd0b5...
  python -m src.cli smoke --pool 0xd0b5... --start 2024-05-06T05:00:00Z --blocks 20000
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .ingest import DEFAULT_CHUNK, ingest_pool, load_events, load_swaps
from .ingest_parallel import DEFAULT_EVENTS as RPC_DEFAULT_EVENTS
from .ingest_parallel import ingest_pool_parallel
from .nfpm import NFPM, ingest_nfpm, load_nfpm
from .pools import get_pool_meta
from .rpc import Rpc
from .snapshot import capture_snapshot, load_snapshot, save_snapshot
from .sqd import DEFAULT_EVENTS, ingest_sqd
from .state import reconstruct_liquidity, validate_positions, validate_tokens

RPCS = {
    "base": os.environ.get("BASE_RPC_URL", "https://base.gateway.tenderly.co"),
    "arbitrum": os.environ.get(
        "ARBITRUM_RPC_URL", "https://arbitrum-one-rpc.publicnode.com"
    ),
}
BASE_FALLBACKS = (
    "https://mainnet.base.org",
    "https://base.publicnode.com",
)


def _rpc(chain: str, override: str | None) -> Rpc:
    fallbacks = BASE_FALLBACKS if chain == "base" and not override else ()
    return Rpc(override or RPCS[chain], fallbacks=fallbacks, min_interval=0.2)


def _paths(chain: str, pool: str, root: str) -> tuple[Path, Path, Path]:
    norm = Path(root) / "norm" / chain / pool
    return norm / "events.parquet", norm / "swaps.parquet", norm / "meta.json"


def parse_timestamp(value: str) -> int:
    if value.isdigit():
        return int(value)
    text = value.replace("Z", "+00:00")
    return int(datetime.fromisoformat(text).timestamp())


def cmd_show_pool(args) -> None:
    rpc = _rpc(args.chain, args.rpc)
    meta = get_pool_meta(rpc, args.chain, args.pool)
    print(json.dumps(meta.__dict__, indent=2))


def cmd_find_block(args) -> None:
    rpc = _rpc(args.chain, args.rpc)
    timestamp = parse_timestamp(args.timestamp)
    block = rpc.find_block_by_timestamp(timestamp)
    print(json.dumps({"timestamp": timestamp, "block": block}, indent=2))


def cmd_find_deployment(args) -> None:
    rpc = _rpc(args.chain, args.rpc)
    block = rpc.find_deployment_block(args.pool)
    print(json.dumps({"pool": args.pool, "deployment_block": block}, indent=2))


def cmd_ingest(args) -> None:
    rpc = _rpc(args.chain, args.rpc)
    to_block = args.to_block if args.to_block is not None else rpc.block_number() - 64
    snapshot = ingest_pool(
        rpc,
        args.chain,
        args.pool,
        args.from_block,
        to_block,
        out_root=args.out,
        chunk=args.chunk,
    )
    print(
        json.dumps(
            {
                "pool": snapshot["pool"],
                "from_block": snapshot["from_block"],
                "to_block": snapshot["to_block"],
                "event_counts": snapshot["event_counts"],
                "files": snapshot["files"],
            },
            indent=2,
        )
    )


def _meta(chain: str, pool: str, root: str):
    from .pools import PoolMeta

    doc = json.loads(_paths(chain, pool, root)[2].read_text())
    return PoolMeta(
        chain=doc["chain"],
        address=doc["pool"],
        token0=doc["token0"],
        token1=doc["token1"],
        fee=doc["fee"],
        tick_spacing=doc["tick_spacing"],
        decimals0=doc["decimals0"],
        decimals1=doc["decimals1"],
    )


def cmd_reconstruct(args) -> None:
    events_path, _, _ = _paths(args.chain, args.pool, args.out)
    events = load_events(events_path)
    swaps, mismatches = reconstruct_liquidity(events)
    frame = pd.DataFrame(
        [
            {
                "block_number": s["block_number"],
                "log_index": s["log_index"],
                "tick": s["tick"],
                "event_liquidity": s["liquidity"],
                "reconstructed_liquidity": s["reconstructed_liquidity"],
            }
            for s in swaps
        ]
    )
    out_path = Path(args.out) / "norm" / args.chain / args.pool / "liquidity.parquet"
    frame.to_parquet(out_path, index=False)
    print(
        json.dumps(
            {
                "swaps": len(swaps),
                "mismatches": len(mismatches),
                "first_mismatches": mismatches[:5],
                "written": str(out_path),
            },
            indent=2,
        )
    )


def cmd_validate(args) -> None:
    events_path, swaps_path, _ = _paths(args.chain, args.pool, args.out)
    events = load_events(events_path)
    swaps = load_swaps(swaps_path)
    meta = _meta(args.chain, args.pool, args.out)
    results = validate_positions(
        events, swaps, meta, max_positions=args.max_positions
    )
    print(json.dumps(results, indent=2))
    if results:
        passed = sum(1 for item in results if item["ok"])
        print(f"\n{passed}/{len(results)} positions within tolerance")
    else:
        print("\nno eligible positions found")


def cmd_ingest_nfpm(args) -> None:
    rpc = _rpc(args.chain, args.rpc)
    to_block = args.to_block if args.to_block is not None else rpc.block_number() - 64
    address = args.nfpm or NFPM[args.chain]
    meta = ingest_nfpm(
        rpc,
        args.chain,
        address,
        args.from_block,
        to_block,
        out_root=args.out,
        chunk=args.chunk,
    )
    print(json.dumps(meta, indent=2))


def cmd_ingest_sqd(args) -> None:
    events = tuple(
        name.strip() for name in args.events.split(",") if name.strip()
    )
    meta = ingest_sqd(
        args.pool,
        args.from_block,
        args.to_block,
        out_root=args.out,
        event_names=events,
        batch_rows=args.batch_rows,
        chunk_blocks=args.chunk_blocks,
    )
    print(json.dumps(meta, indent=2))


def cmd_ingest_parallel(args) -> None:
    events = tuple(
        name.strip() for name in args.events.split(",") if name.strip()
    )
    url = args.rpc or RPCS[args.chain]
    meta = ingest_pool_parallel(
        url,
        args.pool,
        args.from_block,
        args.to_block,
        out_root=args.out,
        chunk=args.chunk,
        workers=args.workers,
        group=args.group,
        group_retries=args.group_retries,
        event_names=events,
    )
    print(json.dumps(meta, indent=2))


def cmd_validate_tokens(args) -> None:
    events_path, _, _ = _paths(args.chain, args.pool, args.out)
    pool_events = load_events(events_path)
    nfpm_path = Path(args.out) / "norm" / args.chain / "nfpm" / "events.parquet"
    if not nfpm_path.exists():
        raise SystemExit(
            f"{nfpm_path} not found; run `ingest-nfpm` for the same block range"
        )
    nfpm_events = load_nfpm(nfpm_path)
    meta = _meta(args.chain, args.pool, args.out)
    results = validate_tokens(
        pool_events,
        nfpm_events,
        meta,
        max_positions=args.max_positions,
    )
    print(json.dumps(results, indent=2))
    if results:
        passed = sum(1 for item in results if item["ok"])
        print(f"\n{passed}/{len(results)} tokenIds within tolerance")
    else:
        print("\nno eligible tokenIds found")


def cmd_snapshot(args) -> None:
    rpc = _rpc(args.chain, args.rpc)
    spacing = args.tick_spacing
    if spacing is None:
        spacing = get_pool_meta(rpc, args.chain, args.pool).tick_spacing
    snapshot = capture_snapshot(
        rpc,
        args.chain,
        args.pool,
        args.block,
        spacing,
        batch=args.batch,
    )
    meta_path, ticks_path = save_snapshot(snapshot, args.out)
    print(
        json.dumps(
            {
                "pool": snapshot.pool,
                "block": snapshot.block,
                "tick_spacing": snapshot.tick_spacing,
                "tick": snapshot.tick,
                "sqrt_price_x96": str(snapshot.sqrt_price_x96),
                "liquidity": str(snapshot.liquidity),
                "liquidity_from_ticks": str(snapshot.active_from_ticks()),
                "liquidity_matches": snapshot.active_from_ticks()
                == snapshot.liquidity,
                "initialized_ticks": len(snapshot.ticks),
                "written": [str(meta_path), str(ticks_path)],
            },
            indent=2,
        )
    )


def cmd_smoke(args) -> None:
    rpc = _rpc(args.chain, args.rpc)
    timestamp = parse_timestamp(args.start)
    start_block = rpc.find_block_by_timestamp(timestamp)
    from_block = max(0, start_block - args.lookback)
    to_block = from_block + args.blocks
    print(
        f"smoke window {from_block}..{to_block} "
        f"({args.blocks} blocks from timestamp block {start_block})"
    )
    snapshot = ingest_pool(
        rpc,
        args.chain,
        args.pool,
        from_block,
        to_block,
        out_root=args.out,
        chunk=args.chunk,
    )
    print(json.dumps({"event_counts": snapshot["event_counts"]}, indent=2))
    args_from_ingest = argparse.Namespace(
        chain=args.chain, pool=args.pool, out=args.out
    )
    cmd_reconstruct(args_from_ingest)
    args.max_positions = args.max_positions
    cmd_validate(argparse.Namespace(
        chain=args.chain, pool=args.pool, out=args.out,
        max_positions=args.max_positions,
    ))


def cmd_e00(args) -> None:
    from .daily import (
        build_daily_series,
        pre_window_closes,
        window_daily_closes,
    )
    from .report import break_even_capital, gate_verdict, summarise
    from .simulate import GasModel, SimConfig, collect_coords, simulate

    rpc = _rpc(args.chain, args.rpc)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    pool = args.pool
    meta = get_pool_meta(rpc, args.chain, pool)
    snapshot = load_snapshot(args.data, args.chain, pool, args.from_block)

    entry = rpc.get_block(args.from_block)
    end = rpc.get_block(args.to_block)

    daily_cache = out_dir / "daily.json"
    if daily_cache.exists():
        import json as _json

        doc = _json.loads(daily_cache.read_text())
        from .daily import DailySeries

        daily = DailySeries(
            days=[int(day) for day in doc["days"]],
            closes=[float(p) for p in doc["closes"]],
        )
    else:
        swap_root = Path(args.data) / "e00_swap" / "raw" / args.chain / pool / "rpc"
        parts = sorted(swap_root.glob("part_*.parquet"))
        pre = pre_window_closes(
            rpc, pool, meta, entry["number"], entry["timestamp"], days=args.sigma_days
        )
        daily = build_daily_series(pre, window_daily_closes(parts, meta))
        daily_cache.write_text(
            json.dumps(
                {"days": daily.days, "closes": daily.closes}, indent=0
            )
            + "\n"
        )

    coords_cache = out_dir / "coords.json"
    if coords_cache.exists():
        coords = {int(t) for t in json.loads(coords_cache.read_text())}
    else:
        state_root = Path(args.data) / "e00_state" / "raw" / args.chain / pool / "rpc"
        coords = collect_coords(sorted(state_root.glob("part_*.parquet")))
        coords_cache.write_text(json.dumps(sorted(coords)) + "\n")

    swap_parts = sorted(
        (Path(args.data) / "e00_swap" / "raw" / args.chain / pool / "rpc").glob(
            "part_*.parquet"
        )
    )
    state_parts = sorted(
        (Path(args.data) / "e00_state" / "raw" / args.chain / pool / "rpc").glob(
            "part_*.parquet"
        )
    )
    gas = GasModel.load(args.data, args.chain)

    runs = []
    for capital in (5_000.0, 50_000.0):
        for stress in (1.0, 1.5):
            if capital != 5_000.0 and stress != 1.0:
                continue
            config = SimConfig(
                meta=meta,
                capital=capital,
                k=args.k,
                h_days=args.h_days,
                cooldown_seconds=int(args.cooldown_hours * 3600),
                slippage_bps=args.slippage_bps,
                stress=stress,
            )
            print(f"running capital={capital:,.0f} stress={stress} ...", flush=True)
            result = simulate(
                config,
                snapshot,
                daily,
                swap_parts,
                state_parts,
                coords,
                gas,
                entry["timestamp"],
                end["timestamp"],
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
                ).to_csv(out_dir / f"equity_{int(capital)}.csv", index=False)
            print(f"  done: {label} excess {runs[-1][2].excess_pp:+.2f} pp", flush=True)

    baseline = next(summary for label, stress, summary in runs if stress == 1.0 and summary.capital == 5_000)
    stress_summary = next(summary for label, stress, summary in runs if stress == 1.5)
    capitals = [summary for label, stress, summary in runs if stress == 1.0]
    gate = gate_verdict(baseline, stress_summary, capitals)

    per_rebalance_cost = (
        (baseline.gas + baseline.swap_cost) / baseline.rebalances
        if baseline.rebalances
        else float("nan")
    )
    payload = {
        "config": {
            "pool": pool,
            "chain": args.chain,
            "fee": meta.fee,
            "k": args.k,
            "h_days": args.h_days,
            "cooldown_hours": args.cooldown_hours,
            "slippage_bps": args.slippage_bps,
            "from_block": args.from_block,
            "to_block": args.to_block,
            "entry_timestamp": entry["timestamp"],
            "end_timestamp": end["timestamp"],
            "entry_price": daily.price_at(entry["timestamp"]),
        },
        "results": [summary.__dict__ for _, _, summary in runs],
        "gate": gate,
        "break_even_capital": break_even_capital(baseline, per_rebalance_cost),
    }
    (out_dir / "e00.json").write_text(json.dumps(payload, indent=2, default=str) + "\n")
    print(json.dumps(gate, indent=2))
    print(f"written {out_dir / 'e00.json'}")


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--chain", default="base", choices=sorted(RPCS))
    common.add_argument("--pool", required=False)
    common.add_argument("--out", default="data")
    common.add_argument("--rpc", default=None)

    parser = argparse.ArgumentParser(prog="dex-lp-research")
    sub = parser.add_subparsers(dest="command", required=True)

    show = sub.add_parser("show-pool", parents=[common])
    show.set_defaults(func=cmd_show_pool)

    find = sub.add_parser("find-block", parents=[common])
    find.add_argument("--timestamp", required=True)
    find.set_defaults(func=cmd_find_block)

    deploy = sub.add_parser("find-deployment", parents=[common])
    deploy.set_defaults(func=cmd_find_deployment)

    ingest = sub.add_parser("ingest", parents=[common])
    ingest.add_argument("--from-block", type=int, required=True)
    ingest.add_argument("--to-block", type=int, default=None)
    ingest.add_argument("--chunk", type=int, default=DEFAULT_CHUNK)
    ingest.set_defaults(func=cmd_ingest)

    reconstruct = sub.add_parser("reconstruct", parents=[common])
    reconstruct.set_defaults(func=cmd_reconstruct)

    validate = sub.add_parser("validate", parents=[common])
    validate.add_argument("--max-positions", type=int, default=10)
    validate.set_defaults(func=cmd_validate)

    ingest_nfpm_p = sub.add_parser("ingest-nfpm", parents=[common])
    ingest_nfpm_p.add_argument("--from-block", type=int, required=True)
    ingest_nfpm_p.add_argument("--to-block", type=int, default=None)
    ingest_nfpm_p.add_argument("--chunk", type=int, default=DEFAULT_CHUNK)
    ingest_nfpm_p.add_argument("--nfpm", default=None)
    ingest_nfpm_p.set_defaults(func=cmd_ingest_nfpm)

    ingest_sqd_p = sub.add_parser("ingest-sqd", parents=[common])
    ingest_sqd_p.add_argument("--from-block", type=int, required=True)
    ingest_sqd_p.add_argument("--to-block", type=int, required=True)
    ingest_sqd_p.add_argument(
        "--events", default=",".join(DEFAULT_EVENTS)
    )
    ingest_sqd_p.add_argument("--batch-rows", type=int, default=50_000)
    ingest_sqd_p.add_argument("--chunk-blocks", type=int, default=100_000)
    ingest_sqd_p.set_defaults(func=cmd_ingest_sqd)

    ingest_parallel_p = sub.add_parser("ingest-parallel", parents=[common])
    ingest_parallel_p.add_argument("--from-block", type=int, required=True)
    ingest_parallel_p.add_argument("--to-block", type=int, required=True)
    ingest_parallel_p.add_argument("--chunk", type=int, default=1_000)
    ingest_parallel_p.add_argument("--workers", type=int, default=16)
    ingest_parallel_p.add_argument("--group", type=int, default=100)
    ingest_parallel_p.add_argument("--group-retries", type=int, default=3)
    ingest_parallel_p.add_argument(
        "--events", default=",".join(RPC_DEFAULT_EVENTS)
    )
    ingest_parallel_p.set_defaults(func=cmd_ingest_parallel)

    validate_tokens_p = sub.add_parser("validate-tokens", parents=[common])
    validate_tokens_p.add_argument("--max-positions", type=int, default=10)
    validate_tokens_p.set_defaults(func=cmd_validate_tokens)

    snapshot_p = sub.add_parser("snapshot", parents=[common])
    snapshot_p.add_argument("--block", type=int, required=True)
    snapshot_p.add_argument("--tick-spacing", type=int, default=None)
    snapshot_p.add_argument("--batch", type=int, default=100)
    snapshot_p.set_defaults(func=cmd_snapshot)

    e00_p = sub.add_parser("e00", parents=[common])
    e00_p.add_argument("--data", default="data")
    e00_p.add_argument("--from-block", type=int, required=True)
    e00_p.add_argument("--to-block", type=int, required=True)
    e00_p.add_argument("--k", type=float, default=2.0)
    e00_p.add_argument("--h-days", type=int, default=30)
    e00_p.add_argument("--cooldown-hours", type=float, default=24.0)
    e00_p.add_argument("--slippage-bps", type=float, default=0.0)
    e00_p.add_argument("--sigma-days", type=int, default=30)
    e00_p.set_defaults(func=cmd_e00)

    smoke = sub.add_parser("smoke", parents=[common])
    smoke.add_argument("--start", required=True)
    smoke.add_argument("--lookback", type=int, default=200)
    smoke.add_argument("--blocks", type=int, default=20_000)
    smoke.add_argument("--chunk", type=int, default=DEFAULT_CHUNK)
    smoke.add_argument("--max-positions", type=int, default=10)
    smoke.set_defaults(func=cmd_smoke)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    pool_required = {
        "show-pool",
        "find-deployment",
        "ingest",
        "reconstruct",
        "validate",
        "validate-tokens",
        "smoke",
        "snapshot",
        "e00",
    }
    if args.command in pool_required and not args.pool:
        parser.error("--pool is required for this command")
    args.func(args)


if __name__ == "__main__":
    main()
