# DEX LP Research

A pre-registered feasibility study for concentrated-liquidity LP on Uniswap v3:
**does net LP return beat simply holding the same two tokens, after fee income,
impermanent loss, gas, and rebalance costs?**

This is a research repository, not a trading system. No wallet, no signing, no
live component. Read-only public RPC only.

**Status (2026-12-20):** Phase A is accepted. Exact fee accrual passes **12/12**
real positions at 0.5% on a 200k-block snapshot (1,520 swaps, 0 liquidity
mismatches). E00 and the 12-month study snapshot are next. **No PnL figure or
chart yet.** Details in [`docs/STATUS.md`](docs/STATUS.md).

New here? [`docs/PROJECT_MAP.md`](docs/PROJECT_MAP.md) is the one-page visual map.

---

## The question

Most LP claims quote a fee APR and stop. The honest comparison is:

```text
net LP return = fee income − impermanent loss − gas − rebalance swap cost
benchmark     = holding the same initial basket, untouched
excess        = net LP return − benchmark return
```

An APR alone is not a result. Every figure must be decomposed in that order,
then compared with holding.

## Pre-registered gate

Fixed in [`docs/DECISIONS.md`](docs/DECISIONS.md) **before** any results are
seen. Evaluated on the baseline configuration `E00` over 2025-12-07 → 2026-12-07,
at $5k and $50k.

| Verdict | Criteria |
|---|---|
| **GO** | excess over HODL ≥ +10 pp; positive in ≥2 of 3 four-month blocks; max drawdown ≤ HODL +5 pp; top-5 episodes < 50% of excess; still positive at 1.5× costs |
| **MAYBE** | +5 to +10 pp, or passes return but fails one robustness check |
| **NO** | < +5 pp, negative, or fails at both capital levels |

`pp` is a percentage point, not a relative change.

## Pools

Primary set: Base WETH/USDC at three fee tiers, so the fee tier is the only
variable. Addresses verified on-chain against the factory.

| Fee tier | Pool | Address |
|---|---|---|
| 0.30% | Base WETH/USDC | `0x6c561b446416e1a00e8e93e221854d6ea4171372` |
| 0.05% (baseline) | Base WETH/USDC | `0xd0b53d9277642d899df5c87a3966a349a798f224` |
| 0.01% | Base WETH/USDC | `0xb4cb800910b228ed3d0834cf79d697127bbb00e5` |

Held-out, frozen until the gate is fixed: Arbitrum WETH/USDC 0.05% and Base
WETH/cbBTC.

## Current status

**Built:** JSON-RPC ingestion, Uniswap v3 event decoding, pool metadata and
factory resolution, point-in-time tick-liquidity reconstruction, Parquet cache
with manifest, CLI, and tests.

**Verified:** a live run on the 0.05% pool from its deployment block
**3,620,407** reproduces every `Swap.liquidity` over 100k blocks: **582 swaps,
0 mismatches**.

**Not accepted:** fee accrual. The provisional per-swap, post-swap-tick share
passed only 2 of 5 real positions at the 0.5% tolerance. Exact accrual requires
tick-walking or `feeGrowth` deltas; see
[`docs/DECISIONS.md`](docs/DECISIONS.md) (2026-12-09) and
[`docs/DATA_CONTRACT.md`](docs/DATA_CONTRACT.md) §6, §9.

## Quick start

Requires Python ≥ 3.12 and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
.venv/bin/python -m pytest

POOL=0xd0b53d9277642d899df5c87a3966a349a798f224

.venv/bin/python -m src.cli show-pool --pool "$POOL"
.venv/bin/python -m src.cli find-deployment --pool "$POOL"

# ingest a block range, reconstruct liquidity, validate against real LPs
.venv/bin/python -m src.cli ingest --pool "$POOL" --from-block 3620400 --to-block 3720400
.venv/bin/python -m src.cli reconstruct --pool "$POOL"
.venv/bin/python -m src.cli validate --pool "$POOL"
```

Use `--rpc <url>` or `BASE_RPC_URL` to point at another free Base endpoint.

## Data sources

Free public data only. Historical logs currently come from the Tenderly Base
gateway, which serves **1000-block** ranges; `publicnode` requires an archive
token and `drpc` caps free `eth_getLogs` at 100 blocks. Snapshots are written to
`data/` (gitignored) with `data/manifest.json` recording block hashes, file
hashes, RPC provider, and code commit.

## Method invariants

- **Point-in-time:** state is rebuilt from logs at or before each block; current
  pool composition is never used to evaluate a past position.
- **Survivorship:** the pool universe comes from factory creation logs, not
  today's top lists.
- **Full subtraction:** fees, IL, gas, and swap cost are reported separately,
  then net, then HODL.
- **Pre-registered gate:** fixed before results; never moved afterwards.
- **One variable per experiment:** fee tier, range width, and rebalance rule are
  separate experiments.
- **Log every configuration:** a config not in
  [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md) may not run.

## Repository layout

| Path | Purpose |
|---|---|
| `src/` | Phase A ingestion, event decoding, liquidity reconstruction, CLI |
| `tests/` | unit tests for price math, decoding, liquidity, fee accrual |
| `docs/` | status, decisions, feasibility plan, data contract, experiments, glossary |
| `data/` | cached snapshots, gitignored |

## Limitations

- No result yet. The gate has not been evaluated.
- Smart-contract, depeg, and exploit risk are not priced into PnL.
- Free RPC limits constrain how much history can be ingested per run.
- The fee-accrual method is provisional until tick-walking passes validation.
- Not investment advice.

## Author and license

Abdorreza Goodarzinick ([@GoodyNick](https://github.com/GoodyNick)).
MIT — see [`LICENSE`](LICENSE).
