"""Structured JSON logs on stderr (stdout carries the MCP protocol). FR-017.

Logs never contain the token or the user's text: a processor drops any field whose name could
carry it, as a second line of defence behind simply not logging those values.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import MutableMapping
from typing import Any, TextIO

import structlog

SENSITIVE_KEYS = frozenset(
    {
        "token",
        "authorization",
        "headers",
        "text",
        "resume",
        "job_description",
        "jobDescription",
        "notes",
        "passages",
        "body",
    }
)


def drop_sensitive(_logger: Any, _method: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    for key in SENSITIVE_KEYS.intersection(event):
        event[key] = "[redacted]"
    return event


def configure_logging(level: str = "info", stream: TextIO | None = None) -> None:
    numeric = logging.getLevelNamesMapping()[level.upper()]
    target = stream or sys.stderr
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            drop_sensitive,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric),
        logger_factory=structlog.PrintLoggerFactory(file=target),
        cache_logger_on_first_use=False,
    )
    # Library logs (the MCP SDK, httpx) also go to stderr, never stdout.
    logging.basicConfig(stream=target, level=max(numeric, logging.WARNING), force=True)


def get_logger() -> structlog.typing.FilteringBoundLogger:
    logger: structlog.typing.FilteringBoundLogger = structlog.get_logger("applytrack_mcp")
    return logger
