# ApplyTrack MCP server

Lets an AI assistant (Claude Desktop, Claude Code or any [MCP](https://modelcontextprotocol.io)
client) read your ApplyTrack job search: applications, stage history, reminders, statistics and
your resume. It runs on your machine over stdio and talks to ApplyTrack only through the public
`/v1` API with a personal access token. It never touches the database.

| Capability | Kind | What it does |
|------------|------|--------------|
| `list_applications` | tool | List applications, filter by stage or text, 50 per page at most |
| `get_application` | tool | One application with job description, notes and stage history |
| `list_reminders` | tool | Overdue, due today and upcoming follow-ups |
| `get_stats` | tool | Totals, stage counts, response and offer rates, weekly activity |
| `applytrack://resume` | resource | Your base resume text |
| `applytrack://stats` | resource | Statistics as JSON |
| `applytrack://applications/{id}` | resource | One application with history as JSON |
| `weekly_review` | prompt | A weekly review of your search with next actions |

All tools are read-only. Contract: [`specs/002-mcp-server/contracts/mcp-server.md`](../../specs/002-mcp-server/contracts/mcp-server.md).

## Requirements

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- A running ApplyTrack API (locally `npm run dev` from the repository root serves it on port 4000)
- A personal access token: `POST /v1/tokens` while signed in, e.g. from the API docs at `/docs`.
  A `read` token is enough and is the safer choice.

## Configuration

| Variable | Required | Default | Notes |
|----------|----------|---------|-------|
| `APPLYTRACK_API_URL` | yes | | e.g. `http://127.0.0.1:4000` |
| `APPLYTRACK_TOKEN` | yes | | starts with `atp_`; never logged |
| `APPLYTRACK_TIMEOUT_SECONDS` | no | `10` | 1 to 30 |
| `LOG_LEVEL` | no | `info` | `debug`, `info`, `warning`, `error` |

Use `127.0.0.1` rather than `localhost` for a local API. On Windows `localhost` resolves to IPv6
first, and the API listens on IPv4, so every new connection waits about 250 ms for the fallback.

Invalid settings stop the server at start with a message on stderr (exit code 2). Logs are JSON
lines on stderr, one per call, with a request id that also appears in the API's logs. They never
contain the token, resume text, job descriptions or notes.

## Connect an assistant

**MCP Inspector** (browser UI to call each tool by hand), from the repository root. The Inspector
does not pass your shell's environment to the server, so give the settings with `-e`:

```powershell
npx @modelcontextprotocol/inspector -e APPLYTRACK_API_URL=http://127.0.0.1:4000 -e APPLYTRACK_TOKEN=atp_... uv --directory apps/mcp run applytrack-mcp
```

**Claude Code**:

```powershell
claude mcp add applytrack -e APPLYTRACK_API_URL=http://127.0.0.1:4000 -e APPLYTRACK_TOKEN=atp_... -- uv --directory "C:\path\to\applytrack\apps\mcp" run applytrack-mcp
```

**Claude Desktop**: add to `claude_desktop_config.json` (Settings → Developer → Edit Config) and
restart the app:

```json
{
  "mcpServers": {
    "applytrack": {
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\applytrack\\apps\\mcp", "run", "applytrack-mcp"],
      "env": {
        "APPLYTRACK_API_URL": "http://127.0.0.1:4000",
        "APPLYTRACK_TOKEN": "atp_..."
      }
    }
  }
}
```

Then ask, for example: "Which of my applications have overdue follow-ups?" or run the
`weekly_review` prompt.

The token in these files is a secret: keep it out of version control, and revoke it in ApplyTrack
(`DELETE /v1/tokens/{id}`) if it leaks. It stops working immediately.

## Testing by hand

Windows PowerShell 5.1 or PowerShell 7, in the repository root. The expected values below are for
a fresh demo account, which always has the same invented data.

**1. Automated tests first.** These start their own API, so only the database needs to be up:

```powershell
docker compose up -d db
```
```powershell
cd apps/mcp; uv sync; uv run pytest; cd ../..
```

Expected: `25 passed`.

**2. Start the app** in its own window (window 1) and leave it running:

```powershell
npm run dev
```

**3. Fail-fast check.** In a second window (window 2), start the server without settings:

```powershell
uv --directory apps/mcp run applytrack-mcp; "exit code: $LASTEXITCODE"
```

Expected: `Invalid ApplyTrack MCP configuration` listing both missing variables, and exit code 2.

**4. Create a demo account and a read token** in window 2:

```powershell
$api = "http://127.0.0.1:4000"
$s = Invoke-RestMethod -Method Post "$api/v1/auth/demo" -ContentType 'application/json' -Body '{}'
$session = @{ Authorization = "Bearer $($s.token)" }
$t = Invoke-RestMethod -Method Post "$api/v1/tokens" -Headers $session -ContentType 'application/json' -Body '{"name":"MCP Inspector","scope":"read"}'
$t | Select-Object name, prefix, scope
```

**5. Open the MCP Inspector** in a new window (window 3), so window 2 stays free for step 7:

```powershell
$cmd = "npm exec --yes -- @modelcontextprotocol/inspector -e APPLYTRACK_API_URL=$api -e APPLYTRACK_TOKEN=$($t.token) uv --directory apps/mcp run applytrack-mcp"
Start-Process powershell -WorkingDirectory (Get-Location) -ArgumentList '-NoExit', '-Command', $cmd
```

The Inspector opens in your browser. The settings are passed with `-e` because the Inspector does
not pass your shell's environment to the server. `npm exec` is used instead of `npx` because an
old global `npx` package fails with `cb.apply is not a function`; `npm uninstall -g npx` fixes that.

**6. Click through the Inspector.** Flip the **Connect** toggle on the `uv` server, then:

| Where | Action | Expected |
|-------|--------|----------|
| Servers | Connect | Green "Connected"; the header reads **ApplyTrack** |
| Tools | List | 4 tools, each marked READ-ONLY |
| Tools → `get_stats` | Execute Tool | `totals`: all 15, submitted 12, responded 6, offers 2 |
| Tools → `list_applications` | Turn on **Edit as JSON**, enter `{"stage": ["applied"]}`, Execute | `total` 4; every item has `id`, `company`, `role`, and no `jobDescription` |
| Tools → `get_application` | Paste an `id` from the previous result, Execute | The application with a `timeline` of stage changes |
| Tools → `get_application` | Enter `00000000-0000-4000-8000-000000000000`, Execute | Tool error: "Application not found" |
| Tools → `list_reminders` | Execute | `overdue` and `upcoming` lists, each reminder with its company and role |
| Resources → Base resume | Open | The demo resume as plain text |
| Resources → Application | Enter an `id`, read | The application and timeline as JSON |
| Prompts → Weekly job search review | Open | One user message asking for `get_stats`, `list_reminders` and `list_applications` |
| Console (right panel) | Read | One JSON line per call with `request_id`, `status` and `duration_ms`; no `atp_` token or resume text |

**7. Revoke the token while connected.** In window 2:

```powershell
Invoke-RestMethod -Method Delete "$api/v1/tokens/$($t.id)" -Headers $session
```

Then run `get_stats` again in the Inspector. Expected: tool error "The ApplyTrack access token is
invalid, expired or revoked". Close window 3 to stop the Inspector.

**8. Optional: a real assistant.** Create a new token as in step 4 and add it to Claude Desktop or
Claude Code as shown in [Connect an assistant](#connect-an-assistant). Then ask "Which of my
applications have overdue follow-ups?" or run the `weekly_review` prompt.

## Evaluation

`eval/` holds a repeatable evaluation over invented demo data (40 applications, 33 queries). It
starts its own API, seeds a new account through the public API, drives the MCP tools as an assistant
would, and writes [eval/EVALUATION.md](eval/EVALUATION.md).

```bash
cd apps/mcp
uv run python -m eval.run                      # keyword-only; needs DATABASE_URL (Postgres with pgvector)
uv run python -m eval.run --embedder ollama    # adds meaning-based search (needs Ollama and nomic-embed-text)
uv run python -m eval.run --smoke --output /tmp/smoke.md   # quick check of the harness itself
```

The full run takes about three minutes: the API allows 300 requests a minute, so the harness waits
out its rate limit during the 500-call latency measurement. Without a reachable Ollama the combined
search figures are reported as "not measured".

## Development

```powershell
cd apps/mcp
uv sync
uv run ruff check; uv run ruff format --check
uv run mypy
uv run pytest            # starts the real API on a free port; needs `docker compose up -d db`
```

`src/applytrack_mcp/models.py` is generated from `apps/api/openapi.json`. After changing the API,
run `npm run openapi` at the repository root and then:

```powershell
uv run python -m scripts.gen_models
```

CI fails if the committed models differ from the generated ones.
