"""Run comparison tests: percentiles, summaries, verdicts (spec 3.3, 4.2)."""

from __future__ import annotations

import pytest
from conftest import (
    BASELINE_FILE,
    CONTEXT_FILE,
    OPTIMIZED_FILE,
    call_compare,
    call_percentile,
    call_summarize,
    make_run_dict,
    make_task_dict,
)

from runlens.schema import load_runs


def _records(statuses, duration_ms=1000):
    return [
        make_run_dict(task_id=f"T-{i:03d}", status=status, duration_ms=duration_ms,
                      start_ms=0, end_ms=duration_ms)
        for i, status in enumerate(statuses, 1)
    ]


@pytest.fixture(scope="module")
def baseline_records():
    return load_runs(BASELINE_FILE)


@pytest.fixture(scope="module")
def optimized_records():
    return load_runs(OPTIMIZED_FILE)


@pytest.fixture(scope="module")
def context_records():
    return load_runs(CONTEXT_FILE)


@pytest.fixture(scope="module")
def baseline_to_optimized(baseline_records, optimized_records):
    return call_compare(baseline_records, optimized_records)


@pytest.fixture(scope="module")
def optimized_to_context(optimized_records, context_records):
    return call_compare(optimized_records, context_records)


def test_percentile_nearest_rank_known_values():
    values = [10, 20, 30, 40]
    assert call_percentile(values, 0.50) == 20
    assert call_percentile(values, 0.95) == 40


def test_percentile_empty_returns_none():
    assert call_percentile([], 0.50) is None
    assert call_percentile([], 0.95) is None


def test_percentile_single_and_unsorted_input():
    assert call_percentile([7], 0.95) == 7
    assert call_percentile([40, 10, 30, 20], 0.50) == 20


def test_percentile_p50_of_five_is_third_value():
    assert call_percentile([5, 1, 4, 2, 3], 0.50) == 3


def test_summarize_baseline_counts(baseline_records):
    summary = call_summarize(baseline_records)
    assert summary["tasks_total"] == 20
    assert summary["passed"] == 14
    # pass_rate is over determinate (pass+fail) tasks per spec 3.3; error/
    # timeout records are not determinate, so recompute from the summary.
    assert summary["determinate_tasks"] >= 5
    assert summary["pass_rate"] == pytest.approx(
        summary["passed"] / summary["determinate_tasks"]
    )
    assert summary["success_rate"] == pytest.approx(
        summary["passed"] / summary["tasks_total"]
    )
    assert summary["coverage"] == 1.0
    assert summary["blocked"] == 0


def test_summarize_pass_rate_null_below_min_samples(optimized_records):
    few = [r for r in optimized_records if r.status == "pass"][:3]
    assert len(few) == 3
    summary = call_summarize(few, min_samples=5)
    assert summary["determinate_tasks"] == 3
    assert summary["pass_rate"] is None


def test_summarize_makespan_matches_span_bounds(baseline_records):
    summary = call_summarize(baseline_records)
    expected = max(r.end_ms for r in baseline_records) - min(
        r.start_ms for r in baseline_records
    )
    assert summary["makespan_ms"] == expected
    assert summary["total_disk_mb"] > 0
    assert summary["total_tokens"] > 0


def test_compare_baseline_to_optimized_verdict_pass(baseline_to_optimized):
    assert baseline_to_optimized["verdict"] == "pass"
    summary_a = baseline_to_optimized["summary_a"]
    summary_b = baseline_to_optimized["summary_b"]
    assert summary_a["passed"] == 14
    assert summary_b["passed"] == 18
    assert summary_b["pass_rate"] == pytest.approx(
        summary_b["passed"] / summary_b["determinate_tasks"]
    )
    assert summary_b["pass_rate"] > summary_a["pass_rate"]
    assert summary_b["qa_catches"] == 3


def test_compare_baseline_to_optimized_no_regressions(baseline_to_optimized):
    diffs = baseline_to_optimized["task_diffs"]
    assert len(diffs) == 20
    assert [d for d in diffs if d["transition"] == "regressed"] == []


def test_compare_optimized_to_context_verdict_fail(optimized_to_context):
    assert optimized_to_context["verdict"] == "fail"


def test_compare_optimized_to_context_regressions_sorted_first(optimized_to_context):
    diffs = optimized_to_context["task_diffs"]
    regressed = [d["task_id"] for d in diffs if d["transition"] == "regressed"]
    assert set(regressed) == {"T-015", "T-012"}
    assert regressed == [d["task_id"] for d in diffs[: len(regressed)]]
    assert diffs[0]["transition"] == "regressed"


def test_compare_deltas_sanity(baseline_to_optimized):
    deltas = baseline_to_optimized["deltas"]
    assert deltas["pass_rate_delta"] == pytest.approx(
        baseline_to_optimized["summary_b"]["pass_rate"]
        - baseline_to_optimized["summary_a"]["pass_rate"],
        abs=1e-9,
    )
    assert deltas["pass_rate_delta"] > 0
    assert deltas["disk_reduction_x"] > 4
    assert deltas["p95_speedup_x"] > 0
    assert deltas["makespan_speedup_x"] > 0


def test_optimized_disk_less_than_quarter_of_baseline(baseline_to_optimized):
    summary_a = baseline_to_optimized["summary_a"]
    summary_b = baseline_to_optimized["summary_b"]
    assert summary_b["total_disk_mb"] < summary_a["total_disk_mb"] / 4


def test_compare_receipt_contains_all_tasks(optimized_to_context):
    ids = {d["task_id"] for d in optimized_to_context["task_diffs"]}
    assert ids == {f"T-{i:03d}" for i in range(1, 21)}


def test_same_run_compare_has_no_regressions(optimized_records):
    receipt = call_compare(optimized_records, optimized_records)
    assert receipt["verdict"] == "pass"
    assert [d for d in receipt["task_diffs"] if d["transition"] == "regressed"] == []
    assert receipt["deltas"]["pass_rate_delta"] == pytest.approx(0.0)


def test_blocked_tasks_cannot_hide_behind_determinate_pass_rate():
    # Observed false pass: A 8 pass / 2 fail, B 5 pass / 5 blocked on the
    # same 10 ids with equal durations. pass_rate rises .8 -> 1.0 only
    # because the blocked work left the denominator.
    a = _records(["pass"] * 8 + ["fail"] * 2)
    b = _records(["pass"] * 5 + ["blocked"] * 5)
    receipt = call_compare(a, b)
    sa, sb = receipt["summary_a"], receipt["summary_b"]

    assert sa["pass_rate"] == pytest.approx(0.8)
    assert sb["pass_rate"] == pytest.approx(1.0)
    assert sa["success_rate"] == pytest.approx(0.8)
    assert sb["success_rate"] == pytest.approx(0.5)
    assert sa["coverage"] == pytest.approx(1.0)
    assert sb["coverage"] == pytest.approx(0.5)

    assert receipt["verdict"] == "fail"
    assert "coverage_drop" in receipt["verdict_reasons"]
    assert "success_rate_drop" in receipt["verdict_reasons"]
    assert "regressions" in receipt["verdict_reasons"]
    regressed = [d["task_id"] for d in receipt["task_diffs"]
                 if d["transition"] == "regressed"]
    assert regressed == ["T-006", "T-007", "T-008"]


def test_coverage_loss_fails_even_when_pass_rate_is_equal():
    a = _records(["pass"] * 8 + ["fail"] * 2)
    b = _records(["pass"] * 4 + ["fail"] + ["blocked"] * 5)
    receipt = call_compare(a, b)

    assert receipt["summary_b"]["pass_rate"] == pytest.approx(0.8)
    assert receipt["summary_b"]["coverage"] == pytest.approx(0.5)
    assert receipt["verdict"] == "fail"
    assert "coverage_drop" in receipt["verdict_reasons"]
    assert "pass_rate_drop" not in receipt["verdict_reasons"]


def test_insufficient_evidence_fails_instead_of_passing():
    a = _records(["pass"] * 5)
    b = _records(["pass"] * 3 + ["blocked"] * 7)
    receipt = call_compare(a, b)

    assert receipt["summary_b"]["determinate_tasks"] == 3
    assert receipt["summary_b"]["pass_rate"] is None
    assert receipt["verdict"] == "fail"
    assert "insufficient_evidence" in receipt["verdict_reasons"]


def test_missing_task_ids_fail_the_gate():
    a = _records(["pass"] * 5)
    b = _records(["pass"] * 4)
    receipt = call_compare(a, b, min_samples=3)

    assert receipt["verdict"] == "fail"
    assert "missing_tasks" in receipt["verdict_reasons"]
    assert receipt["task_integrity"]["missing"] == ["T-005"]


def test_duplicate_task_ids_fail_the_gate():
    a = _records(["pass"] * 5)
    b = _records(["pass"] * 5)
    b.append(make_run_dict(task_id="T-001", status="pass",
                           duration_ms=1000, start_ms=0, end_ms=1000))
    receipt = call_compare(a, b)

    assert receipt["summary_b"]["unique_tasks"] == 5
    assert receipt["verdict"] == "fail"
    assert receipt["verdict_reasons"] == ["duplicate_tasks"]
    assert receipt["task_integrity"]["duplicate_b"] == ["T-001"]


def test_unmatched_task_ids_fail_the_gate():
    a = _records(["pass"] * 5)
    b = _records(["pass"] * 5)
    tasks = [make_task_dict(task_id=f"T-{i:03d}") for i in range(1, 5)]
    receipt = call_compare(a, b, tasks=tasks)

    assert receipt["verdict"] == "fail"
    assert receipt["verdict_reasons"] == ["unmatched_tasks"]
    assert receipt["task_integrity"]["unmatched"] == ["T-005"]


def test_planned_tasks_absent_from_both_runs_reduce_coverage_and_fail():
    # Both runs record only the same 5 of 10 planned tasks, all passing:
    # observed-only coverage would report 100% and pass.
    a = _records(["pass"] * 5)
    b = _records(["pass"] * 5)
    tasks = [make_task_dict(task_id=f"T-{i:03d}") for i in range(1, 11)]
    receipt = call_compare(a, b, tasks=tasks)
    sa, sb = receipt["summary_a"], receipt["summary_b"]

    assert sa["planned_tasks_total"] == 10
    assert sb["planned_tasks_total"] == 10
    assert sa["coverage"] == pytest.approx(0.5)
    assert sb["coverage"] == pytest.approx(0.5)
    assert sa["success_rate"] == pytest.approx(0.5)
    assert sb["success_rate"] == pytest.approx(0.5)
    assert sa["pass_rate"] == pytest.approx(1.0)
    assert receipt["verdict"] == "fail"
    assert receipt["verdict_reasons"] == ["planned_absent_tasks"]
    # Distinct from "missing": the runs agree with each other, so the
    # observed-set difference is empty; the planned ids are reported apart.
    assert receipt["task_integrity"]["missing"] == []
    assert receipt["task_integrity"]["planned_absent"] == [
        f"T-{i:03d}" for i in range(6, 11)
    ]
    assert receipt["task_integrity"]["planned_total"] == 10


def test_planned_absent_control_full_manifest_passes():
    a = _records(["pass"] * 5)
    b = _records(["pass"] * 5)
    tasks = [make_task_dict(task_id=f"T-{i:03d}") for i in range(1, 6)]
    receipt = call_compare(a, b, tasks=tasks)

    assert receipt["summary_a"]["coverage"] == pytest.approx(1.0)
    assert receipt["task_integrity"]["planned_absent"] == []
    assert receipt["verdict"] == "pass"


def test_task_present_in_one_run_is_missing_not_planned_absent():
    a = _records(["pass"] * 5)
    b = _records(["pass"] * 10)
    tasks = [make_task_dict(task_id=f"T-{i:03d}") for i in range(1, 11)]
    receipt = call_compare(a, b, tasks=tasks)

    assert receipt["summary_a"]["coverage"] == pytest.approx(0.5)
    assert receipt["summary_b"]["coverage"] == pytest.approx(1.0)
    assert receipt["task_integrity"]["missing"] == [f"T-{i:03d}" for i in range(6, 11)]
    assert receipt["task_integrity"]["planned_absent"] == []
    assert receipt["verdict"] == "fail"
    assert "missing_tasks" in receipt["verdict_reasons"]
    assert "planned_absent_tasks" not in receipt["verdict_reasons"]


def test_regression_fails_even_when_success_and_coverage_hold():
    a = _records(["pass"] * 9 + ["fail"])
    b = _records(["pass"] * 9 + ["fail"])
    b[-1]["status"] = "pass"
    b[0]["status"] = "fail"
    receipt = call_compare(a, b)

    assert receipt["summary_a"]["success_rate"] == receipt["summary_b"]["success_rate"]
    assert receipt["summary_a"]["coverage"] == receipt["summary_b"]["coverage"]
    assert receipt["verdict"] == "fail"
    assert receipt["verdict_reasons"] == ["regressions"]
