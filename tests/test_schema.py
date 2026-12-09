"""Schema validation and fixture-loading tests (spec sections 3.1-3.2, 5)."""

from __future__ import annotations

from collections import Counter

import pytest
from conftest import (
    BASELINE_FILE,
    CONTEXT_FILE,
    OPTIMIZED_FILE,
    TASKS_FILE,
    TRAIN_FILE,
    make_run_dict,
    make_span,
    make_task_dict,
    read_jsonl_raw,
    write_jsonl,
)

from runlens.schema import (
    SchemaError,
    load_runs,
    load_tasks,
    validate_run_dict,
    validate_task_dict,
)


def _task_dict(**overrides):
    return make_task_dict(**overrides)


def test_valid_task_parses():
    task = validate_task_dict(_task_dict(task_id="T-001"))
    assert task.task_id == "T-001"
    assert task.domain == "systems"
    assert task.prompt
    assert task.license == "MIT"


def test_valid_run_parses():
    record = validate_run_dict(make_run_dict(task_id="T-002"))
    assert record.task_id == "T-002"
    assert record.status == "pass"
    assert len(record.spans) == 1
    assert record.spans[0].kind == "model_call"


@pytest.mark.parametrize("missing", ["schema", "task_id", "split", "domain", "title", "prompt", "license"])
def test_task_missing_required_field_raises(missing):
    row = _task_dict()
    del row[missing]
    with pytest.raises(SchemaError):
        validate_task_dict(row)


@pytest.mark.parametrize("field,value", [("split", "holdout"), ("domain", "marketing")])
def test_task_bad_enum_raises(field, value):
    with pytest.raises(SchemaError):
        validate_task_dict(_task_dict(**{field: value}))


@pytest.mark.parametrize("field,value", [("status", "passed"), ("gate_verdict", "maybe")])
def test_run_bad_enum_raises(field, value):
    with pytest.raises(SchemaError):
        validate_run_dict(make_run_dict(**{field: value}))


def test_span_bad_kind_raises():
    with pytest.raises(SchemaError):
        validate_run_dict(make_run_dict(spans=[make_span(kind="nap")]))


@pytest.mark.parametrize("prompt", ["", "   "])
def test_empty_prompt_raises(prompt):
    with pytest.raises(SchemaError):
        validate_task_dict(_task_dict(prompt=prompt))


def test_empty_task_id_raises():
    with pytest.raises(SchemaError):
        validate_task_dict(_task_dict(task_id=""))


def test_span_out_of_bounds_after_record_end_raises():
    span = make_span(start_ms=1500, end_ms=2500)
    with pytest.raises(SchemaError):
        validate_run_dict(make_run_dict(spans=[span]))


def test_span_before_record_start_raises():
    span = make_span(start_ms=-50, end_ms=100)
    with pytest.raises(SchemaError):
        validate_run_dict(make_run_dict(spans=[span]))


def test_span_end_before_start_raises():
    span = make_span(start_ms=900, end_ms=100)
    with pytest.raises(SchemaError):
        validate_run_dict(make_run_dict(spans=[span]))


@pytest.mark.parametrize("field", ["task_id", "status", "schema"])
def test_run_missing_required_field_raises(field):
    row = make_run_dict()
    del row[field]
    with pytest.raises(SchemaError):
        validate_run_dict(row)


def test_load_tasks_fixture_counts_and_domains():
    tasks = load_tasks(TASKS_FILE)
    assert len(tasks) == 20
    assert {t.task_id for t in tasks} == {f"T-{i:03d}" for i in range(1, 21)}
    counts = Counter(t.domain for t in tasks)
    assert counts == {
        "systems": 4,
        "retrieval": 4,
        "evaluation": 4,
        "backend": 4,
        "tooling": 4,
    }
    by_id = {t.task_id: t for t in tasks}
    assert by_id["T-020"].license == ""


def test_load_train_ref_count():
    train = load_tasks(TRAIN_FILE)
    assert len(train) == 8
    assert len({t.task_id for t in train}) == 8


@pytest.mark.parametrize(
    "path,expected_pass",
    [(BASELINE_FILE, 14), (OPTIMIZED_FILE, 18), (CONTEXT_FILE, 16)],
)
def test_load_runs_fixture_counts(path, expected_pass):
    records = load_runs(path)
    assert len(records) == 20
    assert {r.task_id for r in records} == {f"T-{i:03d}" for i in range(1, 21)}
    assert sum(1 for r in records if r.status == "pass") == expected_pass


def test_optimized_is_superset_of_baseline_passes():
    baseline = {r.task_id for r in load_runs(BASELINE_FILE) if r.status == "pass"}
    optimized = {r.task_id for r in load_runs(OPTIMIZED_FILE) if r.status == "pass"}
    assert baseline < optimized
    assert len(optimized - baseline) == 4


def test_optimized_qa_catches_include_hero_tasks():
    records = {r.task_id: r for r in load_runs(OPTIMIZED_FILE)}
    caught = {
        tid
        for tid, r in records.items()
        if r.gate_verdict in ("rejected_then_fixed", "rejected")
    }
    assert len(caught) == 3
    assert "T-004" in caught
    assert records["T-004"].gate_verdict == "rejected_then_fixed"
    assert records["T-017"].gate_verdict == "rejected"


def test_hero_traces_have_8_to_14_monotonic_spans():
    records = {r.task_id: r for r in load_runs(OPTIMIZED_FILE)}
    for task_id in ("T-004", "T-009", "T-015"):
        record = records[task_id]
        assert 8 <= len(record.spans) <= 14, task_id
        for span in record.spans:
            assert span.start_ms <= span.end_ms
            assert record.start_ms <= span.start_ms
            assert span.end_ms <= record.end_ms


def test_context_regressions_are_exactly_t015_and_t012():
    optimized = {r.task_id: r for r in load_runs(OPTIMIZED_FILE)}
    context = {r.task_id: r for r in load_runs(CONTEXT_FILE)}
    regressed = {
        tid
        for tid in optimized
        if optimized[tid].status == "pass" and context[tid].status != "pass"
    }
    assert regressed == {"T-015", "T-012"}


def test_malformed_jsonl_raises_schema_error(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text("{not json\n", encoding="utf-8")
    with pytest.raises(SchemaError):
        load_tasks(bad)


def test_schema_mismatch_line_raises_schema_error(tmp_path):
    row = _task_dict(schema="runlens.other/v9")
    path = write_jsonl(tmp_path / "wrong.jsonl", [row])
    with pytest.raises(SchemaError):
        load_tasks(path)


def test_raw_fixture_lines_match_loaded_counts():
    assert len(read_jsonl_raw(TASKS_FILE)) == 20
    assert len(read_jsonl_raw(TRAIN_FILE)) == 8
