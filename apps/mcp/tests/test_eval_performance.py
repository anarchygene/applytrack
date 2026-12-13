"""T032a: latency over many calls (SC-003) and the fault run (SC-006)."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator

import httpx
import pytest

from eval.api_process import ApiProcess
from eval.dataset import load_dataset
from eval.performance import (
    READ_CAPABILITIES,
    DelayProxy,
    measure_latency,
    percentile,
    rate_limit_wait,
    run_fault_scenarios,
    summarize,
)
from eval.seed import DemoAccount, seed_demo_account

from .conftest import TEST_DATABASE_URL


def test_percentile_uses_nearest_rank() -> None:
    values = [float(n) for n in range(1, 101)]
    assert percentile(values, 50) == 50.0
    assert percentile(values, 95) == 95.0
    assert percentile([0.2], 95) == 0.2
    with pytest.raises(ValueError, match="empty"):
        percentile([], 50)


def test_summary_reports_share_under_the_target() -> None:
    stats = summarize("get_stats", [0.1] * 95 + [2.0] * 5, target_seconds=1.0, failures=0)
    assert stats.calls == 100
    assert stats.p50 == 0.1
    assert stats.p95 == 0.1
    assert stats.share_under_target == 0.95
    assert stats.meets_target is True
    slow = summarize("get_stats", [0.1] * 94 + [2.0] * 6, target_seconds=1.0, failures=0)
    assert slow.meets_target is False
    failing = summarize("get_stats", [0.1] * 100, target_seconds=1.0, failures=1)
    assert failing.meets_target is False  # a failed call never counts as fast


def test_rate_limit_errors_are_recognised_and_other_errors_are_not() -> None:
    assert rate_limit_wait("ApplyTrack is rate limiting requests; try again in 12 seconds.") == 12.5
    assert rate_limit_wait("ApplyTrack is rate limiting requests; try again shortly.") == 5.5
    assert rate_limit_wait("ApplyTrack is unreachable at 127.0.0.1:1.") is None


def test_the_read_capabilities_cover_the_tools_and_resources_an_assistant_uses() -> None:
    names = {c.name for c in READ_CAPABILITIES}
    expected = {"list_applications", "get_application", "list_reminders", "get_stats", "search_job_posts"}
    assert expected <= names


@pytest.fixture
async def fresh_api() -> AsyncIterator[ApiProcess]:
    """An API process of its own: the API allows 300 requests a minute per client, so a
    measurement must not share that budget with other tests."""
    async with ApiProcess(TEST_DATABASE_URL) as api:
        yield api


async def test_latency_is_measured_per_tool_over_at_least_100_calls(fresh_api: ApiProcess) -> None:
    demo = await seed_demo_account(fresh_api.url, load_dataset())

    results = await measure_latency(demo, calls_per_tool=100)

    assert {r.name for r in results} == {c.name for c in READ_CAPABILITIES}
    for result in results:
        assert result.calls >= 100
        assert result.failures == 0, result.name
        assert 0 < result.p50 <= result.p95
    # 500 calls exceed the API's 300 a minute, so the harness waited the limit out and repeated.
    assert sum(r.rate_limit_pauses for r in results) >= 1
    # Not asserting the 1 s target here: that is what the evaluation reports, and a loaded CI
    # machine must not make a test flaky. The target is judged in the report.


async def test_fewer_than_100_calls_is_refused() -> None:
    demo = DemoAccount("http://127.0.0.1:1", "s", "u", {}, "atp_x")
    with pytest.raises(ValueError, match="100"):
        await measure_latency(demo, calls_per_tool=99)


async def test_delay_proxy_forwards_and_delays(api_url: str) -> None:
    async with DelayProxy(api_url, delay_seconds=0.3) as proxy, httpx.AsyncClient() as http:
        started = time.perf_counter()
        response = await http.get(f"{proxy.url}/ready", timeout=10)
        elapsed = time.perf_counter() - started
    assert response.status_code == 200
    assert elapsed >= 0.3


async def test_fault_run_with_a_slow_api_fails_clearly_within_the_limit(fresh_api: ApiProcess) -> None:
    demo = await seed_demo_account(fresh_api.url, load_dataset())

    outcomes = await run_fault_scenarios(
        demo, api=None, timeout_seconds=1.0, delay_seconds=5.0, scenarios=("slow",)
    )

    assert {o.tool for o in outcomes} == {c.name for c in READ_CAPABILITIES}
    for outcome in outcomes:
        assert outcome.scenario == "slow"
        assert outcome.succeeded is False
        assert outcome.clear_error is True, outcome.message
        assert "did not respond" in outcome.message
        assert 0.9 <= outcome.seconds < 4.0  # failed at the timeout, not after the delay
        assert outcome.within_limit is True


async def test_fault_run_with_the_api_stopped_fails_clearly_and_quickly() -> None:
    async with ApiProcess(TEST_DATABASE_URL) as api:
        demo = await seed_demo_account(api.url, load_dataset())
        outcomes = await run_fault_scenarios(
            demo, api=api, timeout_seconds=2.0, delay_seconds=0.0, scenarios=("stopped",)
        )
        # The harness restores what it stopped: the API answers again afterwards.
        async with httpx.AsyncClient() as http:
            assert (await http.get(f"{api.url}/ready", timeout=5)).status_code == 200

    assert len(outcomes) == len(READ_CAPABILITIES)
    for outcome in outcomes:
        assert outcome.scenario == "stopped"
        assert outcome.succeeded is False
        assert outcome.clear_error is True, outcome.message
        assert "unreachable" in outcome.message
        assert outcome.seconds < 2.0
        assert outcome.within_limit is True
