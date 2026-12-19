# Swappable decision engine for the agents; pgvector case memory for the Case Partner

## Status
Accepted

## Context
Agents 2 to 4 need a judgement step (pick from a set, score, or abstain), and the team wants to try different engines without rewriting agents. The Case Partner must recall earlier visits of one business and never another.

## Decision
- `agents/decision.py` defines a `DecisionClient` seam with three typed outputs: `Choice` (pick from a set), `Score` (0 to 1) and `Noul` (explicit abstain). Backends: `sample` (default, deterministic, offline), TypeSafe **Jev** and Cloudflare **Clef** (generic JSON POST adapters; the wire format is an assumption until the real services are available), and a local **Laya / Strands Decider** stub. `FINAI_DECISION_BACKEND` selects one; any `DecisionError` falls back to `sample`. A manager can force Sample from the console; Live is refused unless a backend is configured.
- Agent 3 uses RAG over `case_memory_chunks` with 384-dim embeddings (dependency-free hashing embedder by default, `sentence-transformers` optional). Postgres uses `pgvector`; SQLite stores vectors as JSON. Retrieval is always filtered by `business_key`.

## Consequences
Everything runs offline and in tests with no model. Real Jev, Clef and Laya wiring needs live endpoints to confirm formats. Cross-business leakage is prevented in the query, not in a prompt.
