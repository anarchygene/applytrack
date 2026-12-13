"""Retrieval quality: recall@5, MRR and groundedness of `search_job_posts` (SC-004, SC-005).

Every benchmark query is sent through the MCP tool. A run that used keyword matching only is
reported as keyword-only; a run in which meaning-based matching also ran is reported as combined.
A section that did not run is `None`, which the report writes as "not measured".
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from eval.dataset import BenchmarkQuery, Dataset
from eval.performance import rate_limit_wait
from eval.seed import DemoAccount
from eval.session import connect, text_of

TOP_K = 5
MAX_PASSAGE_CHARACTERS = 300

Run = tuple[Sequence[str], tuple[str, ...]]
"""Ranked application keys a search returned, and the keys it should have returned."""


def recall_at(runs: Sequence[Run], k: int) -> float:
    """Share of queries with at least one expected application among the first `k` results."""
    if not runs:
        return 0.0
    return sum(1 for ranked, expected in runs if set(ranked[:k]) & set(expected)) / len(runs)


def mean_reciprocal_rank(runs: Sequence[Run]) -> float:
    """Mean of 1 / rank of the first expected application (0 when it is not returned)."""
    if not runs:
        return 0.0
    total = 0.0
    for ranked, expected in runs:
        for rank, key in enumerate(ranked, start=1):
            if key in expected:
                total += 1 / rank
                break
    return total / len(runs)


def utf16_slice(source: str, start: int, end: int) -> str:
    """Slices by UTF-16 code units, the unit the API's offsets use."""
    units = source.encode("utf-16-le")
    return units[start * 2 : end * 2].decode("utf-16-le")


@dataclass(frozen=True)
class KindMetrics:
    queries: int
    recall_at_5: float
    mrr: float


@dataclass(frozen=True)
class RetrievalMetrics:
    queries: int
    recall_at_5: float
    mrr: float
    by_kind: dict[str, KindMetrics]


@dataclass(frozen=True)
class Groundedness:
    checked: int
    mismatches: list[str]

    @property
    def exact(self) -> bool:
        return self.checked > 0 and not self.mismatches


@dataclass(frozen=True)
class RetrievalReport:
    modes_seen: tuple[str, ...]
    keyword: RetrievalMetrics | None
    combined: RetrievalMetrics | None
    groundedness: Groundedness
    rate_limit_pauses: int = 0


def _metrics(runs: Sequence[Run]) -> KindMetrics:
    return KindMetrics(len(runs), recall_at(runs, TOP_K), mean_reciprocal_rank(runs))


def _aggregate(runs: Sequence[tuple[BenchmarkQuery, Run]]) -> RetrievalMetrics:
    overall = _metrics([run for _, run in runs])
    by_kind = {
        kind: _metrics([run for query, run in runs if query.kind == kind]) for kind in ("keyword", "semantic")
    }
    return RetrievalMetrics(overall.queries, overall.recall_at_5, overall.mrr, by_kind)


def _source_text(dataset: Dataset, key: str, field: str) -> str:
    body = next(a.body for a in dataset.applications if a.key == key)
    name = {"job_description": "jobDescription", "notes": "notes"}[field]
    return str(body.get(name) or "")


async def evaluate_retrieval(demo: DemoAccount, dataset: Dataset) -> RetrievalReport:
    """Runs every benchmark query as an assistant would and scores the answers."""
    key_of = {application_id: key for key, application_id in demo.application_ids.items()}
    scored: list[tuple[BenchmarkQuery, Run]] = []
    modes: set[str] = set()
    every_response_semantic = True
    checked = 0
    mismatches: list[str] = []
    pauses = 0

    async with connect(demo.api_url, demo.read_token) as client:
        for query in dataset.queries:
            while True:
                result = await client.call_tool("search_job_posts", {"query": query.query, "limit": TOP_K})
                wait = rate_limit_wait(text_of(result)) if result.is_error else None
                if wait is None:
                    break
                pauses += 1  # the API limits searches per minute (FR-022a): wait and repeat
                await asyncio.sleep(wait)
            if result.is_error or not isinstance(result.structured_content, dict):
                raise RuntimeError(f"search for {query.query!r} failed: {text_of(result)}")
            found: dict[str, Any] = result.structured_content
            response_modes = [str(m) for m in found["modes"]]
            modes.update(response_modes)
            every_response_semantic &= "semantic" in response_modes

            ranked = [key_of[r["applicationId"]] for r in found["results"]]
            scored.append((query, (ranked, query.expected)))
            for r in found["results"]:
                key = key_of[r["applicationId"]]
                for passage in r["passages"]:
                    checked += 1
                    source = _source_text(dataset, key, passage["field"])
                    expected_text = utf16_slice(source, passage["start"], passage["end"])
                    if passage["text"] != expected_text or len(passage["text"]) > MAX_PASSAGE_CHARACTERS:
                        mismatches.append(f"{query.query!r}: {key} {passage['field']} {passage['start']}")

    metrics = _aggregate(scored)
    combined = every_response_semantic and bool(scored)
    return RetrievalReport(
        modes_seen=tuple(sorted(modes)),
        keyword=None if combined else metrics,
        combined=metrics if combined else None,
        groundedness=Groundedness(checked, mismatches),
        rate_limit_pauses=pauses,
    )
