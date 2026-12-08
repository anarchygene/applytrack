"""Settings read from the environment. Invalid settings stop the server before it starts (FR-011)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

TOKEN_PREFIX = "atp_"  # noqa: S105 - a public prefix, not a secret
LOG_LEVELS = ("debug", "info", "warning", "error")


class ConfigError(Exception):
    """The environment is missing a setting or has an invalid one."""


@dataclass(frozen=True)
class Settings:
    api_url: str
    """API origin without a trailing slash, e.g. `http://127.0.0.1:4000`."""
    token: str = field(repr=False)
    timeout_seconds: float = 10.0
    log_level: str = "info"


def load_settings(env: Mapping[str, str]) -> Settings:
    """Parses settings, collecting every problem into one `ConfigError`."""
    problems: list[str] = []

    api_url = env.get("APPLYTRACK_API_URL", "").strip().rstrip("/")
    parts = urlsplit(api_url)
    if not api_url:
        problems.append("APPLYTRACK_API_URL is not set (e.g. http://127.0.0.1:4000)")
    elif parts.scheme not in ("http", "https") or not parts.netloc:
        problems.append("APPLYTRACK_API_URL must be an http(s) URL such as http://127.0.0.1:4000")

    token = env.get("APPLYTRACK_TOKEN", "").strip()
    if not token:
        problems.append("APPLYTRACK_TOKEN is not set; create a personal access token in ApplyTrack")
    elif (
        not token.startswith(TOKEN_PREFIX)
        or len(token) <= len(TOKEN_PREFIX)
        or any(c.isspace() for c in token)
    ):
        problems.append(f"APPLYTRACK_TOKEN must be a personal access token starting with {TOKEN_PREFIX}")

    timeout = 10.0
    raw_timeout = env.get("APPLYTRACK_TIMEOUT_SECONDS", "").strip()
    if raw_timeout:
        try:
            timeout = float(raw_timeout)
        except ValueError:
            timeout = -1.0
        if not 1 <= timeout <= 30:
            problems.append("APPLYTRACK_TIMEOUT_SECONDS must be a number from 1 to 30")

    log_level = env.get("LOG_LEVEL", "info").strip().lower() or "info"
    if log_level not in LOG_LEVELS:
        problems.append(f"LOG_LEVEL must be one of {', '.join(LOG_LEVELS)}")

    if problems:
        raise ConfigError("Invalid ApplyTrack MCP configuration:\n" + "\n".join(f"  - {p}" for p in problems))
    return Settings(api_url=api_url, token=token, timeout_seconds=timeout, log_level=log_level)
