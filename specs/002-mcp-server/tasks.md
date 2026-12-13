---
description: "Task list for ApplyTrack MCP server and personal access tokens"
---

# Tasks: ApplyTrack MCP Server and Personal Access Tokens

**Input**: Design documents from `/specs/002-mcp-server/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: REQUIRED — Constitution II. Access-control tests are written first and must fail before
the implementation that makes them pass.

**Organization**: Grouped by user story (US1–US5 = milestones M1–M5) so each can ship on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to
- Paths are relative to the repository root

---

## Phase 1: Setup

- [X] T001 Amend constitution to v1.1.0 (MCP client rules, PAT rules, Python exception for `apps/mcp`) in .specify/memory/constitution.md
- [X] T002 Write spec, plan, research, data model, contracts and quickstart in specs/002-mcp-server/

---

## Phase 2: Foundational (blocks US1–US5)

- [X] T003 Add error codes `insufficient_scope` (403), `session_required` (403), `token_limit_reached` (409) in apps/api/src/lib/errors.ts
- [X] T004 Add `tokenScopeEnum` and `personalAccessTokens` table with indexes in apps/api/src/db/schema.ts
- [X] T005 Generate migration apps/api/drizzle/0002_personal_access_tokens.sql with `npm run db:generate -w apps/api`
- [X] T006 Add `personal_access_tokens` to the truncate list in apps/api/test/helpers/app.ts and a `createToken` helper

**Checkpoint**: schema migrated in the test database; existing suite still green.

---

## Phase 3: User Story 1 — Personal access tokens (P1, M1) 🎯 MVP

**Goal**: A user can mint a read or write token, use it on data endpoints, and revoke it.

**Independent Test**: `npm test -w apps/api -- tokens token-access`

### Tests (write first, confirm they fail)

- [X] T007 [P] [US1] Lifecycle tests: create shows secret once, list hides secret and revoked tokens, default 90 days, 30/365 accepted and other lifetimes rejected, name validation, 10-active limit → 409 (expired tokens don't count), revoke idempotent, other user's token → 404, account deletion invalidates tokens in apps/api/test/integration/tokens.test.ts
- [X] T008 [P] [US1] Access-control matrix: read token reads all token-eligible GET routes; read token → 403 `insufficient_scope` on every write route with data unchanged; write token can create/edit/move/delete; token → 403 `session_required` on token management, logout, PATCH/DELETE /me and AI tailoring create; cross-user → 404; unknown, malformed, revoked and expired-by-one-second → 401; last-used written at most hourly in apps/api/test/integration/token-access.test.ts

### Implementation

- [X] T009 [US1] Repository: insert (with user-row lock + active count in one transaction), list, revoke, find active by hash with user, touch last-used in apps/api/src/modules/tokens/repository.ts
- [X] T010 [US1] Service: generate `atp_` secret, hash, prefix, expiry; enforce limit; DTO mapping in apps/api/src/modules/tokens/service.ts
- [X] T011 [US1] Routes `GET/POST /v1/tokens`, `DELETE /v1/tokens/:id` (session-only, auth rate limit on POST) in apps/api/src/modules/tokens/routes.ts and register in apps/api/src/app.ts
- [X] T012 [US1] Extend `authenticate`: bearer `atp_` → PAT lookup (fallback to session), `request.credential`, session-only check via route config, read-scope method check, hourly last-used in apps/api/src/lib/auth.ts
- [X] T013 [US1] Mark session-only routes (`/auth/logout`, `PATCH /me`, `DELETE /me`, `POST /applications/:id/tailorings`) in apps/api/src/modules/auth/routes.ts and apps/api/src/modules/tailoring/routes.ts
- [X] T014 [US1] Add `Tokens` tag and update API description in apps/api/src/app.ts; regenerate apps/api/openapi.json with `npm run openapi`; regenerate the web client types
- [ ] T015 [US1] Dashboard Settings → Access tokens screen (create with name/scope/lifetime, copy-once dialog, list, revoke) in apps/web/src/

**Checkpoint**: M1 done — tokens usable from curl/scripts; full suite, lint and typecheck green.

---

## Phase 4: User Story 2 — MCP read tools (P2, M2)

**Goal**: An assistant can list and inspect applications, reminders, stats and the resume.

**Independent Test**: `cd apps/mcp; uv run pytest`

- [X] T016 [US2] Scaffold uv project (`pyproject.toml`, ruff, mypy strict, pytest-asyncio, console script `applytrack-mcp`) in apps/mcp/
- [X] T017 [US2] Generate pydantic models from apps/api/openapi.json into apps/mcp/src/applytrack_mcp/models.py and add a CI drift check in .github/workflows/
- [X] T018 [P] [US2] Config parsing with fail-fast errors in apps/mcp/src/applytrack_mcp/config.py (+ tests)
- [X] T019 [P] [US2] structlog JSON-to-stderr logging with redaction in apps/mcp/src/applytrack_mcp/logging.py (+ tests)
- [X] T020 [US2] httpx API client: bearer auth, timeout, request ids, problem+json → tool errors per contract in apps/mcp/src/applytrack_mcp/client.py
- [X] T021 [US2] Test fixture that starts the real API process on a free port against the test database and seeds users + PATs in apps/mcp/tests/conftest.py
- [X] T022 [US2] Integration tests for tools, resources, prompt and error messages (revoked token, API down) in apps/mcp/tests/test_server.py
- [X] T023 [US2] FastMCP server: `list_applications`, `get_application`, `list_reminders`, `get_stats`, resources, `weekly_review` prompt in apps/mcp/src/applytrack_mcp/server.py
- [X] T024 [US2] README section: connect Claude Desktop / Claude Code in apps/mcp/README.md

---

## Phase 5: User Story 3 — Search with exact passages (P3, M3)

### Setup

- [X] T025 [US3] Enable pgvector in docker-compose (`pgvector/pgvector:pg17`), CI and Neon; migration 0003 with `search_chunks` in apps/api/drizzle/ (creates the table only; does not back-fill existing applications). The migration needs the pgvector extension in every database: docker, CI, Neon and the cloud container

### Tests (write first, confirm they fail)

- [X] T026 [P] [US3] Unit tests for the chunker (exact offsets, ≤ 300 chars, sentence boundaries, 20,000-char input, text with non-BMP characters such as emoji where offsets are UTF-16 code units) in apps/api/test/unit/chunker.test.ts
- [X] T027 [P] [US3] Integration tests: keyword-only, fake-embedder hybrid, embedder failure → `semanticSkipped`, isolation, validation, freshness after edit, a pre-existing application with no chunks is found after its first search, 429 after the per-minute limit, embedding budget exhausted → keyword only with `semanticSkipped`, in apps/api/test/integration/search.test.ts

### Implementation

- [X] T028 [US3] Chunker, `Embedder` interface (Ollama; the fake is `ConceptEmbedder` in apps/api/test/helpers/), chunk rebuild in application create/update, `EMBED_DAILY_LIMIT` in apps/api/src/config.ts and .env.example, in apps/api/src/modules/search/
- [X] T029 [US3] `GET /v1/search` with RRF fusion, lazy back-fill of missing chunks and embeddings, route `config: { rateLimit: { max: 60, timeWindow: '1 minute' } }` and a database-stored daily embedding counter (like the AI quota), in apps/api/src/modules/search/routes.ts
- [X] T030 [US3] `search_job_posts` tool + tests in apps/mcp/

---

## Phase 6: User Story 4 — Evaluation (P4, M4)

- [X] T031 [US4] Invented demo dataset and query → expected-application pairs, including queries with no keyword overlap with their expected job description (only those distinguish semantic from keyword search), in apps/mcp/eval/data/
- [X] T032 [US4] Harness skeleton: entry point apps/mcp/eval/run.py with `--embedder ollama|none`, `apps/mcp/eval/__init__.py`, seeding of a fresh demo account through the API, driving the MCP tools as an assistant would; add `eval` to ruff and mypy in apps/mcp/pyproject.toml
- [X] T032a [US4] Latency and reliability: p50/p95 per tool over at least 100 calls (SC-003); fault run with the API process stopped and with the API slowed by a delaying proxy, recording success rate, error clarity and time to fail (SC-006, at most 15 s) in apps/mcp/eval/
- [X] T032b [US4] Retrieval quality: recall@5 and MRR for keyword-only and combined search; groundedness check that every passage equals the source slice, converting UTF-16 offsets (SC-004, SC-005); with `--embedder ollama` unreachable it prints a clear error and marks the combined-search section "not measured" in apps/mcp/eval/
- [X] T032c [US4] Access-control matrix: cross-user, read versus write, revoked, expired, missing token, each listed pass/fail (SC-002, SC-007) in apps/mcp/eval/
- [X] T032d [US4] Report writer: apps/mcp/eval/EVALUATION.md with every section filled and the embedding model named, or "not measured"
- [X] T032e [US4] Latency and fault run also cover the three resources and the prompt, not only the tools (FR-024, every capability) in apps/mcp/eval/
- [X] T033 [US4] Link EVALUATION.md from the root README.md; its header says which run produced it

---

## Phase 7: User Story 5 — `move_stage` (P5, M5, optional)

- [ ] T034 [US5] Tests: write token moves stage and timeline shows it; read token gets the read-only message in apps/mcp/tests/
- [ ] T035 [US5] `move_stage` tool with annotations in apps/mcp/src/applytrack_mcp/server.py

---

## Phase 8: Polish

- [ ] T036 Remove the Sync Impact Report comment from the constitution before merging
- [ ] T037 Run quickstart end to end; update the root README architecture section (the EVALUATION.md link itself is T033)

## Dependencies

Phase 2 → US1 → US2 → (US3, US5 in either order) → US4. Within US1, T007/T008 before T009–T013.
