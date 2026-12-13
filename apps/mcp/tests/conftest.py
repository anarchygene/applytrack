"""Integration fixtures: a real ApplyTrack API process on the test database (constitution II).

The API is started once per test session from `apps/api` with `MIGRATE_ON_START=true`. Tests
create their own uniquely named users, so they never truncate or depend on other data in the
test database.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from mcp import Client

from applytrack_mcp.client import ApplyTrackApi
from applytrack_mcp.config import Settings
from applytrack_mcp.logs import configure_logging
from applytrack_mcp.server import build_server
from eval.api_process import ApiProcess

API_DIR = Path(__file__).resolve().parents[2] / "api"
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgres://applytrack:applytrack@localhost:5433/applytrack_test"
)
PASSWORD = "correct horse battery"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@pytest.fixture(scope="session", autouse=True)
def _stderr_logging() -> None:
    """Configure logging as the entry point does, so nothing is written to stdout."""
    configure_logging("warning")


@pytest.fixture(scope="session")
def api_url() -> Iterator[str]:
    node = shutil.which("node")
    if node is None:
        pytest.fail("Node.js is required to start the ApplyTrack API for integration tests")
    port = free_port()
    env = {
        **os.environ,
        "NODE_ENV": "test",
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "LOG_LEVEL": "warn",
        "DATABASE_URL": TEST_DATABASE_URL,
        "MIGRATE_ON_START": "true",
        "ANTHROPIC_API_KEY": "",
        "OLLAMA_URL": "",  # keyword-only search; tests never call a real embedding model
        "WEB_DIST_DIR": "",
    }
    process = subprocess.Popen(
        [node, "--import", "tsx", "src/server.ts"],
        cwd=API_DIR,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 60
    try:
        while True:
            if process.poll() is not None:
                stderr = process.stderr.read().decode() if process.stderr else ""
                pytest.fail(
                    "The ApplyTrack API exited during startup. Is the test database running "
                    f"(`docker compose up -d db`)?\n{stderr}"
                )
            try:
                if httpx.get(f"{url}/ready", timeout=1).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            if time.monotonic() > deadline:
                pytest.fail("The ApplyTrack API did not become ready within 60 s")
            time.sleep(0.25)
        yield url
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


@pytest.fixture
async def fresh_api() -> AsyncIterator[ApiProcess]:
    """An API process of its own: the API allows 300 requests a minute per client, so a
    measurement must not share that budget with other tests."""
    async with ApiProcess(TEST_DATABASE_URL) as api:
        yield api


@dataclass
class Account:
    """A registered user with a session, some data and access tokens."""

    api_url: str
    session: str
    user_id: str
    tokens: dict[str, str] = field(default_factory=dict)
    token_ids: dict[str, str] = field(default_factory=dict)
    applications: dict[str, dict[str, Any]] = field(default_factory=dict)

    def http(self) -> httpx.Client:
        return httpx.Client(base_url=self.api_url, headers={"authorization": f"Bearer {self.session}"})

    def create_token(self, label: str, scope: str) -> str:
        with self.http() as http:
            response = http.post("/v1/tokens", json={"name": label, "scope": scope})
            response.raise_for_status()
            body = response.json()
        self.tokens[label] = body["token"]
        self.token_ids[label] = body["id"]
        return str(body["token"])

    def revoke(self, label: str) -> None:
        with self.http() as http:
            http.delete(f"/v1/tokens/{self.token_ids[label]}").raise_for_status()


def register(api_url: str, name: str) -> Account:
    email = f"mcp-{uuid.uuid4().hex[:12]}@example.com"
    response = httpx.post(
        f"{api_url}/v1/auth/register",
        json={"email": email, "name": name, "password": PASSWORD, "timezone": "Asia/Singapore"},
    )
    response.raise_for_status()
    body = response.json()
    return Account(api_url=api_url, session=body["token"], user_id=body["user"]["id"])


@pytest.fixture(scope="session")
def account(api_url: str) -> Account:
    """Alice: three invented applications, a reminder, a resume, and a read token."""
    alice = register(api_url, "Alice")
    with alice.http() as http:
        seeds = {
            "northwind": {
                "company": "Northwind Logistics",
                "role": "Data Platform Intern",
                "stage": "applied",
                "appliedOn": "2026-11-20",
                "jobDescription": "Build streaming pipelines with Kafka and Python.",
                "notes": "Referred by a classmate.",
            },
            "contoso": {
                "company": "Contoso Health",
                "role": "Backend Engineering Intern",
                "stage": "wishlist",
            },
            "fabrikam": {
                "company": "Fabrikam Bank",
                "role": "Software Engineer Intern",
                "stage": "screening",
            },
        }
        for key, body in seeds.items():
            response = http.post("/v1/applications", json=body)
            response.raise_for_status()
            alice.applications[key] = response.json()
        http.post(
            f"/v1/applications/{alice.applications['fabrikam']['id']}/stage",
            json={"stage": "interviewing", "note": "Technical interview booked"},
        ).raise_for_status()
        http.post(
            f"/v1/applications/{alice.applications['northwind']['id']}/reminders",
            json={"title": "Follow up with recruiter", "dueOn": "2026-01-05"},
        ).raise_for_status()
        http.put("/v1/me/resume", json={"text": "Alice Example - Python, TypeScript"}).raise_for_status()
    alice.create_token("read", "read")
    return alice


@pytest.fixture(scope="session")
def other_account(api_url: str) -> Account:
    """Bob: one application that Alice's token must never see."""
    bob = register(api_url, "Bob")
    with bob.http() as http:
        response = http.post("/v1/applications", json={"company": "Bob Secret Co", "role": "Bob Role"})
        response.raise_for_status()
        bob.applications["secret"] = response.json()
    return bob


def settings_for(api_url: str, token: str, timeout: float = 10.0) -> Settings:
    return Settings(api_url=api_url, token=token, timeout_seconds=timeout)


@asynccontextmanager
async def connect(api_url: str, token: str, api_timeout: float = 10.0) -> AsyncIterator[Client]:
    """An MCP client connected in-process to a server that uses `token`.

    A context manager rather than an async fixture: anyio cancel scopes must be entered and
    exited in the same task, and pytest-asyncio runs fixture setup and teardown in different ones.
    """
    async with (
        ApplyTrackApi(settings_for(api_url, token, api_timeout)) as api,
        Client(build_server(api)) as client,
    ):
        yield client
