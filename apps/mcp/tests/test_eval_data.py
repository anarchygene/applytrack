"""The evaluation's demo data (FR-025, T031): invented, well-formed, and a fair benchmark.

These checks keep the ground truth honest: a "keyword" query must expect exactly the applications
that contain its word, and a "semantic" query must share no vocabulary with what it expects, so only
meaning-based matching can find it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

DATA_DIR = Path(__file__).resolve().parents[1] / "eval" / "data"
STAGES = {
    "wishlist",
    "applied",
    "screening",
    "interviewing",
    "offer",
    "accepted",
    "rejected",
    "withdrawn",
}
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "your", "our", "you", "are", "was",
    "who", "what", "which", "their", "them", "have", "has", "can", "will", "all", "any", "out",
    "about", "over", "under", "between", "while", "when", "than", "then", "more", "most", "very",
}  # fmt: skip


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 3 and w not in STOPWORDS}


def stem(word: str) -> str:
    """A crude stemmer, good enough to tell whether two texts share vocabulary."""
    for suffix in ("ing", "ers", "ies", "ed", "es", "er", "s", "y"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def stems(text: str) -> set[str]:
    return {stem(w) for w in words(text)}


@pytest.fixture(scope="module")
def applications() -> list[dict[str, Any]]:
    data = json.loads((DATA_DIR / "applications.json").read_text(encoding="utf-8"))
    assert data["invented"] is True, "the file must say the data is invented (FR-025)"
    items: list[dict[str, Any]] = data["applications"]
    return items


@pytest.fixture(scope="module")
def queries() -> list[dict[str, Any]]:
    data = json.loads((DATA_DIR / "queries.json").read_text(encoding="utf-8"))
    items: list[dict[str, Any]] = data["queries"]
    return items


def text_of(application: dict[str, Any]) -> str:
    return f"{application.get('jobDescription', '')} {application.get('notes', '')}"


def test_about_forty_invented_applications_that_the_api_will_accept(
    applications: list[dict[str, Any]],
) -> None:
    assert 38 <= len(applications) <= 45
    keys = [a["key"] for a in applications]
    assert len(set(keys)) == len(keys)
    assert len({a["company"] for a in applications}) == len(applications)
    for a in applications:
        assert 1 <= len(a["company"]) <= 200
        assert 1 <= len(a["role"]) <= 200
        assert a["stage"] in STAGES
        assert 100 <= len(a["jobDescription"]) <= 20_000  # within the API limit
        assert len(a.get("notes", "")) <= 10_000
        assert "postingUrl" not in a, "demo data must not link to real postings"
        assert not re.search(r"https?://|www\.", text_of(a)), a["key"]


def test_some_descriptions_are_long_enough_to_span_several_passages(
    applications: list[dict[str, Any]],
) -> None:
    long_ones = [a for a in applications if len(a["jobDescription"]) > 300]
    assert len(long_ones) >= 8  # passages longer than 300 characters get split, so offsets matter


def test_job_descriptions_are_all_different(applications: list[dict[str, Any]]) -> None:
    texts = [a["jobDescription"] for a in applications]
    assert len(set(texts)) == len(texts)
    # Nothing is a near-copy of another: no two descriptions share most of their vocabulary.
    sets = [stems(t) for t in texts]
    for i, first in enumerate(sets):
        for j in range(i + 1, len(sets)):
            overlap = len(first & sets[j]) / min(len(first), len(sets[j]))
            assert overlap < 0.6, (applications[i]["key"], applications[j]["key"], overlap)


def test_at_least_25_queries_with_valid_expectations(
    applications: list[dict[str, Any]], queries: list[dict[str, Any]]
) -> None:
    assert len(queries) >= 25
    texts = [q["query"].strip().lower() for q in queries]
    assert len(set(texts)) == len(texts)
    known = {a["key"] for a in applications}
    for q in queries:
        assert 1 <= len(q["query"]) <= 200
        assert q["kind"] in {"keyword", "semantic"}
        assert q["expected"], q["query"]
        assert set(q["expected"]) <= known, q["query"]
        assert len(set(q["expected"])) == len(q["expected"]), q["query"]


def test_both_kinds_are_well_represented(queries: list[dict[str, Any]]) -> None:
    kinds = [q["kind"] for q in queries]
    assert kinds.count("keyword") >= 12
    assert kinds.count("semantic") >= 10


def test_keyword_queries_expect_exactly_the_applications_that_contain_the_words(
    applications: list[dict[str, Any]], queries: list[dict[str, Any]]
) -> None:
    for q in (q for q in queries if q["kind"] == "keyword"):
        wanted = stems(q["query"])
        containing = {a["key"] for a in applications if wanted <= stems(text_of(a))}
        assert set(q["expected"]) == containing, (q["query"], sorted(containing))


def test_semantic_queries_share_no_vocabulary_with_their_expected_applications(
    applications: list[dict[str, Any]], queries: list[dict[str, Any]]
) -> None:
    by_key = {a["key"]: a for a in applications}
    for q in (q for q in queries if q["kind"] == "semantic"):
        asked = stems(q["query"])
        for key in q["expected"]:
            shared = asked & stems(text_of(by_key[key]))
            assert not shared, (q["query"], key, sorted(shared))
