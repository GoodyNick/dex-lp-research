# AGENTS.md — dex-lp-research

Instructions for any agent or session working here. Read `docs/STATUS.md` first.

## What this repository is

A feasibility study for concentrated-liquidity LP on DEXes. It is not a trading
system and has no live component. The current artifact is a written,
pre-registered feasibility plan plus a Phase A data pipeline (ingestion and
point-in-time liquidity reconstruction). The strategy simulator and the E00
result are not built yet.

## Hard invariants

1. **Never push without explicit owner approval.** Local commits by default; a
   push requires the owner to ask for it in the current session.
2. **One session per working tree.** Parallel work goes in a worktree.
3. **Never report a yield without the full subtraction.** Every LP return figure
   must show fee income, impermanent loss, gas and rebalance costs separately,
   then net, then the comparison against holding. An APR alone is not a result.
4. **Free data only.** No paid APIs in this phase. If a data source needs a paid
   key, propose the free substitute or drop the experiment.
5. **Point-in-time or nothing.** Pool state, tick liquidity and prices must be
   aligned to block height or timestamp. Using a pool's *current* composition to
   evaluate a *past* position is the DEX equivalent of lookahead.
6. **Survivorship.** Pools that died, got exploited, or were delisted must stay
   in the sample. Selecting today's top-20 pools and testing them historically is
   the same error as testing today's surviving tokens.
7. **Pre-register the gate.** Before running a study, write down what would make
   it pass. Do not adjust it afterwards.
8. **One variable per experiment.** Fee tier, range width, rebalance rule and
   pool choice are separate experiments.

## Inherited lessons from `freqai-custom-models`

These generalise directly; they cost weeks there.

- **Gross profit is not profit.** Fees consumed 77–83% of gross in a strategy
  whose edge was real. For LP, gas and IL play the role of fees.
- **Ranking quality is not PnL.** An information coefficient of 0.16 coexisted
  with a negative gross result. Here: a high fee APR can coexist with a net loss.
- **A result driven by a few observations is not a result.** Check the top-5
  contributor share before believing any total.
- **Every parameter optimum that moves between regimes is noise.** Do not tune
  range width on one market condition.
- **Prove causality, don't assert it.** There, a feature used the whole slice's
  mean; here, the analogue is using pool composition from after the evaluation
  window.
- **Deflate for the number of trials.** Log every configuration tested.

## Working style

- One deliverable per session, stated in a sentence before starting.
- End with a handoff note: decided / rejected / next.
- Write surprises into `docs/DECISIONS.md` immediately.

## Layout

| Path | Purpose |
|---|---|
| `src/` | Phase A ingestion and point-in-time reconstruction; simulator planned |
| `tests/` | unit tests for decoding, price math, liquidity, fee accrual |
| `data/` | cached pool history, gitignored |
| `docs/` | status, decisions, plan, data contract, experiments, glossary |
