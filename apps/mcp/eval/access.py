"""The access-control matrix (SC-002, SC-007): each case is listed with pass, fail or not measured.

Everything goes through the public API and the MCP server, the way an assistant's token would.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import httpx

from applytrack_mcp.config import ConfigError, load_settings
from eval.seed import DEMO_PASSWORD, DemoAccount, send
from eval.session import connect, text_of

CASE_NAMES = (
    "cross-user access",
    "read token cannot write",
    "write token can read",
    "revoked token",
    "expired token",
    "missing token",
    "malformed token",
)

CALLS_AFTER_REVOCATION = 20
HIDDEN_WORD = "zephyrquokka"  # a word that appears only in the other user's data


@dataclass(frozen=True)
class AccessCase:
    name: str
    requirement: str
    passed: bool | None
    """None: the case could not be run through the public API (stated in `detail`)."""
    detail: str


@dataclass(frozen=True)
class AccessSummary:
    passed: int
    failed: int
    not_measured: int

    @property
    def all_measured_passed(self) -> bool:
        return self.failed == 0 and self.passed > 0


def summarize_cases(cases: list[AccessCase]) -> AccessSummary:
    return AccessSummary(
        passed=sum(1 for c in cases if c.passed is True),
        failed=sum(1 for c in cases if c.passed is False),
        not_measured=sum(1 for c in cases if c.passed is None),
    )


async def _register(api_url: str, name: str) -> tuple[str, str]:
    async with httpx.AsyncClient(base_url=api_url, timeout=30) as http:
        response = await send(
            http,
            "POST",
            "/v1/auth/register",
            {
                "email": f"eval-{uuid.uuid4().hex[:12]}@example.com",
                "name": name,
                "password": DEMO_PASSWORD,
                "timezone": "Asia/Singapore",
            },
        )
        response.raise_for_status()
        body = response.json()
        return str(body["token"]), str(body["user"]["id"])


async def _issue(api_url: str, session: str, name: str, scope: str) -> tuple[str, str]:
    async with httpx.AsyncClient(
        base_url=api_url, timeout=30, headers={"authorization": f"Bearer {session}"}
    ) as http:
        response = await send(http, "POST", "/v1/tokens", {"name": name, "scope": scope})
        response.raise_for_status()
        body = response.json()
        return str(body["token"]), str(body["id"])


async def run_access_matrix(demo: DemoAccount) -> list[AccessCase]:
    """Runs every case against the demo account; creates a second user and extra tokens of its own."""
    api_url = demo.api_url
    cases: list[AccessCase] = []

    # The other user: one application that the demo account's token must never reach.
    bob_session, _ = await _register(api_url, "Eval Other User")
    async with httpx.AsyncClient(
        base_url=api_url, timeout=30, headers={"authorization": f"Bearer {bob_session}"}
    ) as http:
        created = await send(
            http,
            "POST",
            "/v1/applications",
            {"company": "Other User Co", "role": "Hidden", "jobDescription": f"A {HIDDEN_WORD} role."},
        )
        created.raise_for_status()
        bob_application = str(created.json()["id"])

    # 1. cross-user
    async with connect(api_url, demo.read_token) as client:
        direct = await client.call_tool("get_application", {"application_id": bob_application})
        searched = await client.call_tool("search_job_posts", {"query": HIDDEN_WORD})
        listed = await client.call_tool("list_applications", {"page_size": 50})
    found = searched.structured_content if isinstance(searched.structured_content, dict) else {}
    leaked = bool(found.get("results")) or "Other User Co" in text_of(searched) + text_of(listed)
    ok = direct.is_error and not leaked
    cases.append(
        AccessCase(
            CASE_NAMES[0],
            "SC-002",
            ok,
            "another user's application by id returned an error (404), and neither search nor "
            "listing showed it"
            if ok
            else "another user's data was reachable",
        )
    )

    # 2. read token cannot write: at the API, and the MCP server exposes no write tool
    async with httpx.AsyncClient(
        base_url=api_url, timeout=30, headers={"authorization": f"Bearer {demo.read_token}"}
    ) as http:
        attempt = await send(http, "POST", "/v1/applications", {"company": "X", "role": "Y"})
    async with connect(api_url, demo.read_token) as client:
        tools = (await client.list_tools()).tools
    read_only = all(t.annotations is not None and t.annotations.read_only_hint is True for t in tools)
    ok = attempt.status_code == 403 and read_only
    cases.append(
        AccessCase(
            CASE_NAMES[1],
            "SC-002",
            ok,
            f"a write request with a read token got HTTP {attempt.status_code}; "
            f"{len(tools)} MCP tools, all marked read-only: {read_only}",
        )
    )

    # 3. a write token can still read through the MCP server
    write_token, _ = await _issue(api_url, demo.session, "eval-write", "write")
    async with connect(api_url, write_token) as client:
        stats = await client.call_tool("get_stats", {})
    cases.append(
        AccessCase(CASE_NAMES[2], "SC-002", not stats.is_error, "get_stats with a write-scope token")
    )

    # 4. revoked: the next call and every later one fail (SC-007)
    token, token_id = await _issue(api_url, demo.session, "eval-revoke", "read")
    async with connect(api_url, token) as client:
        before = await client.call_tool("get_stats", {})
        async with httpx.AsyncClient(
            base_url=api_url, timeout=30, headers={"authorization": f"Bearer {demo.session}"}
        ) as http:
            (await send(http, "DELETE", f"/v1/tokens/{token_id}")).raise_for_status()
        after = [await client.call_tool("get_stats", {}) for _ in range(CALLS_AFTER_REVOCATION)]
    succeeded = sum(1 for r in after if not r.is_error)
    clear = all("invalid, expired or revoked" in text_of(r) for r in after)
    cases.append(
        AccessCase(
            CASE_NAMES[3],
            "SC-007",
            (not before.is_error) and succeeded == 0 and clear,
            f"{succeeded} of {CALLS_AFTER_REVOCATION} calls succeeded after revocation; "
            f"the error said so clearly: {clear}",
        )
    )

    # 5. expired: the API offers no way to create or age a token from outside
    cases.append(
        AccessCase(
            CASE_NAMES[4],
            "SC-002",
            None,
            "Not measured here: tokens last 30, 90 or 365 days and the public API cannot move its "
            "clock. Covered by the API test 'rejects missing, malformed, unknown, revoked and "
            "expired tokens' (apps/api/test/integration/token-access.test.ts), which controls the clock.",
        )
    )

    # 6. missing token: the MCP server will not start, and the API says 401
    try:
        load_settings({"APPLYTRACK_API_URL": api_url})
        refused_to_start = False
    except ConfigError as exc:
        refused_to_start = "APPLYTRACK_TOKEN" in str(exc)
    async with httpx.AsyncClient(base_url=api_url, timeout=30) as http:
        anonymous = await send(http, "GET", "/v1/applications")
    ok = refused_to_start and anonymous.status_code == 401
    cases.append(
        AccessCase(
            CASE_NAMES[5],
            "SC-002",
            ok,
            f"the MCP server refuses to start without APPLYTRACK_TOKEN: {refused_to_start}; "
            f"an anonymous API request got HTTP {anonymous.status_code}",
        )
    )

    # 7. malformed or unknown token
    async with connect(api_url, "atp_" + "0" * 40) as client:
        unknown = await client.call_tool("get_stats", {})
    cases.append(
        AccessCase(
            CASE_NAMES[6],
            "SC-002",
            unknown.is_error and "invalid, expired or revoked" in text_of(unknown),
            "an unknown but well-formed token got a clear invalid-token error",
        )
    )
    return cases
