"""The ApplyTrack MCP server: tools, resources and a prompt over the public API (FR-012 to FR-017)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field

from applytrack_mcp.client import REQUEST_ID, ApplyTrackApi, ApplyTrackError
from applytrack_mcp.logs import get_logger
from applytrack_mcp.models import (
    Application,
    ApplicationSummary,
    ReminderList,
    Resume,
    SearchResponse,
    Stage,
    StageEvent,
    Stats,
)

INSTRUCTIONS = """\
Read-only access to the user's ApplyTrack job search: applications, their stage history,
reminders and statistics. Every application has an `id`; cite applications by company and role,
and pass the `id` to get_application for details. Dates are in the user's time zone.
Use search_job_posts to find applications by what their job description or notes say, and quote the
returned passages as evidence rather than paraphrasing from memory.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)

CallKind = Literal["tool", "resource", "prompt"]


def _dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json", by_alias=True)


async def _run[T](kind: CallKind, name: str, action: Callable[[], Awaitable[T]]) -> T:
    """Runs one capability call: logs one line for it and turns API failures into MCP errors."""
    request_id = str(uuid.uuid4())
    reset = REQUEST_ID.set(request_id)
    log = get_logger().bind(kind=kind, name=name, request_id=request_id)
    started = time.perf_counter()

    def elapsed() -> int:
        return round((time.perf_counter() - started) * 1000)

    try:
        result = await action()
    except ApplyTrackError as exc:
        log.warning("call_failed", status="error", error_code=exc.code, duration_ms=elapsed())
        if kind == "resource":
            raise ResourceError(exc.message) from exc
        raise ToolError(exc.message) from exc
    except Exception:
        log.exception("call_crashed", status="error", error_code="internal", duration_ms=elapsed())
        raise
    finally:
        REQUEST_ID.reset(reset)
    log.info("call", status="ok", duration_ms=elapsed())
    return result


def build_server(api: ApplyTrackApi) -> MCPServer:
    server = MCPServer(name="ApplyTrack", instructions=INSTRUCTIONS, version="0.1.0")

    async def application_detail(application_id: str) -> dict[str, Any]:
        application = await api.get(f"/v1/applications/{application_id}", Application)
        timeline = await api.get_list(f"/v1/applications/{application_id}/timeline", StageEvent)
        return {**_dump(application), "timeline": [_dump(event) for event in timeline]}

    @server.tool(annotations=READ_ONLY)
    async def list_applications(
        stage: Annotated[
            list[Stage] | None, Field(description="Only applications in any of these stages")
        ] = None,
        search: Annotated[
            str | None, Field(max_length=200, description="Match company, role or location text")
        ] = None,
        page: Annotated[int, Field(ge=1, description="Page number, from 1")] = 1,
        page_size: Annotated[int, Field(ge=1, le=50, description="Results per page, at most 50")] = 20,
    ) -> dict[str, Any]:
        """List the user's job applications, newest first, with optional stage and text filters.

        Returns summaries (no job description or notes); use get_application for full details.
        """
        params: dict[str, Any] = {
            "stage": [s.value for s in stage] if stage else None,
            "q": search,
            "page": page,
            "pageSize": page_size,
        }

        async def fetch() -> dict[str, Any]:
            return _dump(await api.get("/v1/applications", _ApplicationPage, params))

        return await _run("tool", "list_applications", fetch)

    @server.tool(annotations=READ_ONLY)
    async def get_application(
        application_id: Annotated[str, Field(description="Application id from list_applications")],
    ) -> dict[str, Any]:
        """Get one application with its job description, notes and full stage history."""
        return await _run("tool", "get_application", lambda: application_detail(application_id))

    @server.tool(annotations=READ_ONLY)
    async def list_reminders(
        application_id: Annotated[
            str | None, Field(description="Only reminders for this application")
        ] = None,
        include_completed: Annotated[bool, Field(description="Also return completed reminders")] = False,
    ) -> dict[str, Any]:
        """List follow-ups and to-dos grouped as overdue, due today and upcoming."""
        params = {
            "applicationId": application_id,
            "includeCompleted": "true" if include_completed else None,
        }

        async def fetch() -> dict[str, Any]:
            return _dump(await api.get("/v1/reminders", ReminderList, params))

        return await _run("tool", "list_reminders", fetch)

    @server.tool(annotations=READ_ONLY)
    async def get_stats() -> dict[str, Any]:
        """Job search statistics: totals, counts by stage, response and offer rates, weekly
        submissions and results by source. Null rates mean there is not enough data yet."""

        async def fetch() -> dict[str, Any]:
            return _dump(await api.get("/v1/stats", Stats))

        return await _run("tool", "get_stats", fetch)

    @server.tool(annotations=READ_ONLY)
    async def search_job_posts(
        query: Annotated[
            str, Field(min_length=1, max_length=200, description="What to look for, in plain words")
        ],
        limit: Annotated[int, Field(ge=1, le=10, description="Most applications to return, at most 10")] = 5,
    ) -> dict[str, Any]:
        """Search the user's job descriptions and notes; returns the best-matching applications.

        Each result has the application's id, company and role and up to three passages. A passage
        is an exact excerpt of the job description or notes (`field`), so quote it as evidence.
        `modes` says how the match was made: keyword matching always runs, and meaning-based
        matching is added when it is available (`semanticSkipped` explains when it was not).
        """

        async def fetch() -> dict[str, Any]:
            params = {"q": query, "limit": limit}
            return _dump(await api.get("/v1/search", SearchResponse, params))

        return await _run("tool", "search_job_posts", fetch)

    @server.resource(
        "applytrack://resume",
        name="resume",
        title="Base resume",
        description="The user's base resume as plain text (empty if none is saved)",
        mime_type="text/plain",
    )
    async def resume() -> str:
        async def fetch() -> str:
            return (await api.get("/v1/me/resume", Resume)).text or ""

        return await _run("resource", "resume", fetch)

    @server.resource(
        "applytrack://stats",
        name="stats",
        title="Job search statistics",
        mime_type="application/json",
    )
    async def stats() -> str:
        async def fetch() -> str:
            return json.dumps(_dump(await api.get("/v1/stats", Stats)))

        return await _run("resource", "stats", fetch)

    @server.resource(
        "applytrack://applications/{application_id}",
        name="application",
        title="Application",
        description="One application with its stage history, as JSON",
        mime_type="application/json",
    )
    async def application(application_id: str) -> str:
        async def fetch() -> str:
            return json.dumps(await application_detail(application_id))

        return await _run("resource", "application", fetch)

    @server.prompt(title="Weekly job search review")
    def weekly_review() -> str:
        """Review the past week of the job search and suggest next actions."""
        get_logger().info("call", kind="prompt", name="weekly_review", status="ok", duration_ms=0)
        return WEEKLY_REVIEW

    return server


class _ApplicationPage(BaseModel):
    """`GET /v1/applications` response; the API declares it inline, so it has no generated name."""

    items: list[ApplicationSummary]
    page: int
    page_size: Annotated[int, Field(alias="pageSize")]
    total: int


WEEKLY_REVIEW = """\
Give me a weekly review of my job search using my ApplyTrack data.

1. Call get_stats and summarise where things stand: totals, how many applications are in each
   active stage, and my response rate.
2. Call list_reminders and list every overdue follow-up and anything due in the next 7 days.
3. Call list_applications (stages applied, screening and interviewing) and point out
   applications with no update for more than 14 days.
4. Suggest up to three concrete next actions for this week.

Cite every application by company and role. Use only what the tools return; if something is
missing, say so instead of guessing.
"""
