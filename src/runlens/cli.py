"""runlens CLI: validate / compare / hygiene / bench-storage / build-bundle."""

import argparse
import json
import sys
from pathlib import Path

from .bundle import build_bundle
from .compare import compare_runs
from .hygiene import audit_hygiene
from .ingest_local import ingest_local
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


def _render_ttco_md(report):
    lines = [
        f"# runlens TTCO Baseline ({report['window_days']}d)",
        "",
        f"Generated: `{report['generated_at']}` | Total records: `{report['totals']['records']}` | 24h rework flagged: `{report['totals']['rework_24h_flagged']}`",
        "",
        "## By Cohort (Real vs Eval vs Smoke)",
        "",
        "| cohort | sessions | clean_correct | fail/err | blocked | rework_24h | p50_dur_s | p50_turns | p50_pre_edit (n) | kv_cache_hit |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, b in report["by_cohort"].items():
        dur_s = f"{b['p50_duration_ms']/1000:.1f}" if b["p50_duration_ms"] is not None else "-"
        cc = f"{b['clean_correct_rate']*100:.1f}%" if b["clean_correct_rate"] is not None else "-"
        kv = f"{b['kv_cache_hit_rate']*100:.1f}%" if b["kv_cache_hit_rate"] is not None else "-"
        pe = f"{b['p50_pre_edit_turns']} ({b['pre_edit_sample_n']})" if b["p50_pre_edit_turns"] is not None else "-"
        pt = str(b["p50_remote_turns"]) if b["p50_remote_turns"] is not None else "-"
        lines.append(
            f"| {name} | {b['sessions']} | {cc} | {b['failed_or_errored']} | {b['blocked_or_abandoned']} "
            f"| {b['rework_24h']} | {dur_s} | {pt} | {pe} | {kv} |"
        )
    lines.extend([
        "",
        "## Real Work by Model (Top 12)",
        "",
        "| model | sessions | clean_correct | p50_dur_s | p50_turns | p50_pre_edit | kv_cache_hit | fresh_in_M |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for model, b in report["real_by_model"].items():
        dur_s = f"{b['p50_duration_ms']/1000:.1f}" if b["p50_duration_ms"] is not None else "-"
        cc = f"{b['clean_correct_rate']*100:.1f}%" if b["clean_correct_rate"] is not None else "-"
        kv = f"{b['kv_cache_hit_rate']*100:.1f}%" if b["kv_cache_hit_rate"] is not None else "-"
        pe = str(b["p50_pre_edit_turns"]) if b["p50_pre_edit_turns"] is not None else "-"
        pt = str(b["p50_remote_turns"]) if b["p50_remote_turns"] is not None else "-"
        fin = f"{b['tokens_in_fresh']/1_000_000:.2f}" if b["tokens_in_fresh"] else "0.00"
        lines.append(f"| `{model}` | {b['sessions']} | {cc} | {dur_s} | {pt} | {pe} | {kv} | {fin} |")
    return "\n".join(lines)


def _cmd_ingest_local(args):
    oc_db = Path(args.opencode_db) if args.opencode_db else None
    t3_db = Path(args.t3_db) if args.t3_db else None
    run_records, report, _raw = ingest_local(
        opencode_db=oc_db,
        t3_db=t3_db,
        days=args.days,
        include_subagents=args.include_subagents,
    )
    if args.out_runs:
        out_p = Path(args.out_runs)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(
            "\n".join(json.dumps(r.to_dict(), sort_keys=True) for r in run_records) + ("\n" if run_records else ""),
            encoding="utf-8",
        )
    text = _render_ttco_md(report) if args.format == "md" else json.dumps(report, sort_keys=True, indent=2)
    _emit(text, args.out)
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

    pil = sub.add_parser("ingest-local", help="read-only TTCO ingestion from local OpenCode and T3 DBs")
    pil.add_argument("--opencode-db", default=None)
    pil.add_argument("--t3-db", default=None)
    pil.add_argument("--days", type=int, default=14)
    pil.add_argument("--include-subagents", action="store_true")
    pil.add_argument("--out-runs", default=None, help="write runlens.run_record/v1 JSONL")
    pil.add_argument("--out", default=None, help="write TTCO report")
    pil.add_argument("--format", choices=["json", "md"], default="json")
    pil.set_defaults(func=_cmd_ingest_local)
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
