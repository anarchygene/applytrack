"""T032b: recall@5, MRR and groundedness over the benchmark queries (SC-004, SC-005)."""

from __future__ import annotations

import pytest

from eval.dataset import load_dataset
from eval.retrieval import (
    evaluate_retrieval,
    mean_reciprocal_rank,
    recall_at,
    utf16_slice,
)
from eval.seed import seed_demo_account


def test_recall_counts_queries_with_an_expected_application_in_the_top_k() -> None:
    runs = [
        (["a", "b", "c"], ("c",)),  # found at rank 3
        (["a", "b", "c", "d", "e", "f"], ("f",)),  # rank 6: outside the top 5
        (["x"], ("a", "x")),  # any expected application counts
        ([], ("a",)),
    ]
    assert recall_at(runs, 5) == 0.5
    assert recall_at(runs, 3) == 0.5
    assert recall_at(runs, 1) == 0.25
    assert recall_at([], 5) == 0.0


def test_mrr_is_the_mean_of_one_over_the_rank_of_the_first_expected_application() -> None:
    runs = [(["a", "b"], ("a",)), (["a", "b"], ("b",)), (["a"], ("z",))]
    assert mean_reciprocal_rank(runs) == pytest.approx((1 + 0.5 + 0) / 3)
    assert mean_reciprocal_rank([]) == 0.0


def test_utf16_slice_counts_code_units_not_characters() -> None:
    text = "🚀 ship it"  # the rocket is two UTF-16 code units
    assert utf16_slice(text, 3, 7) == "ship"
    assert utf16_slice(text, 0, 2) == "🚀"


async def test_keyword_only_run_reports_keyword_metrics_and_marks_combined_not_measured(
    api_url: str,
) -> None:
    dataset = load_dataset()
    demo = await seed_demo_account(api_url, dataset)

    report = await evaluate_retrieval(demo, dataset)

    assert report.modes_seen == ("keyword",)
    assert report.combined is None  # no embedding service: not measured, never guessed
    assert report.keyword is not None
    assert report.keyword.queries == len(dataset.queries)
    keyword_kind = report.keyword.by_kind["keyword"]
    semantic_kind = report.keyword.by_kind["semantic"]
    assert keyword_kind.recall_at_5 == 1.0
    # Queries with no shared vocabulary cannot be found by keywords alone: the gap that
    # meaning-based search exists to close.
    assert semantic_kind.recall_at_5 < keyword_kind.recall_at_5
    assert 0.0 <= report.keyword.mrr <= 1.0


async def test_every_returned_passage_is_an_exact_excerpt_of_its_source(api_url: str) -> None:
    dataset = load_dataset()
    demo = await seed_demo_account(api_url, dataset)

    report = await evaluate_retrieval(demo, dataset)

    assert report.groundedness.checked > 0
    assert report.groundedness.mismatches == []
    assert report.groundedness.exact is True  # SC-004
