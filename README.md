# ApplyTrack

[![CI](https://github.com/anarchygene/applytrack/actions/workflows/ci.yml/badge.svg)](https://github.com/anarchygene/applytrack/actions/workflows/ci.yml)

**A contract-first REST API for running a job search like a sales pipeline**, with a light React
dashboard on top. You can track applications through hiring stages with a dated timeline, get
automatic follow-up reminders, see SQL-computed statistics about what's working, and optionally
have Claude tailor your resume bullets to a specific job post.

> **Live demo:** _add your Render URL here after deploying_. Click **Try the demo** to get a
> private sandbox account pre-filled with sample data, deleted automatically after 24 hours.
> Interactive API reference: `/docs`.

The backend is the focus of this project. It was built spec-first with
[GitHub Spec Kit](https://github.com/github/spec-kit). The constitution, specification, research,
data model, API contract and task list are all in [`specs/`](specs/001-job-tracker-mvp) and
[`.specify/memory/constitution.md`](.specify/memory/constitution.md).

---

## Highlights

| Area | What it demonstrates |
|------|----------------------|
| **Contract-first API** | One Zod schema per route drives runtime validation, TypeScript types and the OpenAPI 3.1 document. The frontend client is *generated* from that document, and CI fails if the committed contract drifts from the code. |
| **Consistent errors** | Every error is RFC 9457 `application/problem+json` with a stable machine-readable `code`, field-level validation errors and a request id. |
| **Security** | argon2id password hashing, opaque session tokens stored only as SHA-256 hashes, sliding 7-day expiry, httpOnly `SameSite=Lax` cookies or Bearer tokens, timing-safe login, per-route rate limits, strict CSP and helmet headers. Every query is scoped by owner at the repository layer, so other users' records return `404`. |
| **Data & SQL** | PostgreSQL with Drizzle ORM, versioned migrations, check constraints and composite indexes. Statistics use one CTE with `GROUP BY ROLLUP` for overall plus per-source funnels, and `generate_series` for zero-filled weekly counts. |
| **Domain logic** | Stage-transition rules, applied-date stamping in the user's time zone, and transactional stage changes that write the timeline event, update the application and create the automatic follow-up atomically. |
| **Optional AI** | Claude structured outputs validated against a Zod schema, behind a provider interface. Timeouts, input caps, a rolling 24-hour per-user quota stored in the database, and graceful `503` when not configured. Tests use a fake provider. |
| **Testing** | 82 Vitest tests: unit tests for pure domain logic, and HTTP-level integration tests (`fastify.inject`) against a **real PostgreSQL**, including a cross-user isolation suite and a hand-calculated statistics dataset. |
| **Operations** | Structured pino logs with request ids and secret redaction, `/health` + `/ready`, Zod-validated env config that fails fast, graceful shutdown, multi-stage Docker image, GitHub Actions CI, Render blueprint. |

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    SPA["React dashboard<br/>(Vite, TanStack Query)<br/>typed client generated from OpenAPI"]
  end
  subgraph Render["Render web service (one Docker image)"]
    direction TB
    F["Fastify<br/>helmet · rate limit · sessions"]
    R["Routes<br/>Zod schemas → validation + OpenAPI"]
    S["Services<br/>business rules, transactions"]
    Repo["Repositories<br/>Drizzle, owner-scoped SQL"]
    J["Demo cleanup job"]
    F --> R --> S --> Repo
  end
  DB[("Neon PostgreSQL")]
  AI["Claude API<br/>(optional)"]
  SPA -- "same-origin JSON + httpOnly cookie" --> F
  Repo --> DB
  J --> DB
  S -. "TailoringProvider" .-> AI
```

```
apps/
├── api/                       Fastify + TypeScript (the focus)
│   ├── src/
│   │   ├── app.ts             buildApp(): plugins, error contract, docs, routing
│   │   ├── server.ts          entrypoint: config, migrations, graceful shutdown
│   │   ├── config.ts          Zod-validated environment
│   │   ├── db/                schema, client, migrator
│   │   ├── domain/            pure logic: stage transitions, reminders, dates
│   │   ├── lib/               auth/session plugin, problem+json errors, shared schemas
│   │   ├── modules/           auth · applications · reminders · stats · tailoring
│   │   │                      (routes → service → repository per module)
│   │   └── jobs/              demo account cleanup
│   ├── drizzle/               SQL migrations (committed)
│   ├── openapi.json           generated API contract (committed, drift-checked in CI)
│   └── test/                  unit/ and integration/ suites
└── web/                       React + Vite + Tailwind dashboard (a thin API client)
specs/001-job-tracker-mvp/     Spec Kit: spec, plan, research, data model, contract, tasks
```

## API at a glance

The full interactive reference is served at **`/docs`** (Scalar), generated from the code.

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/v1/auth/register` · `/login` · `/logout` · `/demo` | Accounts and sessions |
| `GET` `PATCH` `DELETE` | `/v1/me` | Profile, time zone, account deletion |
| `GET` `PUT` | `/v1/me/resume` | Base resume for AI tailoring |
| `GET` `POST` | `/v1/applications` | Search, filter, sort and paginate; create |
| `GET` `PATCH` `DELETE` | `/v1/applications/{id}` | Read, update, delete |
| `POST` | `/v1/applications/{id}/stage` | Move through the pipeline (validated transitions) |
| `GET` | `/v1/applications/{id}/timeline` | Stage history |
| `GET` · `POST` · `PATCH` `DELETE` | `/v1/reminders` · `/v1/applications/{id}/reminders` · `/v1/reminders/{id}` | Overdue / today / upcoming reminders |
| `GET` | `/v1/stats` | Funnel, weekly pace, response rate by source |
| `GET` · `GET` `POST` | `/v1/ai/status` · `/v1/applications/{id}/tailorings` | Optional AI resume tailoring |

```bash
# Example: start a demo session and query it with the returned bearer token
TOKEN=$(curl -s -X POST localhost:4000/v1/auth/demo | jq -r .token)
curl -s localhost:4000/v1/stats -H "Authorization: Bearer $TOKEN" | jq '.responseRate, .bySource'
```

## Running locally

Prerequisites: Node.js ≥ 22.12 (24 LTS recommended) and Docker.

```bash
npm install
cp apps/api/.env.example apps/api/.env
docker compose up -d db          # PostgreSQL 17 + pgvector on localhost:5433 (dev + test databases)
npm run db:migrate
npm run dev                      # API on :4000, dashboard on :5173 (proxied, same origin)
```

Open http://localhost:5173 and click **Try the demo**, or browse the API at
http://localhost:4000/docs. To enable AI tailoring, set `ANTHROPIC_API_KEY` in `apps/api/.env`.

### Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `DATABASE_URL` | – (required) | PostgreSQL connection string (`?sslmode=require` for Neon) |
| `DATABASE_URL_UNPOOLED` | falls back to `DATABASE_URL` | Direct connection used only for migrations (Neon's non-`-pooler` URL) |
| `PORT` / `HOST` | `4000` in `.env.example` (`3000` in Docker) / `0.0.0.0` | Listen address |
| `LOG_LEVEL` | `info` | pino level, or `silent` |
| `COOKIE_SECURE` | `false` (`true` in Docker) | Send the session cookie over HTTPS only |
| `MIGRATE_ON_START` | `false` | Apply migrations before listening |
| `WEB_DIST_DIR` | – | Serve the built dashboard from this directory |
| `ANTHROPIC_API_KEY` | – | Enables AI tailoring when set |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Model for tailoring (`claude-haiku-5-5` is much cheaper for a public demo) |
| `AI_DAILY_LIMIT` | `10` | Tailoring requests per user per rolling 24 hours |
| `AI_ALLOW_DEMO` | `false` | Let temporary demo accounts use AI |

## Testing

```bash
npm run lint && npm run typecheck && npm test
```

- **Unit** (`apps/api/test/unit`): stage transitions, reminder grouping, time-zone date maths.
- **Integration** (`apps/api/test/integration`): every user story through HTTP against the
  `applytrack_test` database, with tables truncated before each test. Includes
  `isolation.test.ts` (no cross-user access on any route), `stats.test.ts` (hand-calculated
  reference dataset), a rate-limit test, and an OpenAPI completeness check.
- An injectable clock makes session expiry, reminder due dates and the AI quota window
  deterministic.
- **Personal access tokens** (`tokens.test.ts`, `token-access.test.ts`): lifecycle, the
  10-token limit, and the access matrix (read vs write, session-only routes, cross-user,
  revoked and expired).
- **MCP server** (`apps/mcp`): `cd apps/mcp; uv run pytest`. See [apps/mcp/README.md](apps/mcp/README.md).
- **MCP evaluation**: [apps/mcp/eval/EVALUATION.md](apps/mcp/eval/EVALUATION.md) reports latency,
  behaviour under faults, search quality, groundedness and the access-control matrix over invented
  demo data. Its header names the commit and date of the run that produced it. Regenerate it with
  `cd apps/mcp; uv run python -m eval.run` (see [Evaluation](apps/mcp/README.md#evaluation)).

### Testing by hand (Windows PowerShell)

These steps work in Windows PowerShell 5.1 and PowerShell 7. Use two windows, both opened in the
repository root.

**Window 1: start the app.** Leave it running.

```powershell
docker compose up -d db
npm run db:migrate
npm run dev
```

**Dashboard:** open http://localhost:5173 and click **Try the demo**. The demo account has
invented applications, reminders and a resume, and is deleted after 24 hours.

**Window 2: the API.** Run the blocks in order, in the same window: later blocks use variables
from earlier ones.

1. Start a demo session and add a helper that prints the status and error code of a call. The
   `-Body '{}'` matters: without a body, Windows PowerShell sends a form content type, which the
   API rejects.

   ```powershell
   $api = "http://127.0.0.1:4000"
   $s = Invoke-RestMethod -Method Post "$api/v1/auth/demo" -ContentType 'application/json' -Body '{}'
   $session = @{ Authorization = "Bearer $($s.token)" }
   function Invoke-Check {
     param([string]$Method, [string]$Path, [hashtable]$Headers, [string]$Body)
     $params = @{ Method = $Method; Uri = "$api$Path"; Headers = $Headers }
     if ($Body) { $params.ContentType = 'application/json'; $params.Body = $Body }
     try { Invoke-RestMethod @params | Out-Null; "$Method $Path -> OK" }
     catch {
       if (-not $_.ErrorDetails) { return "$Method $Path -> no response: $($_.Exception.Message)" }
       "$Method $Path -> $($_.Exception.Response.StatusCode.value__) $(($_.ErrorDetails.Message | ConvertFrom-Json).code)"
     }
   }
   ```

2. Read data with the session:

   ```powershell
   (Invoke-RestMethod "$api/v1/applications?pageSize=5" -Headers $session).items | Select-Object company, role, stage
   (Invoke-RestMethod "$api/v1/stats" -Headers $session).totals
   ```

   Expected: five applications, and totals of 15 applications, 12 submitted, 6 responses, 2 offers.

3. Create a read-only personal access token. The full token is returned only in this response:

   ```powershell
   $t = Invoke-RestMethod -Method Post "$api/v1/tokens" -Headers $session -ContentType 'application/json' -Body '{"name":"Laptop","scope":"read"}'
   $t | Select-Object name, prefix, scope, expiresAt
   $pat = @{ Authorization = "Bearer $($t.token)" }
   ```

   Expected: scope `read` and an expiry 90 days from now.

4. Check what the read token may do:

   ```powershell
   Invoke-Check GET  /v1/applications $pat
   Invoke-Check POST /v1/applications $pat '{"company":"X","role":"Y"}'
   Invoke-Check GET  /v1/tokens $pat
   Invoke-Check POST /v1/auth/logout $pat '{}'
   ```

   Expected, in order: `OK`, `403 insufficient_scope`, `403 session_required`,
   `403 session_required`.

5. The token list never shows the secret:

   ```powershell
   (Invoke-RestMethod "$api/v1/tokens" -Headers $session).items | Select-Object name, prefix, scope, lastUsedAt
   ```

6. Revoke the token; it stops working at once:

   ```powershell
   Invoke-Check DELETE "/v1/tokens/$($t.id)" $session
   Invoke-Check GET /v1/applications $pat
   ```

   Expected: `OK`, then `401 unauthorized`.

To try the MCP server, create another token as in step 3 and follow
[Testing by hand in apps/mcp/README.md](apps/mcp/README.md#testing-by-hand).

### Running against Neon

The repository is linked to a Neon project (`neon.ts` declares its services; `.neon` and the
pulled credentials in `.env.local` are gitignored). With the [Neon CLI](https://neon.com/docs/reference/cli-quickstart):

```bash
neon env pull              # writes DATABASE_URL (pooled) and DATABASE_URL_UNPOOLED (direct) to .env.local
npm run build
npm run db:migrate:neon    # migrations over the direct connection
npm run start:neon         # API (and dashboard, if WEB_DIST_DIR is set) on the pooled connection
```

The `pg` driver is configured for Neon's URLs: `channel_binding=require` is honoured
(SCRAM-SHA-256-PLUS) and `sslmode=require` is pinned to `verify-full` so certificate checks
survive the driver's next major version.

## Deployment (Render + Neon, free tiers)

1. Create a Neon project and copy two connection strings from **Connect**: the **pooled** one
   (hostname contains `-pooler`) and the **direct** one (pooling toggled off).
2. In Render, choose **New → Blueprint** and select this repository. `render.yaml` defines one
   Docker web service.
3. When prompted, paste the pooled URL into `DATABASE_URL` and the direct URL into
   `DATABASE_URL_UNPOOLED` (optionally also `ANTHROPIC_API_KEY`). Migrations run on start
   (`MIGRATE_ON_START=true`) over the direct connection, as Neon recommends, while the app's
   queries use the pooler.
4. Check `https://<service>.onrender.com/health`, then try the demo.

The dashboard is served by the API from the same origin, so cookies stay first-party. This avoids
the third-party-cookie problem a separate static site on `onrender.com` would have, because that
domain is on the public suffix list.

## How it was built: Spec-Driven Development

This repo follows the [Spec Kit](https://github.com/github/spec-kit) workflow:

1. **Constitution**: non-negotiable principles (contract-first, test-first on real Postgres,
   secure by default, layered simplicity, operability, graceful optional integrations).
2. **Specify**: user stories with priorities and acceptance scenarios, plus functional
   requirements and measurable success criteria.
3. **Plan**: research decisions with alternatives considered, data model, HTTP contract and
   quickstart, checked against the constitution.
4. **Tasks**: 65 tasks ordered by user story so each slice is independently testable.
5. **Implement**: tests and code per story, checked off in `tasks.md`.

## Possible next steps

- Email or push delivery for reminders (a job queue would be justified at that point)
- Password reset and email verification
- CSV import/export and a browser extension to save postings
- Redis-backed rate limiting for running more than one instance

## License

MIT
