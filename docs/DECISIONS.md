# Decisions log

Append-only. Newest last.

---

## 2026-12-05 — Inherited conclusions from `freqai-custom-models`

The project was started after a three-month FreqAI study that ended in an
out-of-sample failure. These findings are carried over because they transfer;
the code does not.

**1. Gross is not net.** In the FreqAI strategy, fees consumed 77–83% of gross
profit while the signal itself was statistically real. The analogous risk here is
quoting fee APR while ignoring impermanent loss and gas. Every number in this
project will be decomposed before it is reported.

**2. A real signal can still be untradeable.** Per-window IC was 0.16 with
p=0.001 and the strategy still lost money on unseen data. Here: a pool can have a
genuinely high fee APR and still underperform holding.

**3. Concentration is a red flag.** In every period, the top five trades
accounted for more than the entire profit. Check the top-contributor share of any
LP result before trusting the total.

**4. Parameter optima that move between regimes are noise.** Rank thresholds and
stop widths disagreed between bull and bear periods there. Range width and
rebalance frequency will be tested across different market conditions here, and a
setting that only works in one regime will be rejected.

**5. Leakage hides in the boring parts.** There, a feature subtracted the mean of
the entire data slice. Here, the equivalent is evaluating a past position with a
pool composition that includes future state, or selecting pools by today's TVL.

**6. Deflate for trials.** Every configuration tested is logged, so the reported
result can be adjusted for the search that produced it.

**7. Structure beats prediction.** The most promising directions identified at
the end of that project were structural (fee income, calendar events), not
forecasting. LP is attractive precisely because the return source is fee income,
not a price prediction.

## 2026-12-05 — Project started

**Decision:** pursue DEX concentrated-liquidity LP as the next candidate, in a
separate repository.

**Why:** it is latency-tolerant (unlike CEX market making), uses the owner's DeFi
background, needs no prediction, and can be evaluated with free public data.

## 2026-12-07 — Pool set verified on-chain; one correction

**Decision:** lock the Base WETH/USDC three-tier set and the held-out set below,
and record the on-chain verification performed for this plan.

All addresses were checked live on 2026-12-07: `fee()`, `token0()`/`token1()`,
and `getPool(token0, token1, fee)` against the chain's factory. Token order is
**token0 = WETH, token1 = USDC** on every pool.

| Role | Pool | Address | Verified |
|---|---|---|---|
| 0.30% | Base WETH/USDC | `0x6c561b446416e1a00e8e93e221854d6ea4171372` | factory pool |
| 0.05% (baseline) | Base WETH/USDC | `0xd0b53d9277642d899df5c87a3966a349a798f224` | factory pool |
| 0.01% | Base WETH/USDC | `0xb4cb800910b228ed3d0834cf79d697127bbb00e5` | factory pool |
| held-out | Arbitrum WETH/USDC | `0xc6962004f452be9203591991d15f6b388e09e8d0` | factory pool |

**Correction to the staged plan.** The staged provisional 0.01% address
`0x72ab388e2e2f6facef59e3c3fa2c4e29011c2d38` reports identical tokens and fee
(100 bps, WETH/USDC) but is **not** what the factory `getPool(WETH, USDC, 100)`
resolves to. The factory returns `0xb4cb800910b228ed3d0834cf79d697127bbb00e5`.
Because the study enumerates pools via the factory, use the **factory-canonical**
`0xb4cb…00e5`. Treat the staged `0x72ab…2d38` as non-canonical (possibly a fork or
an earlier incarnation) and do not use it.

**Factory addresses are chain-dependent.** Base uses
`0x33128a8fC17869897dcE68Ed026d694621f6FDfD`; Arbitrum uses the canonical
mainnet factory `0x1F98431c8aD98523631AE4a59f267346ea31F984`. Do not reuse the
Base address on other chains.

**Substitution rule.** If a tier clears no ≥ $1M at-as-of pool on Base, substitute
the same-tier Arbitrum WETH/USDC pool and log the substitution here. No
substitution was needed on 2026-12-07.

## 2026-12-07 — Feasibility gate pre-registered

**Decision:** the gate and baseline configuration below are committed **before**
any backtest. They are evaluated on the baseline config `E00` (Base WETH/USDC
0.05%, ±2σ trailing-30-day, rebalance on range exit + 24 h cooldown, $5k, fees not
compounded), over 2025-12-07 → 2026-12-07, at both $5k and $50k.

| Verdict | Criteria |
|---|---|
| **GO** | net excess over HODL ≥ +10 pp; positive in ≥2 of 3 four-month blocks; max drawdown ≤ HODL +5 pp; top-5 episodes < 50% of excess; still positive at 1.5× costs |
| **MAYBE** | +5 to +10 pp, or passes return but fails one robustness check |
| **NO** | < +5 pp, negative, or fails at both capital levels |

If the gate proves wrong, record why **here**; do not move it (invariant 7).

## 2026-12-07 — Closed open decisions

- **HODL benchmark:** primary = 50/50 by USD value at entry, untouched; secondary
  = the same initial token amounts as the LP position. Not rebalanced.
- **Gas:** modelled per rebalance action from measured Base L2 costs (median of
  real txs), with 1.5× and 3× stress cases; mainnet as reference only.
- **Fee compounding:** off in the primary; a compounded variant is a separate,
  logged experiment.
- **Re-balance modelling horizon `h`:** 30 days (baseline); sensitivity runs at
  7 d and 90 d are logged experiments.

## 2026-12-09 — Phase A: exact reconstruction, approximate fee accrual

First live build, on Base WETH/USDC 0.05% (`0xd0b5…f224`, deployment block
**3,620,407**). Findings:

1. **Exact liquidity reconstruction works.** Replaying `Mint`/`Burn` from
   deployment reproduces every `Swap.liquidity` over 100k blocks: **582 swaps,
   0 mismatches**. Starting mid-history does not work (all swaps mismatch), so
   ingestion must start at deployment for reconstruction.

2. **Per-swap fee share is not exact.** Crediting `L_pos / L_active` at the
   swap's *post-swap* tick passed only **2 of 5** real positions at the 0.5%
   tolerance; failures were 4–45% off. Cause: a swap that crosses the position's
   range earns fees while crossing, but the post-swap tick can be outside the
   range; and active `L` changes within the swap. A position can therefore be
   under- or over-credited.

3. **`Collect` includes principal, not just fees.** The pool transfers
   `tokensOwed`, which `Burn` credits with the principal. Validation must
   subtract `Burn.amount0/1` from the following `Collect`; this fixed a false
   failure. A validator must also use token-level (NFPM `tokenId`) lifecycle, not
   `(owner, ticks)`, which merges multiple NFTs and pre-window positions.

4. **Free RPC limits.** `base.publicnode.com` requires an archive token for
   historical logs; `base.drpc.org` caps `eth_getLogs` at 100 blocks;
   `base.meowrpc.com` disables it; `mainnet.base.org` rate-limits bursts.
   **Tenderly gateway** serves 1000-block historical ranges and is the current
   default, with 1000-block chunks and 0.2 s pacing.

5. **Pool `Collect` ABI.** `recipient` is **not indexed**: topics are
   `owner`, `tickLower`, `tickUpper`; `recipient` is the first data word. The
   decoder has been corrected.

**Decision:** Phase A is **not accepted** until exact fee accrual passes the §9
validation. Per-swap share must not be used for the gate. Next: tick-walk each
swap across tick boundaries, or use `feeGrowthGlobal`/`feeGrowthInside` deltas,
then re-validate on ≥10 positions per pool.

## 2026-12-20 — Repo prepared for publication

- **Invariant 1 amended:** a push now requires explicit owner approval in the
  current session (previously: never push). No remote is configured and nothing
  has been pushed.
- **README rewritten** to state the pre-registered question, pool set, gate,
  Phase A status, and the exact-fee-accrual gap. It no longer claims “no code”.
- **MIT license added**; `pyproject.toml` now has `readme`, `license`, and
  `authors`.
- **Local absolute path removed** from `docs/FEASIBILITY.md`.
- Publication is gated on exact fee accrual passing §9 validation and E00
  producing a decomposed result and one chart.

## 2026-12-20 — Tick-walk fee accrual implemented; token0 crossing still off

**Implemented:** `walk_swap_fees` splits each swap at initialized ticks and at
the position's own boundaries, allocates the swap fee by net input per segment,
and credits `L_pos / (L_market + L_pos)` for a simulated position (or
`L_pos / L_market` for a real one). `accrue_position_exact` replays events and
uses it; `validate_positions` now uses exact accrual. 12 tests pass, including
in-range, boundary-crossing, fully-out, and principal-subtraction cases.

**Live validation** (100k blocks from deployment, 0.05% pool): **3 of 5** real
positions within 0.5%. Token1 fees match to ~0.002%. Token0 fees are low: −1.9%
for a position deep in range, −23% for a position whose swaps cross its upper
boundary. The error is isolated to zeroForOne swaps entering the range from
above; the segment split at the boundary is the remaining suspect.

**Per-`tokenId` validation implemented (same day):** `src/nfpm.py` ingests
NFPM `IncreaseLiquidity`/`DecreaseLiquidity`/`Collect`; `validate_tokens` groups
by `tokenId` and matches ticks to the pool `Mint` by transaction hash and
amounts. The two-token shared-ticks regression test passes. On the 100k-block
snapshot the result is **still 3/5, with the same tokenIds and the same values**
— so `(owner, ticks)` grouping was **not** the cause. The token0 gap is in the
tick-walk itself, specifically zeroForOne swaps that cross the upper boundary.

**Global check (same day):** reconstructing `feeGrowthGlobal` from the same
segments at block 3,720,400 gives `g1` within **2.2e-6** of chain and `g0`
**−0.47%**. `protocolFees()` is `(0, 0)`, so the small `g0` gap is not a protocol
fee. The step split is therefore close; the larger position-level token0 gap is
boundary attribution, not the global total. Crediting the whole crossing step to
the entering side overshot (token 8782: 0.000665 vs 0.000447), so the below-only
split is retained (0.000342). Exact v3 crossing attribution remains open.

Phase A is still not accepted.

## 2026-12-20 — Phase A fee accrual passes 5/5; root cause fixed

The token0 gap came from the `zeroForOne` tick-boundary case. v3's current tick
is the floor, so the price is normally **above** the current tick's lower
boundary. When that tick is initialized, the step to the boundary must use the
**pre-cross** liquidity, then cross. The code skipped the step (`tick -= 1`) and
used the post-cross liquidity for the whole move, inflating net input and
producing negative fees on some swaps. That is also why token1 was exact
(`oneForZero` has no such skip) and token0 was not.

After the fix, `validate-tokens` passes **5 of 5** tokenIds at 0.5%; token0 now
matches (e.g. token 8782: 0.00044655 vs 0.00044656). Phase A acceptance still
requires **≥10 positions per pool**; the current 100k-block snapshot has only 5
eligible. Next: a larger from-deployment snapshot, then E00 + one chart.

## 2026-12-20 — Phase A accepted

200k-block from-deployment snapshot (blocks 3,620,400–3,820,400):

- **1,520 swaps, 0 liquidity mismatches.**
- 18 `Mint`, 13 `Burn`, 12 `Collect`; 12 eligible tokenIds.
- `validate-tokens`: **12/12 within 0.5%**.

Remaining §8 item: the external daily-volume cross-check against
DeFiLlama/GeckoTerminal has not been run. Phase A is otherwise accepted.

**Next: E00.** The current cache is Aug 2023, not the 2025-12-07 → 2026-12-07
study window. E00 needs the window-start tick state, either from archive
`eth_call` (`slot0`, `tickBitmap`, `ticks`) at 2025-12-07 plus window events, or
from a free bulk source (SQD/subgraph). The point-in-time rule stays.

## Open decisions

- **Exact fee accrual method:** tick-walking vs `feeGrowth` deltas. Tick-walking
  needs the tick distribution we already reconstruct; `feeGrowth` needs archive
  `eth_call` at position boundaries. Pick one before any strategy result.
- Whether to proceed to the strategy simulator after exact fee accrual passes.
  Per `docs/STATUS.md`, no E00 run until the validator passes.

## 2026-12-22 — E00 data path and the σ lookback

Full-window logs were ingested with `ingest-parallel` against Alchemy PAYG. The
free tier caps `eth_getLogs` at **10 blocks**; PAYG removes the range cap but
still caps a single call at **10,000 blocks** and rejects 100k on response size.
Measured throughput oscillated 200–1,200 blocks/s, so both passes were run
detached and resumable. Public Tenderly (1,000-block cap, 20 TU/s) was not used
for the final passes. Cost of both passes: cents. This is a recorded, one-off
exception to invariant 4 (free data only), approved by the owner before use.

**σ lookback.** The ±2σ range needs 30 daily closes *before* entry, which the
window cannot supply. Ingesting 60 extra days of swaps ran at ~166 blocks/s
(≈33 h), so instead each pre-window UTC day's close is read directly: find the
block at that day's end, then take the last `Swap` in the preceding 40 blocks.
That is still point-in-time — each close is at or before that day's end — and it
costs ~90 calls instead of ~2.6M blocks.

## 2026-12-22 — E00 result: NO (+4.21 pp), and it is not robust

Baseline as pre-registered: Base WETH/USDC 0.05%, ±2σ trailing-30d, boundary
rebalance + 24 h, fees uncompounded, $5,000 and $50,000.

$5,000: fees **+$1,053.16**, IL **−$840.39**, gas **−$0.04**, rebalance swap
**−$2.19**, excess **+$210.55 = +4.21 pp**. Net LP −22.25% vs HODL −26.46%.
$50,000: excess **+3.83 pp**. 1.5× costs: **+4.21 pp**. Per-block excess:
−0.10 / +3.98 / +0.33 pp.

Gate verdict **NO** — +4.21 pp is below the pre-registered +5 pp MAYBE floor.
Two criteria fail explicitly: excess < +10 pp, and concentration.

**Concentration is the important finding.** With only 2 rebalances, the
pre-registered "top-5 episodes" metric degenerates to 100% of everything and
carries no information. The equivalent daily measure (added for diagnosis, not
as a gate change) is worse: the **top 5 days account for 165% of the total
excess**, i.e. the other 360 days are net negative. All five are high-volatility
days (|daily log return| 3–12%). Remove the five best days and E00 is a loss.
The 90% block-bootstrap CI is **−9.6 to +16.2 pp**, which contains zero.

The gate is unchanged and the verdict stands: NO. What this rules out is the
weak version of the claim ("LP slightly beats HODL on this pool"); what it does
not rule out is a conditional effect on volatility days, which would need its own
pre-registered experiment (E10) rather than a reinterpretation of E00.

## 2026-12-22 — in-window validation: open issue, not claimed

The 12/12 `Collect` validation is on a **from-deployment** snapshot (Aug 2023):
the replay starts at `Initialize`, so the tick state is complete by construction.
E00 reports a 2025-12 window, so the obvious objection is "validate on the period
you report".

Attempted it. Ingested the NFPM's events for the last 30 days of the window
(132,625 `IncreaseLiquidity`, 106,885 `DecreaseLiquidity`, 184,538 `Collect`),
captured an archive snapshot at the slice start (2,003 initialized ticks), and
added two things the harness needed:

- `TickState.build(events, seed)` and `accrue_position_exact(..., seed=)`, so a
  replay that starts mid-history walks each swap with the correct market liquidity;
- a containment filter (`require_closed`), because a position opened before the
  slice carries fees the replay never saw.

**Result: 1 of 20 positions within 0.5%**, with a systematic ratio of **4/3**
between computed and claimed fees on every position sampled. That is not noise;
it is one structural factor. What is already ruled out:

- the reconstructed liquidity is **not** the cause: replaying the slice with the
  snapshot seed reproduces `Swap.liquidity` on **179,859 swaps with 0 mismatches**;
- the denominator is not the cause: `include_position=True` moves the result to
  1.297× claimed, not to 1.0;
- the position's own liquidity is present in the state at accrual time.

So the factor lives in the fee attribution (crossing/segment split) or in the
position-to-`Mint` matching, where several NFTs in one transaction can share
amounts and only one has the right ticks. The 2023 sample had 12 positions; this
slice has 1,684 matched tokenIds, which makes the matching far more exposed.

**Decision: the in-window number is not published and not claimed.** The README
says the validation is on a from-deployment snapshot because that is true. Until
this resolves, `validate-window` is a diagnostic, not evidence, and the first
client engagement must not quote it.

## 2026-12-23 — in-window 4/3 factor identified: protocol fee

`slot0.feeProtocol` for the E00 pool (`0xd0b5…f224`) reads `0x00` at the window
start (block 39,138,126) and `0x44` at the window end and today: the protocol
takes 1/4 of swap fees on each side (denominators 4 and 4). Binary search over
archive `eth_call` puts the switch at block **43,005,493** (2026-03-06 12:32
UTC), inside the E00 window. LP-claimable fees after that block are 3/4 of gross
swap fees; a model that credits LPs with gross fees overstates by exactly 4/3 —
the systematic ratio in the in-window validation. The 2023 from-deployment
snapshot predates the switch, which is why 12/12 passed there.

Consequences, in order:

1. `validate-window` is expected to pass once the protocol-fee schedule is
   modelled; until that re-run exists it remains a diagnostic, not evidence.
2. E00 fee income after 2026-03-06 is overstated by 1/3 relative to claimable.
   Bound: excess over HODL lies in [−1.05, +4.21] pp. The NO verdict stands.
3. No client number may be quoted from a window containing an unmodelled
   protocol-fee change. Snapshot capture must record `feeProtocol`, and any
   window must be checked for a mid-window switch (binary search or
   `SetFeeProtocol` owner transaction) before reporting.

### Correction status (2026-12-23, later)

The protocol-fee schedule is now modelled end to end: `walk_swap_fees`
subtracts the protocol share, the schedule is plumbed through
simulate/validate/pipeline, snapshot capture records `feeProtocol`, and the
pipeline detects mid-window switches from archive `slot0` reads (verified
live: schedule `[(39138126, 0, 0), (43005493, 4, 4)]`). Unit tests cover the
denominator scaling (4 ⇒ LP fee × 0.75), schedule lookup, and switch
detection.

What has **not** been done: a full E00 re-run. The window logs are ~12.4M
events and re-downloading them from free endpoints is rate-limited to the
point of impracticality (the original ingest took >10 h). Until the re-run
exists — cheapest on the machine that already caches `data/e00_swap` /
`data/e00_state`, where it is simulation-only (~minutes) — the corrected
excess is reported as the bound **[−1.05, +4.21] pp** at $5k
([−1.39, +3.83] pp at $50k), not as a point estimate. A time-weighted
illustration (switch at day ~90 of 365; if fees accrued uniformly, ~75% of
fee income is post-switch) would put excess near **+0.2 pp** at $5k, but
fees are concentrated on volatility days, so that figure is an illustration
of magnitude, not a result. The NO verdict holds at every point in the bound.

The in-window validation needs no new bulk download to interpret: computed
fees were a systematic 4/3× claimed on every sampled position, and applying
the 3/4 LP share makes that ratio 1.0 by construction. A formal
`validate-window` re-run against the runbook's 10/10 stop condition still
requires the slice logs (last 30 days: ~180k swaps plus state and NFPM
events) and remains the gate before quoting client numbers from this window.

### Correction resolved (2026-12-23)

Both re-runs were executed on the machine caching the window logs:

- `validate-window`, blocks 65,760,126 → 67,056,126, schedule
  `((65760126, 4, 4),)`: **20/20 tokenIds within 0.5%**. The runbook's
  10/10 stop condition passes; in-window validation is evidence again and
  client numbers from this window are unblocked.
- Corrected E00, schedule `((39138126, 0, 0), (43005493, 4, 4))`: excess
  **+0.85 pp** at $5k (0.8491), **+0.51 pp** at $50k, **+0.85 pp** at
  1.5× costs, 1 of 3 blocks positive, concentration ≈1.000 (fails),
  drawdown criterion passes. **Verdict NO**, inside the published bound
  [−1.05, +4.21] pp and well below the +5 pp floor.

The bound and the time-weighted illustration above are retired in favour of
the point estimate. Remaining housekeeping: copy the corrected artefacts
into `examples/e00/`, regenerate `docs/E00_onepager.pdf` and the chart from
them, and keep the correction visible in the README — it is a credibility
asset, not an embarrassment.
