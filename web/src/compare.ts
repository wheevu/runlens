import type { Bundle, CompareReceipt, Run, RunRecord, Summary, Task, TaskDiff } from "./types.ts";

export const COMPARE_SCHEMA = "runlens.compare/v1";
const DETERMINATE = new Set(["pass", "fail", "error", "timeout"]);
const REBUILD = "runlens build-bundle --fixtures fixtures --out web/public/data/bundle.json";

export class CompareCompatibilityError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "CompareCompatibilityError";
  }
}

export function percentile(values: Array<number | null | undefined>, q: number): number | null {
  const vals = values.filter((v): v is number => v !== null && v !== undefined).sort((a, b) => a - b);
  if (!vals.length) return null;
  return vals[Math.max(0, Math.ceil(q * vals.length) - 1)]!;
}

function qaCaught(record: RunRecord | undefined): boolean {
  return record?.gate_verdict === "rejected_then_fixed" || record?.gate_verdict === "rejected";
}

export function summarize(run: Run, minSamples = 5): Summary {
  const recs = run.records ?? [];
  const statuses = recs.map((r) => r.status);
  const count = (status: string) => statuses.filter((s) => s === status).length;
  const passed = count("pass");
  const determinate = statuses.filter((s) => DETERMINATE.has(s)).length;
  const tasksTotal = recs.length;
  const starts = recs.map((r) => r.start_ms).filter((v): v is number => v !== null && v !== undefined);
  const ends = recs.map((r) => r.end_ms).filter((v): v is number => v !== null && v !== undefined);
  const total = (pick: (r: RunRecord) => number | null | undefined) =>
    recs.reduce((sum, r) => sum + (pick(r) ?? 0), 0);
  const rss = recs.map((r) => r.peak_rss_mb).filter((v): v is number => v !== null && v !== undefined);
  return {
    tasks_total: tasksTotal,
    unique_tasks: new Set(recs.map((r) => r.task_id)).size,
    determinate_tasks: determinate,
    passed,
    failed: count("fail"),
    blocked: count("blocked"),
    errored: count("error"),
    timed_out: count("timeout"),
    pass_rate: determinate && determinate >= minSamples ? passed / determinate : null,
    success_rate: tasksTotal ? passed / tasksTotal : null,
    coverage: tasksTotal ? determinate / tasksTotal : null,
    planned_tasks_total: null,
    p50_ms: percentile(recs.map((r) => r.duration_ms), 0.5),
    p95_ms: percentile(recs.map((r) => r.duration_ms), 0.95),
    makespan_ms: starts.length && ends.length ? Math.max(...ends) - Math.min(...starts) : null,
    total_disk_mb: total((r) => r.workspace_disk_mb),
    peak_rss_mb: rss.length ? Math.max(...rss) : null,
    total_tokens: total((r) => r.tokens_in) + total((r) => r.tokens_out),
    total_cost_usd: total((r) => r.estimated_cost_usd),
    total_retries: total((r) => r.retries),
    qa_catches: recs.filter(qaCaught).length,
  };
}

function ratio(num: number | null | undefined, den: number | null | undefined): number | null {
  if (num === null || num === undefined || den === null || den === undefined || den === 0) return null;
  return num / den;
}

function transition(statusA: string | null, statusB: string | null): string {
  if (statusA === "pass" && statusB === "pass") return "both_pass";
  if (statusA === "pass" && statusB !== null) return "regressed";
  if (statusB === "pass" && statusA !== null) return "improved";
  return "both_fail";
}

function duplicateIds(records: RunRecord[]): string[] {
  const counts = new Map<string, number>();
  for (const r of records) counts.set(r.task_id, (counts.get(r.task_id) ?? 0) + 1);
  return Array.from(counts).filter(([, n]) => n > 1).map(([id]) => id).sort();
}

export function compareRuns(a: Run, b: Run, tasks: Task[], minSamples = 5, maxLatencyRegressionPct = 10): CompareReceipt {
  const aList = a.records ?? [], bList = b.records ?? [];
  const sa = summarize(a, minSamples), sb = summarize(b, minSamples);
  const byA = new Map(aList.map((r) => [r.task_id, r]));
  const byB = new Map(bList.map((r) => [r.task_id, r]));
  const taskMap = new Map(tasks.map((t) => [t.task_id, t]));
  const ids = Array.from(new Set([...byA.keys(), ...byB.keys()])).sort();
  const diffs: TaskDiff[] = ids.map((tid) => {
    const ra = byA.get(tid), rb = byB.get(tid);
    const task = taskMap.get(tid);
    const statusA = ra?.status ?? null, statusB = rb?.status ?? null;
    return {
      task_id: tid,
      domain: task?.domain ?? "",
      title: task?.title ?? tid,
      status_a: statusA,
      status_b: statusB,
      transition: transition(statusA, statusB),
      duration_a_ms: ra?.duration_ms ?? 0,
      duration_b_ms: rb?.duration_ms ?? 0,
      latency_ratio: ratio(rb?.duration_ms, ra?.duration_ms),
      disk_a_mb: ra?.workspace_disk_mb ?? 0,
      disk_b_mb: rb?.workspace_disk_mb ?? 0,
      retries_a: ra?.retries ?? 0,
      retries_b: rb?.retries ?? 0,
      qa_caught_b: qaCaught(rb),
    };
  });
  const rank: Record<string, number> = { regressed: 0, improved: 1, both_pass: 2, both_fail: 2 };
  const swing = (d: TaskDiff) => d.latency_ratio !== null ? Math.abs(d.latency_ratio - 1) : -1;
  diffs.sort((x, y) => (rank[x.transition] ?? 2) - (rank[y.transition] ?? 2) || swing(y) - swing(x) || x.task_id.localeCompare(y.task_id));

  const aIds = new Set(byA.keys()), bIds = new Set(byB.keys());
  const missing = Array.from(new Set([...aIds, ...bIds])).filter((id) => !aIds.has(id) || !bIds.has(id)).sort();
  const duplicateA = duplicateIds(aList), duplicateB = duplicateIds(bList);
  const unmatched = ids.filter((id) => !taskMap.has(id));
  // Planned tasks absent from *both* runs are not "missing" (the observed-set
  // difference above): they shrink planned coverage/success explicitly.
  const plannedIds = new Set(taskMap.keys());
  const plannedAbsent = Array.from(plannedIds).filter((id) => !aIds.has(id) && !bIds.has(id)).sort();
  if (plannedIds.size) {
    const plannedTotal = plannedIds.size;
    const adjust = (summary: Summary, records: RunRecord[]) => {
      summary.planned_tasks_total = plannedTotal;
      summary.coverage = new Set(records.filter((r) => plannedIds.has(r.task_id) && DETERMINATE.has(r.status)).map((r) => r.task_id)).size / plannedTotal;
      summary.success_rate = new Set(records.filter((r) => plannedIds.has(r.task_id) && r.status === "pass").map((r) => r.task_id)).size / plannedTotal;
    };
    adjust(sa, aList); adjust(sb, bList);
  }
  const regressed = diffs.filter((d) => d.transition === "regressed");
  const costA = sa.total_cost_usd, costB = sb.total_cost_usd;
  const deltas = {
    pass_rate_delta: sa.pass_rate !== null && sb.pass_rate !== null ? sb.pass_rate - sa.pass_rate : null,
    success_rate_delta: sa.success_rate !== null && sb.success_rate !== null ? sb.success_rate - sa.success_rate : null,
    coverage_delta: sa.coverage !== null && sb.coverage !== null ? sb.coverage - sa.coverage : null,
    p95_speedup_x: ratio(sa.p95_ms, sb.p95_ms),
    makespan_speedup_x: ratio(sa.makespan_ms, sb.makespan_ms),
    disk_reduction_x: ratio(sa.total_disk_mb, sb.total_disk_mb),
    cost_delta_pct: costA ? ((costB - costA) / costA) * 100 : null,
  };
  const reasons: string[] = [];
  if (duplicateA.length || duplicateB.length) reasons.push("duplicate_tasks");
  if (missing.length) reasons.push("missing_tasks");
  if (unmatched.length) reasons.push("unmatched_tasks");
  if (plannedAbsent.length) reasons.push("planned_absent_tasks");
  if (sa.pass_rate === null || sb.pass_rate === null) reasons.push("insufficient_evidence");
  if (regressed.length) reasons.push("regressions");
  if (sa.coverage !== null && sb.coverage !== null && sb.coverage < sa.coverage) reasons.push("coverage_drop");
  if (sa.success_rate !== null && sb.success_rate !== null && sb.success_rate < sa.success_rate) reasons.push("success_rate_drop");
  if (sa.pass_rate !== null && sb.pass_rate !== null && sb.pass_rate < sa.pass_rate) reasons.push("pass_rate_drop");
  if (sa.p95_ms !== null && sb.p95_ms !== null && sb.p95_ms > sa.p95_ms * (1 + maxLatencyRegressionPct / 100)) reasons.push("p95_regression");
  return {
    schema: COMPARE_SCHEMA,
    run_a_id: a.run_id,
    run_b_id: b.run_id,
    summary_a: sa,
    summary_b: sb,
    deltas,
    task_diffs: diffs,
    task_integrity: { missing, duplicate_a: duplicateA, duplicate_b: duplicateB, unmatched, planned_absent: plannedAbsent, planned_absent_tasks: plannedAbsent, planned_total: plannedIds.size, planned: Array.from(plannedIds).sort() },
    verdict_reasons: reasons,
    verdict: reasons.length ? "fail" : "pass",
  };
}

function assertCompatible(receipt: CompareReceipt, key: string, a: Run, b: Run): void {
  const fail = (why: string): never => {
    throw new CompareCompatibilityError(`Precomputed comparison "${key}" ${why}. Rebuild with: ${REBUILD}`);
  };
  if (receipt.schema !== COMPARE_SCHEMA) fail(`uses schema ${String(receipt.schema)}, expected ${COMPARE_SCHEMA}`);
  for (const [side, summary] of [["summary_a", receipt.summary_a], ["summary_b", receipt.summary_b]] as const) {
    if (!summary) fail(`is missing ${side}`);
    for (const field of ["tasks_total", "determinate_tasks", "passed", "blocked", "pass_rate", "success_rate", "coverage"] as const) {
      if (!(field in summary)) fail(`is missing ${side}.${field}`);
    }
  }
  if (!receipt.deltas || !("success_rate_delta" in receipt.deltas) || !("coverage_delta" in receipt.deltas)) {
    fail("is missing success_rate_delta/coverage_delta");
  }
  if (!receipt.task_integrity || !Array.isArray(receipt.verdict_reasons)) fail("is missing task_integrity/verdict_reasons");
  if (receipt.summary_a.tasks_total !== (a.records ?? []).length || receipt.summary_b.tasks_total !== (b.records ?? []).length) {
    fail("has stale task totals for these runs");
  }
}

export function resolveComparison(bundle: Bundle, a: Run, b: Run): CompareReceipt {
  const entries = Object.entries(bundle.comparisons ?? {});
  if (entries.length) {
    const missingIds = entries.find(([, receipt]) => typeof receipt.run_a_id !== "string" || typeof receipt.run_b_id !== "string");
    if (missingIds) {
      throw new CompareCompatibilityError(`Precomputed comparison "${missingIds[0]}" lacks run_a_id/run_b_id. Rebuild with: ${REBUILD}`);
    }
    const match = entries.find(([, receipt]) => receipt.run_a_id === a.run_id && receipt.run_b_id === b.run_id);
    if (match) {
      assertCompatible(match[1], match[0], a, b);
      return match[1];
    }
  }
  return compareRuns(a, b, bundle.tasks ?? []);
}
