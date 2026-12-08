# Research: ApplyTrack MCP Server and Personal Access Tokens

Phase 0 decisions. The spec had no open `NEEDS CLARIFICATION` markers; these entries settle the
technical unknowns behind it.

## R1. Token format and storage

**Decision**: `atp_` + 43 characters of base64url from 32 random bytes (256 bits). Store only
`sha256(token)` as hex in a unique column, plus a display prefix of the first 12 characters
(`atp_` + 8). Compare by hash lookup.

**Rationale**: A random 256-bit secret cannot be brute-forced, so a fast hash is enough; argon2
is for low-entropy passwords and would add ~50 ms to every API call. The same scheme already
protects session tokens (`hashToken` in `src/lib/auth.ts`). The `atp_` prefix makes leaked tokens
easy to spot by secret scanners and lets the server tell a PAT from a session token without a
second lookup. A 12-character prefix gives users something to recognise without weakening the
secret (it reveals 48 of 256 random bits).

**Alternatives considered**: JWTs — rejected: cannot be revoked immediately without a deny list,
which is a table lookup anyway. Argon2-hashed tokens with a separate public id
(`atp_<id>_<secret>`) — rejected: needless cost for high-entropy secrets. Storing the token
encrypted — rejected: shown-once means the server never needs it back.

## R2. Bearer PATs alongside cookie and bearer sessions

**Decision**: One `authenticate` hook. It reads `Authorization: Bearer …` first, then the
`at_session` cookie. A bearer value starting with `atp_` is looked up as a PAT; anything else as a
session (today's behaviour). The hook sets `request.credential` to
`{ kind: 'session' }` or `{ kind: 'token', tokenId, scope }`.

**Rationale**: Keeps one code path and one OpenAPI security declaration (`cookieAuth` or
`bearerAuth`). The prefix check avoids hashing and querying two tables per request. A session
token is base64url of 32 random bytes, so the chance one begins with `atp_` is about 1 in 17
million; in that case the hook falls back to a session lookup, so nothing breaks.

**Alternatives considered**: A separate header (`X-API-Key`) — rejected: non-standard for MCP
clients and HTTP tooling. A separate `/v1/pat/...` route tree — rejected: duplicates every route.

## R3. Scope and session-only enforcement

**Decision**:
- **Scope**: a `read` token may call only `GET`/`HEAD` routes; any other method returns
  `403 insufficient_scope` before the handler runs, so nothing changes. `write` allows all
  token-eligible routes.
- **Session-only**: routes mark themselves with `config: { sessionOnly: true }`; a token on such a
  route gets `403 session_required`. Session-only routes: `GET/POST /v1/tokens`,
  `DELETE /v1/tokens/:id`, `POST /v1/auth/logout`, `PATCH /v1/me`, `DELETE /v1/me`,
  `POST /v1/applications/:id/tailorings` (paid AI). There is no password-change endpoint yet; when
  one is added it must carry the same flag.
- Order: authenticate (401) → session-only (403) → scope (403) → handler (404 for other users'
  data, as today).

**Rationale**: Every write in this API is a non-GET method, so method-based scope checking is
complete and cannot be forgotten on a new route. Session-only is an explicit opt-in because it is
the exception. `GET /v1/me` stays open to tokens so the MCP server can learn the user's timezone.
403 (not 401) for session-only routes tells the client its credential is valid but not allowed.

**Alternatives considered**: Per-route scope declarations — rejected: easy to miss on a new route;
method-based default is fail-safe. Returning 404 for session-only routes — rejected: misleading.

## R4. Token lifecycle rules

**Decision**: Lifetime is one of 30/90/365 days (default 90), never unlimited. A user may hold at
most 10 active tokens; the count and insert run in one transaction that locks the user's row, so
two concurrent creates cannot both pass. Revocation sets `revoked_at` (soft delete, kept for
audit); revoked tokens are hidden from the list. `last_used_at` is written only when it is null or
older than one hour. Account deletion cascades to tokens. Token creation shares the auth rate limit
(10 per minute per IP). Expiry is exact: `expires_at > now()`.

**Rationale**: Mirrors GitHub fine-grained tokens and the existing session design (hourly sliding
write). The row lock is cheap and removes a race that a test could otherwise hit.

## R5. Python MCP SDK and transport

**Decision**: Official `mcp` Python SDK with its FastMCP server API, stdio transport, async
`httpx.AsyncClient` (10 s timeout, `Authorization: Bearer` from `APPLYTRACK_TOKEN`), pydantic v2,
structlog JSON to **stderr** (stdout belongs to the MCP protocol). Config from
`APPLYTRACK_API_URL` and `APPLYTRACK_TOKEN`; missing or malformed values exit with a clear message
before the server starts. API problem+json errors map to MCP tool errors with the API's `code`
and `detail`; timeouts and connection errors map to "ApplyTrack is unreachable".

**Rationale**: stdio is what Claude Desktop and Claude Code launch locally and needs no hosting,
TLS or OAuth (OAuth and remote hosting are out of scope per the spec). FastMCP derives tool input
schemas from type hints, keeping tool definitions short and typed.

**Alternatives considered**: Streamable HTTP transport — deferred: needs OAuth to be safe on a
network. TypeScript SDK — rejected for this feature (see plan Complexity Tracking).

## R6. Search approach

**Decision**: A derived `search_chunks` table holds passages of each application's job
description and notes: split on paragraph and sentence boundaries into windows of at most 300
characters, each stored with its source field and character offsets, so every returned passage is
`source.slice(start, end)` — an exact excerpt by construction (FR-019, SC-004). Keyword search uses
a generated `tsvector` column with a GIN index and `websearch_to_tsquery('english', q)`, ranked by
`ts_rank_cd`. When an embedder is configured, each chunk also stores a `vector(768)` from
`nomic-embed-text` (Ollama), and results are fused with reciprocal rank fusion (k = 60). Chunks are
rebuilt inside the same transaction that creates or edits the source text; embedding happens just
after the commit with a 5 s timeout, and missing vectors are back-filled lazily on the next search,
so search reflects edits immediately for keywords and well within 60 s for meaning (FR-021).
Results are grouped to at most 10 applications, best passage first. The response lists the modes
used (`["keyword"]` or `["keyword","semantic"]`) and `semanticSkipped: true` with a reason when the
embedder is configured but failed.

**Rationale**: Postgres full-text needs no new service and is always available (Principle VI).
pgvector keeps vectors next to the rows they describe, so per-user filtering is a plain `WHERE
user_id = $1`. Local Ollama costs nothing and keeps job descriptions on the user's machine during
development; the embedder sits behind an interface so a hosted model can be swapped in.

**Alternatives considered**: `ts_headline` on whole documents — rejected: returns marked-up,
possibly non-contiguous text, not exact excerpts. A separate vector database — rejected: another
service to run and keep in sync. Embedding in a background queue — rejected for now (Principle IV);
inline with timeout plus lazy back-fill meets the 60 s requirement.

## R7. OpenAPI → pydantic generation and drift check

**Decision**: `datamodel-code-generator --input apps/api/openapi.json --input-file-type openapi
--output-model-type pydantic_v2.BaseModel --output apps/mcp/src/applytrack_mcp/models.py`, run by
`uv run poe gen-models`. CI regenerates both `openapi.json` and `models.py` and fails on
`git diff --exit-code`, the same pattern the web client already uses.

**Rationale**: Satisfies constitution Principle I for clients in another language; a schema change
in the API breaks the MCP build instead of failing at runtime.

**Alternatives considered**: Hand-written models — rejected: drift. `openapi-python-client`
(full generated client) — rejected: the MCP server needs only models; a hand-written thin httpx
wrapper keeps error handling and logging in one place.

## R8. Evaluation harness

**Decision**: `apps/mcp/eval/` seeds a fresh demo account with invented applications (no scraped
postings, FR-025), creates read and write PATs, then drives the MCP server through the SDK client
the way an assistant would. It measures latency p50/p95 per tool (SC-003), success rate and error
clarity with the API stopped (SC-006), recall@5 and MRR over a fixed set of query → expected
application pairs (SC-005), checks every passage is an exact substring of its source (SC-004), and
runs the access-control matrix (SC-002, SC-007). It writes `EVALUATION.md` with the numbers,
the environment and the date.

**Rationale**: Turns the success criteria into a repeatable command, which is also the portfolio
evidence for the internship application.
