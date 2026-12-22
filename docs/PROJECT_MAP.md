# Project map — one page

## The relatable version

**Question:** *Is my food stall actually making money, or does just keeping my
cash at home do better?*

You don't guess. You collect every receipt, sort them by date, rebuild what
stock you had each day, count **all** costs honestly, and check your totals
against the card machine's records. And you write down — *before opening* —
what profit would count as success.

That is exactly this repo, with a DEX pool instead of a stall.

```text
CHAIN (free public RPC)
   │  Swap / Mint / Burn / Collect logs, block by block
   ▼
┌──────────────────────────────────────────────────────────────┐
│ 1 · DATA — "the receipts, sorted by date"                    │
│    src/rpc.py → src/events.py → src/ingest.py → src/pools.py │
│    raw/*.parquet → norm/*.parquet + manifest.json            │
│    (manifest = the receipt label: which blocks, which code)  │
└──────────────────────────────────────────────────────────────┘
   ▼
┌──────────────────────────────────────────────────────────────┐
│ 2 · STATE — "rebuild each day exactly as it was"             │
│    src/state.py · src/cli.py                                 │
│    Who provided liquidity, at which tick, in/out of range    │
│    ⚠  YOU ARE HERE: fee accrual passes only 2 of 5 positions │
└──────────────────────────────────────────────────────────────┘
   ▼
┌──────────────────────────────────────────────────────────────┐
│ 3 · LOGIC — "count the money honestly"  (planned)            │
│    position.py · benchmark.py · report.py                    │
│    Fees − Impermanent Loss − Gas − Rebalance = Net           │
│    then compare Net vs just holding the same basket (HODL)   │
└──────────────────────────────────────────────────────────────┘
   ▼
┌──────────────────────────────────────────────────────────────┐
│ 4 · TEST — "check your maths against the card receipt"       │
│    tests/  ·  real Collect events = an LP actually claiming  │
│    PASS (≥10 positions, fee error ≤ 0.5%) → run E00 → gate   │
│    FAIL → STOP. Write the reason in DECISIONS.md. No E00.    │
└──────────────────────────────────────────────────────────────┘

╔══════════════════════════════════════════════════════════════╗
║ GUARDRAILS — beside EVERY step, not bolted on at the end     ║
║ 🕒 Point-in-time: only what existed at that block            ║
║ 🎲 Survivorship: dead/exploited pools stay in the sample     ║
║ 🧾 Full subtraction: show each cost separately, then net     ║
║ 🔒 Gate fixed BEFORE results: ≥ +10pp vs HODL, etc.           ║
║ 🆓 Free data only: paid source → drop the experiment          ║
╚══════════════════════════════════════════════════════════════╝
```

## Mermaid version

```mermaid
flowchart TD
    Q["THE QUESTION<br/>Does concentrated LP beat just holding,<br/>after ALL costs?"]
    Q --> D1

    subgraph DATA["1 · DATA — receipts sorted"]
        direction TB
        D1["Free RPC logs<br/>Swap · Mint · Burn · Collect"]
        D2["decode + normalize"]
        D3["Parquet: raw/ → norm/<br/>+ manifest.json (hashes, commit)"]
        D1 --> D2 --> D3
    end

    subgraph STATE["2 · STATE — rebuild each day as it was"]
        direction TB
        S1["tick liquidity over time"]
        S2["position in / out of range"]
        S3["fee accrual — 12/12 real positions within 0.5%"]
        S1 --> S2 --> S3
    end

    subgraph LOGIC["3 · LOGIC — count money honestly (built)"]
        direction TB
        L1["Fees − IL − Gas − Rebalance = Net"]
        L2["Net vs HODL benchmark"]
        L1 --> L2
    end

    subgraph TEST["4 · TEST — check vs real Collect events"]
        direction TB
        T1{"≥10 positions<br/>fee error ≤ 0.5% ?"}
        T1 -->|"no"| STOP["STOP<br/>write reason in DECISIONS.md<br/>do NOT run E00"]
        T1 -->|"yes"| GATE["Run E00 →<br/>GO / MAYBE / NO by pre-registered gate"]
    end

    D3 --> S1
    S3 --> L1
    L2 --> T1

    G["GUARDRAILS everywhere:<br/>🕒 point-in-time · 🎲 survivorship<br/>🧾 full subtraction · 🔒 gate fixed first · 🆓 free data only"]
    G -.-> DATA
    G -.-> STATE
    G -.-> LOGIC
    G -.-> TEST
```

## Stall ↔ repo translation

| Food stall | This repo |
|---|---|
| Shoebox of receipts | Raw chain logs from a free RPC |
| Sorting receipts by date, labelling bundles | Parquet in `raw/` → `norm/` + `manifest.json` |
| Rebuilding "what stock did I have on Tuesday?" | Liquidity reconstruction in `state.py` |
| Card-machine daily total (ground truth) | Real `Collect` events — an LP claiming fees |
| Honest profit = sales − waste − rent − restock | Net = Fees − IL − Gas − Rebalance, vs HODL |
| "Success = profit ≥ X, decided before opening" | Pre-registered gate in `FEASIBILITY.md` |
| Health inspector / spot check | `tests/` |

## Where you are now

Steps 1–2 partly built, step 2 **blocked** on exact fee accrual.
Steps 3 (position/benchmark/report) are planned, not built — by design.
No E00 result exists yet, and none should until step 4 passes.
