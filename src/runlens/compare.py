"""Run-to-run comparison: nearest-rank percentiles, summaries, task diffs."""

import math
from collections import Counter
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

    Three denominators are exposed so a narrow pass rate cannot hide lost
    work:

    - pass_rate = passed / determinate (None when determinate < min_samples).
      This is the latency/quality rate over tasks that actually reached a
      terminal outcome, retained for compatibility.
    - success_rate = passed / tasks_total. Full-task success, so blocked or
      otherwise incomplete tasks count against the run.
    - coverage = determinate / tasks_total. The share of tasks with enough
      evidence to judge; coverage loss alone is a gate failure.
    """
    records = list(records)
    statuses = [_get(r, "status") for r in records]
    passed = sum(1 for s in statuses if s == "pass")
    failed = sum(1 for s in statuses if s == "fail")
    blocked = sum(1 for s in statuses if s == "blocked")
    errored = sum(1 for s in statuses if s == "error")
    timed_out = sum(1 for s in statuses if s == "timeout")
    determinate = sum(1 for s in statuses if s in ("pass", "fail", "error", "timeout"))
    tasks_total = len(records)
    durations = [_get(r, "duration_ms") for r in records]
    starts = [_get(r, "start_ms") for r in records if _get(r, "start_ms") is not None]
    ends = [_get(r, "end_ms") for r in records if _get(r, "end_ms") is not None]
    makespan = (max(ends) - min(starts)) if starts and ends else None

    def total(field):
        return sum(v for v in (_get(r, field) for r in records) if v is not None)

    def extra_metric(record, key):
        val = _get(record, key)
        if val is not None:
            return val
        for bag_name in ("config", "extra"):
            bag = _get(record, bag_name)
            if isinstance(bag, dict) and bag.get(key) is not None:
                return bag.get(key)
        return None

    rss = [_get(r, "peak_rss_mb") for r in records if _get(r, "peak_rss_mb") is not None]
    remote_turns = [extra_metric(r, "remote_turns") for r in records]
    pre_edit_turns = [extra_metric(r, "pre_edit_turns") for r in records]
    tool_calls = [extra_metric(r, "tool_calls") for r in records]
    return {
        "tasks_total": tasks_total,
        "unique_tasks": len({_get(r, "task_id") for r in records}),
        "determinate_tasks": determinate,
        "passed": passed,
        "failed": failed,
        "blocked": blocked,
        "errored": errored,
        "timed_out": timed_out,
        "pass_rate": (passed / determinate) if determinate and determinate >= min_samples else None,
        "success_rate": (passed / tasks_total) if tasks_total else None,
        "coverage": (determinate / tasks_total) if tasks_total else None,
        "planned_tasks_total": None,
        "p50_ms": percentile(durations, 0.50),
        "p95_ms": percentile(durations, 0.95),
        "p50_remote_turns": percentile(remote_turns, 0.50),
        "p50_pre_edit_turns": percentile(pre_edit_turns, 0.50),
        "p50_tool_calls": percentile(tool_calls, 0.50),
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


def _duplicate_ids(records):
    counts = Counter(_get(r, "task_id") for r in records)
    return sorted(str(tid) for tid, n in counts.items() if tid is not None and n > 1)


def compare_runs(a, b, max_latency_regression_pct=10.0, min_samples=5, tasks=None):
    """Compare run A (baseline) to run B (candidate) -> compare receipt dict.

    Verdict is a gate, not a summary: it fails on any count-based regression
    or evidence gap, not only an aggregate pass-rate drop. The pass rate is
    computed over determinate tasks (pass/fail/error/timeout), so a run that
    blocks work can look better on pass_rate; success_rate (passed/total)
    and coverage (determinate/total) expose that loss, and either a coverage
    drop, a missing/duplicate/unmatched task set, or too little evidence
    forces ``verdict = "fail"`` with the cause in ``verdict_reasons``.
    """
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
    a_ids = {tid for tid in by_a if tid is not None}
    b_ids = {tid for tid in by_b if tid is not None}
    missing_ids = sorted(a_ids ^ b_ids, key=str)
    duplicate_a = _duplicate_ids(a_list)
    duplicate_b = _duplicate_ids(b_list)
    unmatched_ids = sorted((a_ids | b_ids) - set(tmap), key=str) if tasks is not None else []
    # Planned tasks absent from *both* runs are not "missing" (that is the
    # observed-set difference above): they were never recorded, so they
    # shrink planned coverage/success denominators explicitly below.
    planned_ids = {tid for tid in tmap if tid is not None} if tasks is not None else set()
    planned_absent = sorted(planned_ids - a_ids - b_ids, key=str)
    if planned_ids:
        planned_total = len(planned_ids)
        for summary, records in ((sa, a_list), (sb, b_list)):
            planned_determinate = len(
                {
                    _get(r, "task_id")
                    for r in records
                    if _get(r, "task_id") in planned_ids
                    and _get(r, "status") in ("pass", "fail", "error", "timeout")
                }
            )
            planned_passed = len(
                {
                    _get(r, "task_id")
                    for r in records
                    if _get(r, "task_id") in planned_ids and _get(r, "status") == "pass"
                }
            )
            summary["planned_tasks_total"] = planned_total
            summary["coverage"] = planned_determinate / planned_total
            summary["success_rate"] = planned_passed / planned_total
    regressed = [d for d in diffs if d["transition"] == "regressed"]

    cost_a, cost_b = sa["total_cost_usd"], sb["total_cost_usd"]
    rt_a, rt_b = sa["p50_remote_turns"], sb["p50_remote_turns"]
    pe_a, pe_b = sa["p50_pre_edit_turns"], sb["p50_pre_edit_turns"]
    deltas = {
        "pass_rate_delta": (sb["pass_rate"] - sa["pass_rate"])
        if sa["pass_rate"] is not None and sb["pass_rate"] is not None else None,
        "success_rate_delta": (sb["success_rate"] - sa["success_rate"])
        if sa["success_rate"] is not None and sb["success_rate"] is not None else None,
        "coverage_delta": (sb["coverage"] - sa["coverage"])
        if sa["coverage"] is not None and sb["coverage"] is not None else None,
        "p95_speedup_x": _ratio(sa["p95_ms"], sb["p95_ms"]),
        "p50_remote_turns_delta": (rt_b - rt_a) if rt_a is not None and rt_b is not None else None,
        "p50_pre_edit_turns_delta": (pe_b - pe_a) if pe_a is not None and pe_b is not None else None,
        "makespan_speedup_x": _ratio(sa["makespan_ms"], sb["makespan_ms"]),
        "disk_reduction_x": _ratio(sa["total_disk_mb"], sb["total_disk_mb"]),
        "cost_delta_pct": ((cost_b - cost_a) / cost_a * 100) if cost_a else None,
    }
    reasons = []
    if duplicate_a or duplicate_b:
        reasons.append("duplicate_tasks")
    if missing_ids:
        reasons.append("missing_tasks")
    if unmatched_ids:
        reasons.append("unmatched_tasks")
    if planned_absent:
        reasons.append("planned_absent_tasks")
    if sa["pass_rate"] is None or sb["pass_rate"] is None:
        reasons.append("insufficient_evidence")
    if regressed:
        reasons.append("regressions")
    if (sa["coverage"] is not None and sb["coverage"] is not None
            and sb["coverage"] < sa["coverage"]):
        reasons.append("coverage_drop")
    if (sa["success_rate"] is not None and sb["success_rate"] is not None
            and sb["success_rate"] < sa["success_rate"]):
        reasons.append("success_rate_drop")
    if (sa["pass_rate"] is not None and sb["pass_rate"] is not None
            and sb["pass_rate"] < sa["pass_rate"]):
        reasons.append("pass_rate_drop")
    if (sa["p95_ms"] is not None and sb["p95_ms"] is not None
            and sb["p95_ms"] > sa["p95_ms"] * (1 + max_latency_regression_pct / 100)):
        reasons.append("p95_regression")
    return {
        "schema": "runlens.compare/v1",
        "summary_a": sa,
        "summary_b": sb,
        "deltas": deltas,
        "task_diffs": diffs,
        "task_integrity": {
            "missing": missing_ids,
            "duplicate_a": duplicate_a,
            "duplicate_b": duplicate_b,
            "unmatched": unmatched_ids,
            "planned_absent": planned_absent,
            "planned_absent_tasks": planned_absent,
            "planned_total": len(planned_ids),
            "planned": sorted(planned_ids, key=str),
        },
        "verdict_reasons": reasons,
        "verdict": "fail" if reasons else "pass",
    }


def record_to_dict(record):
    return record if isinstance(record, dict) else asdict(record)
