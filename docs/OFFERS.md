# Offers

What is actually for sale, in the order a client buys it. Prices are USDC,
settled 50% on start and 50% on delivery, or through escrow.
Contact: [Telegram](https://t.me/GoodyNick) · [Email](mailto:a.goodarzinick@gmail.com)

The unit of work is always the same: **rebuild the position point-in-time, then
report fees, IL, gas and rebalance cost separately, then net, then versus
holding.** No yield is quoted without that subtraction.

---

## 0. What this is not

Revert Finance already gives every connected wallet per-position PnL versus HOLD,
divergence PnL, and a backtester, free. Bitquery published the panel result in
October 2026, and there is a peer-reviewed-style paper showing fee APR ranks
pools close to backwards. Do not sell any of those three things.

Sell what none of them do: **a counterfactual with a gate, for a specific pool
and rule, in a document that can be cited in a governance vote or used to check
someone else's claim.**

---

## 1. Pre-commitment study for one pool — $250–500

**Who buys it:** a DAO or treasury about to deploy liquidity; a protocol choosing
a range or rebalance rule; an LP deciding between two strategies before committing.

**Scope:** one pool, one 12-month window, one proposed configuration (range
width, rebalance rule, capital), with the pass/fail gate agreed in writing
**before** the run. One revision included.

**Deliverable:** the one-page PDF (`docs/E00_onepager.pdf` is the template), the
JSON with every intermediate number, the equity CSV, and the script commit used.

**Turnaround:** 48 hours, of which 4–10 hours is log ingestion.

**Client must provide:** pool address, chain, window, and the rule they are
considering. If they have no rule, the baseline configuration is used and
labelled as such.

**Not included:** advice on what to do with the result. This is measurement.

---

## 2. Incentive-program audit — $1,500–3,000

**Who buys it:** a protocol or DAO paying liquidity-mining rewards out of a
treasury. The question they cannot answer internally: *is this spend buying net
return, or just paying LPs to absorb impermanent loss?*

**Scope:** all three fee tiers of the pair, three range widths (±1σ/±2σ/±4σ), both
capital levels, break-even capital, per-four-month-block results, concentration
of the excess in the best days, and the cost stress case.

**Deliverable:** multi-pool PDF, the full result matrix as CSV/JSON, and a memo
answering one question: at what range width and fee tier, if any, does the
program produce net return above holding, and how sensitive is that to costs.

**Turnaround:** 1–2 weeks.

**Why it is worth this price:** a program spending $50k a quarter is deciding a
$200k/year question. Two tiers of misinformation in either direction costs more
than the audit.

---

## 3. Pre-purchase strategy validation — $300–800

**Who buys it:** anyone about to pay for an LP bot, vault, or "managed strategy";
a fund doing diligence on a strategy someone pitched them.

**Scope:** reproduce the claimed result, check for lookahead and target leakage,
quantify fee and gas drag, verify the fee-accrual method, and issue
**PASS / CONDITIONAL / FAIL** against a criterion written down before the check.

**Deliverable:** a 2–4 page memo with the reproduction attempt and the verdict.

**Turnaround:** 3–5 days, dominated by how much of the claim is reproducible at
all.

---

## Retainer — $500–1,500/month

After one of the above, the natural continuation: monthly net-vs-HODL report on
the client's pools, plus an alert when a pool's excess over holding flips sign.
The pipeline already produces the report from cached logs, so the recurring work
is maintenance rather than production.

---

## How to talk about it

One paragraph, no adjectives:

> Your dashboard shows fee APR. That is gross. I rebuild the position from
> on-chain state at the time it was opened, accrue fees by walking each swap
> across the tick boundaries, and report fees, impermanent loss, gas and rebalance
> cost separately — then net, then against holding the same tokens. On the
> deepest Base WETH/USDC pool over the last year that came out at +0.85 pp
> (after our own `Collect` check caught the mid-window protocol-fee switch),
> below the bar I pre-registered. I will run the same on your pool for $250.

## Ground rules

- Never quote a yield without the full subtraction.
- Never sell a prediction. The study says the honest version is a cost-accounting
  problem, and the product must match that.
- The gate is written before the run, including for client work. If the client
  wants a different criterion after seeing the result, that is a new run.
- Client data and client results stay private; the public repo carries only the
  E00 case study.
