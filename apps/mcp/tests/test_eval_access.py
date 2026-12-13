"""T032c: the access-control matrix, every case listed with pass or fail (SC-002, SC-007)."""

from __future__ import annotations

from eval.access import CASE_NAMES, AccessCase, run_access_matrix, summarize_cases
from eval.dataset import load_dataset
from eval.seed import seed_demo_account
from eval.session import connect


def test_summary_counts_passes_failures_and_unmeasured_cases() -> None:
    cases = [
        AccessCase("a", "SC-002", True, "ok"),
        AccessCase("b", "SC-002", False, "leaked"),
        AccessCase("c", "SC-002", None, "needs clock control"),
    ]
    summary = summarize_cases(cases)
    assert (summary.passed, summary.failed, summary.not_measured) == (1, 1, 1)
    assert summary.all_measured_passed is False
    assert summarize_cases(cases[:1]).all_measured_passed is True
    assert summarize_cases([]).all_measured_passed is False  # nothing run is not a pass


async def test_the_matrix_covers_every_case_in_the_spec_and_all_measured_cases_pass(api_url: str) -> None:
    demo = await seed_demo_account(api_url, load_dataset())

    cases = await run_access_matrix(demo)

    assert [c.name for c in cases] == list(CASE_NAMES)
    by_name = {c.name: c for c in cases}
    for name in CASE_NAMES:
        if name != "expired token":
            assert by_name[name].passed is True, f"{name}: {by_name[name].detail}"
    # Expiry needs a clock the public API does not expose: stated, never faked as a pass.
    assert by_name["expired token"].passed is None
    assert "not measured" in by_name["expired token"].detail.lower()
    assert by_name["revoked token"].detail  # says how many calls were tried after revocation


async def test_the_matrix_leaves_the_demo_accounts_read_token_usable(api_url: str) -> None:
    demo = await seed_demo_account(api_url, load_dataset())
    await run_access_matrix(demo)
    async with connect(demo.api_url, demo.read_token) as client:
        assert not (await client.call_tool("get_stats", {})).is_error
