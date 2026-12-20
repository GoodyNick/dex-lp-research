# Status

**Last updated:** 2026-12-20
**Phase:** Phase A accepted — 200k-block snapshot, 1,520 swaps / 0 mismatches,
12/12 tokenIds within 0.5%. E00 next.

## The task for this phase

Produce a **written feasibility plan** for concentrated-liquidity LP. Not code,
not a backtest, not a position. The plan must answer four things:

1. **Which three pools**, and why those — chain, pair, fee tier, TVL, volume,
   and how their history can be obtained for free.
2. **What range logic** to test: position width (e.g. ±1σ, ±2σ, ±4σ), rebalance
   trigger, and what happens at the boundary.
3. **How PnL is computed honestly**: fee accrual, impermanent loss, gas, rebalance
   costs, and the HODL benchmark, all separated.
4. **A pre-registered gate**: what net result would justify building the study,
   written before any computation.

## Where this landed

The plan is written in `docs/FEASIBILITY.md` and the pre-registered configuration
log in `docs/EXPERIMENTS.md`. The locked decisions are:

- **Pools** — Base WETH/USDC at three fee tiers (0.30% / 0.05% / 0.01%),
  verified on-chain on 2026-12-07 (fee tier, token order, factory `getPool`).
  Held-out (frozen): Arbitrum WETH/USDC 0.05% and Base WETH/cbBTC.
- **Baseline config** — the 0.05% pool, ±2σ of trailing 30-day vol, rebalance on
  range exit with a 24 h cooldown, $5k, fees not compounded. This is experiment
  `E00` and is the configuration the gate is evaluated on.
- **Window** — 2025-12-07 → 2026-12-07; capital $5k and $50k.
- **Gate** — GO if net excess over HODL ≥ +10 pp, positive in ≥2 of 3 four-month
  blocks, max drawdown ≤ HODL +5 pp, top-5 episodes < 50% of excess, and still
  positive at 1.5× costs. MAYBE = +5 to +10 pp. NO = below that.

## Done means

A document that a second person could pick up and implement without asking
questions — with named data sources, named formulas, and a numeric gate. That is
now `docs/FEASIBILITY.md`; the gate and baseline are pre-registered in
`docs/DECISIONS.md`.

## Phase A status (2026-12-09)

**Built:** `src/` ingestion, event decoding, pool metadata, point-in-time
liquidity reconstruction, CLI, and tests.

**Verified:** live run on Base WETH/USDC 0.05% (`0xd0b5…f224`) from its
deployment block **3,620,407**. Over 100k blocks: **582 swaps, 0 liquidity
mismatches**. Starting mid-history does not reconstruct correctly.

**Accepted:** exact fee accrual passes **12 of 12** real tokenIds at 0.5% on the
200k-block from-deployment snapshot. That snapshot has **1,520 swaps, 0
liquidity mismatches**, 18 Mints, 13 Burns, 12 Collects. Remaining §8 item: the
external daily-volume cross-check against DeFiLlama/GeckoTerminal has not been
run.

**Next: E00.** The current cache is Aug 2023, not the 2025-12-07 → 2026-12-07
study window. E00 needs the window-start tick state, from archive `eth_call` or a
free bulk source; the point-in-time rule stays.

## Next session brief (paste this)

> Work in `~/Dev/dex-lp-research`. Read `AGENTS.md`, `docs/STATUS.md`,
> `docs/DECISIONS.md`, `docs/DATA_CONTRACT.md`, and the Phase A status.
>
> Task: start **E00**. First build the study snapshot for **2025-12-07 →
> 2026-12-07**. The current 200k cache is Aug 2023. Reconstruct the window-start
> tick state via archive `eth_call` (`slot0`, `tickBitmap`, `ticks`) at the start
> block, then ingest the window's pool and NFPM events and replay; or use a free
> bulk source (SQD/subgraph) for the window events. Do not relax point-in-time.
>
> Then build the position simulator: $5k and $50k, ±2σ trailing-30-day range,
> boundary rebalance + 24h cooldown, fees uncompounded, gas and swap cost
> measured. Run E00 and the pre-registered gate. Do not tune the gate.
>
> Free data only; no push.

## Repo state

The repo now has `pyproject.toml`, `uv.lock`, `src/`, `tests/`, and a cached
`data/` snapshot (gitignored). `.venv` is local. Local commits only; no remote
configured and nothing pushed. `pytest` passes (9 tests). The current snapshot
is the 100k-block from-deployment run; it is a smoke cache, not the 12-month
study snapshot.
