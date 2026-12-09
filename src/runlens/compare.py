"""Run-to-run comparison: nearest-rank percentiles, summaries, task diffs."""

import math
from dataclasses import asdict

QA_CATCH_GATES = {"rejected_then_fixed", "rejected"}


def _get(record, field, default=None):
    if isinstance(record, dict):
        return record.get(field, default)
    return getattr(record, field, default)


def percentile(values, q):
    """Nearest-rank percentile: sorted[max(0, ceil(q*n)-1)]; empty -> None."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    idx = max(0, math.ceil(q * len(vals)) - 1)
    return vals[idx]


def summarize(records, min_samples=5):
    """Summarize run records (RunRecord or dict).

    p50/p95 use duration_ms over *all* records with a non-null duration
    (not only determinate pass/fail records), so tail latency includes
    slow timeouts/errors. A record is determinate when it reached a
    terminal outcome (pass/fail/error/timeout); blocked records are not.
    pass_rate = passed / determinate, None when determinate < min_samples.
    """
    records = list(records)
    passed = sum(1 for r in records if _get(r, "status") == "pass")
    failed = sum(1 for r in records if _get(r, "status") == "fail")
    determinate = sum(
        1 for r in records if _get(r, "status") in ("pass", "fail", "error", "timeout"))
    durations = [_get(r, "duration_ms") for r in records]
    starts = [_get(r, "start_ms") for r in records if _get(r, "start_ms") is not None]
    ends = [_get(r, "end_ms") for r in records if _get(r, "end_ms") is not None]
    makespan = (max(ends) - min(starts)) if starts and ends else None

    def total(field):
        return sum(v for v in (_get(r, field) for r in records) if v is not None)

    rss = [_get(r, "peak_rss_mb") for r in records if _get(r, "peak_rss_mb") is not None]
    return {
        "tasks_total": len(records),
        "determinate_tasks": determinate,
        "passed": passed,
        "failed": failed,
        "pass_rate": (passed / determinate) if determinate and determinate >= min_samples else None,
        "p50_ms": percentile(durations, 0.50),
        "p95_ms": percentile(durations, 0.95),
        "makespan_ms": makespan,
        "total_disk_mb": total("workspace_disk_mb"),
        "peak_rss_mb": max(rss) if rss else None,
        "total_tokens": total("tokens_in") + total("tokens_out"),
        "total_cost_usd": total("estimated_cost_usd"),
        "total_retries": total("retries"),
        "qa_catches": sum(1 for r in records if _get(r, "gate_verdict") in QA_CATCH_GATES),
    }


def _ratio(num, den):
    if num is None or den is None or den == 0:
        return None
    return num / den


def _task_map(tasks):
    """Accept None, a task list, or a {task_id: task/dict} mapping."""
    if not tasks:
        return {}
    if isinstance(tasks, dict):
        return tasks
    return {_get(t, "task_id"): t for t in tasks}


def _transition(status_a, status_b):
    if status_a == "pass" and status_b == "pass":
        return "both_pass"
    if status_a == "pass" and status_b is not None:
        return "regressed"
    if status_b == "pass" and status_a is not None:
        return "improved"
    return "both_fail"


def compare_runs(a, b, max_latency_regression_pct=10.0, min_samples=5, tasks=None):
    """Compare run A (baseline) to run B (candidate) -> compare receipt dict."""
    a_list, b_list = list(a), list(b)
    sa, sb = summarize(a_list, min_samples=min_samples), summarize(b_list, min_samples=min_samples)
    by_a = {_get(r, "task_id"): r for r in a_list}
    by_b = {_get(r, "task_id"): r for r in b_list}
    tmap = _task_map(tasks)
    diffs = []
    for tid in sorted(set(by_a) | set(by_b)):
        ra, rb = by_a.get(tid), by_b.get(tid)
        task = tmap.get(tid)
        da, db = _get(ra, "duration_ms"), _get(rb, "duration_ms")
        diffs.append({
            "task_id": tid,
            "domain": _get(task, "domain", "") if task is not None else "",
            "title": _get(task, "title", tid) if task is not None else tid,
            "status_a": _get(ra, "status"),
            "status_b": _get(rb, "status"),
            "transition": _transition(_get(ra, "status"), _get(rb, "status")),
            "duration_a_ms": da,
            "duration_b_ms": db,
            "latency_ratio": _ratio(db, da),
            "disk_a_mb": _get(ra, "workspace_disk_mb"),
            "disk_b_mb": _get(rb, "workspace_disk_mb"),
            "retries_a": _get(ra, "retries"),
            "retries_b": _get(rb, "retries"),
            "qa_caught_b": _get(rb, "gate_verdict") in QA_CATCH_GATES,
        })
    rank = {"regressed": 0, "improved": 1, "both_pass": 2, "both_fail": 2}

    def swing(d):
        return abs(d["latency_ratio"] - 1) if d["latency_ratio"] is not None else -1.0

    diffs.sort(key=lambda d: (rank.get(d["transition"], 2), -swing(d), d["task_id"]))
    cost_a, cost_b = sa["total_cost_usd"], sb["total_cost_usd"]
    deltas = {
        "pass_rate_delta": (sb["pass_rate"] - sa["pass_rate"])
        if sa["pass_rate"] is not None and sb["pass_rate"] is not None else None,
        "p95_speedup_x": _ratio(sa["p95_ms"], sb["p95_ms"]),
        "makespan_speedup_x": _ratio(sa["makespan_ms"], sb["makespan_ms"]),
        "disk_reduction_x": _ratio(sa["total_disk_mb"], sb["total_disk_mb"]),
        "cost_delta_pct": ((cost_b - cost_a) / cost_a * 100) if cost_a else None,
    }
    verdict = "pass"
    if sa["pass_rate"] is not None and sb["pass_rate"] is not None and sb["pass_rate"] < sa["pass_rate"]:
        verdict = "fail"
    if (sa["p95_ms"] is not None and sb["p95_ms"] is not None
            and sb["p95_ms"] > sa["p95_ms"] * (1 + max_latency_regression_pct / 100)):
        verdict = "fail"
    return {
        "schema": "runlens.compare/v1",
        "summary_a": sa,
        "summary_b": sb,
        "deltas": deltas,
        "task_diffs": diffs,
        "verdict": verdict,
    }


def record_to_dict(record):
    return record if isinstance(record, dict) else asdict(record)
