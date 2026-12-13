# ApplyTrack

Job application tracker: a contract-first REST API (Fastify + Zod + Drizzle + PostgreSQL), a React
dashboard, and a read-only Python MCP server. Built spec-first with GitHub Spec Kit.

## Workflow: spec-driven (read this first)

Non-trivial changes follow Spec Kit: **specify → plan → tasks → implement**, using the skills in
`.claude/skills/` (`/speckit-specify`, `/speckit-clarify`, `/speckit-plan`, `/speckit-tasks`,
`/speckit-analyze`, `/speckit-implement`). Do not jump straight to code for a new feature.

- The constitution is `.specify/memory/constitution.md`. It overrides ad-hoc preferences. Every plan
  needs a Constitution Check; record deviations in the plan's Complexity Tracking table. Amend it
  only through `/speckit-constitution`.
- Specs live in `specs/NNN-name/` (`spec.md`, `plan.md`, `research.md`, `data-model.md`,
  `contracts/`, `tasks.md`). Work on the next unchecked task in `tasks.md` and tick it (`- [X]`)
  when done. Open work today: `specs/002-mcp-server/tasks.md`.
- A small bug fix, CI change or docs tweak doesn't need its own new spec, provided it adds or
  changes no endpoint, schema or migration, dependency, or behaviour that a `spec.md` describes.
  Anything beyond that goes through Spec Kit, and a fix that changes described behaviour also
  updates the spec. (The constitution has no such exception; this is a working convention.)
- If code and spec disagree, stop and say so. Don't silently change either.
- Long autonomous runs use `/autopilot` (`.claude/skills/autopilot/SKILL.md`); its state lives in
  `.claude/loop/STATE.md` and a fresh session resumes from it.
- Spec Kit's helper scripts are PowerShell (`.specify/scripts/powershell`, `script: ps`).
  The cloud environment installs `pwsh` in its setup script. If it is missing (for example on a
  machine without it), create the feature folder and branch by hand, following the `NNN-short-name`
  convention.

## Layout

- `apps/api`: Fastify API. Routes → services → repositories (SQL only in repositories).
  Migrations in `apps/api/drizzle`.
- `apps/web`: React + Vite dashboard. Its API client is *generated* from the OpenAPI document.
- `apps/mcp`: Python 3.12+ MCP server (uv, pytest, ruff, mypy strict). Talks only to the public
  HTTP API, never the database.
- `specs/`, `.specify/`: specs, templates, constitution.

## Commands

Run from the repo root unless noted.

```bash
npm ci
npm run lint
npm run typecheck
npm test                      # API tests; needs real PostgreSQL
npm run openapi               # regenerate apps/api/openapi.json and apps/web/src/api/schema.d.ts
npm run build
npm run db:generate           # after schema changes; commit the migration
cd apps/mcp && uv sync --locked && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest
cd apps/mcp && uv run python -m scripts.gen_models   # regenerate models.py from openapi.json
```

CI (`.github/workflows/ci.yml`) runs all of the above and fails if the generated OpenAPI files or
`apps/mcp/src/applytrack_mcp/models.py` are out of date. After changing any route schema, run
`npm run openapi` and then `gen_models`, and commit the results.

## Database for tests

Tests run against a real PostgreSQL (never mock the database). Locally, `docker compose up -d`
exposes it on port **5433**, which is what the test default expects. In the cloud environment there
is no Docker: Postgres 16 runs on port **5432** with the `applytrack` role and the `applytrack` and
`applytrack_test` databases. `TEST_DATABASE_URL` and `DATABASE_URL` are set in the environment
there. If `pg_isready` fails, start it with `pg_ctlcluster 16 main start`.

## Rules that are easy to break

- Every endpoint declares Zod request and response schemas. The OpenAPI document is generated, never
  hand-edited. Errors are RFC 9457 `application/problem+json` with a stable `code`.
- Every query on user-owned data is scoped by the authenticated user's id in the repository layer.
  Another user's resource returns `404`.
- Tests must not call third parties. Fake the LLM and embedding providers behind their interfaces.
  Optional integrations (Claude, embeddings) must degrade to a documented `503`, never break core
  features.
- Secrets come from the environment only. Never commit `.env*`, and never log tokens, passwords or
  resume text. Personal access tokens are stored hashed and shown once.
- Schema changes ship as committed, versioned migrations.
- No new dependency or abstraction without a current requirement (YAGNI).
- Keep the README accurate (setup, env vars, architecture, how to run tests).
- Commits use Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `ci:`).
