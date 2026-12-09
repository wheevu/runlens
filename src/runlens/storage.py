"""JSONL-scan vs Parquet/DuckDB storage benchmark (honest degraded fallback)."""

import contextlib
import json
import math
import platform
import random
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .compare import percentile

TABLES = ["runs", "spans", "metrics"]
ROUTES = ["coding-default", "retrieval", "evaluation", "qa-review"]


def _gen_events(rows, seed=42):
    rng = random.Random(seed)
    events = []
    for i in range(rows):
        events.append({
            "event_id": i,
            "table": TABLES[rng.randrange(len(TABLES))],
            "route": ROUTES[rng.randrange(len(ROUTES))],
            "latency_ms": round(rng.uniform(0.5, 120.0), 3),
            "tokens": rng.randrange(0, 8000),
        })
    return events


def _aggregate(rows):
    counts = {}
    by_route = {}
    for r in rows:
        counts[r["table"]] = counts.get(r["table"], 0) + 1
        by_route.setdefault(r["route"], []).append(r["latency_ms"])
    p95 = {route: percentile(vals, 0.95) for route, vals in sorted(by_route.items())}
    return counts, p95


def _timings(samples):
    return {"p50_ms": percentile(samples, 0.50), "p95_ms": percentile(samples, 0.95)}


def _run_duckdb(cli, sql):
    proc = subprocess.run([cli, "-json", "-c", sql], shell=False, check=False,
                          capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f"duckdb failed ({proc.returncode}): {proc.stderr.strip()[:200]}")
    out = proc.stdout.strip()
    return json.loads(out) if out else []


def _warm_bench(cli, esc_parquet, repeats):
    """Time both queries against one persistent duckdb process (temp table).

    Falls back to raising on any protocol failure; caller degrades honestly.
    """
    import os
    import select

    counts_sql = 'SELECT "table", COUNT(*) AS n FROM ev GROUP BY "table" ORDER BY "table"'
    p95_sql = ("SELECT route, quantile_disc(latency_ms, 0.95) AS p95 "
               "FROM ev GROUP BY route ORDER BY route")
    # Binary pipes + os.read: text-mode readline blocks filling its buffer
    # and would deadlock against select() on a live duckdb process.
    proc = subprocess.Popen([cli, "-json", "-batch"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    fd = proc.stdout.fileno()
    samples = {"counts_by_table": [], "route_calibration_p95": []}

    def send(sql):
        proc.stdin.write((sql + "\n").encode())
        proc.stdin.flush()

    def read_array(deadline=30.0):
        buf, end = b"", time.time() + deadline
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.5)
            if not r:
                continue
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            buf += chunk
            try:
                return json.loads(buf)
            except ValueError:
                continue
        raise RuntimeError("warm duckdb: no complete JSON result within timeout")

    try:
        send(f"CREATE TEMP TABLE ev AS SELECT * FROM read_parquet('{esc_parquet}');")
        for _ in range(repeats):
            t0 = time.perf_counter()
            send(counts_sql + ";")
            read_array()
            samples["counts_by_table"].append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            send(p95_sql + ";")
            try:
                read_array()
            except RuntimeError:
                send(p95_sql.replace("quantile_disc", "quantile_cont") + ";")
                read_array()
            samples["route_calibration_p95"].append((time.perf_counter() - t0) * 1000)
    finally:
        with contextlib.suppress(OSError, ValueError):
            proc.stdin.close()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    return samples


def _close(a, b):
    return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-6)


def bench_storage(rows=5000, repeats=3, duckdb_cli=None, workdir=None):
    """Benchmark JSONL scan vs DuckDB/Parquet cold+warm queries -> receipt."""
    rows = max(0, int(rows))
    repeats = max(1, int(repeats))
    events = _gen_events(rows)
    raw_cli = duckdb_cli or shutil.which("duckdb")
    cli = shutil.which(raw_cli) if raw_cli else None
    if cli is None and raw_cli and Path(raw_cli).exists():
        cli = raw_cli
    cli_ok = cli is not None

    def generate(work):
        jsonl = Path(work) / "events.jsonl"
        with jsonl.open("w", encoding="utf-8") as fh:
            for ev in events:
                fh.write(json.dumps(ev, sort_keys=True) + "\n")
        return jsonl

    def do_bench(work):
        jsonl = generate(work)
        parquet = Path(work) / "events.parquet"
        # JSONL scan (pure python, re-read per repeat, timed per query).
        jsonl_ms = {"counts_by_table": [], "route_calibration_p95": []}
        py_counts, py_p95 = {}, {}
        lines = jsonl.read_text(encoding="utf-8").splitlines()
        for _ in range(repeats):
            t0 = time.perf_counter()
            py_counts = {}
            for line in lines:
                if line.strip():
                    t = json.loads(line)["table"]
                    py_counts[t] = py_counts.get(t, 0) + 1
            jsonl_ms["counts_by_table"].append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            by_route = {}
            for line in lines:
                if line.strip():
                    ev = json.loads(line)
                    by_route.setdefault(ev["route"], []).append(ev["latency_ms"])
            py_p95 = {r: percentile(v, 0.95) for r, v in sorted(by_route.items())}
            jsonl_ms["route_calibration_p95"].append((time.perf_counter() - t0) * 1000)
        query_ms = {"jsonl-scan": {k: _timings(v) for k, v in jsonl_ms.items()}}
        disk_jsonl = jsonl.stat().st_size
        disk_parquet, duck_ver, note = None, None, "duckdb CLI not found; jsonl-scan only"
        duck_ok, equiv = False, False
        if cli_ok:
            try:
                esc = str(parquet).replace("'", "''")
                escj = str(jsonl).replace("'", "''")
                _run_duckdb(cli, f"COPY (SELECT * FROM read_json_auto('{escj}')) TO '{esc}' (FORMAT PARQUET)")
                disk_parquet = parquet.stat().st_size
                try:
                    ver = subprocess.run([cli, "-version"], shell=False, check=False,
                                         capture_output=True, text=True, timeout=30)
                    duck_ver = (ver.stdout or ver.stderr).strip().splitlines()[0] if (ver.stdout or ver.stderr).strip() else None
                except (OSError, subprocess.SubprocessError):
                    duck_ver = None
                counts_sql = f'SELECT "table", COUNT(*) AS n FROM read_parquet(\'{esc}\') GROUP BY "table" ORDER BY "table"'
                p95_sql = (f"SELECT route, quantile_disc(latency_ms, 0.95) AS p95 "
                           f"FROM read_parquet('{esc}') GROUP BY route ORDER BY route")
                cold = {"counts_by_table": [], "route_calibration_p95": []}
                db_counts, db_p95 = {}, {}
                for _ in range(repeats):
                    t0 = time.perf_counter()
                    db_counts = {r["table"]: int(r["n"]) for r in _run_duckdb(cli, counts_sql)}
                    cold["counts_by_table"].append((time.perf_counter() - t0) * 1000)
                    t0 = time.perf_counter()
                    try:
                        rows_p95 = _run_duckdb(cli, p95_sql)
                    except RuntimeError:
                        rows_p95 = _run_duckdb(cli, p95_sql.replace("quantile_disc", "quantile_cont"))
                    db_p95 = {r["route"]: float(r["p95"]) for r in rows_p95}
                    cold["route_calibration_p95"].append((time.perf_counter() - t0) * 1000)
                query_ms["parquet-duckdb-cold"] = {k: _timings(v) for k, v in cold.items()}
                # Warm: one persistent duckdb process, materialized temp table,
                # each query timed separately over the same live process.
                warm = _warm_bench(cli, esc, repeats)
                query_ms["parquet-duckdb-warm"] = {k: _timings(v) for k, v in warm.items()}
                equiv = (db_counts == py_counts and set(db_p95) == set(py_p95)
                         and all(_close(db_p95[k], py_p95[k]) for k in py_p95))
                duck_ok = True
                note = "measured jsonl-scan, parquet-duckdb-cold, parquet-duckdb-warm"
            except Exception as exc:  # noqa: BLE001 - duckdb present but failed: degrade, never crash
                note = f"duckdb unavailable at runtime ({exc}); jsonl-scan only"
                query_ms.pop("parquet-duckdb-cold", None)
                query_ms.pop("parquet-duckdb-warm", None)
                disk_parquet = parquet.stat().st_size if parquet.exists() else None
        compression = (disk_jsonl / disk_parquet) if disk_parquet else None
        return {
            "schema": "runlens.storage_bench/v1",
            "rows": rows, "repeats": repeats,
            "query_ms": query_ms,
            "equivalence_verified": bool(equiv),
            "disk_bytes_jsonl": disk_jsonl,
            "disk_bytes_parquet": disk_parquet,
            "compression_ratio_x": compression,
            "backend_used": "jsonl-scan+parquet-duckdb" if duck_ok else "jsonl-scan",
            "backend_note": note,
            "duckdb_available": bool(cli_ok and duck_ok),
            "duckdb_cli_found": bool(cli_ok),
            "environment": {
                "machine": platform.machine(), "os": platform.system(),
                "python_version": platform.python_version(), "duckdb_version": duck_ver,
            },
            "provenance": "measured_local",
        }

    if workdir:
        Path(workdir).mkdir(parents=True, exist_ok=True)
        return do_bench(workdir)
    with tempfile.TemporaryDirectory(prefix="runlens-storage-") as td:
        return do_bench(td)
