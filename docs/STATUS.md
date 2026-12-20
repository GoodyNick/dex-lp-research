# Status

**Last updated:** 2026-12-20
**Phase:** Phase A core built — ingestion and exact liquidity reconstruction
work; exact fee accrual has **not** passed validation. No strategy result yet.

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

**Not accepted:** fee accrual. Tick-walking is implemented; **3 of 5** real
positions pass at 0.5%. Token1 fees match to ~0.002%; token0 is low (−1.9% deep
in range, −23% for an upper-boundary case). Free historical `eth_call` exists
(thirdweb/drpc/blastapi), so the remaining gap is not a data-access problem; it
is most likely that the validator groups by `(owner, ticks)` and merges multiple
NFT `tokenId`s. Next: per-`tokenId` validation. See `docs/DECISIONS.md`
(2026-12-20) and `docs/DATA_CONTRACT.md` §9.

**No E00 run until this passes.**

## Next session brief (paste this)

> Work in `~/Dev/dex-lp-research`. Read `AGENTS.md`, `docs/STATUS.md`,
> `docs/DECISIONS.md`, `docs/DATA_CONTRACT.md`, and the Phase A status.
>
> Task: fix the validator's **position identity**. Group by NFPM `tokenId`, not
> `(owner, ticks)`: ingest `IncreaseLiquidity`/`DecreaseLiquidity`/`Collect`,
> match them to the pool `Mint`/`Burn` by transaction hash and amounts, or read
> `positions(tokenId)`, then re-run §9 on at least 10 positions per pool. The
> tick-walk is not implicated yet; do not change it until the per-token
> validation says it is wrong. Do not build the strategy simulator or run E00
> until validation passes at `max(0.5%, 1e-6)`.
>
> Free data only: historical `eth_call` works on thirdweb/drpc/blastapi; no
> signup needed. No push.

## Repo state

The repo now has `pyproject.toml`, `uv.lock`, `src/`, `tests/`, and a cached
`data/` snapshot (gitignored). `.venv` is local. Local commits only; no remote
configured and nothing pushed. `pytest` passes (9 tests). The current snapshot
is the 100k-block from-deployment run; it is a smoke cache, not the 12-month
study snapshot.
