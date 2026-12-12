"""Bundle builder: fixtures -> deterministic bundle.json with CLI proof."""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from .compare import compare_runs
from .hygiene import audit_hygiene
from .schema import SchemaError, load_runs, load_tasks
from .storage import bench_storage

RUN_FILES = [
    ("baseline", "run_baseline.jsonl"),
    ("optimized", "run_optimized.jsonl"),
    ("context", "run_context_budget.jsonl"),
]


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _compare(records_a, records_b, tasks):
    """Compare two loaded runs and tag the receipt with the exact run IDs.

    The web UI uses these IDs to select the authoritative precomputed
    receipt instead of recomputing a different verdict in the browser.
    """
    receipt = compare_runs(records_a, records_b, tasks=tasks)
    receipt["run_a_id"] = records_a[0].run_id if records_a else ""
    receipt["run_b_id"] = records_b[0].run_id if records_b else ""
    return receipt


def build_bundle(fixtures_dir, out_path, bench_rows=25000, repeats=5):
    """Compile fixtures + comparisons + hygiene + storage into bundle dict.

    Writes deterministic JSON (sort_keys, indent=1) to out_path and
    returns the bundle dict. Hygiene runs in audit-capture mode: planted
    findings are embedded, never raised as a gate failure here.

    Determinism boundary: every section is byte-identical across runs
    except the measured storage query timings (``query_ms`` p50/p95),
    which are real local measurements and therefore vary by design.
    """
    fx = Path(fixtures_dir)
    files = {
        "dataset_tasks.jsonl": fx / "dataset_tasks.jsonl",
        "dataset_train_ref.jsonl": fx / "dataset_train_ref.jsonl",
        "run_baseline.jsonl": fx / "run_baseline.jsonl",
        "run_optimized.jsonl": fx / "run_optimized.jsonl",
        "run_context_budget.jsonl": fx / "run_context_budget.jsonl",
    }
    hashes = {name: _sha256(p) for name, p in files.items()}
    tasks = load_tasks(files["dataset_tasks.jsonl"])
    train_tasks = load_tasks(files["dataset_train_ref.jsonl"])
    task_ids = {t.task_id for t in tasks}
    runs, records_by_key = [], {}
    for key, fname in RUN_FILES:
        records = load_runs(files[fname])
        records_by_key[key] = records
        unknown = sorted({r.task_id for r in records} - task_ids)
        if unknown:
            raise SchemaError(f"{fname}: unknown task_id(s) not in dataset_tasks: {unknown}")
        first = records[0] if records else None
        runs.append({
            "run_id": first.run_id if first else "",
            "run_label": first.run_label if first else "",
            "config": dict(first.config) if first else {},
            "records": [asdict(r) for r in records],
        })
    comparisons = {
        "baseline__optimized": _compare(records_by_key["baseline"], records_by_key["optimized"], tasks),
        "optimized__context": _compare(records_by_key["optimized"], records_by_key["context"], tasks),
        "baseline__context": _compare(records_by_key["baseline"], records_by_key["context"], tasks),
    }
    hygiene = audit_hygiene(
        tasks, train_tasks,
        runs=[records_by_key["baseline"], records_by_key["optimized"], records_by_key["context"]])
    storage = bench_storage(rows=bench_rows, repeats=repeats)
    proof = {
        "compare_baseline_optimized": {
            "command": "runlens compare --a fixtures/run_baseline.jsonl --b fixtures/run_optimized.jsonl",
            "receipt": comparisons["baseline__optimized"],
        },
        "compare_optimized_context": {
            "command": "runlens compare --a fixtures/run_optimized.jsonl --b fixtures/run_context_budget.jsonl",
            "receipt": comparisons["optimized__context"],
        },
        "hygiene": {
            "command": ("runlens hygiene --eval fixtures/dataset_tasks.jsonl "
                        "--train fixtures/dataset_train_ref.jsonl "
                        "--runs fixtures/run_baseline.jsonl fixtures/run_optimized.jsonl "
                        "fixtures/run_context_budget.jsonl"),
            "receipt": hygiene,
        },
        "storage": {
            "command": f"runlens bench-storage --rows {bench_rows} --repeats {repeats}",
            "receipt": storage,
        },
    }
    bundle = {
        "schema": "runlens.bundle/v1",
        "generated_by": "runlens build-bundle",
        "fixtures_hashes": hashes,
        "tasks": [asdict(t) for t in tasks],
        "train_tasks": [asdict(t) for t in train_tasks],
        "runs": runs,
        "comparisons": comparisons,
        "hygiene": hygiene,
        "storage": storage,
        "proof": proof,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(bundle, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    return bundle
