"""US3 acceptance tests: `search_job_posts` through the MCP server against a real API process."""

from __future__ import annotations

import io
import json
import uuid
from typing import Any

import httpx
from mcp import Client
from mcp_types import CallToolResult, TextContent

from applytrack_mcp.logs import configure_logging

from .conftest import Account, connect, register

EMOJI_JD = "🚀 We ship Kafka streaming pipelines every week 🎉 and love Python tooling."


def structured(result: CallToolResult) -> dict[str, Any]:
    assert not result.is_error, text_of(result)
    assert isinstance(result.structured_content, dict)
    return result.structured_content


def text_of(result: CallToolResult) -> str:
    return " ".join(block.text for block in result.content if isinstance(block, TextContent))


def utf16_slice(source: str, start: int, end: int) -> str:
    """Slices by UTF-16 code units, the unit the API's offsets use (contracts/search-api.md)."""
    units = source.encode("utf-16-le")
    return units[start * 2 : end * 2].decode("utf-16-le")


async def search(client: Client, query: str, **extra: Any) -> dict[str, Any]:
    return structured(await client.call_tool("search_job_posts", {"query": query, **extra}))


async def test_search_tool_is_listed_and_read_only(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        tool = tools["search_job_posts"]
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.description


async def test_search_returns_the_application_and_a_verbatim_passage(api_url: str, account: Account) -> None:
    northwind = account.applications["northwind"]
    async with connect(api_url, account.tokens["read"]) as client:
        found = await search(client, "kafka")

    assert found["query"] == "kafka"
    assert found["modes"] == ["keyword"]  # no embedding service in the test API
    assert found["semanticSkipped"] is None
    assert len(found["results"]) == 1
    result = found["results"][0]
    assert result["applicationId"] == northwind["id"]  # FR-013
    assert result["company"] == "Northwind Logistics"
    assert result["role"] == "Data Platform Intern"
    passage = result["passages"][0]
    assert passage["field"] == "job_description"
    assert passage["text"] == utf16_slice(northwind["jobDescription"], passage["start"], passage["end"])
    assert "Kafka" in passage["text"]


async def test_search_covers_notes(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as client:
        found = await search(client, "classmate")
    assert [r["company"] for r in found["results"]] == ["Northwind Logistics"]
    assert found["results"][0]["passages"][0]["field"] == "notes"


async def test_offsets_are_utf16_so_text_with_emoji_verifies(api_url: str) -> None:
    carol = register(api_url, "Carol")
    with carol.http() as http:
        http.post(
            "/v1/applications",
            json={"company": "Emoji Co", "role": "Engineer", "jobDescription": EMOJI_JD},
        ).raise_for_status()
    token = carol.create_token("read", "read")
    async with connect(api_url, token) as client:
        found = await search(client, "python")
    passage = found["results"][0]["passages"][0]
    assert passage["text"] == utf16_slice(EMOJI_JD, passage["start"], passage["end"])
    assert "🚀" in passage["text"]


async def test_search_never_returns_another_users_text(
    api_url: str, account: Account, other_account: Account
) -> None:
    bob_id = other_account.applications["secret"]["id"]
    with other_account.http() as http:
        http.patch(
            f"/v1/applications/{bob_id}", json={"jobDescription": "Bob guards a secret Kafka vault."}
        ).raise_for_status()
    async with connect(api_url, account.tokens["read"]) as client:
        found = await search(client, "kafka")
    assert {r["company"] for r in found["results"]} == {"Northwind Logistics"}
    assert "Bob" not in json.dumps(found)


async def test_search_limit_is_capped_and_validated(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as client:
        assert len((await search(client, "kafka", limit=1))["results"]) == 1
        for bad in ({"query": ""}, {"query": "x" * 201}, {"query": "kafka", "limit": 11}):
            assert (await client.call_tool("search_job_posts", bad)).is_error
        blank = await client.call_tool("search_job_posts", {"query": "   "})
        assert blank.is_error
        assert text_of(blank)  # the API's validation message, not a crash


async def test_search_with_a_revoked_token_gets_the_clear_message(api_url: str, account: Account) -> None:
    label = f"temp-{uuid.uuid4().hex[:6]}"
    token = account.create_token(label, "read")
    account.revoke(label)
    async with connect(api_url, token) as client:
        result = await client.call_tool("search_job_posts", {"query": "kafka"})
    assert result.is_error
    assert "revoked" in text_of(result).lower()


async def test_search_logs_one_line_without_the_query_or_passages(api_url: str, account: Account) -> None:
    stream = io.StringIO()
    configure_logging("info", stream)
    try:
        async with connect(api_url, account.tokens["read"]) as client:
            found = await search(client, "kafka")
    finally:
        configure_logging("warning")

    lines = [json.loads(line) for line in stream.getvalue().splitlines() if line.startswith("{")]
    calls = [line for line in lines if line.get("event") == "call"]
    assert [(c["kind"], c["name"], c["status"]) for c in calls] == [("tool", "search_job_posts", "ok")]
    raw = stream.getvalue()
    assert found["results"][0]["passages"][0]["text"] not in raw
    assert "kafka" not in raw.lower()  # neither the job description nor the query is logged


def test_api_helper_is_reachable(api_url: str) -> None:
    # Guards the fixtures this module relies on.
    assert httpx.get(f"{api_url}/health", timeout=5).status_code == 200
