# DEX LP Research

A pre-registered feasibility study for concentrated-liquidity LP on Uniswap v3:
**does net LP return beat simply holding the same two tokens, after fee income,
impermanent loss, gas and rebalance costs?**

Short answer, for the one configuration that was fixed before any computation:
**no — +4.21 percentage points, which fails the pre-registered gate.**

![E00: net LP vs HODL](docs/e00_net_vs_hodl.png)

[One-page PDF summary](docs/E00_onepager.pdf) · [Thread write-up](docs/THREAD.md) ·
[How the arithmetic is checked](#why-the-arithmetic-is-credible)

Research repository, not a trading system. No wallet, no signing, no live
component. Read-only public RPC.

---

## The result

Baseline `E00`, fixed on 2026-12-07 and never moved: Base WETH/USDC **0.05%**,
range ±2σ of trailing-30-day volatility, rebalance on range exit with a 24-hour
cooldown, fees collected and **not** compounded. Window 2025-12-07 →
2026-12-07, blocks 39,138,126 → 67,056,126. WETH fell 3,040 → 1,431 (−53%).

| line | $5,000 | $50,000 |
|---|---|---|
| gross fee income | **+$1,053.16** | **+$10,445.24** |
| impermanent loss | **−$840.39** | **−$8,455.46** |
| gas | −$0.04 | −$0.04 |
| rebalance swap cost | −$2.19 | −$74.55 |
| **excess over HODL** | **+$210.55 (+4.21 pp)** | **+$1,915.20 (+3.83 pp)** |
| net LP | −22.25% | −22.63% |
| HODL, 50/50 at entry | −26.46% | −26.46% |

The decomposition identity is exact: `excess = fees − IL − gas − swap cost`, and
`net LP = capital + HODL return + excess`. The identity is asserted in the tests.

**Verdict: NO.** +4.21 pp is below the +5 pp floor, and the result is not
durable. The five best days carry **165%** of the total excess — remove them and
the year is a loss. The 90% block-bootstrap CI is **−9.6 to +16.2 pp**, which
contains zero. Per four-month block: −0.10 / +3.98 / +0.33 pp.

What fails is not "LP is unprofitable" but the unconditional claim that an LP
position beats holding the same tokens. The fee income is real (21% gross APR);
it is offset by impermanent loss in a trending year, and what survives is a
volatility-day effect too small and too concentrated to clear the bar.

## Why the arithmetic is credible

- **Point-in-time state.** The pool's tick distribution at the window start
  (1,909 initialized ticks) was read from archive `eth_call`, not inferred from
  logs — the pool's `Initialize` predates the window. Self-check: the prefix sum
  of `liquidityNet` at the entry tick equals `slot0.liquidity` **exactly**
  (6,202,128,473,200,435,327).
- **Fee accrual validated against reality.** The tick-walking model reproduces
  **12 of 12** real positions' on-chain `Collect` amounts within 0.5% on a
  200k-block snapshot, after fixing a `zeroForOne` boundary bug that had
  understated token0.
- **Complete data.** 10,584,910 `Swap` logs and 1,815,147 state events, 280
  contiguous parts each, no gaps.
- **Measured gas**, not assumed: medians from real receipts (mint 588,641 ·
  burn 359,740 · collect 363,376 · swap 140,733 gas units at ~0.006–0.010 gwei).

## Pre-registered gate

Fixed in [`docs/DECISIONS.md`](docs/DECISIONS.md) before any results were seen.

| Verdict | Criteria |
|---|---|
| **GO** | excess ≥ +10 pp; positive in ≥2 of 3 four-month blocks; max drawdown ≤ HODL +5 pp; top-5 episodes < 50% of excess; still positive at 1.5× costs |
| **MAYBE** | +5 to +10 pp, or passes return but fails one robustness check |
| **NO** | < +5 pp, negative, or fails at both capital levels |

| criterion | E00 |
|---|---|
| excess ≥ +10 pp | ✗ (+4.21) |
| 2 of 3 blocks positive | ✓ (−0.10 / +3.98 / +0.33) |
| drawdown ≤ HODL +5 pp | ✓ (−30.3% vs −31.7%) |
| top-5 < 50% of excess | ✗ (165% on days; the episode metric degenerates at 2 rebalances) |
| positive at 1.5× costs | ✓ (+4.21) |

`pp` is a percentage point, not a relative change.

## Reproduce

Requires Python ≥ 3.12 and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
.venv/bin/python -m pytest        # 39 tests

POOL=0xd0b53d9277642d899df5c87a3966a349a798f224

# 1. window-start state (archive eth_call: slot0, tickBitmap, ticks)
.venv/bin/python -m src.cli snapshot --pool $POOL --block 39138126

# 2. window logs, resumable
.venv/bin/python -m src.cli ingest-parallel --pool $POOL \
  --from-block 39138126 --to-block 67056126 --events Swap \
  --chunk 10000 --workers 4 --out data/e00_swap
.venv/bin/python -m src.cli ingest-parallel --pool $POOL \
  --from-block 39138126 --to-block 67056126 \
  --events Mint,Burn,Flash,Collect,Initialize --out data/e00_state

# 3. measured gas, then the simulation and the gate
.venv/bin/python -m src.cli e00 --pool $POOL \
  --from-block 39138126 --to-block 67056126 --out data/e00_run
```

`data/` is gitignored; the run artefacts are `data/e00_run/e00.json`,
`equity_5000.csv`, `equity_50000.csv`.

## Run it on any pool

The same pipeline works on any Uniswap v3 pool. `report` fetches what it needs
(resumable), simulates, applies the gate, and renders the PDF:

```bash
.venv/bin/python -m src.cli report --chain base \
  --pool 0x6c561b446416e1a00e8e93e221854d6ea4171372 \
  --from-block 39138126 --to-block 67056126 \
  --k 2 --client "Example DAO" --ingest --out data/report_030
```

Outputs: `e00.json` (decomposition, gate, bootstrap CI), `equity_*.csv`,
`net_vs_hodl.png`, and `report_<pool>.pdf`. Logs land in
`data/ingest/{swap,state}/` and are reused on every later run, so a second
configuration on the same pool is simulation-only (about 3 minutes).

## Method invariants

- **Full subtraction.** Fees, IL, gas and swap cost are separate lines, then net,
  then HODL. An APR alone is not a result.
- **Point-in-time or nothing.** A past position is never evaluated with current
  pool composition.
- **Pre-registered gate.** Written before results; not moved afterwards, including
  when the result was close to a boundary.
- **One variable per experiment.** Fee tier, range width, rebalance rule and
  capital are separate experiments in [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md).
- **Survivorship.** The pool universe comes from factory creation logs, not
  today's rankings.

## Limitations

- One pool, one year, one market regime: WETH fell 53%, which flatters neither
  LP nor HODL and stresses both.
- The three fee tiers share one price path, so they are not independent samples.
  Held-out pools (Arbitrum 0.05%, Base WETH/cbBTC) are frozen and not yet run.
- Smart-contract, depeg and exploit risk are stated as qualitative risks, not
  priced into PnL.
- Gas medians come from whole transactions and therefore include router overhead;
  this overstates our cost slightly, which is the conservative direction.
- Historical logs for the full window were fetched with an Alchemy pay-as-you-go
  key (one-off, cents) after free endpoints proved rate- or range-limited. This
  is the only departure from the free-data rule, and it is recorded.
- Not investment advice.

## Layout

| Path | Purpose |
|---|---|
| `src/snapshot.py` | window-start `slot0` / `tickBitmap` / `ticks` capture |
| `src/ingest_parallel.py` | resumable parallel log ingestion |
| `src/state.py` | tick-liquidity reconstruction, tick-walk fee accrual |
| `src/position.py` | v3 position math and IL |
| `src/simulate.py` | event-driven simulation, rebalances, gas, swap cost |
| `src/report.py` | decomposition, drawdown, bootstrap, gate |
| `src/pipeline.py` | one path from logs to gate for any pool |
| `docs/` | plan, status, decisions, data contract, experiments |
| `docs/OFFERS.md` | what the study is sold as, and at what price |

## Author and license

Abdorreza Goodarzinick ([@GoodyNick](https://github.com/GoodyNick)).
MIT — see [`LICENSE`](LICENSE).
