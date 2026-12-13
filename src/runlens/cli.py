"""runlens CLI: validate / compare / hygiene / bench-storage / build-bundle."""

import argparse
import json
import sys
from pathlib import Path

from .bundle import build_bundle
from .compare import compare_runs
from .hygiene import audit_hygiene
from .schema import SchemaError, load_raw_jsonl, load_runs, load_tasks
from .storage import bench_storage


def _emit(text, out=None):
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    print(text)


def _render_compare(receipt, fmt):
    if fmt == "text":
        sa, sb, d = receipt["summary_a"], receipt["summary_b"], receipt["deltas"]
        reasons = receipt.get("verdict_reasons") or []
        integrity = receipt.get("task_integrity") or {}
        lines = [
            f"verdict: {receipt['verdict']}",
            f"reasons: {', '.join(reasons) if reasons else 'none'}",
            (
                f"A passed={sa['passed']}/{sa['tasks_total']} pass_rate={sa['pass_rate']} "
                f"success_rate={sa['success_rate']} coverage={sa['coverage']} "
                f"blocked={sa['blocked']} p95_ms={sa['p95_ms']} makespan_ms={sa['makespan_ms']}"
            ),
            (
                f"B passed={sb['passed']}/{sb['tasks_total']} pass_rate={sb['pass_rate']} "
                f"success_rate={sb['success_rate']} coverage={sb['coverage']} "
                f"blocked={sb['blocked']} p95_ms={sb['p95_ms']} makespan_ms={sb['makespan_ms']}"
            ),
            f"deltas: {json.dumps(d, sort_keys=True)}",
            f"regressions: {sum(1 for t in receipt['task_diffs'] if t['transition'] == 'regressed')}",
            f"task_integrity: {json.dumps(integrity, sort_keys=True)}",
        ]
        return "\n".join(lines)
    if fmt == "md":
        sa, sb = receipt["summary_a"], receipt["summary_b"]
        reasons = ", ".join(receipt.get("verdict_reasons") or []) or "none"
        rows = [
            (
                f"- A passed {sa['passed']}/{sa['tasks_total']} pass_rate {sa['pass_rate']} "
                f"success_rate {sa['success_rate']} coverage {sa['coverage']}"
            ),
            (
                f"- B passed {sb['passed']}/{sb['tasks_total']} pass_rate {sb['pass_rate']} "
                f"success_rate {sb['success_rate']} coverage {sb['coverage']}"
            ),
            "",
            "| task | domain | A -> B | transition | latency A (ms) | latency B (ms) | ratio |",
            "|---|---|---|---|---|---|---|",
        ]
        for t in receipt["task_diffs"]:
            rows.append(f"| {t['task_id']} | {t['domain']} | {t['status_a']} -> {t['status_b']} "
                        f"| {t['transition']} | {t['duration_a_ms']} | {t['duration_b_ms']} "
                        f"| {t['latency_ratio']} |")
        return (f"# runlens compare - verdict: {receipt['verdict']}\n\n"
                f"Reasons: {reasons}\n\n" + "\n".join(rows))
    return json.dumps(receipt, sort_keys=True, indent=2)


def _render_hygiene(receipt, fmt):
    if fmt == "text":
        c = receipt["counts"]
        return (f"verdict: {receipt['verdict']}\nblockers: {c['blockers']} "
                f"warnings: {c['warnings']} issues_total: {c['issues_total']}\n"
                + json.dumps(receipt["checks"], sort_keys=True, indent=2))
    return json.dumps(receipt, sort_keys=True, indent=2)


def _detect_kind(path):
    rows = load_raw_jsonl(path)
    if not rows:
        raise SchemaError(f"{path}: no records")
    schema = str(rows[0].get("schema", ""))
    if "task" in schema:
        return "task", len(rows)
    if "run" in schema:
        return "run", len(rows)
    if "prompt" in rows[0]:
        return "task", len(rows)
    return "run", len(rows)


def _cmd_validate(args):
    kind, _count = args.kind, None
    if kind is None:
        kind, _count = _detect_kind(args.file)
    records = load_tasks(args.file) if kind == "task" else load_runs(args.file)
    print(json.dumps({"file": str(args.file), "kind": kind,
                      "records": len(records), "valid": True}, sort_keys=True))
    return 0


def _cmd_compare(args):
    a, b = load_runs(args.a), load_runs(args.b)
    tasks = load_tasks(args.tasks) if args.tasks else None
    receipt = compare_runs(a, b, max_latency_regression_pct=args.max_latency_regression_pct,
                           min_samples=args.min_samples, tasks=tasks)
    _emit(_render_compare(receipt, args.format), args.out)
    return 1 if receipt["verdict"] == "fail" else 0


def _cmd_hygiene(args):
    evals = load_raw_jsonl(args.eval)
    trains = load_raw_jsonl(args.train) if args.train else None
    runs = [load_raw_jsonl(p) for p in (args.runs or [])]
    receipt = audit_hygiene(evals, trains, runs=runs,
                            near_dup_threshold=args.near_dup_threshold,
                            leak_threshold=args.leak_threshold)
    _emit(_render_hygiene(receipt, args.format), args.out)
    return 1 if receipt["counts"]["blockers"] > 0 else 0


def _cmd_bench_storage(args):
    receipt = bench_storage(rows=args.rows, repeats=args.repeats)
    _emit(json.dumps(receipt, sort_keys=True, indent=2), args.out)
    return 1 if receipt["duckdb_available"] and not receipt["equivalence_verified"] else 0


def _cmd_build_bundle(args):
    bundle = build_bundle(args.fixtures, args.out, bench_rows=args.bench_rows, repeats=args.repeats)
    print(json.dumps({"schema": bundle["schema"], "out": str(args.out),
                      "tasks": len(bundle["tasks"]),
                      "comparisons": sorted(bundle["comparisons"])}, sort_keys=True))
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="runlens", description="Agent run & eval workbench")
    sub = p.add_subparsers(dest="command", required=True)

    pv = sub.add_parser("validate", help="validate a task/run JSONL file")
    pv.add_argument("file")
    pv.add_argument("--kind", choices=["task", "run"], default=None)
    pv.set_defaults(func=_cmd_validate)

    pc = sub.add_parser("compare", help="compare two run JSONL files")
    pc.add_argument("--a", required=True)
    pc.add_argument("--b", required=True)
    pc.add_argument("--max-latency-regression-pct", type=float, default=10.0)
    pc.add_argument("--min-samples", type=int, default=5)
    pc.add_argument("--tasks", default=None)
    pc.add_argument("--format", choices=["json", "text", "md"], default="json")
    pc.add_argument("--out", default=None)
    pc.set_defaults(func=_cmd_compare)

    ph = sub.add_parser("hygiene", help="audit eval dataset hygiene")
    ph.add_argument("--eval", required=True)
    ph.add_argument("--train", default=None)
    ph.add_argument("--runs", nargs="*", default=None)
    ph.add_argument("--near-dup-threshold", type=float, default=0.75)
    ph.add_argument("--leak-threshold", type=float, default=0.70)
    ph.add_argument("--format", choices=["json", "text"], default="json")
    ph.add_argument("--out", default=None)
    ph.set_defaults(func=_cmd_hygiene)

    pb = sub.add_parser("bench-storage", help="benchmark JSONL vs Parquet/DuckDB")
    pb.add_argument("--rows", type=int, default=50000)
    pb.add_argument("--repeats", type=int, default=5)
    pb.add_argument("--out", default=None)
    pb.set_defaults(func=_cmd_bench_storage)

    pbb = sub.add_parser("build-bundle", help="compile fixtures into bundle.json")
    pbb.add_argument("--fixtures", required=True)
    pbb.add_argument("--out", required=True)
    pbb.add_argument("--bench-rows", type=int, default=25000)
    pbb.add_argument("--repeats", type=int, default=5)
    pbb.set_defaults(func=_cmd_build_bundle)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except SchemaError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
