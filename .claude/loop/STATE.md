# Autopilot state

Read by `/autopilot` at the start of every iteration; updated and committed at the end of each.

## Run

- **Scope:** specs/002-mcp-server milestone M4 (US4 evaluation): T031, T032, T032a, T032b, T032c,
  T032d, T033. Out of scope: T015, T034-T037.
- **Branch:** `002-mcp-search-eval` (also allowed: `claude/laughing-lamport-4j6uhp`)
- **Run started:** not started
- **Iteration:** 0 of 25
- **Compactions this run:** 0 of 2
- **Attempts on current problem:** 0 of 3
- **No-progress streak:** 0 of 2
- **Status:** ready (set up, supervised first iteration pending)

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

- Setup script now installs `postgresql-16-pgvector`; not yet proven in a fresh session.
- SC-005 (80% recall with a real embedding model) cannot be measured in the cloud; the report must
  say "not measured" and list it as open for someone with Ollama.
- `SEMANTIC_MIN_SIMILARITY = 0.5` in apps/api/src/modules/search/service.ts is a first guess; to
  be calibrated with a real model.
- Local Docker users may need `docker compose down -v` once after the image change (mention in
  README at T037).
- PR plan: one PR for M3 search (ready once the fresh-session pgvector check passes), one for M4.

## Log (newest first)

- Setup: protocol skill and state file written; allowlist proposed, not active.
