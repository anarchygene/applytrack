# Quickstart: validating 002-mcp-server

Run guides per milestone. Contracts: [tokens](./contracts/tokens-api.md),
[search](./contracts/search-api.md), [MCP server](./contracts/mcp-server.md).

## Prerequisites

- Node.js 24, npm; Docker (for Postgres); for M2+ Python 3.12 and `uv`; for semantic search, Ollama
  with `ollama pull nomic-embed-text`.
- `docker compose up -d db` (test database on port 5433).

## M1 — Personal access tokens

Automated:

```powershell
npm test -w apps/api -- tokens token-access
```

Expected: all tests pass, covering create/list/revoke, the 10-token limit, the shown-once rule,
read → 403 on every write route, session-only routes → 403, cross-user → 404, revoked and expired
→ 401, and last-used updated at most hourly.

Manual: follow [Testing by hand](../../README.md#testing-by-hand-windows-powershell) in the root
README. Every command there was run against the API, and the expected output is listed for each step.

## M2 — MCP read tools

```powershell
cd apps/mcp; uv sync; uv run ruff check; uv run mypy; uv run pytest
```

Expected: `25 passed`, including one test that launches the real server over stdio.

Manual: follow [Testing by hand](../../apps/mcp/README.md#testing-by-hand) in the MCP README:
a fail-fast check, the MCP Inspector walkthrough with expected values for a demo account, and
revoking the token while connected. Every command there was run before being documented.

## M3 — Search

```powershell
npm test -w apps/api -- search
```

Expected: passages are exact excerpts ≤ 300 chars; keyword-only when no embedder is configured
(`modes: ["keyword"]`); with the fake embedder both modes; other users' text never returned.

## M4 — Evaluation

```powershell
cd apps/mcp; uv run python -m eval.run
```

Expected: `apps/mcp/eval/EVALUATION.md` regenerated with latency p50/p95, reliability, recall@5,
MRR, groundedness (100%) and the access-control matrix (100% pass).
