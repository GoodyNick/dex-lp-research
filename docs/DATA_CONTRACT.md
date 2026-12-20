# Data contract — ingestion ↔ simulation

**Status:** active. This is the interface freeze between `src/pools.py` (ingestion)
and `src/state.py` / `src/simulate.py` (reconstruction and simulation). Freeze it
**before** writing code; a change to this document is a change to the study and
must be recorded in `docs/DECISIONS.md`.

The goal is that a second person can build the ingestion layer from this document
alone, and that the simulator can never accidentally read future pool state.

---

## 1. Scope

- **Chains:** Base (primary), Arbitrum (held-out only).
- **Pools:** the three Base WETH/USDC tiers and the two held-out pools named in
  `docs/FEASIBILITY.md` §2. Addresses are resolved from the factory, not hardcoded
  by trust; the verified values are recorded in `docs/DECISIONS.md`.
- **Window:** 2025-12-07 00:00 UTC → 2026-12-07 00:00 UTC.
- **Data:** on-chain event logs only, from free public RPCs. No paid indexers, no
  candles as a substitute for tick state.
- **Out of scope:** the current pool composition, live RPC in the analysis path,
  and any data source that cannot be pinned to a block.

---

## 2. Chain and factory anchors

| Chain | Factory | Notes |
|---|---|---|
| Base | `0x33128a8fC17869897dcE68Ed026d694621f6FDfD` | V3 factory for Base |
| Arbitrum | `0x1F98431c8aD98523631AE4a59f267346ea31F984` | canonical mainnet V3 factory |

Factory address is **chain-specific**. Every pool must resolve back to
`getPool(token0, token1, fee)` on that chain's factory; a pool that does not is
non-canonical and must not enter the study (log it and stop).

---

## 3. Event schema

Ingest these events. Derive topic0 by `keccak(signature)` at ingestion time and
assert it against the known signature; do not copy an unverified hash.

### Factory

```
PoolCreated(address indexed token0, address indexed token1, uint24 indexed fee,
            int24 tickSpacing, address pool)
```

### Pool

```
Initialize(uint160 sqrtPriceX96, int24 tick)

Mint(address sender, address indexed owner,
     int24 indexed tickLower, int24 indexed tickUpper,
     uint128 amount, uint256 amount0, uint256 amount1)

Burn(address indexed owner,
     int24 indexed tickLower, int24 indexed tickUpper,
     uint128 amount, uint256 amount0, uint256 amount1)

Swap(address indexed sender, address indexed recipient,
     int256 amount0, int256 amount1,
     uint160 sqrtPriceX96, uint128 liquidity, int24 tick)

Collect(address indexed owner, address indexed recipient,
        int24 indexed tickLower, int24 indexed tickUpper,
        uint128 amount0, uint128 amount1)

Flash(address indexed sender, address indexed recipient,
      uint256 amount0, uint256 amount1, uint256 paid0, uint256 paid1)
```

For cross-checking real positions, also ingest the position-manager events:

```
IncreaseLiquidity(uint256 indexed tokenId, uint128 liquidity,
                  uint256 amount0, uint256 amount1)
DecreaseLiquidity(uint256 indexed tokenId, uint128 liquidity,
                  uint256 amount0, uint256 amount1)
Collect(uint256 indexed tokenId, address recipient,
        uint256 amount0, uint256 amount1)
```

(Use the nonfungible position manager used by the pool's deployment; verify its
address on-chain and record it.)

---

## 4. Normalization rules

**Token order and decimals.** Read `token0()`, `token1()`, and `decimals()` for
both tokens at ingestion. Never assume order from symbols. On these pools token0
= WETH, token1 = USDC; WETH has 18 decimals, USDC has 6.

**Price.** From `sqrtPriceX96`:

```
raw   = (sqrtPriceX96 / 2^96)^2          # token1_raw per token0_raw
price = raw * 10^(dec0 - dec1)           # token1 human per token0 human
```

For WETH/USDC this is USDC per WETH. Store the price as `float64` for analysis
and keep the raw `sqrtPriceX96` as a decimal string.

**Tick.** Use the `tick` field from `Swap`. Assert
`-887272 <= tick <= 887272`. Do not recompute it for fee logic; use it to decide
in-range.

**Fee tier.** `fee()` is in hundredths of a bip: `500` = 0.05%, `3000` = 0.30%.
The fraction is `fee / 1e6`. Read it from the pool; do not trust the label.

**Amounts.** `Swap.amount0` / `amount1` are the pool's balance deltas: positive =
the pool received, negative = the pool paid out. The input side is the positive
amount. For an exact-input or exact-output swap:

```
fee_amount_in_input_token = amountIn * fee / 1e6
```

where `amountIn` is the positive amount. Store fees per token, not a single USD
number, so they can be valued at accrual time.

**Timestamps.** Use the block header timestamp (UTC seconds), not the RPC wall
clock. Store it on every row.

---

## 5. Ingestion rules

- Fetch logs in **block ranges**; paginate by the RPC's `eth_getLogs` limit.
  Never request the whole window in one call.
- Record `from_block`, `to_block`, and the `to_block` hash in the manifest.
- **Reorgs:** store `block_hash` per block. On re-ingest, compare hashes from the
  tip backwards; on a mismatch, drop rows from the divergence point and refetch.
  Use `finalized`/`safe` block tags where the RPC supports them, otherwise wait
  a fixed confirmation depth (document the depth per chain).
- **Gaps:** if the observed block span is missing more than **0.1%** of blocks,
  stop and report. Do not interpolate.
- **Duplicates:** deduplicate on `(tx_hash, log_index, event_type)`; a duplicate
  is a bug, not a feature.
- **Ordering:** sort strictly by `(block_number, log_index)`.
- **RPC failures:** retry with backoff; if a range still fails after 3 attempts,
  record it as missing and continue only if the gap threshold holds.

---

## 6. Reconstruction algorithm

Process events in `(block_number, log_index)` order.

1. **Tick liquidity.** Maintain a map `tick -> liquidity_delta`:
   - `Mint`: `+amount` at `tickLower`, `-amount` at `tickUpper`.
   - `Burn`: `-amount` at `tickLower`, `+amount` at `tickUpper`.
   Do not apply a Mint/Burn retroactively; apply at its event position.

2. **Active liquidity.** For every `Swap`, the event's `liquidity` field is the
   authoritative active liquidity **after** the swap. Use it to check the
   reconstructed tick state; a persistent mismatch is a stop condition. Do not
   use the post-swap `liquidity` alone for fee accrual (see item 4).

3. **In-range test.** A position with `[lower, upper)` earns fees on the portion
   of a swap that executes while the price is inside the range. A swap can move
   the price across several ticks, so the fee must be split across the traversed
   tick ranges, not applied wholesale at the post-swap tick.

4. **Fee accrual (exact).** For each swap, walk the price from the pre-swap
   `sqrtPriceX96` (previous swap or `Initialize`) to the post-swap
   `sqrtPriceX96`, using the reconstructed tick liquidity to split the swap's
   fee across the traversed segments. Credit each segment's fee as

   ```
   fee_segment * L_position / L_active_segment
   ```

   for segments whose tick range intersects the position. Alternative: use
   `feeGrowthGlobal`/`feeGrowthInside` deltas at position boundaries.

   **Provisional method, rejected:** crediting `L_position / post_swap_liquidity`
   once per swap at the post-swap tick. It failed real-position validation
   (2/5 within 0.5%; see `docs/DECISIONS.md`, 2026-12-09). Do not use it for the
   gate.

5. **Position lifetime.** A simulated position accrues only from its entry block
   to its exit/rebalance block. A real position for validation accrues from its
   `IncreaseLiquidity` to its `DecreaseLiquidity`/`Collect`.

6. **Fee valuation.** Value fees at the price of the accrual block and hold them;
   do not compound in the primary result.

---

## 7. Cache format

All caches live under `data/` (gitignored). Use Parquet for tables and JSON for
metadata. Python: `pandas`/`pyarrow`; keep `uint256` values as decimal strings.

```
data/
  manifest.json
  raw/{chain}/{pool}/{event_type}.parquet
  norm/{chain}/{pool}/
    meta.json
    events.parquet
    swaps.parquet
    liquidity.parquet
  derived/{chain}/{pool}/...
```

**`norm/swaps.parquet` columns**

| Column | Type | Notes |
|---|---|---|
| `block_number` | uint64 | |
| `block_hash` | string | reorg check |
| `block_timestamp` | int64 | UTC seconds |
| `tx_hash` | string | |
| `log_index` | uint32 | |
| `tick` | int32 | from event |
| `sqrt_price_x96` | string | decimal integer |
| `liquidity` | string | decimal integer |
| `amount0` | string | signed decimal integer |
| `amount1` | string | signed decimal integer |
| `price` | float64 | token1 per token0, human units |
| `fee0` | float64 | input-side fee in token0, if amount0 > 0 |
| `fee1` | float64 | input-side fee in token1, if amount1 > 0 |

**`meta.json`** records: chain, pool, token0, token1, decimals, fee, tick spacing,
creation block, ingestion block range, RPC provider, code commit.

---

## 8. Data-quality checks (fail loudly)

Run before any analysis and store the results in the manifest.

1. No duplicate `(tx_hash, log_index, event_type)`.
2. `block_number` non-decreasing; `block_timestamp` non-decreasing.
3. Every `liquidity >= 0`; every `tick` in range; every `sqrt_price_x96 > 0`.
4. Reconstructed active liquidity agrees with each `Swap.liquidity` (allow zero
   mismatch; a mismatch is a stop).
5. Sum of `Mint`/`Burn` deltas equals the change in active liquidity across tick
   crossings.
6. Price continuity: flag any single-swap log move beyond a configured threshold
   (e.g. 50%) and inspect; do not silently drop it.
7. Daily volume from logs agrees with DeFiLlama/GeckoTerminal within ±5%; a larger
   gap is a stop.
8. Snapshot hash: `sha256` of each Parquet file plus the block hash at `to_block`.

---

## 9. Validation against real positions

Before any strategy result is reported:

- Choose at least **10 real positions per pool** with a clean
  increase → hold → collect → decrease lifecycle, identified by the position
  manager's `tokenId` — **not** by `(owner, ticks)`, which merges multiple NFTs
  and pre-window positions.
- Replay each from logs using the same code path as the simulator.
- Compare simulated fees against the `Collect` transfer. The transfer includes
  principal credited by `DecreaseLiquidity`/`Burn`, so subtract that principal
  before comparing; otherwise a principal return looks like a fee.
- Tolerance: `max(0.5% relative, 1e-6 absolute)` per token. If any position fails,
  **stop** and fix the accounting. Do not report strategy results with a failing
  validation.

**Known result (2026-12-20):** tick-walking is implemented. On the 100k-block
from-deployment snapshot, **3 of 5** positions pass at this tolerance; token1
fees match to ~0.002%, while token0 remains low. Free historical `eth_call` is
available (thirdweb/drpc/blastapi), so this is not a data-access block. The
likely cause is that this validator groups by `(owner, ticks)` and merges
multiple NFT `tokenId`s; validate per `tokenId` before judging the tick-walk.
Phase A is not accepted until this passes.

This is the invariant-5 check: if the simulator cannot reproduce what real LPs
actually collected, its number for a hypothetical position is not evidence.

---

## 10. Reproducibility

Every run reads a **snapshot**, not live RPC:

- `data/manifest.json`: chain, pool, `from_block`, `to_block`, `to_block_hash`,
  RPC provider, ingestion time, row counts, per-file `sha256`, code commit.
- The analysis records the manifest hash in its output.
- Re-running against the same snapshot must produce identical numbers; a
  difference is a bug or an undocumented change.

---

## 11. Stop conditions

Stop and write to `docs/DECISIONS.md` if any of these occur:

- a pool does not resolve to the factory's `getPool`;
- reconstructed liquidity disagrees with `Swap.liquidity`;
- the block gap exceeds 0.1%;
- volume disagrees with the external cross-check by more than 5%;
- real-position validation fails;
- the snapshot is not reproducible.

A study that proceeds past one of these is not point-in-time and not reportable.
