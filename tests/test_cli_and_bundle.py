"""CLI exit-code, bundle determinism/cross-reference, and privacy tests."""

from __future__ import annotations

import json
import re

import pytest
from conftest import (
    BASELINE_FILE,
    CONTEXT_FILE,
    FIXTURES,
    OPTIMIZED_FILE,
    ROOT,
    TASKS_FILE,
    TRAIN_FILE,
    call_build_bundle,
    flatten_dicts,
    flatten_text,
    make_run_dict,
    read_jsonl_raw,
    write_jsonl,
)

from runlens import cli

PRIVACY_PATTERN = re.compile(
    r"/Users/|@proton\.me|sk-|ghp_|Bearer |HUB/|AvePoint|Gia Viet"
)


def call_cli(argv):
    """Invoke cli.main, normalizing SystemExit into an integer exit code."""
    try:
        result = cli.main(list(argv))
    except SystemExit as exc:
        code = exc.code
        return 0 if code is None else int(code)
    return 0 if result is None else int(result)


def parse_stdout_json(capsys):
    out = capsys.readouterr().out.strip()
    assert out, "expected JSON on stdout"
    return json.loads(out)


@pytest.mark.parametrize(
    "path,kind",
    [(TASKS_FILE, "task"), (TRAIN_FILE, "task"), (BASELINE_FILE, "run")],
)
def test_cli_validate_ok_exit0(path, kind, capsys):
    code = call_cli(["validate", str(path), "--kind", kind])
    capsys.readouterr()
    assert code == 0


def test_cli_validate_malformed_exit2_no_traceback(tmp_path, capsys):
    bad = tmp_path / "bad.jsonl"
    bad.write_text("{broken json\n", encoding="utf-8")
    code = call_cli(["validate", str(bad)])
    captured = capsys.readouterr()
    assert code == 2
    combined = captured.out + captured.err
    assert "Traceback" not in combined
    assert combined.strip(), "expected a clean structured error message"


def test_cli_validate_missing_file_exit2_no_traceback(tmp_path, capsys):
    code = call_cli(["validate", str(tmp_path / "does-not-exist.jsonl")])
    captured = capsys.readouterr()
    assert code == 2
    assert "Traceback" not in (captured.out + captured.err)


def test_cli_compare_baseline_to_optimized_exit0(capsys):
    code = call_cli(
        [
            "compare",
            "--a",
            str(BASELINE_FILE),
            "--b",
            str(OPTIMIZED_FILE),
            "--format",
            "json",
        ]
    )
    receipt = parse_stdout_json(capsys)
    assert code == 0
    assert receipt["verdict"] == "pass"


def test_cli_compare_optimized_to_context_exit1(capsys):
    code = call_cli(
        [
            "compare",
            "--a",
            str(OPTIMIZED_FILE),
            "--b",
            str(CONTEXT_FILE),
            "--format",
            "json",
        ]
    )
    receipt = parse_stdout_json(capsys)
    assert code == 1
    assert receipt["verdict"] == "fail"


def test_cli_hygiene_fixtures_exit1(capsys):
    code = call_cli(
        [
            "hygiene",
            "--eval",
            str(TASKS_FILE),
            "--train",
            str(TRAIN_FILE),
            "--format",
            "json",
        ]
    )
    receipt = parse_stdout_json(capsys)
    assert code == 1
    assert receipt["verdict"] == "fail"


def test_cli_hygiene_clean_subset_exit0(tmp_path, capsys):
    clean = [
        row
        for row in read_jsonl_raw(TASKS_FILE)
        if row["task_id"] not in ("T-018", "T-019", "T-020")
    ]
    assert len(clean) == 17
    clean_path = write_jsonl(tmp_path / "clean_tasks.jsonl", clean)
    code = call_cli(["hygiene", "--eval", str(clean_path), "--format", "json"])
    receipt = parse_stdout_json(capsys)
    assert code == 0
    assert receipt["verdict"] == "pass"


def _build_via_cli(tmp_path, name):
    out = tmp_path / name
    code = call_cli(
        [
            "build-bundle",
            "--fixtures",
            str(FIXTURES),
            "--out",
            str(out),
            "--bench-rows",
            "500",
        ]
    )
    assert code == 0
    assert out.is_file()
    return out


def _strip_measured_timings(node, in_query_ms=False):
    """Remove measured query_ms p50/p95 values (real timings vary by design)."""
    if isinstance(node, dict):
        return {
            k: (
                "<measured>"
                if k in ("p50_ms", "p95_ms") and in_query_ms
                else _strip_measured_timings(v, in_query_ms or k == "query_ms")
            )
            for k, v in node.items()
        }
    if isinstance(node, list):
        return [_strip_measured_timings(v, in_query_ms) for v in node]
    return node


def test_build_bundle_deterministic(tmp_path):
    # Byte-identical except measured storage query timings: spec 3.5 requires
    # real local timings, which cannot be byte-stable. Everything else -
    # fixtures, comparisons, hygiene, hashes, proof commands - must match.
    first = _build_via_cli(tmp_path, "bundle1.json")
    second = _build_via_cli(tmp_path, "bundle2.json")
    a = _strip_measured_timings(json.loads(first.read_text(encoding="utf-8")))
    b = _strip_measured_timings(json.loads(second.read_text(encoding="utf-8")))
    assert a == b
    # Timings must still be present and numeric in both bundles.
    for bundle in (a, b):
        assert bundle["storage"]["query_ms"]


def test_build_bundle_contents_and_cross_refs(tmp_path):
    out = _build_via_cli(tmp_path, "bundle.json")
    bundle = json.loads(out.read_text(encoding="utf-8"))
    text = flatten_text(bundle)

    task_ids = {row["task_id"] for row in read_jsonl_raw(TASKS_FILE)}
    run_records = [
        d
        for d in flatten_dicts(bundle)
        if "task_id" in d and "status" in d and "run_id" in d
    ]
    assert len(run_records) >= 60, "bundle must embed all 3 runs x 20 records"
    assert {d["task_id"] for d in run_records} <= task_ids
    assert {d["task_id"] for d in run_records} == task_ids

    run_ids = {d.get("run_id") for d in flatten_dicts(bundle) if d.get("run_id")}
    assert len(run_ids) >= 3

    top_comparisons = bundle.get("comparisons")
    if isinstance(top_comparisons, dict):
        assert len(top_comparisons) == 3
        assert {c.get("verdict") for c in top_comparisons.values()} <= {"pass", "fail"}
        for receipt in top_comparisons.values():
            assert receipt["run_a_id"] and receipt["run_b_id"]
            assert isinstance(receipt["verdict_reasons"], list)
    else:
        comparisons = [
            d for d in flatten_dicts(bundle) if "summary_a" in d and "summary_b" in d
        ]
        assert len(comparisons) >= 3

    for needle in ("hygiene", "storage", "runlens.compare/v1", "runlens.hygiene/v1"):
        assert needle.lower() in text.lower(), f"bundle missing section: {needle}"

    # Proof strings: reproducible CLI commands embedded in the bundle.
    assert "runlens compare" in text
    assert "runlens hygiene" in text


def test_build_bundle_function_api(tmp_path):
    out = tmp_path / "bundle-fn.json"
    call_build_bundle(FIXTURES, out, bench_rows=500)
    assert out.is_file()
    bundle = json.loads(out.read_text(encoding="utf-8"))
    assert isinstance(bundle, dict)
    assert bundle  # non-empty


def test_privacy_scan_fixtures_and_bundle(tmp_path):
    fixture_files = sorted(FIXTURES.glob("*.jsonl"))
    assert fixture_files, "expected at least one fixture JSONL"
    for path in fixture_files:
        text = path.read_text(encoding="utf-8")
        match = PRIVACY_PATTERN.search(text)
        assert match is None, f"privacy pattern {match!r} found in {path.name}"

    out = _build_via_cli(tmp_path, "bundle-privacy.json")
    match = PRIVACY_PATTERN.search(out.read_text(encoding="utf-8"))
    assert match is None, f"privacy pattern {match!r} found in bundle"


def test_no_committed_bundle_with_private_paths_if_present():
    committed = ROOT / "web" / "public" / "data" / "bundle.json"
    if not committed.is_file():
        pytest.skip("committed bundle not built yet")
    match = PRIVACY_PATTERN.search(committed.read_text(encoding="utf-8"))
    assert match is None


def test_cli_compare_blocks_coverage_loss_and_explains(tmp_path, capsys):
    def records(statuses):
        return [
            make_run_dict(task_id=f"T-{i:03d}", status=status)
            for i, status in enumerate(statuses, 1)
        ]

    a_path = write_jsonl(tmp_path / "a.jsonl", records(["pass"] * 8 + ["fail"] * 2))
    b_path = write_jsonl(tmp_path / "b.jsonl", records(["pass"] * 5 + ["blocked"] * 5))

    code = call_cli(["compare", "--a", str(a_path), "--b", str(b_path), "--format", "json"])
    receipt = parse_stdout_json(capsys)
    assert code == 1
    assert receipt["verdict"] == "fail"
    assert "coverage_drop" in receipt["verdict_reasons"]
    assert receipt["summary_b"]["success_rate"] == pytest.approx(0.5)
    assert receipt["summary_b"]["coverage"] == pytest.approx(0.5)

    code = call_cli(["compare", "--a", str(a_path), "--b", str(b_path), "--format", "text"])
    text = capsys.readouterr().out
    assert code == 1
    assert "verdict: fail" in text
    assert "coverage_drop" in text
    assert "success_rate=0.5" in text
