# Thread draft — the audit angle

Post as a single thread. Numbers are copied from `data/e00_run/e00.json`; the
chart is `docs/e00_net_vs_hodl.png`, the one-pager is `docs/E00_onepager.pdf`.

The framing matters: Bitquery published the panel result in October, so this
thread must not present "LP loses to holding" as news. It leads with *method and
concentration*, which is what this repository actually adds.

---

**1/7**
In October, Bitquery published the panel result: Uniswap v3 LPs collected $41.6M
in fees over a year and finished $20.4M behind holding.

I wanted the version you can audit. One pool, one rule, the pass/fail criteria
written down before the run. It came out at +4.21 pp — and failed.

---

**2/7**
The setup, fixed on 2026-12-07 and never adjusted:
· Base WETH/USDC 0.05%
· range ±2σ of trailing-30d vol, rebalanced at the boundary, 24 h cooldown
· fees collected, not compounded
· $5k and $50k, one year, blocks 39,138,126 → 67,056,126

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
Here's the part the panel studies can't show you.

The five best days carry **165%** of the total excess. Remove them and the year
is a loss. 90% block-bootstrap CI on daily excess: −9.6 to +16.2 pp. Contains
zero.

The positive number is five volatile days wearing a trench coat.

---

**5/7**
Gas is not the story, and I measured it rather than assuming it. Real receipts
on Base: mint 588k, burn 360k, collect 363k, swap 141k gas at ~0.006–0.010 gwei.
Total for the year: $0.04.

Break-even capital where costs equal fees: $10.56. Cost is not the obstacle.

---

**6/7**
Why you can trust the arithmetic:
· entry tick distribution read from archive eth_call, not inferred. Prefix sum of
  liquidityNet == slot0.liquidity exactly (6.202e18)
· fee model reproduces 12/12 real positions' on-chain Collect within 0.5%
· 10.58M swaps + 1.82M state events, 280 parts, no gaps
· gate committed before the run, reported even when it lost by 0.79 pp

---

**7/7**
What this rules out: the unconditional claim that an LP position on this pool
beats holding. What it doesn't: a conditional effect on high-vol days, which
needs its own pre-registered test.

If you run liquidity — a pool, a program, a vault you're about to buy — I'll
measure yours the same way: fees, IL, gas and rebalance cost separately, then net,
then versus holding. Gate agreed before I look. $250, 48 hours, USDC.

Repo: github.com/GoodyNick/dex-lp-research
Contact: t.me/GoodyNick
