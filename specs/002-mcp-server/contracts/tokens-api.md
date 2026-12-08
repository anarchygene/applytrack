# Contract: Personal Access Tokens (M1)

All routes are under `/v1`, JSON in and out, errors as RFC 9457 `application/problem+json` with a
stable `code`. The generated `apps/api/openapi.json` is the source of truth once implemented; this
file records intent.

## Authentication rules (all protected routes)

Credential order: `Authorization: Bearer <value>` header, else the `at_session` cookie.

| Credential | Result |
|------------|--------|
| none, empty, or unknown value | `401 unauthorized` |
| `atp_…` token that is revoked or past `expires_at` | `401 unauthorized` |
| session token / cookie | full access, as before |
| valid token on a route marked session-only | `403 session_required` |
| valid `read` token on a non-`GET`/`HEAD` route | `403 insufficient_scope` (nothing changes) |
| valid token on another user's resource | `404 not_found` (unchanged isolation rule) |

**Session-only routes**: `GET /tokens`, `POST /tokens`, `DELETE /tokens/{id}`,
`POST /auth/logout`, `PATCH /me`, `DELETE /me`, `POST /applications/{id}/tailorings`.

**Token-eligible routes** (FR-005): everything else that is protected — applications, stage
moves and timeline, reminders, stats, `GET /me`, `GET/PUT /me/resume`, `GET /ai/status`,
`GET /applications/{id}/tailorings`.

## Schemas

```text
PersonalAccessToken {
  id: uuid
  name: string            # 1–100
  prefix: string          # e.g. "atp_x7Kq2mPa"
  scope: "read" | "write"
  createdAt: date-time
  lastUsedAt: date-time | null
  expiresAt: date-time
}

CreatedPersonalAccessToken = PersonalAccessToken + {
  token: string           # full secret, returned only here
}
```

## POST /v1/tokens — create (session only)

Body (strict):

```json
{ "name": "Claude Desktop on laptop", "scope": "read", "expiresInDays": 90 }
```

- `name`: string, trimmed, 1–100. Required.
- `scope`: `"read"` | `"write"`. Required.
- `expiresInDays`: `30` | `90` | `365`. Optional, default `90`.

Responses: `201 CreatedPersonalAccessToken` · `400 validation_failed` · `401 unauthorized` ·
`403 session_required` · `409 token_limit_reached` (10 active already) · `429 rate_limited`
(10/min, shared auth limit).

## GET /v1/tokens — list (session only)

`200 { "items": PersonalAccessToken[] }` — active and expired tokens, newest first; revoked tokens
omitted; never includes the secret or its hash. `401` · `403 session_required`.

## DELETE /v1/tokens/{id} — revoke (session only)

`204` — sets `revoked_at`; the token fails with `401` on its next use. Revoking an already-revoked
token of your own is also `204` (idempotent). `404 not_found` for an unknown id or another user's
token. `401` · `403 session_required`.

## New error codes

| code | status | When |
|------|--------|------|
| `insufficient_scope` | 403 | Read token used for a change |
| `session_required` | 403 | Token used on a session-only route |
| `token_limit_reached` | 409 | Creating an 11th active token |
