# runlens

An offline workbench for comparing AI coding-agent runs, inspecting multi-agent execution traces, benchmarking telemetry storage, and catching dataset hygiene bugs.

![runlens compare view](docs/preview.png)

## Why I built this

When you change an agent harness, scheduler, or context budget, aggregate pass rate hides where things actually improved or regressed. I pulled the core ideas from my local multi-agent tooling into a small standalone repo you can inspect and run offline with zero API keys:

- **Compare runs:** Task-by-task diffs across pass rate, nearest-rank p50/p95 latency, wall-clock makespan, workspace disk, token cost, retries, and QA-gate catches, with a pass/fail gate verdict.
- **Trace timeline:** Aligned span timelines across parallel Git worktrees (context lookup, model call, edit, tests, QA review, retry recovery, RAM wait) so failure and recovery paths are obvious.
- **Storage profiler:** Local benchmark comparing line-by-line JSONL scans against cold and persistent warm Parquet/DuckDB queries, verified row-for-row before reporting timings.
- **Eval hygiene:** Deterministic checks for exact duplicates, 5-word shingle near-duplicates, train/eval leakage, missing license/schema fields, and seed flakiness.

## Architecture

`fixtures/*.jsonl` -> `runlens` Python CLI (`schema`, `compare`, `hygiene`, `storage`, `bundle`) -> `web/public/data/bundle.json` -> static React/TypeScript/SVG observatory.

## Quickstart

```bash
pip install -e ".[dev]"

# Compare runs (exit 0 = pass, exit 1 = regression/gate fail)
runlens compare --a fixtures/run_baseline.jsonl --b fixtures/run_optimized.jsonl
runlens compare --a fixtures/run_optimized.jsonl --b fixtures/run_context_budget.jsonl

# Run dataset hygiene gate (catches planted leakage, near-duplicate, and missing license)
runlens hygiene --eval fixtures/dataset_tasks.jsonl --train fixtures/dataset_train_ref.jsonl

# Run local JSONL vs. Parquet/DuckDB storage benchmark
runlens bench-storage --rows 5000 --repeats 2

# Verify tests, lint, and static bundle
ruff check src tests && pytest -q

# Verify the web compare gate and production build
cd web && npm ci && npm run typecheck && npm test && npm run build
```

### Compare gate semantics

`verdict` is a gate, not an average. `pass_rate` is kept as `passed / determinate` (only pass, fail, error, and timeout are determinate), but that denominator shrinks when a candidate blocks work. Two more figures make the loss visible:

- `success_rate` = `passed / tasks_total`, so blocked tasks count against the candidate.
- `coverage` = `determinate / tasks_total`, the share of tasks with enough evidence to judge.

The gate fails, and prints `verdict_reasons`, when coverage or full-task success drops, when any task regresses from pass, when the two runs do not cover the same task IDs (missing), when a run repeats a task ID (duplicate), when run IDs are absent from the supplied `--tasks` dataset (unmatched), or when either side has fewer than `--min-samples` determinate tasks (insufficient evidence). Latency and pass-rate gates are unchanged.

A run that blocks half its tasks can therefore show a higher `pass_rate` and still fail: the reason is `coverage_drop`, not a hidden denominator win.

To run the web UI locally:

```bash
cd web && npm install && npm run dev
```

## Notes and limitations

- **Recorded fixtures:** The 20-task Baseline, Optimized, and 2k Context Budget runs are sanitized fixtures modeled on local multi-agent workflows, not live model executions. Three hygiene traps (`T-018` leakage, `T-019` near-duplicate, `T-020` missing license) are planted intentionally so the gate can be seen failing on raw data and passing after remediation.
- **Bundle-first web compare:** The web UI uses the Python-produced comparison receipts embedded in `web/public/data/bundle.json` for the three recorded pairs. A bundle from an older runlens shows a rebuild message instead of a stale or silently recomputed verdict. Arbitrary run pairs are computed in the browser with the same coverage, regression, and evidence gate as the CLI.
- **Modeled vs. measured:** Storage latency and Parquet compression are measured locally by `runlens bench-storage` (and degrade explicitly to JSONL-only if `duckdb` is not installed). Multi-agent scaling curves (1–16 agents) are modeled from measured per-agent baselines and labeled as modeled in the UI.
- **Out of scope:** No live LLM execution, distributed cluster scheduling, or auth/multi-tenant backend.

## Related projects

- [orda-book](https://github.com/wheevu/orda-book) — C++17 limit-order matching engine with memory-layout benchmarks and interactive browser replay.
- [between-the-lines](https://github.com/wheevu/between-the-lines) — Zero-LLM EN/VI/KO text verification CLI and MCP server.
- Merged upstream PRs in [falcosecurity/libs](https://github.com/falcosecurity/libs/pulls?q=is%3Apr+author%3Awheevu+is%3Amerged), [planarity](https://github.com/graph-algorithms/planarity/pulls?q=is%3Apr+author%3Awheevu+is%3Amerged), and [RustPython](https://github.com/RustPython/RustPython/pulls?q=is%3Apr+author%3Awheevu+is%3Amerged).

## License

MIT
