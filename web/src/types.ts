export interface Task { schema: string; task_id: string; split: string; domain: string; title: string; prompt: string; expected_checks: string[]; license: string; source_origin: string; difficulty: string }
export interface Span { span_id: string; kind: string; label: string; start_ms: number; end_ms: number; status: string; tool: string; exit_code: number | null; disk_delta_mb: number; summary: string }
export interface RunRecord { schema: string; run_id: string; run_label: string; config: Record<string, unknown>; task_id: string; seed: number; worker_id: string; status: string; gate_verdict: string; retries: number; start_ms: number; end_ms: number; duration_ms: number; tokens_in: number; tokens_out: number; estimated_cost_usd: number; workspace_disk_mb: number; peak_rss_mb: number; tool_calls: number; failure_reason: string | null; spans: Span[] }
export interface Run { run_id: string; run_label: string; config: Record<string, unknown>; records: RunRecord[] }
export interface Summary {
  tasks_total: number; unique_tasks: number; determinate_tasks: number;
  passed: number; failed: number; blocked: number; errored: number; timed_out: number;
  pass_rate: number | null; success_rate: number | null; coverage: number | null; planned_tasks_total: number | null;
  p50_ms: number | null; p95_ms: number | null; makespan_ms: number | null;
  total_disk_mb: number; peak_rss_mb: number | null; total_tokens: number;
  total_cost_usd: number; total_retries: number; qa_catches: number;
}
export interface TaskDiff { task_id: string; domain: string; title: string; status_a: string | null; status_b: string | null; transition: string; duration_a_ms: number; duration_b_ms: number; latency_ratio: number | null; disk_a_mb: number; disk_b_mb: number; retries_a: number; retries_b: number; qa_caught_b: boolean }
export interface TaskIntegrity { missing: string[]; duplicate_a: string[]; duplicate_b: string[]; unmatched: string[]; planned_absent: string[]; planned_absent_tasks: string[]; planned_total: number; planned: string[] }
export interface CompareReceipt {
  schema: string; run_a_id?: string; run_b_id?: string;
  summary_a: Summary; summary_b: Summary;
  deltas: { pass_rate_delta: number | null; success_rate_delta: number | null; coverage_delta: number | null; p95_speedup_x: number | null; makespan_speedup_x: number | null; disk_reduction_x: number | null; cost_delta_pct: number | null };
  task_diffs: TaskDiff[]; task_integrity: TaskIntegrity; verdict_reasons: string[]; verdict: string;
}
export interface HygieneReceipt { schema: string; counts: { eval_tasks: number; train_tasks: number; issues_total: number; blockers: number; warnings: number }; checks: { exact_duplicates: unknown[]; near_duplicates: { task_ids: string[]; score: number }[]; train_eval_leakage: { eval_task_id: string; train_task_id: string; score: number; kind: string }[]; schema_and_licensing: { task_id: string; issue: string; severity: string }[]; seed_flakiness: unknown[] }; verdict: string }
export interface StorageReceipt { schema: string; duckdb_available: boolean; backend_used: string; backend_note: string; equivalence_verified: boolean; disk_bytes_jsonl: number; disk_bytes_parquet: number | null; compression_ratio_x: number | null; query_ms: Record<string, Record<string, { p50_ms: number; p95_ms: number }>>; environment: Record<string, string>; provenance: string }
export interface Bundle { schema: string; generated_by: string; fixtures_hashes: Record<string, string>; tasks: Task[]; train_tasks: Task[]; runs: Run[]; comparisons: Record<string, CompareReceipt>; hygiene: HygieneReceipt; storage: StorageReceipt; proof: Record<string, { command: string; receipt: unknown }> }
export const fmtMs = (v: number | null | undefined) => v === null || v === undefined ? "-" : v >= 1000 ? `${(v / 1000).toFixed(1)}s` : `${Math.round(v)}ms`;
export const fmtPct = (v: number | null | undefined) => v === null || v === undefined ? "-" : `${(v * 100).toFixed(1)}%`;
export const fmtX = (v: number | null | undefined) => v === null || v === undefined ? "-" : `${v.toFixed(2)}x`;
export const shortRun = (run: Run) => run.run_label.replace(/\(.*\)/, "").trim() || run.run_id;
export const runKey = (run: Run) => run.run_id.replace(/^run-/, "");
