# Feature Specification: ApplyTrack MCP Server

**Feature Branch**: `002-mcp-server`

**Created**: 2026-12-08

**Status**: Draft

**Input**: User description: "Add an MCP server so AI assistants (Claude Desktop, Claude Code) can
use a user's ApplyTrack data. A user creates a personal access token in ApplyTrack (scopes: read,
write; revocable; shown once) and configures the MCP server with it. Through the server, an
assistant can list and filter the user's applications, read one application with its stage
timeline, read the user's resume, get pipeline statistics, and search the user's job descriptions
and notes by meaning or keyword, receiving the exact matching snippets with the application they
came from. The server must only ever see the token owner's data, must refuse writes with a
read-only token, and must return clear errors when ApplyTrack is unreachable. The MCP server is a
separate Python app that talks to ApplyTrack only through its public HTTP API. Success: an
evaluation over at least 25 benchmark queries reports p95 latency, recall@5, groundedness of every
snippet, and passes every access-control case."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Give an AI tool safe, limited access to my account (Priority: P1)

A signed-in user creates a personal access token for a tool they want to connect, gives it a name
("Claude Desktop on laptop"), picks how long it lasts, and picks what it may do: read only, or
read and write. ApplyTrack shows the full token once; afterwards the user sees only its name, a
short prefix, its scope, when it was created, when it was last used and when it expires. The user
can revoke any token at any time, and it stops working immediately. A token can read or change
only its owner's data and can never manage tokens, change the password or delete the account.

**Why this priority**: Every other story depends on a credential the user can hand to an AI tool
without handing over their password. On its own it also lets the user script against their data
safely.

**Independent Test**: Create a read token and a write token for one account; call the API with
each; confirm reads work for both, writes work only with the write token, the other account's data
is never visible, and a revoked or expired token is rejected.

**Acceptance Scenarios**:

1. **Given** a signed-in user, **When** they create a token named "Laptop" with read scope and a
   90-day lifetime, **Then** the full token is shown once, and their token list shows "Laptop",
   its prefix, scope "read", creation date and expiry date, but never the full token again.
2. **Given** a read-scope token, **When** it is used to list applications, **Then** the user's
   applications are returned; **When** it is used to create, edit, delete or move an application,
   **Then** the request is refused as forbidden and nothing changes.
3. **Given** a write-scope token, **When** it is used to move an application to a new stage,
   **Then** the move succeeds exactly as it would from the dashboard.
4. **Given** user A's token, **When** it requests user B's application by id, **Then** the system
   responds as if the application does not exist.
5. **Given** a token the user has revoked, or one past its expiry, **When** it is used, **Then**
   the request is rejected as unauthenticated.
6. **Given** any token, **When** it is used to create or revoke tokens, change the password, sign
   out or delete the account, **Then** the request is refused; those actions require the user's
   own signed-in session.

---

### User Story 2 - Ask my AI assistant about my job search (Priority: P2)

The user adds the ApplyTrack MCP server to their AI assistant with their token. They can then ask
things like "Which applications are still in Screening?", "Show me the timeline for the Grab
role", "How is my search going?" or "Read my resume and compare it with my DBS application". The
assistant answers from the user's real data, naming the applications it used. If ApplyTrack is
down or the token stops working, the assistant reports that clearly instead of failing silently.

**Why this priority**: This is the core value of the MCP server: the user's tracker becomes
something they can talk to.

**Independent Test**: Connect an assistant to the server with a read token over seeded demo data;
ask for applications in one stage, one application's timeline, the pipeline statistics and the
resume; confirm every answer matches the data in ApplyTrack.

**Acceptance Scenarios**:

1. **Given** a connected assistant, **When** the user asks for applications in "Screening",
   **Then** the assistant receives exactly the user's applications in that stage, each with its id,
   company and role.
2. **Given** a connected assistant, **When** the user asks about one application, **Then** the
   assistant receives that application's details and its stage timeline in date order.
3. **Given** a connected assistant, **When** the user asks how their search is going, **Then** the
   assistant receives the same statistics the dashboard shows.
4. **Given** ApplyTrack is unreachable, **When** the assistant calls any capability, **Then** it
   gets a clear "ApplyTrack is unavailable" error within the time limit, and the server keeps
   running.
5. **Given** the token was revoked, **When** the assistant calls any capability, **Then** it gets
   a clear "token is invalid or revoked" error.
6. **Given** the server is started without a token or with an invalid one, **Then** it refuses to
   start and says which setting is wrong.

---

### User Story 3 - Find job posts by meaning, with the evidence (Priority: P3)

The user asks their assistant something like "Which of my applications mention Kubernetes?" or
"Which roles involve building data pipelines?". The assistant searches the user's job descriptions
and notes and gets back the best matches, each with the application it came from and the exact
passage that matched, so it can quote the evidence instead of guessing.

**Why this priority**: Job descriptions are long, unstructured text. Search with cited passages is
what makes the assistant's answers trustworthy; it builds on Stories 1 and 2.

**Independent Test**: Over seeded demo data, run a set of benchmark queries; confirm each result
names its application and that every returned passage appears word for word in that application's
job description or notes.

**Acceptance Scenarios**:

1. **Given** applications whose job descriptions mention "Kubernetes", **When** the user searches
   "kubernetes", **Then** those applications are returned with the passages containing the word.
2. **Given** a job description about "building ETL jobs", **When** the user searches "data
   pipelines", **Then** that application is returned when meaning-based matching is available.
3. **Given** meaning-based matching is not configured, **When** the user searches, **Then**
   keyword matching still returns results and the response says which mode was used.
4. **Given** the user edits a job description, **When** they search shortly afterwards, **Then**
   results reflect the edited text, not the old text.
5. **Given** another user's job descriptions match the query, **Then** none of them are returned.

---

### User Story 4 - Prove the integration works (Priority: P4)

The developer runs one repeatable evaluation over seeded demo data and gets a report showing how
fast each capability responds, how reliably it handles failures, how well search finds the right
applications, whether every cited passage is genuine, and whether every access-control case
behaves correctly.

**Why this priority**: Without measurement, claims about the server's quality are opinions. The
report also documents limitations honestly.

**Independent Test**: Run the evaluation from a clean checkout following the README; confirm it
produces the report with every section filled in.

**Acceptance Scenarios**:

1. **Given** seeded demo data, **When** the evaluation runs, **Then** the report lists p50 and p95
   response time per capability over at least 100 calls each.
2. **Given** at least 25 benchmark queries with expected applications, **When** the evaluation
   runs, **Then** the report lists recall@5 and mean reciprocal rank for keyword-only and for
   combined search.
3. **Given** the evaluation runs, **Then** it checks every returned passage against its source and
   reports the share that are exact excerpts.
4. **Given** the access-control matrix (cross-user, read vs write, revoked, expired, missing
   token), **When** the evaluation runs, **Then** each case is listed with pass or fail. The
   expired-token case cannot be reproduced through the public API (it cannot move its clock), so
   the report lists it as "not measured" and points to the API test that covers it
   (`apps/api/test/integration/token-access.test.ts`).
5. **Given** ApplyTrack is stopped or slowed during a fault run, **Then** the report lists how each
   capability failed and how long it took to fail.

---

### User Story 5 - Let my assistant update a stage for me (Priority: P5, optional)

With a write token, the user tells their assistant "I got an interview invite from Grab, move it to
Interviewing". The assistant moves the application, with a note, following the same stage rules as
the dashboard, and shows the updated timeline.

**Why this priority**: Useful but riskier: it is the only capability that changes data, so it comes
last and only with an explicitly granted write token.

**Independent Test**: With a write token, move an application through the assistant and confirm
the timeline; with a read token, confirm the same request is refused and nothing changes.

**Acceptance Scenarios**:

1. **Given** a write token, **When** the assistant moves an application to "Interviewing" with a
   note, **Then** the stage changes and the timeline gains one entry with that note.
2. **Given** a read token, **When** the assistant attempts the same move, **Then** it gets a clear
   "this token cannot make changes" error and the application is unchanged.
3. **Given** an application in a closed stage, **When** the assistant attempts a disallowed move,
   **Then** it gets the same refusal and reason the dashboard would give.

---

### Edge Cases

- A token is revoked while the MCP server is running: the next call fails with the revoked-token
  error; no cached data from before the revocation is returned.
- The user deletes their account: all their tokens stop working at once.
- A token is used after its expiry by seconds: it is rejected; expiry is exact, not rounded.
- A user tries to create an 11th active token: refused with a clear limit message.
- Two tokens with the same name: allowed; the prefix tells them apart.
- An application has no job description or notes: it is never a search result and is not an error.
- A search query is empty, whitespace only or longer than 200 characters: refused with a clear
  validation error.
- A job description is very long (up to the 20,000-character limit): search still returns short
  passages, never the whole text.
- ApplyTrack responds slowly: the MCP server gives up after its time limit and says so; it never
  hangs the assistant.
- The meaning-based matching service is down mid-search: keyword results are returned and the
  response says meaning-based matching was skipped.

## Requirements *(mandatory)*

### Functional Requirements

**Personal access tokens**

- **FR-001**: Signed-in users MUST be able to create a personal access token with a name
  (1–100 characters), a scope (`read`, or `write` which includes read) and a lifetime of 30, 90 or
  365 days (default 90).
- **FR-002**: The full token MUST be shown exactly once, at creation. Afterwards only its name, a
  short identifying prefix, scope, creation time, last-used time and expiry time are visible.
- **FR-003**: Users MUST be able to list their own tokens and revoke any of them; a revoked token
  MUST be rejected on its next use.
- **FR-004**: A user MUST NOT have more than 10 active (unrevoked, unexpired) tokens at once.
- **FR-005**: The system MUST accept a token as a credential on every endpoint that reads or
  changes the user's applications, stage history, reminders, statistics and resume.
- **FR-006**: A request with a read-scope token that would change data MUST be refused as
  forbidden, with nothing changed. A missing, malformed, unknown, revoked or expired token MUST be
  refused as unauthenticated.
- **FR-007**: A token MUST NOT be able to create, list or revoke tokens, change the password, sign
  out, delete the account, or use the paid AI resume-tailoring feature; those actions require the
  user's signed-in session.
- **FR-008**: The system MUST record when each token was last used, updated at most once per hour.
- **FR-009**: Token creation MUST be rate-limited like the other authentication actions.
- **FR-010**: Deleting an account MUST invalidate all of its tokens.

**MCP server: reading data**

- **FR-011**: The MCP server MUST read its ApplyTrack address and token from its environment, and
  MUST refuse to start, with a message naming the problem, if either is missing or the token is
  rejected.
- **FR-012**: Through the MCP server, an assistant MUST be able to: list the user's applications
  filtered by stage and by text in company or role, at most 50 per page; read one application with
  its stage timeline; get pipeline statistics; and read the user's resume.
- **FR-013**: Every application returned to the assistant MUST carry its id, company and role so
  the assistant can name its sources.
- **FR-014**: The MCP server MUST provide a ready-made "weekly review" prompt that asks the
  assistant to find stale applications and suggest next steps.
- **FR-015**: The MCP server MUST reach ApplyTrack only through its public API.
- **FR-016**: The MCP server MUST turn every failure into a clear message for the assistant:
  ApplyTrack unreachable or too slow (time limit 10 seconds), token invalid or revoked, token
  lacks write permission, item not found, or invalid input. It MUST keep running after any such
  failure.
- **FR-017**: The MCP server MUST log one structured entry per capability call with a request id,
  the capability name, duration and outcome. Logs MUST NOT contain the token, resume text or job
  description text.

**Search**

- **FR-018**: Users MUST be able to search their own job descriptions and notes with a query of
  1–200 characters, receiving at most 10 results (one per application). Each result carries the
  application id, company, role, a relevance score and up to 3 passages, each saying which field
  matched (job description or notes) and holding at most 300 characters.
- **FR-019**: Every returned passage MUST be an exact excerpt of the source text.
- **FR-020**: Keyword matching MUST always be available. Meaning-based matching MUST be used in
  addition when configured; each response MUST say which modes were used.
- **FR-021**: After a job description or notes are created or edited, search MUST reflect the new
  text within 60 seconds.
- **FR-022**: Search MUST only ever consider the requesting user's applications.
- **FR-022a**: Search and embedding calls MUST be limited per user: at most 60 searches per minute,
  and at most `EMBED_DAILY_LIMIT` chunk embeddings per user per rolling 24 hours (default 2,000).
  When the embedding budget is exhausted, keyword search still works and the response sets
  `semanticSkipped: "embedding limit reached"`. Chunks left without a vector are filled in later,
  within the budget.

**Changing data (optional story)**

- **FR-023**: With a write-scope token, an assistant MUST be able to move an application to a new
  stage with an optional note, under the same stage rules as the dashboard.

**Evaluation**

- **FR-024**: The project MUST include a repeatable evaluation that runs against seeded demo data
  and writes a report covering: p50/p95 response time per capability (at least 100 calls each);
  success rate under normal and fault conditions; recall@5 and mean reciprocal rank on at least 25
  benchmark queries, for keyword-only and combined search; the share of passages that are exact
  excerpts; and a pass/fail line for each access-control case. The report MUST state which
  embedding model produced the combined-search figures. When no real embedding model is reachable,
  the harness MUST still produce the keyword-only figures and MUST mark the combined-search
  section "not measured", not fill it with fake-embedder results.
- **FR-025**: Demo data MUST be invented for the purpose; it MUST NOT contain real job postings
  copied from job portals.

### Key Entities

- **Personal Access Token**: A credential a user creates for one tool. Has a name, an identifying
  prefix, a scope (read or write), creation, last-used and expiry times, and a revoked time if
  revoked. Belongs to exactly one user; only a one-way fingerprint of the secret is stored.
- **Searchable Passage** (stored as a `search_chunks` row): A short stretch of one application's job description or notes, kept so
  search can return evidence. Belongs to one application (and so to one user); replaced whenever
  the source text changes.
- **Benchmark Query**: A test question used by the evaluation, with the application(s) a correct
  search should return. Lives with the evaluation, not in user data.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can create a token and connect an AI assistant to their ApplyTrack data in
  under 5 minutes by following the README.
- **SC-002**: 100% of access-control cases pass: cross-user access, read versus write, revoked,
  expired and missing tokens.
- **SC-003**: On demo data, 95% of read capability calls, including keyword-only search, return in
  under 1 second. Combined (keyword plus meaning-based) search is measured and reported
  separately, with a target of 95% under 3 seconds, because it embeds the query.
- **SC-004**: 100% of search passages returned during the evaluation are exact excerpts of their
  source.
- **SC-005**: With meaning-based matching on, the expected application appears in the top 5
  results for at least 80% of benchmark queries, measured with a real embedding model that the
  report names; keyword-only results are reported beside it.
- **SC-006**: When ApplyTrack is unreachable, 100% of capability calls return a clear error within
  15 seconds, and the MCP server never crashes or hangs.
- **SC-007**: After a token is revoked, 0 requests made with it succeed.

## Assumptions

- The MCP server runs on the user's own computer and is started by their AI assistant (one user,
  one token). Hosting it remotely for many users, and signing in through OAuth, are out of scope
  for this feature.
- Token management is available through the API first; a small token screen in the dashboard's
  settings follows within this feature.
- Meaning-based matching uses an embedding model that may not be present (for example on the hosted
  demo); keyword search is the guaranteed baseline.
- Demo data is about 40 invented applications with realistic job descriptions, and 25 or more
  benchmark queries are written by hand against it.
- Job descriptions and notes are in English.
- The interactive "MCP App" interface and agent frameworks that use the server are out of scope;
  they may follow as separate features.
- Existing rules stay as they are: session sign-in for the dashboard, stage transition rules, field
  length limits and per-user data scoping.
