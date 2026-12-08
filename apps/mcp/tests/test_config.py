"""FR-011: configuration is read from the environment and fails fast with clear messages."""

from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

from applytrack_mcp.config import ConfigError, load_settings

VALID = {"APPLYTRACK_API_URL": "http://localhost:4000/", "APPLYTRACK_TOKEN": "atp_abc123"}


def test_reads_valid_settings_with_defaults() -> None:
    settings = load_settings(VALID)
    assert settings.api_url == "http://localhost:4000"
    assert settings.token == "atp_abc123"
    assert settings.timeout_seconds == 10
    assert settings.log_level == "info"
    assert "atp_abc123" not in repr(settings)


def test_reads_optional_settings() -> None:
    settings = load_settings({**VALID, "APPLYTRACK_TIMEOUT_SECONDS": "5", "LOG_LEVEL": "DEBUG"})
    assert settings.timeout_seconds == 5
    assert settings.log_level == "debug"


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"APPLYTRACK_API_URL": ""}, "APPLYTRACK_API_URL is not set"),
        ({"APPLYTRACK_API_URL": "localhost:4000"}, "must be an http(s) URL"),
        ({"APPLYTRACK_API_URL": "ftp://x"}, "must be an http(s) URL"),
        ({"APPLYTRACK_TOKEN": ""}, "APPLYTRACK_TOKEN is not set"),
        ({"APPLYTRACK_TOKEN": "session-token"}, "starting with atp_"),
        ({"APPLYTRACK_TOKEN": "atp_"}, "starting with atp_"),
        ({"APPLYTRACK_TIMEOUT_SECONDS": "0"}, "from 1 to 30"),
        ({"APPLYTRACK_TIMEOUT_SECONDS": "abc"}, "from 1 to 30"),
        ({"LOG_LEVEL": "loud"}, "LOG_LEVEL must be one of"),
    ],
)
def test_rejects_invalid_settings(env: dict[str, str], message: str) -> None:
    with pytest.raises(ConfigError, match=re.escape(message)):
        load_settings({**VALID, **env})


def test_entry_point_exits_with_code_2_and_never_prints_the_token() -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("APPLYTRACK_")}
    env["APPLYTRACK_TOKEN"] = "not-a-pat-secret"
    result = subprocess.run(
        [sys.executable, "-m", "applytrack_mcp"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 2
    assert "APPLYTRACK_API_URL is not set" in result.stderr
    assert "not-a-pat-secret" not in result.stderr
    assert result.stdout == ""
