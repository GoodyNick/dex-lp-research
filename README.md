# DEX LP Research

**Measuring what a liquidity position actually returns after fees, impermanent
loss, gas and rebalance cost — then comparing it with simply holding the tokens.**

A year-long test on Base WETH/USDC 0.05%, with the pass/fail gate written down
before the run, came out at **+0.85 pp over HODL and failed that gate** (corrected for the
pool's mid-window protocol-fee switch; see Limitations). The
engine behind it is general: any Uniswap v3 pool, any window, any range rule,
reproducible from a commit.

It is used for three jobs: auditing a claimed LP return, modelling a proposed
position before a treasury commits capital, and attributing an incentive
program's spend to net return rather than to impermanent loss.

![E00: net LP vs HODL](docs/e00_net_vs_hodl.png)

[One-page PDF summary](docs/E00_onepager.pdf) · [The raw numbers](examples/e00/e00.json) ·
[Thread write-up](docs/THREAD.md) · [How the arithmetic is checked](#why-the-arithmetic-is-credible)

Research repository, not a trading system. No wallet, no signing, no live
component. Read-only public RPC.

> **Available for hire — LP and incentive audits.** I rebuild a proposed or
> existing Uniswap v3 position point-in-time and report fees, impermanent
> loss, gas and rebalance cost separately, then net, then versus holding —
> with the pass/fail gate agreed before the run. Fixed-price one-pool study
> $250–500; incentive-program audit $1,500–3,000; monthly monitoring retainer
> $500–1,500. Details and scope: [`docs/OFFERS.md`](docs/OFFERS.md).
> Sample deliverable: [one-page PDF](docs/E00_onepager.pdf).
> Contact: [Telegram](https://t.me/GoodyNick) · [Email](mailto:a.goodarzinick@gmail.com)

---

## The result

Baseline `E00`, fixed on 2026-12-07 and never moved: Base WETH/USDC **0.05%**,
range ±2σ of trailing-30-day volatility, rebalance on range exit with a 24-hour
cooldown, fees collected and **not** compounded. Window 2025-12-07 →
2026-12-07, blocks 39,138,126 → 67,056,126. WETH fell 3,040 → 1,431 (−53%).

| line | $5,000 | $50,000 |
|---|---|---|
| LP-claimable fee income | **+$885.08** | see `e00.json` |
| impermanent loss | **−$840.39** | **−$8,455.46** |
| gas | −$0.04 | −$0.04 |
| rebalance swap cost | −$2.19 | −$74.55 |
| **excess over HODL** | **+$42.46 (+0.85 pp)** | **+0.51 pp** |
| HODL, 50/50 at entry | −26.46% | −26.46% |

Corrected run 2026-12-23 with the protocol-fee schedule modelled
(`((39138126, 0, 0), (43005493, 4, 4))`); it supersedes the originally
published +4.21 pp, which credited LPs with gross fees after the protocol
began taking 1/4. Full decomposition for both capitals is in the corrected
`examples/e00/e00.json`.

The decomposition identity is exact: `excess = fees − IL − gas − swap cost`, and
`net LP = capital + HODL return + excess`. The identity is asserted in the tests.

**Verdict: NO.** +0.85 pp is below the +5 pp floor, only 1 of 3 four-month
blocks is positive, and concentration fails (top-5 share ≈100% of excess).
At 1.5× costs excess is still +0.85 pp — costs are not what kills it; the
gross effect is simply too small.

What fails is not "LP is unprofitable" but the unconditional claim that an LP
position beats holding the same tokens. The fee income is real (21% gross APR);
it is offset by impermanent loss in a trending year, and what survives is an
effect too small and too concentrated to clear the bar.

## Where this sits

The aggregate finding is **confirmatory, not novel**. Nobody should buy the
sentence "LP fees can lose to divergence"; three independent bodies of work
already say it:

| Work | Scope | What it establishes |
|---|---|---|
| [Bitquery, Oct 2026](https://www.bitquery.io/investigations/uniswap-v3-lp-returns) | 8 busiest Ethereum v3 pools, 12 months | LPs collected $41.6M in fees and still finished $20.4M behind holding |
| [Fee APR ranks liquidity pools backwards, Oct 2026](https://www.researchsquare.com/article/rs-11118453/v1) | 62 v3 pools on 3 chains, 37 weeks | once loss-versus-rebalancing is netted out, fee APR orders pools close to the reverse of net profitability |
| [Revert Finance](https://docs.revert.finance/revert/position-analytics/how-revert-measures-performance) | live, per position | what *your existing position* did versus HOLD, including divergence PnL |

What this repository adds is different in kind, not in insight:

1. **A counterfactual, not a post-mortem.** The question is what a *proposed*
   rule — this range, this rebalance trigger, this capital — would have returned
   over a fixed window, not what someone's existing position happened to do.
2. **A gate committed before the run.** `docs/DECISIONS.md` fixes the pass/fail
   criteria, and the verdict is reported against them even when the margin is
   one percentage point.
3. **Arithmetic checked against the chain.** Fee accrual reproduces 12 of 12 real
   positions' on-chain `Collect` amounts within 0.5% from deployment and 20 of 20
   in-window; the entry tick state is read from archive `eth_call` and satisfies
   an exact liquidity identity.
4. **Reproducibility per pool.** One command takes a pool address and a window to
   a decomposition and a PDF, from a pinned commit. That is what an audit of
   somebody else's claim requires, and what a live dashboard cannot provide.

## What this is not

- **Not a dashboard.** Revert does live position analytics better and for free.
  This is slower, wider and defensible: a written decomposition with a gate.
- **Not a prediction.** No forecast, no signal, no claim about next year.
- **Not a panel study.** One pool and one rule at a time, so the result can be
  attributed rather than averaged.
- **Not investment advice.**

## Why the arithmetic is credible

- **Point-in-time state.** The pool's tick distribution at the window start
  (1,909 initialized ticks) was read from archive `eth_call`, not inferred from
  logs — the pool's `Initialize` predates the window. Self-check: the prefix sum
  of `liquidityNet` at the entry tick equals `slot0.liquidity` **exactly**
  (6,202,128,473,200,435,327).
- **Fee accrual validated against reality.** The tick-walking model reproduces
  **12 of 12** real positions' on-chain `Collect` amounts within 0.5% on a
  from-deployment snapshot, and **20 of 20** positions within 0.5% on the
  last 30 days of the E00 window itself (`validate-window`, blocks
  65,760,126 → 67,056,126, protocol-fee schedule `((65760126, 4, 4),)`).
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
| excess ≥ +10 pp | ✗ (+0.85) |
| 2 of 3 blocks positive | ✗ (1 of 3) |
| drawdown ≤ HODL +5 pp | ✓ |
| top-5 < 50% of excess | ✗ (≈100%) |
| positive at 1.5× costs | ✓ (+0.85) |

`pp` is a percentage point, not a relative change.

## Reproduce

Requires Python ≥ 3.12 and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
.venv/bin/python -m pytest        # 50 tests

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
- **Protocol fee, corrected.** The pool's Uniswap v3 protocol fee
  (`slot0.feeProtocol = 0x44`, 1/4 of swap fees per side) switched on at
  block 43,005,493 (2026-03-06), inside the E00 window. The originally
  published run did not subtract it and overstated excess as +4.21 pp; the
  in-window validation failure it caused (computed fees a systematic 4/3×
  claimed, 1 of 20) is how it was caught. The schedule is now modelled end
  to end, in-window validation passes **20/20 within 0.5%**, and the
  corrected excess is **+0.85 pp** ($5k) / **+0.51 pp** ($50k) — verdict NO,
  strengthened. See `docs/DECISIONS.md`.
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
| `docs/AUDIT_RUNBOOK.md` | how a client engagement runs, including the red lines |
| `examples/e00/` | the committed run artefacts behind the table above |

## Author and license

Abdorreza Goodarzinick ([@GoodyNick](https://github.com/GoodyNick)).
MIT — see [`LICENSE`](LICENSE).
