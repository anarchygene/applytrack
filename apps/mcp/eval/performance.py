"""Latency and reliability measurements (SC-003, SC-006).

Latency: each read tool is called many times through a real MCP client against the real API.
Faults: the same tools are called while the API is stopped, and while a proxy delays its answers
beyond the MCP server's timeout; each call must fail clearly, within the limit, without hanging.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Literal, Self
from urllib.parse import urlsplit

from mcp import Client
from mcp.shared.exceptions import MCPError

from eval.api_process import ApiProcess
from eval.seed import DemoAccount
from eval.session import connect, text_of

MIN_CALLS_PER_TOOL = 100
LATENCY_TARGET_SECONDS = 1.0
LATENCY_TARGET_SHARE = 0.95
FAIL_WITHIN_SECONDS = 15.0
"""SC-006: a clear error within this time when ApplyTrack is unreachable."""

SEARCH_QUERIES = ("kafka pipelines", "react dashboard", "python backend", "data analysis", "cloud security")

Scenario = Literal["stopped", "slow"]
CLEAR_ERROR_PHRASES = ("unreachable", "did not respond")


@dataclass(frozen=True)
class Capability:
    name: str
    arguments: Callable[[DemoAccount, int], dict[str, Any]]
    """Arguments for the i-th call; varied so the API does not answer the same request every time."""
    kind: Literal["tool", "resource", "prompt"] = "tool"
    uri: Callable[[DemoAccount, int], str] | None = None
    """For a resource: the URI to read."""


async def invoke(client: Client, capability: Capability, demo: DemoAccount, i: int) -> tuple[bool, str]:
    """Makes one call as an assistant would; returns whether it failed, and the text it got."""
    if capability.kind == "tool":
        result = await client.call_tool(capability.name.removeprefix("tool:"), capability.arguments(demo, i))
        return result.is_error, text_of(result)
    try:
        if capability.kind == "resource":
            assert capability.uri is not None
            read = await client.read_resource(capability.uri(demo, i))
            return False, " ".join(getattr(c, "text", "") or "" for c in read.contents)
        prompt = await client.get_prompt(capability.name.removeprefix("prompt:"))
        return False, str(prompt.messages)
    except MCPError as exc:
        return True, str(exc)


def _application_id(demo: DemoAccount, i: int) -> str:
    ids = sorted(demo.application_ids.values())
    return ids[i % len(ids)]


READ_CAPABILITIES: tuple[Capability, ...] = (
    Capability("list_applications", lambda _demo, i: {"page_size": 10 + i % 5}),
    Capability("get_application", lambda demo, i: {"application_id": _application_id(demo, i)}),
    Capability("list_reminders", lambda _demo, _i: {}),
    Capability("get_stats", lambda _demo, _i: {}),
    Capability("search_job_posts", lambda _demo, i: {"query": SEARCH_QUERIES[i % len(SEARCH_QUERIES)]}),
    Capability("resource:resume", lambda _d, _i: {}, "resource", lambda _d, _i: "applytrack://resume"),
    Capability("resource:stats", lambda _d, _i: {}, "resource", lambda _d, _i: "applytrack://stats"),
    Capability(
        "resource:application",
        lambda _d, _i: {},
        "resource",
        lambda demo, i: f"applytrack://applications/{_application_id(demo, i)}",
    ),
    Capability("prompt:weekly_review", lambda _d, _i: {}, "prompt"),
)


def percentile(values: Sequence[float], p: float) -> float:
    """Nearest-rank percentile: the smallest value with at least p % of the values at or below it."""
    if not values:
        raise ValueError("cannot take a percentile of an empty list")
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


@dataclass(frozen=True)
class ToolLatency:
    name: str
    calls: int
    failures: int
    p50: float
    p95: float
    share_under_target: float
    target_seconds: float
    rate_limit_pauses: int = 0
    """Times a call was held back by the API's rate limit (300 requests a minute) and repeated."""

    @property
    def meets_target(self) -> bool:
        return self.failures == 0 and self.share_under_target >= LATENCY_TARGET_SHARE


def summarize(
    name: str,
    durations: Sequence[float],
    *,
    target_seconds: float,
    failures: int,
    rate_limit_pauses: int = 0,
) -> ToolLatency:
    """`durations` are the seconds taken by every call; a failed call counts as not under the target."""
    calls = len(durations)
    fast = sum(1 for d in durations if d < target_seconds)
    return ToolLatency(
        name=name,
        calls=calls,
        failures=failures,
        p50=percentile(durations, 50),
        p95=percentile(durations, 95),
        share_under_target=(fast - failures) / calls if calls else 0.0,
        target_seconds=target_seconds,
        rate_limit_pauses=rate_limit_pauses,
    )


RATE_LIMIT_WAIT = re.compile(r"rate limiting requests; try again (?:in (\d+) seconds|shortly)")


def rate_limit_wait(message: str) -> float | None:
    """Seconds to wait if `message` is the MCP server's rate-limit error, else None."""
    match = RATE_LIMIT_WAIT.search(message)
    if match is None:
        return None
    return float(match.group(1) or 5) + 0.5


async def measure_latency(
    demo: DemoAccount,
    *,
    calls_per_tool: int = MIN_CALLS_PER_TOOL,
    target_seconds: float = LATENCY_TARGET_SECONDS,
    capabilities: Sequence[Capability] = READ_CAPABILITIES,
    min_calls: int = MIN_CALLS_PER_TOOL,
) -> list[ToolLatency]:
    """Calls each capability `calls_per_tool` times, one call at a time, and times each call.

    `min_calls` is lowered only by a smoke run, which the report labels as such.
    """
    if calls_per_tool < min_calls:
        raise ValueError(f"SC-003 needs at least {min_calls} calls per tool, got {calls_per_tool}")
    results: list[ToolLatency] = []
    async with connect(demo.api_url, demo.read_token) as client:
        for capability in capabilities:
            durations: list[float] = []
            failures = 0
            pauses = 0
            for i in range(calls_per_tool):
                while True:
                    started = time.perf_counter()
                    failed, text = await invoke(client, capability, demo, i)
                    elapsed = time.perf_counter() - started
                    wait = rate_limit_wait(text) if failed else None
                    if wait is None:
                        break
                    # The API's own rate limit is not latency: wait it out and repeat the call.
                    pauses += 1
                    await asyncio.sleep(wait)
                durations.append(elapsed)
                failures += 1 if failed else 0
            results.append(
                summarize(
                    capability.name,
                    durations,
                    target_seconds=target_seconds,
                    failures=failures,
                    rate_limit_pauses=pauses,
                )
            )
    return results


class DelayProxy:
    """A TCP proxy in front of the API that holds back every answer by `delay_seconds`."""

    def __init__(self, target_url: str, *, delay_seconds: float) -> None:
        parts = urlsplit(target_url)
        self._host = parts.hostname or "127.0.0.1"
        self._port = parts.port or 80
        self._delay = delay_seconds
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def url(self) -> str:
        assert self._server is not None, "proxy not started"
        return f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"

    async def __aenter__(self) -> Self:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        assert self._server is not None
        self._server.close()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self._server.wait_closed()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._tasks.add(task)
        upstream_writer: asyncio.StreamWriter | None = None
        try:
            upstream_reader, upstream_writer = await asyncio.open_connection(self._host, self._port)

            async def pipe(source: asyncio.StreamReader, sink: asyncio.StreamWriter, delay: float) -> None:
                while chunk := await source.read(65536):
                    if delay:
                        await asyncio.sleep(delay)
                    sink.write(chunk)
                    await sink.drain()

            await asyncio.gather(
                pipe(reader, upstream_writer, 0.0), pipe(upstream_reader, writer, self._delay)
            )
        except (OSError, asyncio.CancelledError):
            pass
        finally:
            writer.close()
            if upstream_writer is not None:
                upstream_writer.close()
            if task is not None:
                self._tasks.discard(task)


@dataclass(frozen=True)
class FaultOutcome:
    scenario: Scenario
    tool: str
    succeeded: bool
    seconds: float
    message: str
    clear_error: bool
    """An error result whose text says what is wrong (unreachable or no response) and shows no traceback."""
    needs_api: bool = True
    """False for the prompt, which is fixed text: it keeps working when ApplyTrack is down."""

    @property
    def as_expected(self) -> bool:
        """SC-006: a call that needs ApplyTrack fails clearly and in time; one that does not still works."""
        if not self.needs_api:
            return self.succeeded and self.within_limit
        return not self.succeeded and self.clear_error and self.within_limit

    @property
    def within_limit(self) -> bool:
        return self.seconds <= FAIL_WITHIN_SECONDS


def _is_clear(message: str) -> bool:
    lowered = message.lower()
    return any(p in lowered for p in CLEAR_ERROR_PHRASES) and "traceback" not in lowered


async def _call_all(
    api_url: str, demo: DemoAccount, scenario: Scenario, timeout_seconds: float
) -> list[FaultOutcome]:
    async with connect(api_url, demo.read_token, timeout_seconds=timeout_seconds) as client:

        async def one(capability: Capability) -> FaultOutcome:
            started = time.perf_counter()
            try:
                failed, message = await asyncio.wait_for(
                    invoke(client, capability, demo, 0),
                    timeout=FAIL_WITHIN_SECONDS * 2,  # a hang is reported as a failure, not waited for
                )
            except TimeoutError:
                return FaultOutcome(
                    scenario, capability.name, False, time.perf_counter() - started, "hung", False
                )
            seconds = time.perf_counter() - started
            return FaultOutcome(
                scenario,
                capability.name,
                not failed,
                seconds,
                message,
                failed and _is_clear(message),
                needs_api=capability.kind != "prompt",
            )

        return list(await asyncio.gather(*(one(c) for c in READ_CAPABILITIES)))


async def run_fault_scenarios(
    demo: DemoAccount,
    *,
    api: ApiProcess | None,
    timeout_seconds: float = 10.0,
    delay_seconds: float = 30.0,
    scenarios: Sequence[Scenario] = ("stopped", "slow"),
) -> list[FaultOutcome]:
    """Calls every read tool in each fault scenario. "stopped" needs the `api` process the harness runs."""
    outcomes: list[FaultOutcome] = []
    for scenario in scenarios:
        if scenario == "stopped":
            if api is None:
                raise ValueError("the 'stopped' scenario needs the API process the harness started")
            api.stop()
            try:
                outcomes += await _call_all(api.url, demo, scenario, timeout_seconds)
            finally:
                await api.start()  # restore what was stopped
        else:
            async with DelayProxy(demo.api_url, delay_seconds=delay_seconds) as proxy:
                outcomes += await _call_all(proxy.url, demo, scenario, timeout_seconds)
    return outcomes
