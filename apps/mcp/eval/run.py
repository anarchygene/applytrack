"""Entry point of the evaluation: `uv run python -m eval.run` (spec 002, US4).

Seeds a fresh demo account through the API and, as later sections are added, drives the MCP tools
as an assistant would and writes `EVALUATION.md`.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx

from eval.access import run_access_matrix
from eval.api_process import ApiProcess, ApiStartError
from eval.dataset import load_dataset
from eval.performance import (
    READ_CAPABILITIES,
    FaultOutcome,
    ToolLatency,
    measure_latency,
    run_fault_scenarios,
)
from eval.report import RunInfo, render_report, write_report
from eval.retrieval import Groundedness, RetrievalReport, evaluate_retrieval
from eval.seed import DemoAccount, seed_demo_account

EMBEDDERS = ("ollama", "none")
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_EMBEDDING_MODEL = "nomic-embed-text"
DEFAULT_REPORT = Path(__file__).resolve().parent / "EVALUATION.md"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.run", description="Evaluate the ApplyTrack MCP server over invented demo data."
    )
    parser.add_argument(
        "--embedder",
        choices=EMBEDDERS,
        default="none",
        help="'ollama' adds meaning-based search (needs a running Ollama); 'none' is keyword-only",
    )
    parser.add_argument(
        "--api-url",
        help="use an API that is already running; by default the harness starts its own",
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="database for the API the harness starts (default: $DATABASE_URL)",
    )
    parser.add_argument(
        "--ollama-url",
        default=os.environ.get("OLLAMA_URL") or DEFAULT_OLLAMA_URL,
        help=f"Ollama address for --embedder ollama (default: $OLLAMA_URL or {DEFAULT_OLLAMA_URL})",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_REPORT),
        help="where to write the report (default: apps/mcp/eval/EVALUATION.md)",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="a quick check of the harness itself (10 calls per tool, short fault timeouts); the report "
        "says it does not establish the targets",
    )
    return parser.parse_args(argv)


async def ollama_reachable(url: str, *, timeout_seconds: float = 3.0) -> bool:
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as http:
            return (await http.get(f"{url.rstrip('/')}/api/tags")).status_code == 200
    except httpx.HTTPError:
        return False


def _commit() -> str:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607 - git on PATH, fixed arguments
            capture_output=True,
            text=True,
            check=True,
            cwd=Path(__file__).resolve().parent,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return done.stdout.strip() or "unknown"


def _merge(keyword_run: RetrievalReport, combined_run: RetrievalReport) -> RetrievalReport:
    """Keyword-only figures from one API, combined figures from another, in one report."""
    return RetrievalReport(
        modes_seen=tuple(sorted({*keyword_run.modes_seen, *combined_run.modes_seen})),
        keyword=keyword_run.keyword,
        combined=combined_run.combined,
        groundedness=Groundedness(
            keyword_run.groundedness.checked + combined_run.groundedness.checked,
            [*keyword_run.groundedness.mismatches, *combined_run.groundedness.mismatches],
        ),
        rate_limit_pauses=keyword_run.rate_limit_pauses + combined_run.rate_limit_pauses,
    )


async def run(args: argparse.Namespace) -> int:
    embedder: str = args.embedder
    if embedder == "ollama" and not await ollama_reachable(args.ollama_url):
        print(
            f"error: --embedder ollama was given but nothing answers at {args.ollama_url}. "
            "Start Ollama and pull the model (ollama pull nomic-embed-text), or pass --ollama-url. "
            "Continuing keyword-only; combined (meaning-based) search is not measured.",
            file=sys.stderr,
        )
        embedder = "none"

    dataset = load_dataset()
    model = os.environ.get("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
    print(f"embedder: {embedder}")
    started = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    api: ApiProcess | None = None
    keyword_api: ApiProcess | None = None
    api_url: str | None = args.api_url
    try:
        if api_url is None:
            if not args.database_url:
                print(
                    "error: pass --api-url, or --database-url (or set DATABASE_URL) so the API can start",
                    file=sys.stderr,
                )
                return 2
            api = ApiProcess(
                args.database_url,
                ollama_url=args.ollama_url if embedder == "ollama" else "",
                embedding_model=model,
            )
            await api.start()
            api_url = api.url
        demo = await seed_demo_account(api_url, dataset)
        print(f"Seeded {len(demo.application_ids)} applications for a new demo account")

        # Small sections first: the API allows 300 requests a minute, and the long latency run waits it out.
        access = await run_access_matrix(demo)
        retrieval = await evaluate_retrieval(demo, dataset)
        if embedder == "ollama" and api is not None and retrieval.combined is not None:
            keyword_api = ApiProcess(args.database_url, ollama_url="", embedding_model="")
            await keyword_api.start()
            keyword_demo = await seed_demo_account(keyword_api.url, dataset)
            retrieval = _merge(await evaluate_retrieval(keyword_demo, dataset), retrieval)
        latency, combined_latency = await _latency(demo, retrieval, smoke=args.smoke)
        faults = await _faults(demo, api, smoke=args.smoke)
    except (ApiStartError, httpx.HTTPError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        if api is not None:
            api.stop()
        if keyword_api is not None:
            keyword_api.stop()

    info = RunInfo(
        started=started,
        commit=_commit(),
        embedder=embedder if retrieval.combined is not None else "none",
        embedding_model=model if retrieval.combined is not None else None,
        applications=len(dataset.applications),
        queries=len(dataset.queries),
        smoke=args.smoke,
        api_started_by_harness=api is not None,
    )
    output = Path(args.output)
    write_report(output, render_report(info, latency, combined_latency, faults, retrieval, access))
    print(f"Wrote {output}")
    return 0


async def _latency(
    demo: DemoAccount, retrieval: RetrievalReport, *, smoke: bool
) -> tuple[list[ToolLatency], list[ToolLatency] | None]:
    calls = 10 if smoke else 100
    minimum = 10 if smoke else 100
    latency = await measure_latency(demo, calls_per_tool=calls, min_calls=minimum)
    combined: list[ToolLatency] | None = None
    if retrieval.combined is not None:
        search = [c for c in READ_CAPABILITIES if c.name == "search_job_posts"]
        combined = await measure_latency(
            demo, calls_per_tool=calls, min_calls=minimum, target_seconds=3.0, capabilities=search
        )
    return latency, combined


async def _faults(demo: DemoAccount, api: ApiProcess | None, *, smoke: bool) -> list[FaultOutcome]:
    scenarios: tuple[str, ...] = ("stopped", "slow") if api is not None else ("slow",)
    timeout, delay = (2.0, 4.0) if smoke else (10.0, 30.0)
    return await run_fault_scenarios(
        demo,
        api=api,
        timeout_seconds=timeout,
        delay_seconds=delay,
        scenarios=scenarios,  # type: ignore[arg-type]
    )


def main() -> None:
    sys.exit(asyncio.run(run(parse_args())))


if __name__ == "__main__":
    main()
