"""Shared helpers, fixture paths, and synthetic record factories for runlens tests."""

from __future__ import annotations

import dataclasses
import inspect
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
TASKS_FILE = FIXTURES / "dataset_tasks.jsonl"
TRAIN_FILE = FIXTURES / "dataset_train_ref.jsonl"
BASELINE_FILE = FIXTURES / "run_baseline.jsonl"
OPTIMIZED_FILE = FIXTURES / "run_optimized.jsonl"
CONTEXT_FILE = FIXTURES / "run_context_budget.jsonl"


def read_jsonl_raw(path: Path) -> list[dict]:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )
    return path


def make_task_dict(
    task_id: str = "T-900",
    prompt: str = (
        "Investigate the socket accept loop under burst load and add a "
        "bounded retry with exponential backoff and structured logging"
    ),
    **overrides,
) -> dict:
    row = {
        "schema": "runlens.task/v1",
        "task_id": task_id,
        "split": "eval",
        "domain": "systems",
        "title": f"Synthetic task {task_id}",
        "prompt": prompt,
        "expected_checks": ["pytest -q"],
        "license": "MIT",
        "source_origin": "internal-sanitized",
        "difficulty": "medium",
    }
    row.update(overrides)
    return row


def make_span(**overrides) -> dict:
    span = {
        "span_id": "sp-01",
        "kind": "model_call",
        "label": "Synthetic model call",
        "start_ms": 100,
        "end_ms": 900,
        "status": "ok",
        "tool": "synthetic",
        "exit_code": 0,
        "disk_delta_mb": 0.1,
        "summary": "Synthetic span",
    }
    span.update(overrides)
    return span


def make_run_dict(
    task_id: str = "T-900",
    status: str = "pass",
    seed: int = 42,
    **overrides,
) -> dict:
    row = {
        "schema": "runlens.run_record/v1",
        "run_id": "run-synthetic",
        "run_label": "Synthetic Run",
        "config": {
            "worktree_mode": "apfs-cow",
            "scheduler": "ram-paced",
            "telemetry_backend": "parquet-duckdb",
            "qa_gate": "independent-reviewer",
            "context_budget_tokens": 6000,
            "model_route": "coding-agent-default",
        },
        "task_id": task_id,
        "seed": seed,
        "worker_id": "wt-01",
        "status": status,
        "gate_verdict": "approved" if status == "pass" else "none",
        "retries": 0,
        "start_ms": 0,
        "end_ms": 2000,
        "duration_ms": 2000,
        "tokens_in": 1000,
        "tokens_out": 200,
        "estimated_cost_usd": 0.001,
        "workspace_disk_mb": 1.0,
        "peak_rss_mb": 100.0,
        "tool_calls": 1,
        "failure_reason": None if status == "pass" else "synthetic failure",
        "spans": [make_span()],
    }
    row.update(overrides)
    return row


def receipt_dict(value):
    """Normalize a receipt returned as dict / dataclass / exporter to a dict."""
    if isinstance(value, dict):
        return value
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    for method in ("to_dict", "as_dict", "model_dump"):
        fn = getattr(value, method, None)
        if callable(fn):
            return fn()
    return {"_receipt": value}


def flatten_dicts(value):
    """Yield every dict nested anywhere inside value (including lists)."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from flatten_dicts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from flatten_dicts(item)


def flatten_text(value) -> str:
    return json.dumps(value, default=str, sort_keys=True)


def get_first_key(mapping: dict, names, default=None):
    for name in names:
        if name in mapping and mapping[name] is not None:
            return mapping[name]
    return default


def _params(fn) -> dict:
    try:
        return dict(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        return {}


def _fill_kwargs(fn, candidates: dict, filled: set) -> dict:
    """Map candidate values onto fn's parameter names where they exist."""
    params = _params(fn)
    kwargs = {}
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    for value, names in candidates.items():
        for name in names:
            if name in params:
                kwargs[name] = value
                filled.add(name)
                break
        else:
            if has_var_kw:
                kwargs[names[0]] = value
                filled.add(names[0])
    return kwargs


def call_percentile(values, q):
    from runlens.compare import percentile

    params = _params(percentile)
    names = [n for n in params if n not in ("values", "vals", "data", "xs")]
    if names:
        kwargs = {names[0]: q}
        return percentile(list(values), **kwargs)
    return percentile(list(values), q)


def call_shingles(text_value):
    from runlens.hygiene import normalize_text, shingles

    params = _params(shingles)
    first = next(iter(params), "text")
    if first in ("tokens", "words", "token_list"):
        return shingles(normalize_text(text_value).split())
    return shingles(text_value)


def call_summarize(records, min_samples=5):
    from runlens.compare import summarize

    params = _params(summarize)
    kwargs = {}
    for name in ("min_samples", "min_n", "minimum_samples"):
        if name in params:
            kwargs[name] = min_samples
            break
    return receipt_dict(summarize(list(records), **kwargs))


def call_compare(a_records, b_records, **kwargs):
    from runlens.compare import compare_runs

    params = _params(compare_runs)
    extra = {k: v for k, v in kwargs.items() if k in params}
    return receipt_dict(compare_runs(list(a_records), list(b_records), **extra))


def _as_plain(records):
    plain = []
    for record in records:
        if isinstance(record, dict):
            plain.append(record)
        elif dataclasses.is_dataclass(record):
            plain.append(dataclasses.asdict(record))
        else:
            plain.append(record)
    return plain


def call_audit(eval_tasks, train_tasks=None, runs=None, **kwargs):
    from runlens.hygiene import audit_hygiene

    params = _params(audit_hygiene)
    pairs = []
    if train_tasks is not None:
        pairs.append(
            (
                list(train_tasks),
                ("train_tasks", "train", "train_ref", "train_records", "reference_tasks"),
            )
        )
    if runs is not None:
        pairs.append((list(runs), ("runs", "run_records", "run_files", "records")))
    pairs.extend((v, (k,)) for k, v in kwargs.items())
    extra = {}
    filled = set()
    for value, names in pairs:
        for name in names:
            if name in params:
                extra[name] = value
                filled.add(name)
                break
    plain_eval = _as_plain(list(eval_tasks))
    # Extra values are record lists; normalize those too.
    for key, val in list(extra.items()):
        if isinstance(val, list):
            extra[key] = _as_plain(val)
    try:
        return receipt_dict(audit_hygiene(plain_eval, **extra))
    except (TypeError, AttributeError, KeyError):
        if plain_eval == list(eval_tasks):
            raise
        return receipt_dict(audit_hygiene(list(eval_tasks), **extra))


def call_bench_storage(tmp_path, rows=2000, repeats=2, duckdb_cli=None):
    from runlens.storage import bench_storage

    filled = set()
    candidates = {
        rows: ("rows", "row_count", "n_rows", "num_rows", "n"),
        repeats: ("repeats", "repeat_count", "n_repeats", "iterations"),
        Path(tmp_path): (
            "workdir",
            "work_dir",
            "tmp_path",
            "tmpdir",
            "tmp_dir",
            "temp_dir",
            "output_dir",
            "out_dir",
            "directory",
            "dir_path",
            "base_dir",
            "root",
        ),
    }
    if duckdb_cli is not None:
        candidates[duckdb_cli] = ("duckdb_cli", "duckdb_path", "duckdb_executable", "duckdb")
    kwargs = _fill_kwargs(bench_storage, candidates, filled)
    return receipt_dict(bench_storage(**kwargs)), kwargs


def call_build_bundle(fixtures_dir, out_path, bench_rows=None):
    from runlens.bundle import build_bundle

    filled = set()
    candidates = {
        Path(fixtures_dir): (
            "fixtures_dir",
            "fixtures",
            "fixture_dir",
            "fixtures_path",
            "input_dir",
            "source_dir",
            "source",
        ),
        Path(out_path): ("out_path", "out", "output_path", "output", "dest", "destination", "target"),
    }
    if bench_rows is not None:
        candidates[bench_rows] = ("bench_rows", "bench_row_count", "rows", "storage_rows")
    kwargs = _fill_kwargs(build_bundle, candidates, filled)
    # Positional fallback covers two-positional-arg signatures.
    if len(kwargs) < 2:
        return build_bundle(Path(fixtures_dir), Path(out_path))
    return build_bundle(**kwargs)


def get_check(receipt: dict, check_name: str):
    """Locate one hygiene check section by spec name, tolerantly."""
    checks = receipt.get("checks") if isinstance(receipt, dict) else None
    if isinstance(checks, dict) and check_name in checks:
        return checks[check_name]
    if isinstance(receipt, dict) and check_name in receipt:
        return receipt[check_name]
    if isinstance(checks, (list, tuple)):
        for item in checks:
            if isinstance(item, dict) and (
                item.get("check") == check_name or item.get("name") == check_name
            ):
                return item
    return None


def check_mentions(receipt: dict, check_name: str, *needles: str) -> bool:
    section = get_check(receipt, check_name)
    text = flatten_text(section) if section is not None else flatten_text(receipt)
    return all(needle in text for needle in needles)


@pytest.fixture
def tasks_path():
    return TASKS_FILE


@pytest.fixture
def train_path():
    return TRAIN_FILE


@pytest.fixture
def baseline_path():
    return BASELINE_FILE


@pytest.fixture
def optimized_path():
    return OPTIMIZED_FILE


@pytest.fixture
def context_path():
    return CONTEXT_FILE
