# Thread draft — E00 result

Post as a single thread. Numbers are copied from `data/e00_run/e00.json`; the
chart is `docs/e00_net_vs_hodl.png`, the one-pager is `docs/E00_onepager.pdf`.

---

**1/7**
I pre-registered a test of concentrated-liquidity LP before running it: does a
Uniswap v3 position beat just holding the same two tokens, after fees, IL, gas
and rebalance costs?

Verdict: **NO**. +4.21 pp over 12 months, below the +5 pp floor I wrote down
first. Full study, code and data pipeline:

---

**2/7**
The setup, fixed on 2026-12-07 and never adjusted:
· Base WETH/USDC 0.05%
· range ±2σ of trailing-30d vol, rebalanced at the boundary, 24 h cooldown
· fees collected, not compounded
· $5k and $50k, one year, 39,138,126 → 67,056,126

---

**3/7**
The subtraction, $5,000:

fees +$1,053.16
IL −$840.39
gas −$0.04
swap cost −$2.19
─────────────
excess +$210.55 (+4.21 pp)

Net LP −22.25% vs HODL −26.46%. At $50k: +3.83 pp.

Fees were real — 21% gross APR. IL ate 80% of them.

---

**4/7**
The part I care about more than the verdict: it isn't durable.

The five best days carry 165% of the total excess. Remove them and the year is a
loss. 90% block-bootstrap CI on daily excess: −9.6 to +16.2 pp. Contains zero.

That's a volatility-day effect, not an edge.

---

**5/7**
Gas is not the story, and I wanted to check that properly rather than assume it.
Measured from real receipts on Base: mint 588k, burn 360k, collect 363k, swap
141k gas at ~0.006–0.010 gwei. Total gas for the year: $0.04.

Break-even capital where costs equal fees: $10.56.

---

**6/7**
Why the numbers are trustworthy:
· entry tick distribution read from archive eth_call, not inferred — the pool's
  Initialize predates the window. Prefix sum of liquidityNet == slot0.liquidity
  exactly (6.202e18).
· fee model reproduces 12/12 real positions' on-chain Collect amounts within 0.5%
· 10.58M swaps + 1.82M state events, 280 parts, no gaps

---

**7/7**
What this rules out: the unconditional claim that an LP position on this pool
beats holding. What it doesn't rule out: a conditional effect on high-vol days,
which needs its own pre-registered test, not a reinterpretation of this one.

A negative result I can defend is worth more than a positive one I can't.

Repo: github.com/GoodyNick/dex-lp-research
Contact: t.me/GoodyNick
