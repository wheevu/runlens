"""Frozen task/run schemas, dataclasses, and strict JSONL validators."""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

TASK_SCHEMA = "runlens.task/v1"
RUN_SCHEMA = "runlens.run_record/v1"
SPLITS = {"train", "dev", "eval"}
DOMAINS = {"systems", "retrieval", "evaluation", "backend", "tooling"}
STATUSES = {"pass", "fail", "error", "timeout", "blocked"}
GATES = {"approved", "rejected_then_fixed", "rejected", "skipped", "none"}
SPAN_KINDS = {
    "context_lookup", "model_call", "code_edit", "test_exec",
    "qa_gate", "retry_recovery", "resource_wait",
}


class SchemaError(ValueError):
    """Raised when a task/run record violates the frozen schema."""


@dataclass
class Task:
    schema: str = TASK_SCHEMA
    task_id: str = ""
    split: str = ""
    domain: str = ""
    title: str = ""
    prompt: str = ""
    expected_checks: list = field(default_factory=list)
    license: str = ""
    source_origin: str = ""
    difficulty: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class Span:
    span_id: str = ""
    kind: str = ""
    label: str = ""
    start_ms: float | None = None
    end_ms: float | None = None
    status: str = ""
    tool: str = ""
    exit_code: int | None = None
    disk_delta_mb: float | None = None
    summary: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class RunRecord:
    schema: str = RUN_SCHEMA
    run_id: str = ""
    run_label: str = ""
    config: dict = field(default_factory=dict)
    task_id: str = ""
    seed: int | None = None
    worker_id: str = ""
    status: str = ""
    gate_verdict: str = "none"
    retries: int = 0
    start_ms: float | None = None
    end_ms: float | None = None
    duration_ms: float | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    estimated_cost_usd: float | None = None
    workspace_disk_mb: float | None = None
    peak_rss_mb: float | None = None
    tool_calls: int | None = None
    failure_reason: str | None = None
    spans: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def _require(d, fields, ctx):
    if not isinstance(d, dict):
        raise SchemaError(f"{ctx}: record must be a JSON object")
    for f in fields:
        if f not in d:
            raise SchemaError(f"{ctx}: missing required field '{f}'")


def _enum(d, f, allowed, ctx):
    v = d.get(f)
    if v not in allowed:
        raise SchemaError(f"{ctx}: field '{f}' must be one of {sorted(allowed)}, got {v!r}")


def _non_empty(d, f, ctx):
    v = d.get(f)
    if not isinstance(v, str) or not v.strip():
        raise SchemaError(f"{ctx}: field '{f}' must be a non-empty string")


def validate_task_dict(d):
    """Validate a raw task dict and return a Task. Raises SchemaError."""
    ctx = "task"
    _require(d, ["schema", "task_id", "split", "domain", "title", "prompt", "license"], ctx)
    if d["schema"] != TASK_SCHEMA:
        raise SchemaError(f"{ctx}: schema must be {TASK_SCHEMA!r}, got {d['schema']!r}")
    _non_empty(d, "task_id", ctx)
    _non_empty(d, "title", ctx)
    _non_empty(d, "prompt", ctx)
    _enum(d, "split", SPLITS, ctx)
    _enum(d, "domain", DOMAINS, ctx)
    if not isinstance(d.get("license", ""), str):
        raise SchemaError(f"{ctx}: field 'license' must be a string")
    checks = d.get("expected_checks", [])
    if checks is None:
        checks = []
    if not isinstance(checks, list):
        raise SchemaError(f"{ctx}: field 'expected_checks' must be a list")
    return Task(
        schema=d["schema"], task_id=d["task_id"], split=d["split"], domain=d["domain"],
        title=d["title"], prompt=d["prompt"], expected_checks=list(checks),
        license=d.get("license", ""), source_origin=d.get("source_origin", "") or "",
        difficulty=d.get("difficulty", "") or "",
    )


def validate_span_dict(d, ctx="span"):
    if not isinstance(d, dict):
        raise SchemaError(f"{ctx}: span must be a JSON object")
    kind = d.get("kind")
    if kind is not None and kind not in SPAN_KINDS:
        raise SchemaError(f"{ctx}: span kind must be one of {sorted(SPAN_KINDS)}, got {kind!r}")
    if kind is None:
        raise SchemaError(f"{ctx}: missing required field 'kind'")
    start, end = d.get("start_ms"), d.get("end_ms")
    if start is not None and end is not None and end < start:
        raise SchemaError(f"{ctx}: span end_ms {end} < start_ms {start}")
    return Span(
        span_id=d.get("span_id", "") or "", kind=kind, label=d.get("label", "") or "",
        start_ms=start, end_ms=end, status=d.get("status", "") or "",
        tool=d.get("tool", "") or "", exit_code=d.get("exit_code"),
        disk_delta_mb=d.get("disk_delta_mb"), summary=d.get("summary", "") or "",
    )


def validate_run_dict(d):
    """Validate a raw run-record dict and return a RunRecord. Raises SchemaError."""
    ctx = "run_record"
    _require(d, ["schema", "run_id", "task_id", "status"], ctx)
    if d["schema"] != RUN_SCHEMA:
        raise SchemaError(f"{ctx}: schema must be {RUN_SCHEMA!r}, got {d['schema']!r}")
    _non_empty(d, "task_id", ctx)
    _enum(d, "status", STATUSES, ctx)
    gate = d.get("gate_verdict", "none")
    if gate is None:
        gate = "none"
    if gate not in GATES:
        raise SchemaError(f"{ctx}: field 'gate_verdict' must be one of {sorted(GATES)}, got {gate!r}")
    config = d.get("config") or {}
    if not isinstance(config, dict):
        raise SchemaError(f"{ctx}: field 'config' must be an object")
    raw_spans = d.get("spans") or []
    if not isinstance(raw_spans, list):
        raise SchemaError(f"{ctx}: field 'spans' must be a list")
    spans = [validate_span_dict(s, f"{ctx} span {i}") for i, s in enumerate(raw_spans)]
    start, end = d.get("start_ms"), d.get("end_ms")
    for sp in spans:
        if start is not None and sp.start_ms is not None and sp.start_ms < start:
            raise SchemaError(f"{ctx}: span {sp.span_id!r} starts before run start_ms")
        if end is not None and sp.end_ms is not None and sp.end_ms > end:
            raise SchemaError(f"{ctx}: span {sp.span_id!r} ends after run end_ms")
    known = {f for f in RunRecord.__dataclass_fields__}  # noqa: SLF001 - fixed schema
    kwargs = {k: v for k, v in d.items() if k in known and k not in ("spans", "config")}
    kwargs["gate_verdict"] = gate
    record = RunRecord(config=dict(config), spans=spans, **kwargs)
    return record


def _load_jsonl(path, validator, ctx):
    p = Path(path)
    records = []
    with p.open(encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SchemaError(f"{ctx} {p}:{lineno}: invalid JSON: {exc}") from exc
            try:
                records.append(validator(obj))
            except SchemaError as exc:
                raise SchemaError(f"{ctx} {p}:{lineno}: {exc}") from exc
    return records


def load_tasks(path):
    """Load and validate a task JSONL file -> list[Task]."""
    return _load_jsonl(path, validate_task_dict, "task")


def load_runs(path):
    """Load and validate a run-record JSONL file -> list[RunRecord]."""
    return _load_jsonl(path, validate_run_dict, "run_record")


def load_raw_jsonl(path):
    """Load JSON objects without schema validation (for hygiene audit input)."""
    p = Path(path)
    out = []
    with p.open(encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SchemaError(f"jsonl {p}:{lineno}: invalid JSON: {exc}") from exc
            if not isinstance(obj, dict):
                raise SchemaError(f"jsonl {p}:{lineno}: record must be a JSON object")
            out.append(obj)
    return out
