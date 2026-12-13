"""Seeds a fresh demo account through the public API only (the harness never touches the database)."""

from __future__ import annotations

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


async def seed_demo_account(api_url: str, dataset: Dataset, *, name: str = "Eval Demo") -> DemoAccount:
    """Registers a new user, creates every demo application, and issues a read token."""
    async with httpx.AsyncClient(base_url=api_url, timeout=30) as http:
        registered = await http.post(
            "/v1/auth/register",
            json={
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
            created = await http.post("/v1/applications", json=application.body)
            created.raise_for_status()
            application_ids[application.key] = created.json()["id"]

        issued = await http.post("/v1/tokens", json={"name": "eval-read", "scope": "read"})
        issued.raise_for_status()
        return DemoAccount(
            api_url=api_url,
            session=body["token"],
            user_id=body["user"]["id"],
            application_ids=application_ids,
            read_token=issued.json()["token"],
        )
