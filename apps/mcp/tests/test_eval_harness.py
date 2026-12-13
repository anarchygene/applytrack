"""T032: the evaluation harness skeleton seeds a demo account and drives the MCP tools.

These run the real API process from `conftest.py`; the harness code under test lives in `eval/`.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from mcp_types import CallToolResult

from eval.api_process import ApiProcess
from eval.dataset import load_dataset
from eval.run import EMBEDDERS, ollama_reachable, parse_args, run
from eval.seed import seed_demo_account

from .conftest import TEST_DATABASE_URL, connect, free_port


def structured(result: CallToolResult) -> dict[str, object]:
    assert not result.is_error
    assert isinstance(result.structured_content, dict)
    return result.structured_content


def test_dataset_loads_with_applications_and_queries() -> None:
    dataset = load_dataset()
    assert len(dataset.applications) == 40
    assert len(dataset.queries) >= 25
    keys = {a.key for a in dataset.applications}
    assert all(set(q.expected) <= keys for q in dataset.queries)
    assert {q.kind for q in dataset.queries} == {"keyword", "semantic"}
    # The API body carries only what the create endpoint takes; the key stays on our side.
    body = dataset.applications[0].body
    assert "key" not in body
    assert {"company", "role", "stage", "jobDescription"} <= set(body)


def test_embedder_defaults_to_none_and_only_two_values_are_accepted() -> None:
    assert EMBEDDERS == ("ollama", "none")
    assert parse_args([]).embedder == "none"
    assert parse_args(["--embedder", "ollama"]).embedder == "ollama"
    with pytest.raises(SystemExit) as exit_info:
        parse_args(["--embedder", "openai"])
    assert exit_info.value.code == 2


async def test_unreachable_embedding_service_is_detected_quickly() -> None:
    assert await ollama_reachable(f"http://127.0.0.1:{free_port()}", timeout_seconds=1) is False


async def test_seeding_creates_a_fresh_demo_account_with_a_read_token(api_url: str) -> None:
    dataset = load_dataset()
    demo = await seed_demo_account(api_url, dataset)

    assert set(demo.application_ids) == {a.key for a in dataset.applications}
    assert demo.read_token.startswith("atp_")
    async with connect(api_url, demo.read_token) as client:
        page = structured(await client.call_tool("list_applications", {"page_size": 50}))
    assert page["total"] == 40


async def test_each_seeding_is_a_separate_account(api_url: str) -> None:
    dataset = load_dataset()
    first = await seed_demo_account(api_url, dataset)
    second = await seed_demo_account(api_url, dataset)

    assert first.user_id != second.user_id
    assert set(first.application_ids.values()).isdisjoint(second.application_ids.values())
    async with connect(api_url, first.read_token) as client:
        page = structured(await client.call_tool("list_applications", {"page_size": 50}))
    assert page["total"] == 40  # not 80: the second account's data is not visible


async def test_run_against_a_running_api_seeds_and_writes_the_report(
    fresh_api: ApiProcess, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    report = tmp_path / "EVALUATION.md"
    argv = ["--api-url", fresh_api.url, "--embedder", "none", "--smoke", "--output", str(report)]
    code = await run(parse_args(argv))

    assert code == 0
    out = capsys.readouterr().out
    assert "Seeded 40 applications" in out
    assert "embedder: none" in out
    text = report.read_text(encoding="utf-8")
    assert "smoke run" in text.lower()
    assert "Combined search: **not measured**" in text
    for heading in ("## Latency", "## Reliability under faults", "## Search quality", "## Access control"):
        assert heading in text


def test_the_default_report_path_is_evaluation_md_beside_the_harness() -> None:
    args = parse_args([])
    assert Path(args.output).name == "EVALUATION.md"
    assert Path(args.output).parent.name == "eval"
    assert args.smoke is False


async def test_run_starts_its_own_api_when_none_is_given(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    report = tmp_path / "EVALUATION.md"
    argv = ["--embedder", "none", "--database-url", TEST_DATABASE_URL, "--smoke", "--output", str(report)]
    assert await run(parse_args(argv)) == 0
    assert "Seeded 40 applications" in capsys.readouterr().out
    # It owns the API process, so the API-stopped fault scenario was measured too.
    text = report.read_text(encoding="utf-8")
    assert "| stopped |" in text or "stopped | no |" in text
    assert "API-stopped scenario: **not measured**" not in text


async def test_unreachable_ollama_falls_back_to_keyword_only_with_a_clear_message(
    api_url: str, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    dead = f"http://127.0.0.1:{free_port()}"
    argv = ["--api-url", api_url, "--embedder", "ollama", "--ollama-url", dead]
    code = await run(parse_args([*argv, "--smoke", "--output", str(tmp_path / "r.md")]))

    captured = capsys.readouterr()
    assert code == 0
    assert dead in captured.err
    assert "not measured" in captured.err  # combined search cannot be measured without the service
    assert "embedder: none" in captured.out  # the run continues keyword-only


async def test_seeding_waits_out_the_apis_rate_limit_instead_of_failing() -> None:
    """The API allows 300 requests a minute; seeding 40 applications must survive a busy API."""
    limited = {"left": 3}

    def handler(request: httpx.Request) -> httpx.Response:
        if limited["left"] > 0:
            limited["left"] -= 1
            return httpx.Response(
                429, headers={"retry-after": "0"}, json={"code": "rate_limited", "status": 429}
            )
        path = request.url.path
        if path == "/v1/auth/register":
            return httpx.Response(201, json={"token": "s", "user": {"id": "u1"}})
        if path == "/v1/applications":
            return httpx.Response(201, json={"id": f"app-{request.read()[:8]!r}"})
        return httpx.Response(201, json={"token": "atp_abc", "id": "t1"})

    dataset = load_dataset()
    demo = await seed_demo_account("http://api.test", dataset, transport=httpx.MockTransport(handler))

    assert limited["left"] == 0  # it met the limit three times and carried on
    assert demo.read_token == "atp_abc"
    assert len(demo.application_ids) == 40
