"""Entry point: `applytrack-mcp` (or `python -m applytrack_mcp`) runs the server over stdio."""

from __future__ import annotations

import os
import sys

import anyio

from applytrack_mcp.client import ApplyTrackApi
from applytrack_mcp.config import ConfigError, load_settings
from applytrack_mcp.logs import configure_logging, get_logger
from applytrack_mcp.server import build_server


def main() -> None:
    try:
        settings = load_settings(os.environ)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)

    configure_logging(settings.log_level)
    get_logger().info("starting", api_url=settings.api_url, timeout_seconds=settings.timeout_seconds)

    async def serve() -> None:
        async with ApplyTrackApi(settings) as api:
            await build_server(api).run_stdio_async()

    anyio.run(serve)


if __name__ == "__main__":
    main()
