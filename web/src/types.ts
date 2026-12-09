export interface Task { schema: string; task_id: string; split: string; domain: string; title: string; prompt: string; expected_checks: string[]; license: string; source_origin: string; difficulty: string }
export interface Span { span_id: string; kind: string; label: string; start_ms: number; end_ms: number; status: string; tool: string; exit_code: number | null; disk_delta_mb: number; summary: string }
export interface RunRecord { schema: string; run_id: string; run_label: string; config: Record<string, unknown>; task_id: string; seed: number; worker_id: string; status: string; gate_verdict: string; retries: number; start_ms: number; end_ms: number; duration_ms: number; tokens_in: number; tokens_out: number; estimated_cost_usd: number; workspace_disk_mb: number; peak_rss_mb: number; tool_calls: number; failure_reason: string | null; spans: Span[] }
export interface Run { run_id: string; run_label: string; config: Record<string, unknown>; records: RunRecord[] }
export interface Summary { tasks_total: number; determinate_tasks: number; passed: number; failed: number; pass_rate: number | null; p50_ms: number | null; p95_ms: number | null; makespan_ms: number | null; total_disk_mb: number; peak_rss_mb: number; total_tokens: number; total_cost_usd: number; total_retries: number; qa_catches: number }
export interface TaskDiff { task_id: string; domain: string; title: string; status_a: string; status_b: string; transition: string; duration_a_ms: number; duration_b_ms: number; latency_ratio: number | null; disk_a_mb: number; disk_b_mb: number; retries_a: number; retries_b: number; qa_caught_b: boolean }
export interface CompareReceipt { schema: string; summary_a: Summary; summary_b: Summary; deltas: { pass_rate_delta: number | null; p95_speedup_x: number | null; makespan_speedup_x: number | null; disk_reduction_x: number | null; cost_delta_pct: number | null }; task_diffs: TaskDiff[]; verdict: string }
export interface HygieneReceipt { schema: string; counts: { eval_tasks: number; train_tasks: number; issues_total: number; blockers: number; warnings: number }; checks: { exact_duplicates: unknown[]; near_duplicates: { task_ids: string[]; score: number }[]; train_eval_leakage: { eval_task_id: string; train_task_id: string; score: number; kind: string }[]; schema_and_licensing: { task_id: string; issue: string; severity: string }[]; seed_flakiness: unknown[] }; verdict: string }
export interface StorageReceipt { schema: string; duckdb_available: boolean; backend_used: string; backend_note: string; equivalence_verified: boolean; disk_bytes_jsonl: number; disk_bytes_parquet: number | null; compression_ratio_x: number | null; query_ms: Record<string, Record<string, { p50_ms: number; p95_ms: number }>>; environment: Record<string, string>; provenance: string }
export interface Bundle { schema: string; generated_by: string; fixtures_hashes: Record<string, string>; tasks: Task[]; train_tasks: Task[]; runs: Run[]; comparisons: Record<string, CompareReceipt>; hygiene: HygieneReceipt; storage: StorageReceipt; proof: Record<string, { command: string; receipt: unknown }> }
export function percentile(values: number[], q: number): number | null {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b);
  return s[Math.max(0, Math.ceil(q * s.length) - 1)];
}
export function summarize(run: Run): Summary {
  const recs = run.records ?? [];
  const det = recs.filter((r) => ["pass", "fail", "error", "timeout", "blocked"].includes(r.status));
  const passed = det.filter((r) => r.status === "pass").length;
  const durations = recs.map((r) => r.duration_ms);
  return {
    tasks_total: recs.length, determinate_tasks: det.length, passed, failed: det.length - passed,
    pass_rate: det.length ? passed / det.length : null,
    p50_ms: percentile(durations, 0.5), p95_ms: percentile(durations, 0.95),
    makespan_ms: recs.length ? Math.max(...recs.map((r) => r.end_ms)) - Math.min(...recs.map((r) => r.start_ms)) : null,
    total_disk_mb: recs.reduce((s, r) => s + (r.workspace_disk_mb || 0), 0),
    peak_rss_mb: recs.reduce((s, r) => Math.max(s, r.peak_rss_mb || 0), 0),
    total_tokens: recs.reduce((s, r) => s + r.tokens_in + r.tokens_out, 0),
    total_cost_usd: recs.reduce((s, r) => s + r.estimated_cost_usd, 0),
    total_retries: recs.reduce((s, r) => s + r.retries, 0),
    qa_catches: recs.filter((r) => r.gate_verdict === "rejected_then_fixed" || r.gate_verdict === "rejected").length,
  };
}
export function compareRuns(a: Run, b: Run, tasks: Task[]): CompareReceipt {
  const sa = summarize(a), sb = summarize(b);
  const am = new Map(a.records.map((r) => [r.task_id, r]));
  const bm = new Map(b.records.map((r) => [r.task_id, r]));
  const title = new Map(tasks.map((t) => [t.task_id, t]));
  const ratio = (x: number | null, y: number | null) => (x && y ? x / y : null);
  const diffs: TaskDiff[] = tasks.map((t) => {
    const ra = am.get(t.task_id), rb = bm.get(t.task_id);
    const pa = ra?.status === "pass", pb = rb?.status === "pass";
    return {
      task_id: t.task_id, domain: t.domain, title: t.title,
      status_a: ra?.status ?? "missing", status_b: rb?.status ?? "missing",
      transition: pa && pb ? "both_pass" : !pa && !pb ? "both_fail" : pa ? "regressed" : "improved",
      duration_a_ms: ra?.duration_ms ?? 0, duration_b_ms: rb?.duration_ms ?? 0,
      latency_ratio: ra && rb && ra.duration_ms > 0 ? rb.duration_ms / ra.duration_ms : null,
      disk_a_mb: ra?.workspace_disk_mb ?? 0, disk_b_mb: rb?.workspace_disk_mb ?? 0,
      retries_a: ra?.retries ?? 0, retries_b: rb?.retries ?? 0,
      qa_caught_b: rb ? (rb.gate_verdict === "rejected_then_fixed" || rb.gate_verdict === "rejected") : false,
    };
  }).filter((d) => am.has(d.task_id) || bm.has(d.task_id));
  // tasks not in task list but in runs (defensive): title fallback covered above by tasks iteration only; ignore extras
  void title;
  const order: Record<string, number> = { regressed: 0, improved: 1, both_fail: 2, both_pass: 3 };
  diffs.sort((x, y) => (order[x.transition] - order[y.transition]) || Math.abs((y.latency_ratio ?? 1) - 1) - Math.abs((x.latency_ratio ?? 1) - 1));
  const passDrop = sa.pass_rate !== null && sb.pass_rate !== null && sb.pass_rate < sa.pass_rate;
  const p95Reg = sa.p95_ms !== null && sb.p95_ms !== null && sa.p95_ms > 0 && (sb.p95_ms - sa.p95_ms) / sa.p95_ms > 0.1;
  return {
    schema: "runlens.compare/v1", summary_a: sa, summary_b: sb,
    deltas: {
      pass_rate_delta: sa.pass_rate !== null && sb.pass_rate !== null ? sb.pass_rate - sa.pass_rate : null,
      p95_speedup_x: ratio(sa.p95_ms, sb.p95_ms), makespan_speedup_x: ratio(sa.makespan_ms, sb.makespan_ms),
      disk_reduction_x: sb.total_disk_mb > 0 ? sa.total_disk_mb / sb.total_disk_mb : null,
      cost_delta_pct: sa.total_cost_usd > 0 ? ((sb.total_cost_usd - sa.total_cost_usd) / sa.total_cost_usd) * 100 : null,
    },
    task_diffs: diffs, verdict: passDrop || p95Reg ? "fail" : "pass",
  };
}
export const fmtMs = (v: number | null | undefined) => v === null || v === undefined ? "-" : v >= 1000 ? `${(v / 1000).toFixed(1)}s` : `${Math.round(v)}ms`;
export const fmtPct = (v: number | null | undefined) => v === null || v === undefined ? "-" : `${(v * 100).toFixed(1)}%`;
export const fmtX = (v: number | null | undefined) => v === null || v === undefined ? "-" : `${v.toFixed(2)}x`;
export const shortRun = (run: Run) => run.run_label.replace(/\(.*\)/, "").trim() || run.run_id;
export const runKey = (run: Run) => run.run_id.replace(/^run-/, "");
