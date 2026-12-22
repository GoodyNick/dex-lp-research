# Experiment log

Pre-registered configurations. **A config not listed here may not run.** Newest
last. When a config is run, update its row: fill in the commit and set
`status` = `done` and record the result in `docs/FEASIBILITY.md` §6.

Every config is a separate row because invariant 8 ("one variable per
experiment") means each row differs from its neighbour by exactly one knob.

Columns:

| ID | pool | tier | k | h | rebalance | capital | costs | window | commit | status |
|---|---|---|---|---|---|---|---|---|---|---|

`tier` is the fee basis points (3000 = 0.30%, 500 = 0.05%, 100 = 0.01%).

Pre-registered on 2026-12-07. Window is 2025-12-07 → 2026-12-07 unless noted.

---

<!-- E00 is the locked baseline (gate is evaluated on it). Do not renumber. -->

| E00 | Base WETH/USDC 0.05% `0xd0b5…f224` | 500 | 2 | 30d | boundary + 24h | $5k | measured | 2025-12-07..2026-12-07 | `10b0347` | **done: NO — +4.21 pp (+3.83 pp at $50k)** |
| E01 | Base WETH/USDC 0.30% `0x6c56…1372` | 3000 | 2 | 30d | boundary + 24h | $5k | measured | same | — | planned |
| E02 | Base WETH/USDC 0.01% `0xb4cb…00e5` | 100 | 2 | 30d | boundary + 24h | $5k | measured | same | — | planned |
| E03 | Base WETH/USDC 0.05% `0xd0b5…f224` | 500 | 1 | 30d | boundary + 24h | $5k | measured | same | — | planned |
| E04 | Base WETH/USDC 0.05% `0xd0b5…f224` | 500 | 4 | 30d | boundary + 24h | $5k | measured | same | — | planned |
| E05 | Base WETH/USDC 0.05% `0xd0b5…f224` | 500 | 2 | 30d | time (weekly) | $5k | measured | same | — | planned |
| E06 | Base WETH/USDC 0.05% `0xd0b5…f224` | 500 | 2 | 30d | drift (80% width) | $5k | measured | same | — | planned |
| E07 | Base WETH/USDC 0.05% `0xd0b5…f224` | 500 | 2 | 30d | boundary + 24h | $50k | measured | same | — | planned |

<!-- Held-out configs. Frozen: must NOT run until the gate (E00) is resolved. -->

| E08 | Arbitrum WETH/USDC 0.05% `0xc696…e8d0` | 500 | 2 | 30d | boundary + 24h | $5k | measured | same | — | frozen (held-out) |
| E09 | Base WETH/cbBTC 0.05% (as-of resolution) | 500 | 2 | 30d | boundary + 24h | $5k | measured | same | — | frozen (held-out) |

<!-- Add rows here for any further config tried — e.g. fee compounding, h = 7d/90d,
1.5×/3× cost stress. A config not logged before running is invalid. -->