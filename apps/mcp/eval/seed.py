"""Seeds a fresh demo account through the public API only (the harness never touches the database)."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass

import httpx

from eval.dataset import Dataset

DEMO_PASSWORD = "correct horse battery"  # noqa: S105 - a throwaway account on a local API


@dataclass(frozen=True)
class DemoAccount:
    api_url: str
    session: str
    """Session token, used only to create applications and tokens."""
    user_id: str
    application_ids: dict[str, str]
    """Dataset key to the id the API assigned."""
    read_token: str
    """Personal access token with the read scope, as an assistant would be given."""


MAX_RATE_LIMIT_WAITS = 5


async def send(
    http: httpx.AsyncClient, method: str, path: str, body: dict[str, object] | None = None
) -> httpx.Response:
    """Sends a request, and waits out the API's rate limit (300 requests a minute) instead of failing."""
    for _ in range(MAX_RATE_LIMIT_WAITS):
        response = await http.request(method, path, json=body)
        if response.status_code != 429:
            return response
        await asyncio.sleep(float(response.headers.get("retry-after", "5")) + 0.5)
    return await http.request(method, path, json=body)


async def seed_demo_account(
    api_url: str,
    dataset: Dataset,
    *,
    name: str = "Eval Demo",
    transport: httpx.AsyncBaseTransport | None = None,
) -> DemoAccount:
    """Registers a new user, creates every demo application, and issues a read token."""
    async with httpx.AsyncClient(base_url=api_url, timeout=30, transport=transport) as http:
        registered = await send(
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
        registered.raise_for_status()
        body = registered.json()
        http.headers["authorization"] = f"Bearer {body['token']}"

        application_ids: dict[str, str] = {}
        for application in dataset.applications:
            created = await send(http, "POST", "/v1/applications", application.body)
            created.raise_for_status()
            application_ids[application.key] = created.json()["id"]

        issued = await send(http, "POST", "/v1/tokens", {"name": "eval-read", "scope": "read"})
        issued.raise_for_status()
        return DemoAccount(
            api_url=api_url,
            session=body["token"],
            user_id=body["user"]["id"],
            application_ids=application_ids,
            read_token=issued.json()["token"],
        )
