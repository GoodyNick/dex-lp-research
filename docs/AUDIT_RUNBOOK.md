# Audit runbook

How a client engagement runs, start to finish. Written down so the work is
repeatable, so a client knows what they are buying, and so I cannot quietly move
the goalposts once the first number appears.

The governing rule: **the pass/fail criterion is agreed in writing before the
data is touched.** If the answer changes the criterion, that is a new run.

---

## 1. What is being checked

Four claims arrive, in roughly this order of frequency:

| Claim | Form | What an audit produces |
|---|---|---|
| A strategy works | "this range/rule would have beaten holding" | counterfactual replay with a gate |
| A program worked | "our rewards bought $X of liquidity" | program-level net return vs holding, per pool |
| A product works | a bot's or vault's marketed backtest | reproduction attempt + lookahead check |
| A position worked | "my LP made 30%" | decomposition: fees, divergence, gas, cost |

The last one is usually free elsewhere (Revert). Say so and quote the other three.

## 2. Intake — the eight questions

Refuse to start until these are answered. Half of them exist to catch a claim
that cannot be tested at all.

1. **Pool address, chain, and the version** (v3 / Slipstream / v4). Version
   determines the event schema and the fee accounting.
2. **Window**: exact dates or blocks. Not "last year".
3. **The rule**, stated so it could be executed by a robot: range width or
   absolute bounds, rebalance trigger, cooldown, capital, compounding on/off.
4. **The benchmark** they want to be measured against: holding the entry basket,
   holding 50/50 by value, staying in USDC, or staking. Default is 50/50 at entry.
5. **Cost assumptions** they will accept: gas source, swap-cost model, slippage.
6. **What decision the result feeds** — a vote, a purchase, a public claim. This
   determines whether the memo needs to be citable or just informative.
7. **For a backtest claim**: the code, or the exact configuration plus enough
   detail to rebuild it. If neither exists, the claim is not testable and that is
   the finding.
8. **Data provenance** for a third-party claim: what did they ingest, at what
   block height, and did they reconstruct state at the start of the window.

## 3. The five things that are usually wrong

Check these before anything else; they are ordered by how often they turn up.

1. **Lookahead.** The range or the signal uses data from after the entry. The
   cheapest test: rebuild the decision at several timestamps and see whether the
   parameter values shift only forward.
2. **Fee accounting invented rather than accrued.** `fee APR = volume × fee tier
   / TVL` is not a position's fee income; it ignores range, share of active
   liquidity, and time out of range. Ask for the accrual method. Ours walks each
   swap across tick boundaries and is validated against real `Collect` events.
3. **Benchmark choice.** Comparing against USDC in a bull market, or against the
   token in a bear market, produces whichever answer the seller wants. Pin the
   benchmark in intake.
4. **Cost omission.** Gas is small on L2s, so sellers omit it and skip the part
   that matters: the rebalance swap cost and the divergence loss. Ask for the
   four lines separately.
5. **Selection.** The pool was chosen after the fact, or the config is the best
   of twenty unlogged trials. Ask how many configurations were run. If the answer
   is not a number, treat the result as one of many.

## 4. Procedure

```bash
# 1. entry state from the chain, not inferred from logs
python -m src.cli snapshot --pool $POOL --block $FROM

# 2. window logs (resumable; hours, not minutes)
python -m src.cli ingest-parallel --pool $POOL --from-block $FROM --to-block $TO \
  --events Swap --chunk 10000 --workers 4 --out data/<job>_swap
python -m src.cli ingest-parallel --pool $POOL --from-block $FROM --to-block $TO \
  --events Mint,Burn,Flash,Collect,Initialize --out data/<job>_state

# 3. sanity: entry liquidity identity, and fee accrual against real Collects
python -m src.cli validate-window --pool $POOL --from-block $FROM --to-block $TO \
  --swap-root data/<job>_swap --state-root data/<job>_state --nfpm-root data/<job>_nfpm

# 4. the run + gate + PDF
python -m src.cli report --pool $POOL --from-block $FROM --to-block $TO \
  --k $K --client "$CLIENT" --out data/<job>
```

Stop conditions, in order:

- the snapshot's liquidity identity does not hold → the entry state is wrong;
- in-window `Collect` validation is below 10/10 within tolerance → the fee model
  is wrong for this pool, do not report a number;
- the data has gaps → do not report a number.

## 5. Outputs

1. One-page PDF: the four lines, net, HODL, excess, and the gate with pass/fail.
2. `e00.json`: every intermediate number plus provenance (commit, run time,
   snapshot block, data fingerprint).
3. Equity CSV, daily, so the client can redraw the chart themselves.
4. A two-line answer in the email body. The client should not have to open the
   PDF to learn the verdict.

## 6. Red lines

- **Never quote an APR without the subtraction.**
- **Never adjust the gate after seeing the result.** Report the near-miss as a
  near-miss, with the margin.
- **Never present one configuration as "the strategy".** Log every configuration
  tested and say how many.
- **Refuse untestable claims** rather than approximate them: no code, no window,
  no rule means no audit.
- **Say when the data cannot support the question.** A pool younger than the
  window, a token with an exploit, a chain with a reorg in range — each of these
  ends the job honestly.

## 7. Effort and price

| Job | Wall clock | Client price |
|---|---|---|
| one pool, one rule, 12 months | 48 h (4–10 h ingest, 15 min simulation) | $250–500 |
| three tiers × three widths, program audit | 1–2 weeks | $1,500–3,000 |
| reproduce a third-party backtest | 3–5 days | $300–800 |
| monthly monitoring after a first job | recurring | $500–1,500/mo |

Marginal cost per run is cents of RPC. The price is for the gate, the validation
and the willingness to publish a number that fails.
