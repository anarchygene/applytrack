"""US2 acceptance tests: the MCP server against a real API process (FR-012 to FR-017)."""

from __future__ import annotations

import io
import json
import os
import sys
import time
from typing import Any

import pytest
from mcp import Client, MCPError, StdioServerParameters
from mcp_types import CallToolResult, TextContent, TextResourceContents

from applytrack_mcp.logs import configure_logging

from .conftest import Account, connect, free_port


def structured(result: CallToolResult) -> dict[str, Any]:
    assert not result.is_error, text_of(result)
    assert isinstance(result.structured_content, dict)
    return result.structured_content


def text_of(result: CallToolResult) -> str:
    return " ".join(block.text for block in result.content if isinstance(block, TextContent))


async def test_lists_capabilities(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as mcp_client:
        tools = {tool.name: tool for tool in (await mcp_client.list_tools()).tools}
        assert set(tools) == {
            "list_applications",
            "get_application",
            "list_reminders",
            "get_stats",
            "search_job_posts",
        }
        for tool in tools.values():
            assert tool.annotations is not None
            assert tool.annotations.read_only_hint is True
            assert tool.description

        prompts = [p.name for p in (await mcp_client.list_prompts()).prompts]
        assert prompts == ["weekly_review"]

        resources = {str(r.uri) for r in (await mcp_client.list_resources()).resources}
        assert resources == {"applytrack://resume", "applytrack://stats"}
        templates = (await mcp_client.list_resource_templates()).resource_templates
        assert [t.uri_template for t in templates] == ["applytrack://applications/{application_id}"]


async def test_list_applications_returns_ids_company_and_role(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as mcp_client:
        page = structured(await mcp_client.call_tool("list_applications", {}))
        assert page["total"] == 3
        companies = {item["company"] for item in page["items"]}
        assert companies == {"Northwind Logistics", "Contoso Health", "Fabrikam Bank"}
        for item in page["items"]:
            for key in ("id", "company", "role"):  # FR-013
                assert item[key]
            assert "jobDescription" not in item

        filtered = structured(
            await mcp_client.call_tool("list_applications", {"stage": ["applied", "interviewing"]})
        )
        assert {item["company"] for item in filtered["items"]} == {"Northwind Logistics", "Fabrikam Bank"}

        searched = structured(await mcp_client.call_tool("list_applications", {"search": "contoso"}))
        assert [item["company"] for item in searched["items"]] == ["Contoso Health"]

        paged = structured(await mcp_client.call_tool("list_applications", {"page_size": 2, "page": 2}))
        assert paged["pageSize"] == 2
        assert len(paged["items"]) == 1


async def test_list_applications_caps_page_size_at_50(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as mcp_client:
        result = await mcp_client.call_tool("list_applications", {"page_size": 51})
        assert result.is_error


async def test_get_application_includes_timeline(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as mcp_client:
        fabrikam = account.applications["fabrikam"]["id"]
        detail = structured(await mcp_client.call_tool("get_application", {"application_id": fabrikam}))
        assert detail["id"] == fabrikam
        assert detail["company"] == "Fabrikam Bank"
        assert detail["role"] == "Software Engineer Intern"
        assert detail["stage"] == "interviewing"
        stages = [event["toStage"] for event in detail["timeline"]]
        assert stages == ["screening", "interviewing"]
        assert detail["timeline"][-1]["note"] == "Technical interview booked"

        northwind = account.applications["northwind"]["id"]
        detail = structured(await mcp_client.call_tool("get_application", {"application_id": northwind}))
        assert detail["jobDescription"] == "Build streaming pipelines with Kafka and Python."


async def test_other_users_data_is_not_found(
    api_url: str,
    other_account: Account,
    account: Account,
) -> None:
    async with connect(api_url, account.tokens["read"]) as mcp_client:
        secret = other_account.applications["secret"]["id"]
        result = await mcp_client.call_tool("get_application", {"application_id": secret})
        assert result.is_error
        assert "not found" in text_of(result).lower()
        assert "Bob Secret Co" not in text_of(result)

        page = structured(await mcp_client.call_tool("list_applications", {"search": "Bob"}))
        assert page["total"] == 0

        with pytest.raises(MCPError):
            await mcp_client.read_resource(f"applytrack://applications/{secret}")


async def test_invalid_application_id_is_a_clear_error(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as mcp_client:
        result = await mcp_client.call_tool("get_application", {"application_id": "not-a-uuid"})
        assert result.is_error
        assert "id" in text_of(result).lower()


async def test_list_reminders_and_stats(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as mcp_client:
        reminders = structured(await mcp_client.call_tool("list_reminders", {}))
        overdue = reminders["overdue"]
        # The API also adds an automatic follow-up for applications in the applied stage.
        manual = next(r for r in overdue if r["title"] == "Follow up with recruiter")
        assert manual["application"] == {"company": "Northwind Logistics", "role": "Data Platform Intern"}
        assert manual["applicationId"] == account.applications["northwind"]["id"]
        for reminder in overdue:
            assert reminder["application"]["company"]
            assert reminder["application"]["role"]

        only_contoso = structured(
            await mcp_client.call_tool(
                "list_reminders", {"application_id": account.applications["contoso"]["id"]}
            )
        )
        assert only_contoso["overdue"] == []

        stats = structured(await mcp_client.call_tool("get_stats", {}))
        assert stats["totals"]["all"] == 3
        assert stats["byStage"]["interviewing"] == 1


async def test_resources(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as mcp_client:
        resume = (await mcp_client.read_resource("applytrack://resume")).contents[0]
        assert isinstance(resume, TextResourceContents)
        assert resume.text == "Alice Example - Python, TypeScript"

        stats = (await mcp_client.read_resource("applytrack://stats")).contents[0]
        assert isinstance(stats, TextResourceContents)
        assert json.loads(stats.text)["totals"]["all"] == 3

        northwind = account.applications["northwind"]["id"]
        app = (await mcp_client.read_resource(f"applytrack://applications/{northwind}")).contents[0]
        assert isinstance(app, TextResourceContents)
        body = json.loads(app.text)
        assert body["company"] == "Northwind Logistics"
        assert body["timeline"][0]["toStage"] == "applied"


async def test_weekly_review_prompt(api_url: str, account: Account) -> None:
    async with connect(api_url, account.tokens["read"]) as mcp_client:
        prompt = await mcp_client.get_prompt("weekly_review")
        assert len(prompt.messages) == 1
        content = prompt.messages[0].content
        assert isinstance(content, TextContent)
        for tool in ("get_stats", "list_reminders", "list_applications"):
            assert tool in content.text
        assert "company and role" in content.text


async def test_revoked_token_fails_on_next_call(api_url: str, account: Account) -> None:
    token = account.create_token("revoke-me", "read")
    async with connect(api_url, token) as client:
        assert not (await client.call_tool("get_stats", {})).is_error
        account.revoke("revoke-me")
        result = await client.call_tool("get_stats", {})
        assert result.is_error
        assert "invalid, expired or revoked" in text_of(result)


async def test_unreachable_api_gives_clear_error_quickly() -> None:
    url = f"http://127.0.0.1:{free_port()}"  # nothing listens here
    async with connect(url, "atp_unused", api_timeout=2) as client:
        started = time.monotonic()
        result = await client.call_tool("get_stats", {})
        assert time.monotonic() - started < 15  # SC-006
        assert result.is_error
        assert "unreachable" in text_of(result)


async def test_logs_one_line_per_call_without_secrets(api_url: str, account: Account) -> None:
    stream = io.StringIO()
    configure_logging("info", stream)
    token = account.tokens["read"]
    try:
        async with connect(api_url, token) as client:
            northwind = account.applications["northwind"]["id"]
            await client.call_tool("get_application", {"application_id": northwind})
            await client.read_resource("applytrack://resume")
            await client.call_tool(
                "get_application", {"application_id": "00000000-0000-4000-8000-000000000000"}
            )
    finally:
        configure_logging("warning")

    lines = [json.loads(line) for line in stream.getvalue().splitlines() if line.startswith("{")]
    calls = [line for line in lines if line.get("event") in ("call", "call_failed")]
    assert [(c["kind"], c["name"], c["status"]) for c in calls] == [
        ("tool", "get_application", "ok"),
        ("resource", "resume", "ok"),
        ("tool", "get_application", "error"),
    ]
    assert calls[2]["error_code"] == "not_found"
    for call in calls:
        assert call["request_id"]
        assert isinstance(call["duration_ms"], int)

    raw = stream.getvalue()
    assert token not in raw
    assert "Kafka" not in raw  # job description
    assert "Alice Example" not in raw  # resume


async def test_stdio_entry_point_end_to_end(api_url: str, account: Account) -> None:
    """Launches `python -m applytrack_mcp` as an MCP client would and talks to it over stdio."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("APPLYTRACK_")}
    env |= {"APPLYTRACK_API_URL": api_url, "APPLYTRACK_TOKEN": account.tokens["read"]}
    params = StdioServerParameters(command=sys.executable, args=["-m", "applytrack_mcp"], env=env)
    async with Client(params) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert "list_applications" in names
        stats = structured(await client.call_tool("get_stats", {}))
        assert stats["totals"]["all"] == 3
