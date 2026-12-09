# Data Model: ApplyTrack MCP Server and Personal Access Tokens

Adds three tables to the model in [001 data-model](../001-job-tracker-mvp/data-model.md). Existing
tables are unchanged.

## personal_access_tokens (M1)

| Column | Type | Rules |
|--------|------|-------|
| `id` | `uuid` PK, default random | Public id used in `DELETE /v1/tokens/:id` |
| `user_id` | `uuid` FK → `users.id`, `ON DELETE CASCADE` | Owner; every query filters on it (FR-010 via cascade) |
| `name` | `text` NOT NULL | 1–100 chars after trim; duplicates allowed |
| `prefix` | `text` NOT NULL | First 12 chars of the token (`atp_` + 8), for display only |
| `token_hash` | `text` NOT NULL UNIQUE | SHA-256 hex of the full token; the token itself is never stored |
| `scope` | enum `token_scope` (`read`, `write`) NOT NULL | `write` includes read |
| `created_at` | `timestamptz` NOT NULL default now | |
| `last_used_at` | `timestamptz` NULL | Updated when null or older than 1 hour (FR-008) |
| `expires_at` | `timestamptz` NOT NULL | `created_at` + 30, 90 or 365 days |
| `revoked_at` | `timestamptz` NULL | Set once by revoke; never cleared |

**Indexes**: unique on `token_hash` (auth lookup); `(user_id, created_at DESC)` (list).

**Derived state**:

```text
active   = revoked_at IS NULL AND expires_at > now()
expired  = revoked_at IS NULL AND expires_at <= now()
revoked  = revoked_at IS NOT NULL
```

**Transitions**: `active → revoked` (user revokes) · `active → expired` (time passes). Both are
terminal; a token is never reactivated or extended.

**Validation**: at most 10 active tokens per user at create time (FR-004), enforced in a
transaction that locks the user row. Lifetime must be 30, 90 or 365 days (FR-001).

**Listing**: returns active and expired tokens (newest first) with `id, name, prefix, scope,
createdAt, lastUsedAt, expiresAt`; revoked tokens are hidden. `token_hash` is never returned.

## search_chunks (M3)

| Column | Type | Rules |
|--------|------|-------|
| `id` | `bigserial` PK | |
| `user_id` | `uuid` FK → `users.id`, cascade | Denormalised for a direct per-user filter (FR-022) |
| `application_id` | `uuid` FK → `applications.id`, cascade | |
| `field` | enum (`job_description`, `notes`) | Source field |
| `start_offset` | `integer` NOT NULL | Inclusive offset into the source text, counted in UTF-16 code units (what JavaScript `slice` uses) |
| `end_offset` | `integer` NOT NULL | Exclusive, UTF-16 code units; `end_offset - start_offset` ≤ 300 |
| `content` | `text` NOT NULL | Exactly `source.slice(start_offset, end_offset)` (FR-019) |
| `tsv` | `tsvector` GENERATED ALWAYS AS `to_tsvector('english', content)` STORED | GIN index |
| `embedding` | `vector(768)` NULL | Filled when an embedder is configured; HNSW cosine index |
| `embedding_model` | `text` NULL | Model that produced `embedding`; a model change triggers re-embedding |

**Lifecycle**: when an application is created, or its `job_description` or `notes` change, its
chunks for that field are deleted and rebuilt in the same transaction (so keyword search is current
at once). Vectors are computed after commit with a timeout; rows with `embedding IS NULL` are
back-filled on the next search (FR-021). Deleting an application or user cascades.

An application whose text fields are non-empty but which has no chunk rows for that field is
treated as "not yet indexed". `GET /v1/search` builds its chunks (and their embeddings, when
configured) before ranking, for at most 20 applications per request, oldest first. Migration `0003`
creates the table empty and does not back-fill.

## embedding_usage (M3)

| Column | Type | Rules |
|--------|------|-------|
| `id` | `bigserial` PK | |
| `user_id` | `uuid` FK → `users.id`, cascade | Owner of the budget |
| `chunks` | `integer` NOT NULL | Embeddings charged by this batch (a search query counts as 1) |
| `created_at` | `timestamptz` NOT NULL | Set from the application clock; usage is the sum over the last 24 hours |

**Index**: `(user_id, created_at)`. The daily budget (`EMBED_DAILY_LIMIT`, FR-022a) is
`EMBED_DAILY_LIMIT - sum(chunks)` over the rolling window, so it survives restarts.

## Not persisted

- **MCP server state**: none. Configuration comes from the environment; every call goes to the
  API, so a revoked token fails on the next call and nothing stale is served.
- **Evaluation results**: written to `apps/mcp/eval/EVALUATION.md`, not the database.
