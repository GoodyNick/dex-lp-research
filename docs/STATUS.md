# Status

**Last updated:** 2026-12-23
**Phase:** E00 complete, corrected — verdict **NO** (+0.85 pp at $5k, +0.51 pp
at $50k, below the +5 pp floor; protocol-fee schedule modelled, in-window
validation 20/20). Phase A
accepted. The engine is parameterised: `report` runs the same pipeline on any
Uniswap v3 pool and renders the PDF.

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

## E00 data (2026-12-22)

Window **39,138,126 → 67,056,126** (2025-12-07 → 2026-12-07), Base WETH/USDC
0.05% (`0xd0b5…f224`), all free endpoints or Alchemy PAYG (one-off, cents).

| Artefact | Kind | Rows | Parts | Status |
|---|---|---|---|---|
| `data/e00_swap` | Swap | **10,584,910** | 280 | 100% of window, gap-free |
| `data/e00_state` | Mint/Burn/Collect/Flash | **1,815,147** | 280 | 100% of window, gap-free |
| `data/e00_snapshot` | window-start state | 1,909 ticks | — | matches `slot0` |

State mix: 471,476 Mint · 679,296 Burn · 660,471 Collect · 3,904 Flash ·
**0 Initialize** — the pool was created before the window, which is exactly why
the start state must come from archive calls, not from logs.

**Snapshot self-check** at block 39,138,126: `tick` −196,124 (≈3,030 USDC/WETH),
`liquidity` 6,202,128,473,200,435,327, and the prefix sum of `liquidityNet` over
the 1,909 initialized ticks **equals** `slot0.liquidity` exactly. Point-in-time
state is therefore trusted, not assumed.

**Ingestion notes.** Public Tenderly allows 1,000-block `eth_getLogs` and
throttles to bursts; Alchemy free tier caps at **10 blocks**, PAYG removes that
cap but keeps a 10,000-block max range. Best measured config: `--chunk 1000
--workers 8` (burst) or `--chunk 10000 --workers 4` (sustained). Throughput
oscillated 200–1,200 blocks/s. `ingest-parallel` is resumable: atomic parts and
`progress.json`, gap-free resume at any chunk size, 3 group retries.

## E00 corrected result (2026-12-23) — verdict **NO**

Re-run with the protocol-fee schedule `((39138126, 0, 0), (43005493, 4, 4))`
modelled: excess **+0.85 pp** at $5k (0.8491), **+0.51 pp** at $50k, 1 of 3
blocks positive, concentration ≈100% (fails), +0.85 pp at 1.5× costs,
drawdown criterion passes. `validate-window` on the last 30 days
(65,760,126 → 67,056,126, schedule `((65760126, 4, 4),)`) reproduces
**20/20** positions within 0.5% — the runbook stop condition passes and
client numbers from this window are unblocked. The 2026-12-22 figures below
(+4.21 pp) are superseded; they credited LPs with gross fees after the
protocol began taking 1/4. Artefacts: copy `data/e00_run_corrected/`
`e00.json` + equity CSVs into `examples/e00/` and regenerate the one-pager.

## E00 original result (2026-12-22, superseded) — verdict **NO**

Pre-registered baseline: 0.05% pool, ±2σ trailing-30d, boundary rebalance + 24 h
cooldown, fees uncompounded. Window 39,138,126 → 67,056,126 (365.5 days).
Entry σ was 3.62%/day → ±39.6% range. WETH fell 3,040 → 1,431 over the window.

| line | $5,000 | $50,000 |
|---|---|---|
| gross fee income | **+$1,053.16** | **+$10,445.24** |
| impermanent loss | **−$840.39** | **−$8,455.46** |
| gas | −$0.04 | −$0.04 |
| rebalance swap cost | −$2.19 | −$74.55 |
| **excess over HODL** | **+$210.55 (+4.21 pp)** | **+$1,915.20 (+3.83 pp)** |
| net LP | −22.25% | −22.63% |
| HODL (50/50 at entry) | −26.46% | −26.46% |

Diagnostics: 2 rebalances, 100% time in range, gross fee APR 21.1%, max drawdown
−30.3% (HODL −31.7%), break-even capital **$10.56**, 1.5× costs give +4.21 pp,
90% block-bootstrap CI **−9.6 to +16.2 pp**.

Per-block excess: **−0.10 / +3.98 / +0.33 pp** — positive in 2 of 3.

**Gate: NO.** +4.21 pp is below the +5 pp MAYBE floor, and concentration fails:
the pre-registered top-5 *episode* metric degenerates at 2 rebalances (100% by
construction), and the daily equivalent is 165% — the five best days carry more
than the whole excess, so the remaining 360 days are net negative.

The result is not that LP loses; it is that the excess is a volatility-day
effect too small and too concentrated to clear the bar. `docs/DECISIONS.md`
records why the gate was not moved.

## Client path (2026-12-22)

`src/pipeline.py` is now the single path from logs to gate, and both `e00` and
`report` are thin wrappers over it. `report` adds: `--ingest` (fetch missing logs
for any pool, resumable), `--client`, and it renders the one-pager PDF and chart
from the run artefacts.

Verified two ways: re-running E00 through the new pipeline reproduces all three
runs **bit-for-bit** (excess +4.210944 / +4.210513 / +3.830394 pp, gate NO), and
a report on a second pool with a fresh ingest produced a one-page PDF, JSON,
chart and equity CSVs. Logs are cached per pool under `data/ingest/{swap,state}`,
so a second configuration on the same pool costs simulation only (~3 min).

## Next session brief (paste this)

> Work in `~/Dev/dex-lp-research`. Read `AGENTS.md`, `docs/STATUS.md`,
> `docs/DECISIONS.md`, `docs/DATA_CONTRACT.md`, and the Phase A status.
>
> Task: build the **E00 simulator** on the completed window data. Inputs are
> `data/e00_swap` (10.58M swaps), `data/e00_state` (1.82M state events) and
> `data/e00_snapshot` (window-start `slot0` + 1,909 initialized ticks) for Base
> WETH/USDC 0.05%, block 39,138,126 → 67,056,126.
>
> $5k and $50k, ±2σ trailing-30-day range, boundary rebalance + 24h cooldown,
> fees uncompounded, gas and swap cost measured. Report fee income, IL, gas and
> rebalance cost separately, then net, then net vs HODL. Run the pre-registered
> gate. Do not tune the gate.
>
> Free data only; no push.

## Repo state

The repo now has `pyproject.toml`, `uv.lock`, `src/`, `tests/`, and a cached
`data/` snapshot (gitignored). `.venv` is local. Local commits only; no remote
configured and nothing pushed. `pytest` passes (9 tests). The current snapshot
is the 100k-block from-deployment run; it is a smoke cache, not the 12-month
study snapshot.
