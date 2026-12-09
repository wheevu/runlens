"""Storage benchmark tests: JSONL vs Parquet/DuckDB equivalence (spec 3.5)."""

from __future__ import annotations

import inspect
import shutil

import pytest

from conftest import call_bench_storage


def _duckdb_available(receipt) -> bool:
    return bool(receipt.get("duckdb_available"))


def test_bench_storage_jsonl_and_parquet_when_duckdb_present(tmp_path):
    receipt, _kwargs = call_bench_storage(tmp_path, rows=2000, repeats=2)
    jsonl_bytes = receipt.get("disk_bytes_jsonl")
    assert jsonl_bytes is not None and jsonl_bytes > 0
    if _duckdb_available(receipt) or shutil.which("duckdb"):
        assert receipt.get("equivalence_verified") is True
        parquet_bytes = receipt.get("disk_bytes_parquet")
        assert parquet_bytes is not None and parquet_bytes > 0
        assert parquet_bytes < jsonl_bytes
        ratio = receipt.get("compression_ratio_x")
        if ratio is not None:
            assert ratio > 1


def test_bench_storage_degraded_without_duckdb(tmp_path, monkeypatch):
    from runlens import storage

    params = inspect.signature(storage.bench_storage).parameters
    duckdb_param = next(
        (n for n in ("duckdb_cli", "duckdb_path", "duckdb_executable", "duckdb") if n in params),
        None,
    )
    if duckdb_param is None:
        real_which = shutil.which

        def fake_which(cmd, *args, **kwargs):
            if "duckdb" in str(cmd):
                return None
            return real_which(cmd, *args, **kwargs)

        monkeypatch.setattr(shutil, "which", fake_which)
        monkeypatch.setattr(storage.shutil, "which", fake_which, raising=False)
    receipt, _kwargs = call_bench_storage(
        tmp_path, rows=500, repeats=1, duckdb_cli="/nonexistent/duckdb"
    )
    assert receipt.get("duckdb_available") is False
    assert receipt.get("backend_note")
    assert isinstance(receipt.get("backend_note"), str)
    assert receipt.get("equivalence_verified") is False
    assert receipt.get("disk_bytes_jsonl", 0) > 0
    # Degraded mode must never invent Parquet timings.
    assert not receipt.get("disk_bytes_parquet")
    query_ms = receipt.get("query_ms") or {}
    if isinstance(query_ms, dict):
        assert "parquet" not in str(query_ms.get("p50", "")).lower()


def test_bench_storage_receipt_shape(tmp_path):
    receipt, _kwargs = call_bench_storage(tmp_path, rows=200, repeats=1)
    for key in ("disk_bytes_jsonl", "equivalence_verified", "backend_note"):
        assert key in receipt, f"missing storage receipt key: {key}"
    schema = receipt.get("schema")
    if schema is not None:
        assert schema == "runlens.storage_bench/v1"
    environment = receipt.get("environment")
    if environment is not None:
        assert "python_version" in environment


@pytest.mark.parametrize("rows", [50, 500])
def test_bench_storage_small_row_counts_do_not_crash(tmp_path, rows):
    receipt, _kwargs = call_bench_storage(tmp_path, rows=rows, repeats=1)
    assert receipt["disk_bytes_jsonl"] > 0
