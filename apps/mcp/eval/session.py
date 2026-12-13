"""An in-process MCP client connected to the real server, as an assistant would use it."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp import Client
from mcp_types import CallToolResult, TextContent

from applytrack_mcp.client import ApplyTrackApi
from applytrack_mcp.config import Settings
from applytrack_mcp.server import build_server


@asynccontextmanager
async def connect(api_url: str, token: str, *, timeout_seconds: float = 10.0) -> AsyncIterator[Client]:
    settings = Settings(api_url=api_url, token=token, timeout_seconds=timeout_seconds)
    async with ApplyTrackApi(settings) as api, Client(build_server(api)) as client:
        yield client


def text_of(result: CallToolResult) -> str:
    return " ".join(block.text for block in result.content if isinstance(block, TextContent))
