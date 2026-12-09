"""Dataset hygiene tests: duplicates, leakage, licensing, flakes (spec 3.4)."""

from __future__ import annotations

import pytest

from conftest import (
    OPTIMIZED_FILE,
    TASKS_FILE,
    TRAIN_FILE,
    call_audit,
    call_shingles,
    check_mentions,
    flatten_text,
    get_check,
    make_run_dict,
    make_task_dict,
)
from runlens.hygiene import jaccard, normalize_text, prompt_hash
from runlens.schema import load_runs, load_tasks, validate_run_dict, validate_task_dict

LONG_A = (
    "debug the clustered cache eviction policy under sustained write pressure "
    "and measure hit ratio latency and memory churn across every node type"
)
LONG_B = (
    "debug the clustered cache eviction policy under sustained write pressure "
    "and measure hit ratio latency and memory churn across every node kind"
)
UNRELATED = (
    "write a small command line tool that converts tabular invoices into "
    "normalized csv rows with deterministic column ordering and clear errors"
)


def _task(task_id, prompt, **overrides):
    return validate_task_dict(make_task_dict(task_id=task_id, prompt=prompt, **overrides))


def test_normalize_lowercases_collapses_and_strips_punctuation():
    assert normalize_text("  Hello,   WORLD! Foo_Bar   42 ") == "hello world foo_bar 42"


def test_shingles_five_word_windows():
    shingles = call_shingles("one two three four five six seven eight nine ten")
    assert len(shingles) == 6


def test_shingles_short_prompt_falls_back_to_three_words():
    shingles = call_shingles("one two three four five")
    assert len(shingles) == 3


def test_shingles_identical_text_equal():
    assert set(call_shingles(LONG_A)) == set(call_shingles(LONG_A))


def test_jaccard_identical_is_one():
    a = set(call_shingles(LONG_A))
    assert jaccard(a, set(a)) == 1.0


def test_jaccard_disjoint_is_zero():
    assert jaccard(set(call_shingles(LONG_A)), set(call_shingles(UNRELATED))) == 0.0


def test_prompt_hash_ignores_case_and_punctuation():
    assert prompt_hash("Hello, World! 42") == prompt_hash("hello world 42")
    assert prompt_hash("hello world 42") != prompt_hash("hello world 43")


def test_exact_duplicate_synthetic_detected():
    tasks = [_task("T-900", LONG_A), _task("T-901", LONG_A)]
    receipt = call_audit(tasks)
    assert receipt["verdict"] == "fail"
    assert check_mentions(receipt, "exact_duplicates", "T-900", "T-901")


def test_near_duplicate_synthetic_detected():
    assert jaccard(set(call_shingles(LONG_A)), set(call_shingles(LONG_B))) >= 0.75
    tasks = [_task("T-900", LONG_A), _task("T-901", LONG_B), _task("T-902", UNRELATED)]
    receipt = call_audit(tasks)
    assert check_mentions(receipt, "near_duplicates", "T-900", "T-901")


def test_leakage_synthetic_detected():
    train = [_task("TR-900", LONG_A)]
    tasks = [_task("T-900", LONG_A), _task("T-901", UNRELATED)]
    receipt = call_audit(tasks, train_tasks=train)
    assert receipt["verdict"] == "fail"
    assert check_mentions(receipt, "train_eval_leakage", "T-900", "TR-900")


def test_clean_synthetic_set_passes():
    tasks = [
        _task("T-900", LONG_A),
        _task("T-901", UNRELATED),
        _task(
            "T-902",
            "add retry backoff with jitter to the flaky object store client "
            "and record every attempt in the structured audit log stream",
        ),
    ]
    train = [
        _task(
            "TR-900",
            "port the legacy batch importer to streaming reads so peak memory "
            "stays flat while large archives are processed in the background",
        )
    ]
    receipt = call_audit(tasks, train_tasks=train)
    assert receipt["verdict"] == "pass"
    assert receipt["counts"]["blockers"] == 0


def test_audit_real_fixtures_detects_all_traps():
    receipt = call_audit(load_tasks(TASKS_FILE), train_tasks=load_tasks(TRAIN_FILE))
    assert receipt["verdict"] == "fail"
    assert receipt["counts"]["blockers"] >= 1
    assert check_mentions(receipt, "train_eval_leakage", "T-018")
    assert check_mentions(receipt, "near_duplicates", "T-019", "T-007")
    assert check_mentions(receipt, "schema_and_licensing", "T-020")


def test_audit_real_fixtures_license_is_warning_not_silent():
    receipt = call_audit(load_tasks(TASKS_FILE), train_tasks=load_tasks(TRAIN_FILE))
    section = get_check(receipt, "schema_and_licensing")
    assert section is not None
    text = flatten_text(section)
    assert "T-020" in text
    assert "license" in text.lower()


def test_seed_flakiness_synthetic_detected():
    passing = validate_run_dict(make_run_dict(task_id="T-900", status="pass", seed=1))
    failing = validate_run_dict(make_run_dict(task_id="T-900", status="fail", seed=2))
    steady = validate_run_dict(make_run_dict(task_id="T-901", status="pass", seed=1))
    receipt = call_audit([_task("T-900", LONG_A)], runs=[passing, failing, steady])
    assert check_mentions(receipt, "seed_flakiness", "T-900")


def test_no_flakiness_when_outcomes_agree():
    records = [
        validate_run_dict(make_run_dict(task_id="T-900", status="pass", seed=seed))
        for seed in (1, 2, 3)
    ]
    receipt = call_audit([_task("T-900", LONG_A)], runs=records)
    section = get_check(receipt, "seed_flakiness")
    # Either the check section exists with zero findings, or it is absent/empty.
    if section is not None:
        assert "T-900" not in flatten_text(section)


def test_real_optimized_runs_alone_have_no_flakiness_for_same_config():
    # One run file = one outcome per task, so no seed flakiness can be inferred.
    receipt = call_audit(load_tasks(TASKS_FILE), runs=load_runs(OPTIMIZED_FILE))
    section = get_check(receipt, "seed_flakiness")
    if section is not None:
        assert "flaky" not in flatten_text(section).lower() or "T-" not in flatten_text(section)


@pytest.mark.parametrize("threshold_kw", ["near-dup-threshold"])
def test_audit_receipt_counts_are_consistent(threshold_kw):
    del threshold_kw
    receipt = call_audit(load_tasks(TASKS_FILE), train_tasks=load_tasks(TRAIN_FILE))
    counts = receipt["counts"]
    assert counts["eval_tasks"] == 20
    assert counts["train_tasks"] == 8
    assert counts["issues_total"] >= counts["blockers"]
    assert counts["warnings"] >= 0
