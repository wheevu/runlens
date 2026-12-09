import { useEffect, useMemo, useRef, useState } from "react";
import { fmtMs, runKey, shortRun, type Bundle, type CompareReceipt } from "../types";
import MetricStrip from "./MetricStrip";
import ProofDrawer from "./ProofDrawer";
const STATUSES = ["All", "Regressions", "Improvements", "QA Caught", "Failed"] as const;
export default function CompareView({ bundle, aIdx, bIdx, cmp, onInspect, escapeTick }: { bundle: Bundle; aIdx: number; bIdx: number; cmp: CompareReceipt; onInspect: (id: string) => void; escapeTick: number }) {
  const runA = bundle.runs[aIdx]!, runB = bundle.runs[bIdx]!;
  const domains = useMemo(() => ["All", ...Array.from(new Set(bundle.tasks.map((t) => t.domain)))], [bundle.tasks]);
  const [status, setStatus] = useState<string>("All");
  const [domain, setDomain] = useState("All");
  const [query, setQuery] = useState("");
  const [sel, setSel] = useState(0);
  const rowRefs = useRef<Array<HTMLTableRowElement | null>>([]);
  const filtered = useMemo(() => cmp.task_diffs.filter((d) => {
    if (status === "Regressions" && d.transition !== "regressed") return false;
    if (status === "Improvements" && d.transition !== "improved") return false;
    if (status === "QA Caught" && !d.qa_caught_b) return false;
    if (status === "Failed" && d.status_b === "pass") return false;
    if (domain !== "All" && d.domain !== domain) return false;
    const q = query.trim().toLowerCase();
    return !q || d.task_id.toLowerCase().includes(q) || d.title.toLowerCase().includes(q);
  }), [cmp, status, domain, query]);
  const counts = useMemo(() => ({
    all: cmp.task_diffs.length,
    reg: cmp.task_diffs.filter((d) => d.transition === "regressed").length,
    imp: cmp.task_diffs.filter((d) => d.transition === "improved").length,
    qa: cmp.task_diffs.filter((d) => d.qa_caught_b).length,
    fail: cmp.task_diffs.filter((d) => d.status_b !== "pass").length,
  }), [cmp]);
  useEffect(() => { setSel(0); }, [status, domain, query, aIdx, bIdx]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.tagName === "INPUT" || el.tagName === "SELECT" || el.tagName === "TEXTAREA") return;
      if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(filtered.length - 1, s + 1)); }
      if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
    };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, [filtered.length]);
  useEffect(() => { rowRefs.current[sel]?.scrollIntoView({ block: "nearest" }); }, [sel]);
  const reg = counts.reg, imp = counts.imp;
  const verdictText = cmp.verdict === "pass"
    ? `${shortRun(runA)} → ${shortRun(runB)}: PASS - ${imp > 0 ? `+${imp} improved, ` : ""}${reg === 0 ? "0 regressions, " : ""}${cmp.summary_b.qa_catches} defect(s) caught by independent QA gate.`
    : `${shortRun(runA)} → ${shortRun(runB)}: FAIL - ${reg} regression(s) and/or pass-rate or p95 gate breach detected. Inspect regressed rows first.`;
  const proofKey = `${runKey(runA)}__${runKey(runB)}`;
  const proof = bundle.proof?.[`compare:${proofKey}`] ?? bundle.proof?.compare;
  const liveProof = proof ? { command: proof.command, receipt: cmp } : { command: `runlens compare --a fixtures/run_${runKey(runA)}.jsonl --b fixtures/run_${runKey(runB)}.jsonl`, receipt: cmp };
  return (
    <section aria-label="Compare runs">
      <h1 className="view-title">Compare Runs</h1>
      <p className="view-sub">Did this change actually make the system better, and where did it break? Switching Run A / Run B in the masthead recomputes every summary, delta, and verdict live from the recorded traces (nearest-rank percentiles, same rule as the Python CLI).</p>
      <MetricStrip runA={runA} runB={runB} cmp={cmp} />
      <div className={`verdict ${cmp.verdict === "pass" ? "" : "fail"}`} role="status"><strong>{cmp.verdict.toUpperCase()}</strong> · {verdictText}</div>
      <div className="filter-bar" aria-label="Task filters">
        {STATUSES.map((s) => {
          const n = s === "All" ? counts.all : s === "Regressions" ? counts.reg : s === "Improvements" ? counts.imp : s === "QA Caught" ? counts.qa : counts.fail;
          return <button key={s} type="button" className={`pill ${s === "Regressions" && counts.reg ? "bad" : ""}`} aria-pressed={status === s} onClick={() => setStatus(s)}>{s} ({n})</button>;
        })}
        <span className="spacer" />
        {domains.map((d) => <button key={d} type="button" className="pill" aria-pressed={domain === d} onClick={() => setDomain(d)}>{d}</button>)}
        <input type="search" aria-label="Search task id or title" placeholder="Search T-004 or title" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>
      <p className="muted" style={{ fontSize: 13 }}>Keyboard: <span className="mono">j</span>/<span className="mono">k</span> or arrow keys step rows, Enter opens the trace. Click any row to inspect its timeline.</p>
      <div className="table-scroll">
        <table aria-label="per-task run comparison">
          <thead><tr><th>Task ID</th><th>Task &amp; Domain</th><th>Run A → Run B</th><th>Latency (A → B)</th><th>Disk (A → B)</th><th>Retries / QA Gate</th><th>Inspect</th></tr></thead>
          <tbody>
            {filtered.map((d, i) => (
              <tr key={d.task_id} ref={(el) => { rowRefs.current[i] = el; }} tabIndex={i === sel ? 0 : -1} className={`task-row ${i === sel ? "selected" : ""}`} aria-selected={i === sel}
                onClick={() => onInspect(d.task_id)}
                onKeyDown={(e) => { if (e.key === "Enter") onInspect(d.task_id); }}
                onMouseEnter={() => setSel(i)}>
                <td><span className="task-id">{d.task_id}</span></td>
                <td><div className="task-title">{d.title}</div><div className="muted mono" style={{ fontSize: 11.5 }}>{d.domain}</div></td>
                <td><span className="status-pill" style={{ marginRight: 6 }}>{d.status_a}</span>→<span className={`status-pill ${d.transition}`} style={{ marginLeft: 6 }}>{d.transition.replace("_", " ")}</span><div className="muted" style={{ fontSize: 12 }}>B: {d.status_b}</div></td>
                <td className="latency">{fmtMs(d.duration_a_ms)} → {fmtMs(d.duration_b_ms)}{d.latency_ratio ? <div className={d.latency_ratio > 1 ? "muted" : ""} style={{ color: d.latency_ratio > 1.05 ? "var(--bad)" : d.latency_ratio < 0.95 ? "var(--good)" : undefined }}>{d.latency_ratio.toFixed(2)}x</div> : null}</td>
                <td className="num">{d.disk_a_mb.toFixed(1)} → {d.disk_b_mb.toFixed(1)} MB</td>
                <td>{d.retries_a} → {d.retries_b}{d.qa_caught_b ? <span className="badge warn" style={{ marginLeft: 8 }}>QA caught in B</span> : null}</td>
                <td><span className="inspect-arrow">Timeline →</span></td>
              </tr>
            ))}
            {filtered.length === 0 ? <tr><td colSpan={7} style={{ textAlign: "center", padding: 28 }}>No tasks match these filters.</td></tr> : null}
          </tbody>
        </table>
      </div>
      <ProofDrawer title="Proof: CLI command + compare receipt (live-recomputed)" proof={liveProof} escapeTick={escapeTick} />
    </section>
  );
}
