# Contract: ApplyTrack MCP Server (M2–M5)

Local stdio MCP server in `apps/mcp`, package `applytrack_mcp`, launched by an MCP client.

## Configuration (FR-011)

| Variable | Required | Rules |
|----------|----------|-------|
| `APPLYTRACK_API_URL` | yes | Absolute `http(s)` URL of the API origin, e.g. `http://127.0.0.1:4000` |
| `APPLYTRACK_TOKEN` | yes | Must start with `atp_`; never logged |
| `APPLYTRACK_TIMEOUT_SECONDS` | no | 1–30, default 10 (FR-016) |
| `LOG_LEVEL` | no | `debug`/`info`/`warning`/`error`, default `info` |

Missing or invalid → write one clear line to stderr and exit with code 2 before serving.

Example client entry:

```json
{
  "mcpServers": {
    "applytrack": {
      "command": "uv",
      "args": ["--directory", "<repo>/apps/mcp", "run", "applytrack-mcp"],
      "env": { "APPLYTRACK_API_URL": "http://127.0.0.1:4000", "APPLYTRACK_TOKEN": "atp_…" }
    }
  }
}
```

## Tools

Every application in any tool result carries `id`, `company` and `role` (FR-013).

| Tool | Milestone | Input | API call | Notes |
|------|-----------|-------|----------|-------|
| `list_applications` | M2 | `stage?`, `search?`, `page=1`, `page_size=20` (max 50) | `GET /v1/applications` | FR-012 |
| `get_application` | M2 | `application_id` | `GET /v1/applications/{id}` + `/timeline` | Includes stage history |
| `list_reminders` | M2 | `application_id?` | `GET /v1/reminders` | Overdue and upcoming |
| `get_stats` | M2 | — | `GET /v1/stats` | |
| `search_job_posts` | M3 | `query` (1–200), `limit=5` (max 10) | `GET /v1/search` | Returns passages verbatim plus `modes` |
| `move_stage` | M5 | `application_id`, `stage`, `note?` | `POST /v1/applications/{id}/stage` | Needs write token; annotated `destructiveHint: false`, `idempotentHint: false` |

Read tools are annotated `readOnlyHint: true`.

## Resources

| URI | Milestone | Content |
|-----|-----------|---------|
| `applytrack://resume` | M2 | Base resume text (`GET /v1/me/resume`) |
| `applytrack://applications/{id}` | M2 | One application with timeline, as JSON |
| `applytrack://stats` | M2 | Current stats, as JSON |

## Prompt

`weekly_review` (M2, FR-014) — no arguments. Asks the assistant to use `get_stats`,
`list_reminders` and `list_applications` to summarise the past week, list overdue follow-ups and
suggest up to three next actions, citing applications by company and role.

## Errors (FR-016)

| Cause | Message to the assistant (tool error) |
|-------|---------------------------------------|
| API `401` | "The ApplyTrack token is invalid, expired or revoked. Create a new one in Settings → Access tokens." |
| API `403 insufficient_scope` | "This token is read-only. Use a write token to make changes." |
| API `403 session_required` | "This action needs the ApplyTrack web app, not a token." |
| API `404` | "No application with that id." (or the API `detail`) |
| API `400` | The API `detail` and field errors |
| API `429` | "ApplyTrack is rate limiting requests; try again in N seconds." |
| Timeout / connection refused | "ApplyTrack is unreachable at <host> (timed out after 10 s)." |
| API `5xx` | "ApplyTrack had an internal error (request id …)." |

## Logging (FR-017)

One JSON line per tool/resource/prompt call on stderr:
`{ "event": "tool_call", "tool": "...", "request_id": "...", "status": "ok|error", "error_code": "...", "duration_ms": 123 }`.
The `x-request-id` sent to the API equals `request_id`. Never logged: the token, resume text,
job-description text, notes, search passages.
