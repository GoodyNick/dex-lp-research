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
    address = args.pool
    override = None
    if args.kind == "nfpm":
        from .events import NFPM_EVENT_SPECS

        override = [spec for spec in NFPM_EVENT_SPECS if spec.name in events]
        if not address:
            address = NFPM[args.chain]
    meta = ingest_pool_parallel(
        url,
        address,
        args.from_block,
        args.to_block,
        out_root=args.out,
        chunk=args.chunk,
        workers=args.workers,
        group=args.group,
        group_retries=args.group_retries,
        event_names=events,
        specs_override=override,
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
                "fee_protocol": [snapshot.fee_protocol0, snapshot.fee_protocol1],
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
    from .pipeline import Request, prepare, run

    rpc = _rpc(args.chain, args.rpc)
    request = Request(
        rpc=rpc,
        chain=args.chain,
        pool=args.pool,
        from_block=args.from_block,
        to_block=args.to_block,
        out_dir=Path(args.out),
        data_root=Path(args.data),
        k=args.k,
        h_days=args.h_days,
        cooldown_hours=args.cooldown_hours,
        slippage_bps=args.slippage_bps,
        sigma_days=args.sigma_days,
        swap_dir=Path(args.data) / "e00_swap",
        state_dir=Path(args.data) / "e00_state",
    )
    context = prepare(request)
    payload = run(request, context)
    print(json.dumps(payload["gate"], indent=2))
    print(f"written {request.out_dir / 'e00.json'}")


def cmd_report(args) -> None:
    """Client-facing report: ingest if needed, simulate, gate, render a PDF."""
    from .ingest_parallel import ingest_pool_parallel
    from .pipeline import Request, prepare, run
    from .plot import make_chart
    from .onepager import build as build_pdf

    rpc = _rpc(args.chain, args.rpc)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    request = Request(
        rpc=rpc,
        chain=args.chain,
        pool=args.pool,
        from_block=args.from_block,
        to_block=args.to_block,
        out_dir=out_dir,
        data_root=Path(args.data),
        k=args.k,
        h_days=args.h_days,
        cooldown_hours=args.cooldown_hours,
        slippage_bps=args.slippage_bps,
        sigma_days=args.sigma_days,
    )

    if args.ingest:
        url = args.rpc or RPCS[args.chain]
        for kind, events in (
            ("swap", ("Swap",)),
            ("state", ("Mint", "Burn", "Flash", "Collect", "Initialize")),
        ):
            print(f"ensuring {kind} logs ...", flush=True)
            ingest_pool_parallel(
                url,
                args.pool,
                args.from_block,
                args.to_block,
                out_root=str(Path(args.data) / "ingest" / kind),
                chunk=args.chunk,
                workers=args.workers,
                group=args.group,
                group_retries=3,
                event_names=events,
            )

    context = prepare(request)
    payload = run(request, context)

    capital = int(request.capitals[0])
    chart = make_chart(
        run_dir=str(out_dir),
        capital=capital,
        out_path=str(out_dir / "net_vs_hodl.png"),
    )
    pdf = build_pdf(
        run_dir=str(out_dir),
        chart=str(chart),
        out_path=str(out_dir / f"report_{args.pool[:10]}.pdf"),
        client=args.client,
    )
    print(json.dumps(payload["gate"], indent=2))
    print(f"written {out_dir / 'e00.json'}")
    print(f"written {pdf}")


def cmd_validate_window(args) -> None:
    """Validate fee accrual on the study window's own data."""
    from .validate import (
        load_nfpm_events,
        load_pool_events,
        resolve_parts_root,
        validate_window,
    )

    rpc = _rpc(args.chain, args.rpc)
    meta = get_pool_meta(rpc, args.chain, args.pool)
    swap_root = resolve_parts_root(Path(args.swap_root), args.chain, args.pool)
    state_root = resolve_parts_root(Path(args.state_root), args.chain, args.pool)
    nfpm_root = Path(args.nfpm_root)
    if not list(nfpm_root.glob("part_*.parquet")):
        nfpm_root = resolve_parts_root(nfpm_root, args.chain, NFPM[args.chain])
    pool_events = load_pool_events(
        swap_root, state_root, args.from_block, args.to_block
    )
    nfpm_events = load_nfpm_events(nfpm_root, args.from_block, args.to_block)
    print(
        f"pool events {len(pool_events):,} · nfpm events {len(nfpm_events):,}",
        flush=True,
    )
    seed = None
    if args.snapshot_block:
        from .snapshot import load_snapshot
        from .validate import snapshot_seed

        snapshot = load_snapshot(args.data, args.chain, args.pool, args.snapshot_block)
        seed = snapshot_seed(snapshot)
        print(f"seeded with {len(seed)} ticks at block {args.snapshot_block:,}", flush=True)
    from .snapshot import detect_protocol_fee_schedule

    schedule = detect_protocol_fee_schedule(
        rpc, args.pool, args.from_block, args.to_block
    )
    print(f"protocol fee schedule: {schedule}", flush=True)
    results = validate_window(
        pool_events,
        nfpm_events,
        meta,
        max_positions=args.max_positions,
        tolerance=args.tolerance,
        seed=seed,
        protocol_fee_schedule=schedule,
    )
    payload = {
        "from_block": args.from_block,
        "to_block": args.to_block,
        "protocol_fee_schedule": [list(entry) for entry in schedule],
        "positions": len(results),
        "within_tolerance": sum(1 for item in results if item["ok"]),
        "tolerance": args.tolerance,
        "results": results,
    }
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(payload, indent=2) + "\n")
    print(json.dumps({k: v for k, v in payload.items() if k != "results"}, indent=2))
    if results:
        print(
            f"{payload['within_tolerance']}/{payload['positions']} tokenIds within "
            f"{args.tolerance:.1%}"
        )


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
    ingest_parallel_p.add_argument(
        "--kind",
        default="pool",
        choices=("pool", "nfpm"),
        help="which event set to decode; nfpm uses the position manager's topics",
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

    report_p = sub.add_parser("report", parents=[common])
    report_p.add_argument("--data", default="data")
    report_p.add_argument("--from-block", type=int, required=True)
    report_p.add_argument("--to-block", type=int, required=True)
    report_p.add_argument("--k", type=float, default=2.0)
    report_p.add_argument("--h-days", type=int, default=30)
    report_p.add_argument("--cooldown-hours", type=float, default=24.0)
    report_p.add_argument("--slippage-bps", type=float, default=0.0)
    report_p.add_argument("--sigma-days", type=int, default=30)
    report_p.add_argument("--client", default=None)
    report_p.add_argument(
        "--ingest", action="store_true", help="fetch missing logs for the window"
    )
    report_p.add_argument("--chunk", type=int, default=10_000)
    report_p.add_argument("--workers", type=int, default=4)
    report_p.add_argument("--group", type=int, default=10)
    report_p.set_defaults(func=cmd_report)

    validate_window_p = sub.add_parser("validate-window", parents=[common])
    validate_window_p.add_argument("--from-block", type=int, required=True)
    validate_window_p.add_argument("--to-block", type=int, required=True)
    validate_window_p.add_argument("--swap-root", default="data/e00_swap")
    validate_window_p.add_argument("--state-root", default="data/e00_state")
    validate_window_p.add_argument("--nfpm-root", default="data/e00_nfpm")
    validate_window_p.add_argument("--max-positions", type=int, default=20)
    validate_window_p.add_argument("--tolerance", type=float, default=0.005)
    validate_window_p.add_argument("--json-out", default=None)
    validate_window_p.add_argument("--data", default="data")
    validate_window_p.add_argument(
        "--snapshot-block",
        type=int,
        default=None,
        help="archive snapshot at the slice start; required for a mid-history replay",
    )
    validate_window_p.set_defaults(func=cmd_validate_window)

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
        "report",
        "validate-window",
    }
    if args.command in pool_required and not args.pool:
        parser.error("--pool is required for this command")
    args.func(args)


if __name__ == "__main__":
    main()
