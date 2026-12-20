# Glossary

Living lookup table for terms used in this repo. One to three lines per term:
what it means, and where it appears here. This is a reference, not a textbook.

## How to add an entry

1. **From any OpenCode session in this repo:** run `/glossary <term>`
   (e.g. `/glossary tick spacing`). It appends or updates the entry in a
   background child session, so the current conversation stays clean.
2. **By asking the agent:** "add `<term>` to the glossary".
3. **Manually:** append a row to the table below, or run

   ```sh
   printf '| %s | %s | %s |\n' "term" "one-sentence meaning" "where it appears" >> docs/GLOSSARY.md
   ```

Rules: one sentence for the meaning; point to the doc or section where it is
used; update the existing row instead of adding a duplicate.

## Terms

| Term | Meaning | Where it appears |
|---|---|---|
| AMM | Automated Market Maker: a pool that prices assets by a formula instead of an order book. | FEASIBILITY §1 |
| DEX | Decentralized exchange: swaps executed by smart contracts, with no custodian. | README |
| LP | Liquidity Provider: deposits tokens into a pool and earns a share of swap fees. | README, FEASIBILITY §1 |
| Concentrated liquidity | v3 feature: liquidity provided only inside a chosen price range, so it is denser and earns a larger fee share while in range. | FEASIBILITY §1, §4 |
| TVL | Total value locked: USD value of tokens in a pool; used for pool selection, never as a return. | FEASIBILITY §2 |
| L2 | Layer 2 rollup (Base, Arbitrum) where gas is cents rather than dollars. | FEASIBILITY §2 |
| Bip | One hundredth of a percent (0.01%); v3 fee tiers are quoted in hundredths of a bip. | DATA_CONTRACT §4 |
| Fee tier | Swap fee a pool charges (500 = 0.05%, 3000 = 0.30%), read on-chain via `fee()`. | DATA_CONTRACT §4 |
| Tick | Discrete price step in v3; `price = 1.0001^tick`. | DATA_CONTRACT §4 |
| Tick spacing | Minimum tick increment for a fee tier (1, 10, 60), setting range granularity. | DECISIONS (pool table), DATA_CONTRACT §4 |
| sqrtPriceX96 | v3's packed price: `price = (sqrtPriceX96 / 2^96)^2`, adjusted for token decimals. | DATA_CONTRACT §4 |
| Active liquidity (L) | Virtual liquidity currently in range at the current tick; fee share is `L_position / L_active`. | DATA_CONTRACT §6 |
| feeGrowthGlobal / feeGrowthOutside | v3's cumulative-fee-per-liquidity accounting, including periods when a position was out of range. | FEASIBILITY §3 |
| Range | The `[lower tick, upper tick)` interval in which a concentrated position earns fees. | FEASIBILITY §4 |
| In-range / out-of-range | In range the position earns fees; out of range it is 100% one token and earns zero. | FEASIBILITY §4 |
| Impermanent loss (IL) | LP value minus holding the same initial basket: the cost of the AMM's forced trades along a price move. | FEASIBILITY §5 |
| HODL benchmark | Holding the initial basket untouched; primary is 50/50 by USD value at entry. | FEASIBILITY §5 |
| Rebalance | Withdraw, swap the residual token, and re-mint the range around the new price. | FEASIBILITY §4 |
| Gas | On-chain transaction cost; measured per action and stress-tested at 1.5× and 3×. | FEASIBILITY §4 |
| Slippage | Execution price worse than quoted; modelled separately from gas. | FEASIBILITY §4 |
| MEV | Maximal extractable value: ordering/arbitrage profit taken by others; a rebalance risk. | FEASIBILITY §8 |
| Point-in-time | Using only state at or before the evaluated block/timestamp; the DEX analogue of no lookahead. | AGENTS invariant 5 |
| Survivorship | Keeping dead, exploited, or delisted pools in the universe; selecting today's survivors is a bias. | AGENTS invariant 6 |
| pp | Percentage point: the arithmetic difference between two percentages, not a relative change. | FEASIBILITY §10 |
| σ (sigma) | Standard deviation of log returns; range width uses trailing 30-day σ scaled to the horizon. | FEASIBILITY §4 |
| Swap event | Pool event carrying amounts, `sqrtPriceX96`, active liquidity, and tick; the atom of fee accrual. | DATA_CONTRACT §3 |
| Mint / Burn event | Add or remove liquidity; used to reconstruct tick liquidity. | DATA_CONTRACT §6 |
| Collect event | An LP claiming accrued fees; the validation target for the simulator. | DATA_CONTRACT §9 |
| NFPM (position manager) | Nonfungible Position Manager: the contract that holds each v3 position as an NFT, so positions are identified by `tokenId` rather than by owner, emitting `IncreaseLiquidity`/`DecreaseLiquidity`/`Collect`. | DATA_CONTRACT §3, §9, DECISIONS (per-`tokenId` validation), `src/nfpm.py` |
| Break-even capital | Position size at which gas plus swap cost equals fee income. | FEASIBILITY §7 |
| Deflation / multiple testing | Adjusting a reported result for the number of configurations tried. | AGENTS inherited lessons |
| Top-5 concentration | Share of net PnL from the five largest contributors; a red flag if it exceeds the total. | FEASIBILITY §5 |
| Pre-registered gate | Pass/fail criteria fixed before any results are seen. | FEASIBILITY §7 |
| Fee APR | Gross annualized fee income divided by capital; a diagnostic, never a result. | FEASIBILITY §5 |
| RPC | Remote procedure call endpoint (here a free, rate-limited public one) used to read chain logs and block data during ingestion only, never in the analysis path. | FEASIBILITY §2 (data sources), DATA_CONTRACT §5, §7 |
| Factory | The chain-specific Uniswap v3 contract that creates pools and resolves them via `getPool(token0, token1, fee)`, emitting `PoolCreated`. | DATA_CONTRACT §2, §3 (Factory), FEASIBILITY §2 |
| Parquet | Columnar file format used for the cached event tables. | DATA_CONTRACT §7 |
| Manifest | JSON record of a snapshot's block range, hashes, RPC provider, and code commit. | DATA_CONTRACT §7 |
