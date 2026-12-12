import { fmtMs, fmtPct, type CompareReceipt, type Run } from "../types";
import { Activity, CheckCircle, Clock, HardDrive } from "./Icons";
function ratioLabel(a: number | null, b: number | null, kind: "speed" | "size") {
  if (a === null || b === null || !a || !b) return { text: "n/a", cls: "" };
  if (b < a) return { text: kind === "speed" ? `${(a / b).toFixed(2)}x faster` : `${(a / b).toFixed(2)}x smaller`, cls: "good" };
  if (b > a) return { text: kind === "speed" ? `${(b / a).toFixed(2)}x slower` : `${(b / a).toFixed(2)}x larger`, cls: "bad" };
  return { text: "same", cls: "" };
}
export default function MetricStrip({ runA, runB, cmp }: { runA: Run; runB: Run; cmp: CompareReceipt }) {
  void runA; void runB;
  const a = cmp.summary_a, b = cmp.summary_b, d = cmp.deltas;
  const sd = d.success_rate_delta === null ? null : d.success_rate_delta * 100;
  const lat = ratioLabel(a.p95_ms, b.p95_ms, "speed");
  const mk = ratioLabel(a.makespan_ms, b.makespan_ms, "speed");
  const disk = ratioLabel(a.total_disk_mb || null, b.total_disk_mb || null, "size");
  return (
    <section aria-label="Key comparison metrics">
      <div className="metric-strip">
        <div className="metric">
          <div className="metric-label"><CheckCircle size={14} /> Full-task success (B)</div>
          <div className="kpi-value">{fmtPct(b.success_rate)}</div>
          <span className={`delta ${sd === null || sd === 0 ? "" : sd > 0 ? "good" : "bad"}`}>{sd === null ? "n/a" : `${sd >= 0 ? "+" : ""}${sd.toFixed(1)} pp vs A`}</span>
          <div className="secondary">{b.passed}/{b.tasks_total} tasks passed, coverage {fmtPct(b.coverage)}</div>
          <div className="secondary">pass rate {fmtPct(b.pass_rate)} ({b.passed}/{b.determinate_tasks} determinate)</div>
        </div>
        <div className="metric">
          <div className="metric-label"><Clock size={14} /> P95 task latency (B)</div>
          <div className="kpi-value">{fmtMs(b.p95_ms)}</div>
          <span className={`delta ${lat.cls}`}>{lat.text} vs A</span>
          <div className="secondary">A p95 {fmtMs(a.p95_ms)} <span className="sep-dot" aria-hidden="true" /> B p50 {fmtMs(b.p50_ms)}</div>
        </div>
        <div className="metric">
          <div className="metric-label"><Activity size={14} /> Batch makespan (B)</div>
          <div className="kpi-value">{fmtMs(b.makespan_ms)}</div>
          <span className={`delta ${mk.cls}`}>{mk.text} vs A</span>
          <div className="secondary">Wall-clock across concurrent worktrees</div>
        </div>
        <div className="metric">
          <div className="metric-label"><HardDrive size={14} /> Workspace disk (B)</div>
          <div className="kpi-value">{(b.total_disk_mb / 1024).toFixed(2)} GB</div>
          <span className={`delta ${disk.cls}`}>{disk.text} vs A</span>
          <div className="secondary">Cost {d.cost_delta_pct === null ? "-" : `${d.cost_delta_pct >= 0 ? "+" : ""}${d.cost_delta_pct.toFixed(1)}%`} <span className="sep-dot" aria-hidden="true" /> {b.qa_catches} QA-gate catch{b.qa_catches === 1 ? "" : "es"} in B</div>
        </div>
      </div>
    </section>
  );
}
