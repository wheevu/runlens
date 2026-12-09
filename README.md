# runlens

Offline run-comparison, multi-agent trace timeline, storage profiler, and
dataset hygiene gate for AI coding-agent platforms.

Live observatory: https://wheevu.github.io/runlens/
CI: [![CI](https://github.com/wheevu/runlens/actions/workflows/ci.yml/badge.svg)](https://github.com/wheevu/runlens/actions/workflows/ci.yml)
Repo: https://github.com/wheevu/runlens

![RunLens preview](docs/preview.png)
<!-- Screenshot placeholder: docs/preview.png (1440px dark desktop capture) is added by the controller. -->

## What it does

`runlens` answers four questions about an agent platform change:

- Did the change get better or worse? Compare two recorded runs task by task
  (pass rate, p50/p95 latency, makespan, disk, tokens, cost, retries, QA-gate
  catches) with a strict gate verdict and exit code.
- Where did it break? Inspect multi-agent span traces (context lookup, model
  call, code edit, test execution, QA gate, retry recovery, resource wait) on
  a shared millisecond axis, including the QA catch-and-recovery trace.
- Is the telemetry store fast enough? Benchmark JSONL scan against
  Parquet/DuckDB cold and warm queries on identical rows, with a row-for-row
  equivalence check before any timing is trusted.
- Can the evaluation numbers be trusted? Audit a dataset for exact and
  near duplicates, train/eval leakage, missing licenses/schema fields, and
  seed flakiness across runs.

The hosted observatory is a fully static React/TypeScript/SVG site reading a
pre-compiled `bundle.json`. Everything runs offline from recorded traces;
no API key or live model call is required.

## Architecture

JSONL fixtures -> runlens CLI (schema / compare / hygiene / storage) -> bundle.json -> static React/TS SVG observatory.

Python core (`src/runlens/`): `schema.py` (frozen `runlens.task/v1` and
`runlens.run_record/v1` contracts), `compare.py` (nearest-rank percentiles,
regression-first diffs), `hygiene.py` (normalized SHA-256 exact matching plus
5-word shingle Jaccard for near-duplicates and leakage), `storage.py`
(JSONL vs. Parquet/DuckDB benchmark with explicit degraded fallback),
`bundle.py` (deterministic, hash-stamped, cross-reference-verified bundle),
and `cli.py` (`validate`, `compare`, `hygiene`, `bench-storage`,
`build-bundle` with exit codes 0/1/2 and no raw tracebacks on user errors).

## Quickstart

```bash
pip install -e ".[dev]"

# Validate fixtures
runlens validate fixtures/dataset_tasks.jsonl --kind task
runlens validate fixtures/run_optimized.jsonl --kind run

# Compare Baseline -> Optimized (expected: verdict pass, exit 0)
runlens compare --a fixtures/run_baseline.jsonl --b fixtures/run_optimized.jsonl

# Compare Optimized -> Context Budget (expected: verdict fail, exit 1)
runlens compare --a fixtures/run_optimized.jsonl --b fixtures/run_context_budget.jsonl

# Audit eval hygiene (expected: verdict fail, exit 1 on the raw fixtures)
runlens hygiene --eval fixtures/dataset_tasks.jsonl --train fixtures/dataset_train_ref.jsonl

# Storage benchmark (JSONL scan vs. Parquet/DuckDB when the CLI is present)
runlens bench-storage --rows 5000 --repeats 2

# Tests and lint
ruff check src tests
pytest -q

# Rebuild the web bundle
runlens build-bundle --fixtures fixtures/ --out web/public/data/bundle.json --bench-rows 25000

# Web observatory (development)
cd web && npm install && npm run dev
```

## Engineering notes and limitations

Provenance is labeled everywhere, and the three data classes are distinct:

- Recorded fixture runs are sanitized, recorded traces over 20 tasks
  (Baseline 14/20 pass, Optimized 18/20 pass with 3 QA-gate catches,
  Context Budget 16/20 pass). They are fixtures, not live executions.
- Storage timings are measured locally on the machine that ran
  `runlens bench-storage` (Apple M1 in development) and carry that machine,
  OS, Python, and DuckDB version in the receipt. If the `duckdb` CLI is
  absent, the benchmark degrades to JSONL scan only, says so explicitly in
  `backend_note`, and never invents Parquet numbers.
- Concurrency scaling projections in the web profiler are modeled from
  measured per-agent baselines (linear full-copy worktrees vs. APFS
  copy-on-write cloning). They are labeled as modeled, not measured.

What `runlens` does not do: no live LLM execution, no distributed cluster
scheduling, no production auth or multi-tenant backend, and no network calls
at runtime. Percentiles are nearest-rank by design (see `compare.py`), and
`pass_rate` is null when fewer than 5 determinate (pass/fail) tasks exist.

The fixture suite intentionally plants three hygiene traps so the audit can
be seen working: a train/eval leakage pair (T-018), a near-duplicate of
T-007 (T-019), and a missing license tag (T-020). `runlens hygiene` exits 1
on the raw fixtures and 0 on the clean subset used in tests.

## Related work

- orda-book - interactive reading/proof systems work by the same author
- between-the-lines - editorial web engineering by the same author
- falcosecurity/libs, graph-algorithms/planarity, RustPython - merged
  open-source contributions (see profile activity on GitHub)

## License

MIT - see `LICENSE`.
