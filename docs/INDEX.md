# Index

Map of the repository. Status: **active** (in use), **planned** (not built yet).

| Path | Status | Contents |
|---|---|---|
| `AGENTS.md` | active | invariants, inherited lessons, working style |
| `docs/STATUS.md` | active | phase, the scoping task, open questions, next brief |
| `docs/DECISIONS.md` | active | inherited conclusions + decisions made here |
| `docs/FEASIBILITY.md` | active | the deliverable of the scoping phase; full plan, pool set, PnL formulas, gate |
| `docs/EXPERIMENTS.md` | active | pre-registered config log; a config not listed here may not run |
| `docs/DATA_CONTRACT.md` | active | frozen ingestion ↔ simulation interface: events, normalization, cache, checks |
| `docs/GLOSSARY.md` | active | term lookup; add with `/glossary <term>` |
| `docs/PROJECT_MAP.md` | active | one-page visual map: data → state → logic → test, with guardrails |
| `docs/PROJECT_MAP.md` | active | one-page visual map: question → data → state → logic → test, with guardrails |
| `src/` | active | Phase A ingestion/reconstruction built; position/simulate/report planned |
| `tests/` | active | unit tests for price, decoding, liquidity, fee accrual |
| `pyproject.toml` | active | dependencies and test config (`uv sync`) |
| `data/` | cached | pool event snapshots, gitignored |

## Components

| Component | Status | Purpose |
|---|---|---|
| `src/rpc.py` | active | JSON-RPC client, chunked logs, block/deployment lookup |
| `src/events.py` | active | v3 topic0 derivation and log decoders |
| `src/pools.py` | active | pool metadata, factory resolution, price conversion |
| `src/ingest.py` | active | fetch → decode → Parquet → manifest |
| `src/state.py` | active | tick liquidity reconstruction; tick-walk fee accrual; per-tokenId validation |
| `src/nfpm.py` | active | NFPM event ingestion for per-`tokenId` validation |
| `src/cli.py` | active | `show-pool`, `find-block`, `find-deployment`, `ingest`, `ingest-nfpm`, `reconstruct`, `validate`, `validate-tokens`, `smoke` |
| `src/position.py` | planned | simulate a CLMM position: fees, IL, gas, rebalances |
| `src/benchmark.py` | planned | HODL comparison at identical entry/exit |
| `src/report.py` | planned | per-period results, drawdown, contributor concentration |

## Docs map

- `docs/STATUS.md` — current phase and open questions
- `docs/DECISIONS.md` — inherited conclusions + decisions made here (incl. gate pre-registration and pool verification)
- `docs/FEASIBILITY.md` — the feasibility plan (the deliverable)
- `docs/EXPERIMENTS.md` — pre-registered config log
- `docs/DATA_CONTRACT.md` — frozen ingestion ↔ simulation interface
- `docs/PROJECT_MAP.md` — one-page visual map of the pipeline
