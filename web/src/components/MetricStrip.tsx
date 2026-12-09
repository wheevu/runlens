import { fmtMs, fmtPct, fmtX, shortRun, type CompareReceipt, type Run } from "../types";
function deltaClass(goodWhenHigh: boolean, v: number | null, inverseGood = false) {
  if (v === null) return "";
  const good = inverseGood ? v < 0 : v > 0;
  void goodWhenHigh;
  return good ? "good" : v === 0 ? "" : "bad";
}
export default function MetricStrip({ runA, runB, cmp }: { runA: Run; runB: Run; cmp: CompareReceipt }) {
  const a = cmp.summary_a, b = cmp.summary_b, d = cmp.deltas;
  const pp = d.pass_rate_delta === null ? null : d.pass_rate_delta * 100;
  const diskGood = (d.disk_reduction_x ?? 0) >= 1;
  return (
    <section aria-label="Key comparison metrics">
      <div className="eyebrow" style={{ marginBottom: 8 }}>{shortRun(runA)} (A) → {shortRun(runB)} (B) · recomputed live in browser</div>
      <div className="metric-strip">
        <div className="metric">
          <div className="eyebrow">Pass rate (B)</div>
          <div className="kpi-value">{fmtPct(b.pass_rate)}</div>
          <span className={`delta ${deltaClass(true, pp)}`}>{pp === null ? "n/a" : `${pp >= 0 ? "+" : ""}${pp.toFixed(1)} pp vs A`}</span>
          <div className="secondary">{b.passed}/{b.determinate_tasks} determinate tasks passed</div>
        </div>
        <div className="metric">
          <div className="eyebrow">P95 task latency (B)</div>
          <div className="kpi-value">{fmtMs(b.p95_ms)}</div>
          <span className={`delta ${d.p95_speedup_x !== null && d.p95_speedup_x >= 1 ? "good" : d.p95_speedup_x === null ? "" : "bad"}`}>{fmtX(d.p95_speedup_x)} {d.p95_speedup_x !== null && d.p95_speedup_x >= 1 ? "faster" : "slower"} vs A</span>
          <div className="secondary">A p95 {fmtMs(a.p95_ms)} · B p50 {fmtMs(b.p50_ms)}</div>
        </div>
        <div className="metric">
          <div className="eyebrow">Batch makespan (B)</div>
          <div className="kpi-value">{fmtMs(b.makespan_ms)}</div>
          <span className={`delta ${d.makespan_speedup_x !== null && d.makespan_speedup_x >= 1 ? "good" : d.makespan_speedup_x === null ? "" : "bad"}`}>{fmtX(d.makespan_speedup_x)} vs A</span>
          <div className="secondary">Wall-clock across concurrent worktrees</div>
        </div>
        <div className="metric">
          <div className="eyebrow">Workspace disk (B)</div>
          <div className="kpi-value">{(b.total_disk_mb / 1024).toFixed(2)} GB</div>
          <span className={`delta ${diskGood ? "good" : "bad"}`}>{fmtX(d.disk_reduction_x)} {diskGood ? "smaller (CoW)" : "larger"} vs A</span>
          <div className="secondary">Cost {d.cost_delta_pct === null ? "-" : `${d.cost_delta_pct >= 0 ? "+" : ""}${d.cost_delta_pct.toFixed(1)}%`} · {b.qa_catches} QA-gate catch{b.qa_catches === 1 ? "" : "es"} in B</div>
        </div>
      </div>
    </section>
  );
}
