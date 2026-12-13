# Autopilot state

Read by `/autopilot` at the start of every iteration; updated and committed at the end of each.

## Run

- **Scope:** specs/002-mcp-server milestone M4 (US4 evaluation): T031, T032, T032a, T032b, T032c,
  T032d, T033. Out of scope: T015, T034-T037.
- **Branch:** `002-mcp-search-eval` (also allowed: `claude/laughing-lamport-4j6uhp`)
- **Run started:** 2026-12-13 (supervised first run)
- **Iteration:** 7 of 25 done (T032d, T033); scope complete, final checks
- **Compactions this run:** 0 of 2
- **Attempts on current problem:** 0 of 3
- **No-progress streak:** 0 of 2
- **Status:** T032b, T032c, T032d, T033 done; real evaluation run written to apps/mcp/eval/EVALUATION.md

## Caps

3 attempts per problem, 25 iterations, 6 hours, stop on 2 iterations without progress, stop after
more than 2 compactions or if the rate limit is not "allowed".

## Decisions already made by the user

- Scope is the rest of milestone 3, meaning M4 (T031-T033); M3 search (T025-T030) is done.
- Pushes allowed without asking: `002-mcp-search-eval`, `claude/laughing-lamport-4j6uhp`.
- Open pull requests at milestone boundaries; merging stays with the user.
- No Ollama available: mark combined search "not measured" and move on (do not block on it).
- Escalate by push notification plus `.claude/loop/BLOCKED.md`.

## Done so far

- M1 tokens, M2 MCP read tools: merged to `main`.
- M3 search (T025-T030): built, tested, pushed (126 API tests, 34 MCP tests green).
- Spec findings C1, C2, A1 and the medium/low items: fixed in the spec.

## Open items to carry

- Setup script installs `postgresql-16-pgvector`; proven in a fresh session (pgvector, pwsh 7.7.1, npm test 126/126, pytest 34).
- SC-005 (80% recall with a real embedding model) cannot be measured in the cloud; the report must
  say "not measured" and list it as open for someone with Ollama.
- `SEMANTIC_MIN_SIMILARITY = 0.5` in apps/api/src/modules/search/service.ts is a first guess; to
  be calibrated with a real model.
- Local Docker users may need `docker compose down -v` once after the image change (mention in
  README at T037).
- PR #3 (M3 search + T031 + loop files) is open against main; the user merges. M4 gets its own PR once T033 is done. Ask the user whether to watch PR #3.

## Log (newest first)

- Iterations 4-7 (T032b, T032c, T032d, T033): retrieval (recall@5, MRR, UTF-16 groundedness), access matrix
  (expired token reported "not measured": the public API cannot move its clock), report writer, `--smoke`
  and `--output` options, README links. Real run: SC-003, SC-004, SC-006, SC-007 pass; keyword recall@5 58%
  overall (100% keyword queries, 0% semantic); combined search not measured (no Ollama). CI fix: seeding now
  waits out the API's 429 (CI shares one API across tests and exceeded 300 requests a minute).

- Iteration 3 (T032a): tests first (`tests/test_eval_performance.py`, 9 tests), then `eval/performance.py`
  (nearest-rank p50/p95, `measure_latency` over 100 calls per read tool, `DelayProxy`, fault run with the
  API stopped and slowed) and `eval/session.py`. Finding: the API rate-limits to 300 requests a minute
  per client, so 500 calls in a burst get 429; the harness waits the limit out, repeats the call and
  reports the pauses (not counted as latency). Latency test takes about 2 minutes (run it on its own).
  MCP gate green (ruff, mypy, 49 + 9 tests). Next: T032b. T033 needs EVALUATION.md, so it follows T032d.

- Iteration 2 (T032): tests first (`tests/test_eval_harness.py`, 8 tests), then `eval/` package:
  `dataset.py`, `seed.py` (registers a fresh account via the API, creates 40 applications, issues a
  read token), `api_process.py` (starts, stops and restarts the API child process, for the fault
  run), `run.py` (`--embedder ollama|none`, `--api-url`, `--database-url`, `--ollama-url`; an
  unreachable Ollama prints a clear error and continues keyword-only). Added `eval` to mypy,
  `pythonpath = ["."]` to pytest and an S603 ignore for `eval/**` in ruff. MCP gate: 49 tests,
  ruff, mypy green. Postgres had stopped again between iterations: always run `pg_isready` and
  `pg_ctlcluster 16 main start` first.
- Iteration 1 (T031): wrote tests first (`apps/mcp/tests/test_eval_data.py`), then generated 40 invented
  applications and 33 queries (19 keyword, 14 semantic with no shared vocabulary) into
  `apps/mcp/eval/data/`. MCP gate green (41 tests, ruff, mypy). Observation: Postgres was stopped
  after the environment restarted; `pg_ctlcluster 16 main start` fixes it (the loop should check
  `pg_isready` first). Long-description test threshold lowered to 300 chars: descriptions are
  short, which still yields several passages for the longest ones.
- Setup: protocol skill and state file written; allowlist proposed, not active.
