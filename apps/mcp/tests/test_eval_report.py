"""T032d: the report writer fills every section, names the embedding model or says "not measured"."""

from __future__ import annotations

from pathlib import Path

from eval.access import AccessCase
from eval.performance import FaultOutcome, ToolLatency
from eval.report import RunInfo, render_report
from eval.retrieval import Groundedness, KindMetrics, RetrievalMetrics, RetrievalReport


def info(**changes: object) -> RunInfo:
    base = {
        "started": "2026-12-13 21:00 UTC",
        "commit": "abc1234",
        "embedder": "none",
        "embedding_model": None,
        "applications": 40,
        "queries": 33,
        "smoke": False,
        "api_started_by_harness": True,
    }
    return RunInfo(**{**base, **changes})  # type: ignore[arg-type]


def latency(name: str = "get_stats", p95: float = 0.02, share: float = 1.0) -> ToolLatency:
    return ToolLatency(name, 100, 0, 0.01, p95, share, 1.0)


def metrics(recall: float = 0.5) -> RetrievalMetrics:
    kind = KindMetrics(10, recall, 0.4)
    return RetrievalMetrics(20, recall, 0.4, {"keyword": kind, "semantic": kind})


def retrieval(combined: RetrievalMetrics | None = None) -> RetrievalReport:
    return RetrievalReport(
        modes_seen=("keyword",),
        keyword=metrics(),
        combined=combined,
        groundedness=Groundedness(120, []),
    )


def fault(scenario: str = "stopped", clear: bool = True) -> FaultOutcome:
    return FaultOutcome(scenario, "get_stats", False, 0.01, "ApplyTrack is unreachable at x", clear)  # type: ignore[arg-type]


def access() -> list[AccessCase]:
    return [
        AccessCase("cross-user access", "SC-002", True, "ok"),
        AccessCase("expired token", "SC-002", None, "Not measured here: no clock"),
    ]


def test_every_section_is_present_and_the_header_says_which_run_produced_it() -> None:
    text = render_report(info(), [latency()], None, [fault()], retrieval(), access())
    for heading in (
        "## Run",
        "## Latency",
        "## Reliability under faults",
        "## Search quality",
        "## Groundedness",
        "## Access control",
        "## Limitations",
    ):
        assert heading in text
    assert "abc1234" in text
    assert "2026-12-13 21:00 UTC" in text
    assert "40 invented applications and 33 benchmark queries" in text


def test_combined_search_without_a_real_embedding_model_says_not_measured() -> None:
    text = render_report(info(), [latency()], None, [fault()], retrieval(None), access())
    assert "Combined search: **not measured**" in text
    assert "SC-005" in text


def test_combined_search_names_the_embedding_model() -> None:
    text = render_report(
        info(embedder="ollama", embedding_model="nomic-embed-text"),
        [latency()],
        [latency("search_job_posts")],
        [fault()],
        retrieval(metrics(0.9)),
        access(),
    )
    assert "nomic-embed-text" in text
    assert "Combined search: **not measured**" not in text


def test_pass_fail_and_unmeasured_are_listed_per_case() -> None:
    text = render_report(info(), [latency()], None, [fault(clear=False)], retrieval(), access())
    assert "| cross-user access | SC-002 | pass |" in text
    assert "| expired token | SC-002 | not measured |" in text
    assert "| get_stats | stopped | no | 0.01 | no | yes |" in text  # the unclear error is visible


def test_a_slow_tool_is_reported_as_missing_the_target_not_hidden() -> None:
    text = render_report(info(), [latency(p95=2.5, share=0.7)], None, [fault()], retrieval(), access())
    assert "fail" in text.lower()
    assert "70%" in text


def test_smoke_runs_say_they_do_not_prove_the_targets() -> None:
    text = render_report(info(smoke=True), [latency()], None, [fault()], retrieval(), access())
    assert "smoke run" in text.lower()
    assert "does not establish" in text.lower()


def test_report_can_be_written_to_a_file(tmp_path: Path) -> None:
    from eval.report import write_report

    path = tmp_path / "EVALUATION.md"
    write_report(path, "# x\n")
    assert path.read_text(encoding="utf-8") == "# x\n"
