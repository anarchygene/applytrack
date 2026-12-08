# Implementation Plan: ApplyTrack MCP Server and Personal Access Tokens

**Branch**: `002-mcp-server` | **Date**: 2026-12-08 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-mcp-server/spec.md`

## Summary

Let a user connect an AI assistant (Claude Desktop, Claude Code or any MCP client) to their
ApplyTrack data without handing over their password. The API gains **personal access tokens**
(PATs): random `atp_`-prefixed secrets stored only as a SHA-256 hash, scoped `read` or `write`,
expiring after 30/90/365 days and revocable at once. A new **Python MCP server** in `apps/mcp`
runs locally over stdio, reads the API address and a PAT from its environment, and exposes tools,
resources and a `weekly_review` prompt that call only the public `/v1` API with pydantic models
generated from the committed OpenAPI document. A new **`GET /v1/search`** endpoint returns
passages that are exact excerpts of the user's job descriptions and notes, using Postgres
full-text search always and pgvector similarity when an embedding model (Ollama
`nomic-embed-text`) is configured. An **evaluation harness** seeds invented demo data, drives the
MCP server as a client would, and writes `EVALUATION.md` with latency, reliability, retrieval
quality, groundedness and an access-control matrix.

Delivery is in milestones that match the user stories: M1 tokens (US1), M2 MCP read tools (US2),
M3 search (US3), M4 evaluation (US4), M5 optional `move_stage` (US5).

## Technical Context

**Language/Version**: API — TypeScript 6 (strict, ESM) on Node.js 24 LTS. MCP server — Python
3.12+ (the constitution's one permitted exception, for `apps/mcp` only).

**Primary Dependencies**: API — unchanged stack (Fastify 5, Zod 4, Drizzle 0.45, pg); pgvector
extension for M3. MCP — official `mcp` Python SDK (FastMCP), `httpx` (async), `pydantic` v2,
`datamodel-code-generator` (dev), `structlog`; tooling `uv`, `ruff`, `mypy --strict`, `pytest` +
`pytest-asyncio`.

**Storage**: PostgreSQL 17 — new `personal_access_tokens` table (M1); new `search_chunks` table
with a `tsvector` column and an optional `vector(768)` column (M3). See [data-model.md](./data-model.md).

**Testing**: API — Vitest integration tests via `app.inject()` on real Postgres (existing
harness). MCP — pytest integration tests that start the real API process against the test
database and talk to the MCP server through the SDK's in-memory client; embeddings faked with a
deterministic test model.

**Target Platform**: API unchanged (Linux container on Render + Neon). MCP server runs on the
user's machine (Windows/macOS/Linux) as a stdio subprocess of the MCP client.

**Project Type**: Web service + local MCP server (npm workspaces monorepo plus one uv project).

**Performance Goals**: SC-003 — 95% of read tool calls under 1 s on demo data (API p95 < 200 ms
already holds; MCP adds one local hop). Search p95 < 300 ms at 500 applications.

**Constraints**: MCP never touches the database (FR-015); 10 s HTTP timeout per call (FR-016); no
token, resume or job-description text in MCP logs (FR-017); embedding model optional (FR-020).

**Scale/Scope**: One user per MCP process; ≤ 5,000 applications per user; 3 PAT endpoints,
1 search endpoint, ~7 MCP tools, 3 resources, 1 prompt.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.* Checked against
constitution v1.1.0.

| Principle | How the design complies | Status |
|-----------|-------------------------|--------|
| I. API-First, Contract-Driven | PAT and search endpoints are Zod-schema routes under `/v1` with RFC 9457 errors and appear in `openapi.json`; the MCP server is a client of the public API only and generates its pydantic models from `openapi.json`, with a CI drift check | ✅ |
| II. Test-First Discipline | Access-control matrix (cross-user 404, read→403, revoked/expired→401, session-only→403) is written as failing integration tests first; MCP tests run against a real API process and Postgres; embeddings faked | ✅ |
| III. Secure by Default | PATs: 256-bit random, hash-only at rest, shown once, `read`/`write` least privilege, expiry mandatory, revocable, max 10 active, creation rate-limited; token management, logout, profile/account changes and paid AI are session-only; search filters on `user_id` in SQL | ✅ |
| IV. Layered Simplicity | New `tokens` and `search` modules follow `routes → services → repositories`; no new services or queues — search chunks are refreshed in the same request that edits the text; embeddings computed inline with a short timeout | ✅ |
| V. Observable and Operable | API logs already redact `authorization`; PAT id (never the secret) added to request logs; MCP logs one structlog JSON line per call with request id, tool, status, duration | ✅ |
| VI. Optional Integrations Degrade Gracefully | Embedding provider is optional: absent or failing → keyword-only search with `modes: ["keyword"]`; core tracker and token features unaffected | ✅ |
| Platform constraints | Python only in `apps/mcp` (explicitly permitted by v1.1.0); pgvector permitted; everything else unchanged | ✅ |

**Post-design re-check (after Phase 1)**: ✅ No violations. Two design choices worth noting, both
recorded in [research.md](./research.md): bearer PATs share the `Authorization` header with
bearer session tokens and are told apart by the `atp_` prefix (R2); search keeps a derived
`search_chunks` table rather than computing passages per query (R6), which is consistent with
Principle IV because it is maintained synchronously by the existing services.

## Project Structure

### Documentation (this feature)

```text
specs/002-mcp-server/
├── plan.md              # This file
├── research.md          # Phase 0 decisions
├── data-model.md        # Phase 1 entities
├── quickstart.md        # Phase 1 validation guide
├── contracts/
│   ├── tokens-api.md    # PAT endpoints + auth rules (M1)
│   ├── search-api.md    # GET /v1/search (M3)
│   └── mcp-server.md    # MCP tools, resources, prompt, env, errors (M2–M5)
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks output
```

### Source Code (repository root)

```text
apps/api/
├── src/
│   ├── db/schema.ts                     # + personalAccessTokens (M1), searchChunks (M3)
│   ├── lib/auth.ts                      # bearer PAT lookup, scope + session-only enforcement
│   ├── lib/errors.ts                    # + insufficient_scope, session_required, token_limit_reached
│   └── modules/
│       ├── tokens/{routes,service,repository}.ts   # M1
│       └── search/{routes,service,repository,embedder}.ts   # M3
├── drizzle/0002_personal_access_tokens.sql          # M1
├── drizzle/0003_search_chunks.sql                   # M3
└── test/integration/
    ├── tokens.test.ts                  # M1 lifecycle
    ├── token-access.test.ts            # M1 access-control matrix
    └── search.test.ts                  # M3

apps/mcp/                                # M2+ (Python, uv project)
├── pyproject.toml
├── src/applytrack_mcp/
│   ├── server.py        # FastMCP app: tools, resources, prompt
│   ├── client.py        # httpx client, timeouts, problem+json → ToolError
│   ├── config.py        # env parsing, fail fast
│   ├── logging.py       # structlog JSON to stderr
│   └── models.py        # GENERATED from apps/api/openapi.json
├── tests/
└── eval/                # M4 harness → EVALUATION.md
```

**Structure Decision**: Keep the existing npm-workspaces layout and add `apps/mcp` as a
standalone uv project (not an npm workspace). The API owns all data and rules; the MCP server is a
thin, typed client of it.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Second language (Python) in `apps/mcp` | The target internship works in Python; the official MCP Python SDK is mature; shows an API consumed across languages via OpenAPI | A TypeScript MCP server would be simpler for the repo but misses the learning goal. Permitted by constitution v1.1.0, so not a violation — listed for transparency |
| Derived `search_chunks` table (M3) | Passages must be exact excerpts with stable offsets, and vectors need a home | Ranking whole documents with `ts_headline` cannot hold embeddings and returns marked-up text rather than exact excerpts |
