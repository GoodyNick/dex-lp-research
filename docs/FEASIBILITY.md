# Feasibility plan — concentrated-liquidity DEX LP

**Status:** written feasibility plan (2026-12-07). At the time of writing there
was no code, backtest, or position; implementation status is tracked in
`docs/STATUS.md`. This document is the contract a second person can implement
without asking questions.

**Date:** 2026-12-07
**Owner decisions:** ratified defaults from `docs/STATUS.md`; the gate and
baseline are pre-registered in `docs/DECISIONS.md`.

---

## 1. Question and non-goals

**Question.** Can a concentrated-liquidity position earn more, after all costs,
than simply holding the same two tokens?

```
net LP return = fee income − impermanent loss − gas − rebalance swap cost
benchmark     = holding the same initial basket, untouched
excess        = net LP return − benchmark return
```

**Non-goals.**

- No price prediction. This is not a forecasting study.
- No live bot, no capital deployment, no wallet.
- No claim of future profitability. History is evidence, not promise.
- No paid data. Everything is free and public (invariant 4).
- The gate is never adjusted after results are seen (invariant 7).

**Why this is a cost-accounting problem, not a forecasting problem.** Fees accrue
from trades; trades happen because price moves; price movement is what creates
impermanent loss. Gross fee yield and IL are the same event viewed from two
sides. The study exists to subtract one from the other.

---

## 2. Pool selection (locked and verified on-chain 2026-12-07)

**Chain:** Base primary. Arbitrum used only for held-out validation.

**Primary set — same pair, same chain, three fee tiers.** Same pair + same chain
isolates the fee tier as the single variable. State explicitly: the three pools
**share one price path** and are therefore **not independent samples**; independence
comes from the held-out set.

All addresses below were verified against the live chain (fee tier, token0/token1,
and `getPool` factory resolution) on 2026-12-07.

| # | Pool | Fee tier | Address | Role |
|---|---|---|---|---|
| 1 | Base WETH/USDC | 0.30% | `0x6c561b446416e1a00e8e93e221854d6ea4171372` | deep liquidity, high fee |
| 2 | Base WETH/USDC | 0.05% | `0xd0b53d9277642d899df5c87a3966a349a798f224` | mid tier (baseline) |
| 3 | Base WETH/USDC | 0.01% | `0xb4cb800910b228ed3d0834cf79d697127bbb00e5` | low tier, high volume |

Token order on all four pools: **token0 = WETH, token1 = USDC** (verified on-chain).

**Held-out set (frozen; excluded from the gate).** Opened **only after** the gate
is committed, to test transportability.

| Pool | Fee tier | Address |
|---|---|---|
| Arbitrum WETH/USDC | 0.05% | `0xc6962004f452be9203591991d15f6b388e09e8d0` |
| Base WETH/cbBTC | 0.05% | resolve address at as-of per §2 selection rule |

**Selection rule, fixed ex ante (do not change).**

1. Enumerate every Uniswap V3 pool created on Base before the as-of date
   **2025-12-07** from factory `PoolCreated` logs.
   - Base factory: `0x33128a8fC17869897dcE68Ed026d694621f6FDfD`.
   - Arbitrum factory (held-out): `0x1F98431c8aD98523631AE4a59f267346ea31F984`.
   - Factory address is **chain-dependent**; do not reuse the Base address elsewhere.
2. Keep pools whose two tokens are exactly WETH and USDC (resolve token0/token1
   on-chain; do not trust symbol labels).
3. Reconstruct each pool's active liquidity **at 2025-12-07** from
   `Mint`/`Burn`/`Swap` logs replayed to that block. **Do not use today's TVL.**
4. One pool per fee tier: take the highest-liquidity pool in that tier at the
   as-of date, provided it clears **≥ $1M TVL at as-of**.
5. If a tier clears no pool, substitute the Arbitrum WETH/USDC pool of that tier
   and record the substitution in `docs/DECISIONS.md`.

**Survivorship.** The universe comes from factory creation logs, not from today's
DeFiLlama/GeckoTerminal top lists. Pools that died, were exploited, or were
delisted remain eligible for the universe scan. Selection happens at the as-of
date, never by current rank (invariant 6).

**Why this set.** Same pair + three tiers = one variable (invariant 8). The
held-out chain/pair tests whether the finding transports, not whether it exists.

---

## 3. Data sources (free only — invariant 4)

| Source | What it gives | Access |
|---|---|---|
| Base public RPC (`https://base-rpc.publicnode.com`) | factory + pool event logs, block timestamps | free, rate-limited |
| Arbitrum public RPC (`https://arbitrum-one-rpc.publicnode.com`) | same, held-out only | free, rate-limited |
| The Graph decentralized network | pool metadata, day/hour cross-check | free tier (~100k queries/mo, free API key) |
| SQD (Subsquid) Uniswap v3 datasets | archive events, alternate cross-check | free public datasets |
| DeFiLlama yields API | current/historical TVL and volume sanity checks | free, no key |
| GeckoTerminal API | OHLCV, pool metadata, creation dates | free, no key |
| CoinGecko free API | ETH/USD, BTC/USD for HODL valuation | free, rate-limited |

**Do not use** any source requiring a paid key. The Graph **hosted** service is
deprecated; use the decentralized network or SQD.

**Events to ingest per pool:** `Initialize`, `Mint`, `Burn`, `Swap`, `Collect`,
`Flash`. Factory: `PoolCreated`.

**Point-in-time reconstruction (invariant 5).**

- `Swap` carries `sqrtPriceX96`, `liquidity`, `tick`, `amount0`, `amount1`.
  Price `P = (sqrtPriceX96 / 2^96)^2`, adjusted for token order and decimals.
- Active liquidity at each swap is the `liquidity` field. Tick-range liquidity is
  maintained by replaying `Mint`/`Burn` (`tickLower`, `tickUpper`, `amount`).
- A position's fee share for a given swap is `L_position / L_active` **iff the
  current tick is inside the position's range**, else zero.
- Fee amount for an exact-input swap is `amountIn × fee / 1e6`; handle
  exact-output swaps separately. Determine input side from the signs of
  `amount0`/`amount1`.
- Value fees at accrual time (mark-to-market) and hold them; **do not compound**
  in the primary result.

**Simulator cross-check.** Pick real LP positions in these pools, replay their
exact entry/exit from logs, and compare computed fee accrual against their
on-chain `Collect` amounts. If the simulator does not reproduce real `Collect`
values within a small tolerance, **stop** and fix the accounting before reporting
anything (invariant 5).

**Implementation contract.** Event schema, normalization rules, cache layout,
data-quality checks, validation tolerance and stop conditions are frozen in
`docs/DATA_CONTRACT.md`. Build ingestion from that document, not from memory.

---

## 4. Position model

**Capital.** $5,000 and $50,000, run separately.

**Entry.** At a pre-registered timestamp, range centred on the entry price,
symmetric **in log space**:

```
sigma_h = stdev(daily log returns over trailing 30 days) × sqrt(h)
lower   = p0 × exp(−k × sigma_h)
upper   = p0 × exp(+k × sigma_h)
```

- `h` = 30 days (baseline holding horizon); `k` ∈ {1, 2, 4}.
- σ uses only data up to entry (point-in-time, no lookahead).

**Initial composition** (v3 formulas; `p` = entry price, `pa` = lower, `pb` = upper):

```
amount0 = L × (1/sqrt(p) − 1/sqrt(pb))
amount1 = L × (sqrt(p)   − sqrt(pa))
value   = amount0 × price0_usd + amount1 × price1_usd
```

Solve `L` so `value` equals the target capital.

**Boundary behaviour.** Outside the range the position is 100% in one token and
earns zero fees. It does **not** auto-close.

**Baseline rebalance rule.** Rebalance only when price **exits the range**, with a
**24-hour cooldown** after each rebalance to avoid thrash. During the cooldown,
record out-of-range time; do not rebalance again.

**At rebalance** (example, in this order):
1. collect accrued fees (gas), 2. decrease liquidity / burn (gas), 3. swap the
residual token to re-centre (pool fee + price impact + slippage), 4. mint the new
position (gas), 5. reset the 24h cooldown.

Realise IL at that moment; the new position gets a new cost basis. Rebalance
executes at the **next block** after the trigger, not at the exact boundary.

**Alternatives (separate experiments, one variable at a time):** time-based
(e.g. weekly); drift-threshold (e.g. price reaches 80% of range width).

**Fees.** Collected but **not compounded** in the primary result. A compounded
variant is a separate experiment.

**Gas.** Measured Base L2 costs (median of real transactions), applied per action:
approve (once), mint, collect, decrease/burn, swap. Stress cases at **1.5× and
3×** measured gas. Ethereum mainnet appears only as a reference row.

**Rebalance swap cost.** Model price impact from the pool's constant-product
depth at the rebalance block, plus the pool's fee tier, plus a slippage
assumption. **Keep this separate from gas**; never fold one into the other.

---

## 5. PnL accounting (the only accepted format — invariant 3)

Every result row:

```
gross fee income          +$___
impermanent loss          −$___     (vs holding the same initial basket)
gas                       −$___
rebalance swap cost       −$___
──────────────────────────────────
net LP                    =$___
HODL benchmark            =$___
excess over HODL          =$___
```

An APR may appear only as a *diagnostic*, never as a result.

**Supporting diagnostics (not substitutes):** gross fee APR; fee income as % of
gross; IL as % of initial capital; gas + swap as % of fee income; time in range %;
number of rebalances; max drawdown of net LP and of HODL; top-5 rebalance-episode
share of net excess and of gross fees.

**Definitions.**

- `V_pos(t)` — position value from current token amounts at time-`t` prices.
- `F(t)` — accumulated fees, valued at accrual, held.
- `G(t)` — cumulative gas in USD.
- `S(t)` — cumulative rebalance swap cost in USD.
- `net LP(t) = V_pos(t) + F(t) − G(t) − S(t) − V_initial`.
- `HODL(t)` — initial basket held untouched, valued at time-`t` prices.
- `excess(t) = net LP(t) − (HODL(t) − V_initial)`.

**Benchmark (primary):** 50/50 by USD value at entry, untouched. **Secondary:**
same initial token amounts as the LP position. Do **not** use a rebalanced
benchmark as primary.

**Contributor concentration (inherited lesson 3).** Rank rebalance episodes by net
contribution. If the top five account for more than the entire net excess (i.e.
the rest is negative), the result is not a result.

---

## 6. Experiment matrix (one variable per experiment — invariant 8)

Run in this order; **stop and report at each step.** Add complexity only if the
simple result is ambiguous.

| Exp | Variable | Held fixed | Configs |
|---|---|---|---|
| 0 | Baseline accounting | — | 0.05% pool, ±2σ, boundary+24h, $5k, no compounding |
| 1 | Fee tier | range, rebalance, capital | 0.30% / 0.05% / 0.01% |
| 2 | Range width | fee tier, rebalance | ±1σ / ±2σ / ±4σ |
| 3 | Rebalance rule | fee tier, width | boundary / time / drift |
| 4 | Capital | everything else | $5k / $50k |
| 5 | Held-out | baseline only | Arbitrum 0.05%, Base WETH/cbBTC |

**Baseline is the pre-registered config.** Other configs are secondary. The
best-performing config must **not** be reported as *the* result post hoc.

**Logging.** Every config gets: ID, pool address, fee tier, range `k`, `h`,
rebalance rule, capital, cost assumptions, data window, git commit, timestamp. A
config not in `docs/EXPERIMENTS.md` is not allowed to run.

**Deflation (inherited lesson 6).** Report the number of configs tested. If a
config is selected as best, apply a multiple-testing adjustment (e.g. deflated
Sharpe) and say so.

---

## 7. Pre-registered gate (locked — invariant 7)

Evaluated on the **baseline config**, 12-month window, at **both** capital levels.

| Verdict | Criteria |
|---|---|
| **GO** | net excess over HODL ≥ **+10 pp**; positive in **≥ 2 of 3** non-overlapping four-month blocks; max drawdown ≤ HODL + **5 pp**; top-5 episodes < **50%** of net excess; still positive under **1.5× costs**. |
| **MAYBE** | +5 to +10 pp, or passes return but fails one robustness check. |
| **NO** | < +5 pp, negative, or fails at both capital levels. |

**Additional required findings:**
- The **break-even capital** at which gas + rebalance cost equals fee income.
- A block-bootstrap **90% CI** on daily excess (7-day blocks); report it, do not
  gate on it alone.
- **Per-block** results, not just the pooled total.

**Pre-registration.** The gate and baseline config are committed to
`docs/DECISIONS.md` (see the 2026-12-07 entry) **before** the first backtest. If
the gate proves wrong, record why in `DECISIONS.md`; do not move it.

---

## 8. Threats to validity

| Threat | Check |
|---|---|
| Lookahead | Rebuild state only from logs at/before each timestamp; never use current composition for a past position. |
| Survivorship | Universe from factory `PoolCreated`; as-of selection date fixed before performance is seen. |
| Selection / multiple testing | Baseline pre-registered; all configs logged; deflated result reported. |
| Unrealistic costs | Gas measured; swap cost modelled separately; 1.5×/3× stress. |
| Non-independence | State the three tiers share one price path; use held-out chain/pair. |
| Regime dependence | Three four-month blocks; reject a config that only works in one. |
| Data gaps / reorgs | Block-timestamp alignment; cross-check a second source; document gaps. |
| Execution / MEV | Rebalance at next block; price-impact and slippage modelled, not zero. |
| Smart-contract / depeg / exploit | Unpriced; state as a qualitative risk, not a PnL line. |
| Fee-accounting error | Simulator cross-checked against real `Collect` events. |
| Token order / decimals | Resolve token0/token1 and decimals on-chain. |

---

## 9. Phase-2 build spec (if the gate passes)

| Module | Responsibility |
|---|---|
| `src/pools.py` | factory enumeration, event ingestion, cache in `data/` |
| `src/state.py` | point-in-time tick/liquidity reconstruction (no future state) |
| `src/position.py` | v3 position math, fee accrual, IL |
| `src/benchmark.py` | HODL at identical entry/exit |
| `src/simulate.py` | event-driven simulation, rebalance rules, gas |
| `src/report.py` | full decomposition, drawdown, concentration, bootstrap |
| `src/validate.py` | cross-check against real `Collect` events |

Tests must include: a hand-computed v3 position at a fixed price; a hand-computed
IL for a known price move; and a simulator-vs-`Collect` reconciliation.

---

## 10. How to read these numbers (definition)

**pp = percentage point** — the arithmetic difference between two percentages, not
a relative change. HODL returning 20% and LP returning 30% is `+10 pp`. `+25%`
would mean a relative increase of a quarter, which is a different claim. The gate
uses pp so "beats HODL by 10 pp" is unambiguous.