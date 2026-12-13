import { useEffect, useMemo, useRef, useState } from "react";
import { fmtMs, fmtPct, runKey, shortRun, type Bundle, type CompareReceipt } from "../types";
import MetricStrip from "./MetricStrip";
import ProofDrawer from "./ProofDrawer";
import { RunToolbar } from "./Masthead";
import { ArrowRight, ChevronRight, Search } from "./Icons";
const FILTERS = [
  { key: "All", label: "All" },
  { key: "Regressions", label: "Regressions" },
  { key: "Improved", label: "Improved" },
  { key: "QA Caught", label: "QA Caught" },
  { key: "Failed", label: "Failed" },
] as const;
export default function CompareView({ bundle, aIdx, bIdx, cmp, onInspect, escapeTick, onA, onB, onSwap }: { bundle: Bundle; aIdx: number; bIdx: number; cmp: CompareReceipt; onInspect: (id: string) => void; escapeTick: number; onA: (n: number) => void; onB: (n: number) => void; onSwap: () => void }) {
  const runA = bundle.runs[aIdx]!, runB = bundle.runs[bIdx]!;
  const domains = useMemo(() => ["All", ...Array.from(new Set(bundle.tasks.map((t) => t.domain)))], [bundle.tasks]);
  const [status, setStatus] = useState<string>("All");
  const [domain, setDomain] = useState("All");
  const [query, setQuery] = useState("");
  const [sel, setSel] = useState(0);
  const rowRefs = useRef<Array<HTMLTableRowElement | null>>([]);
  const filtered = useMemo(() => cmp.task_diffs.filter((d) => {
    if (status === "Regressions" && d.transition !== "regressed") return false;
    if (status === "Improved" && d.transition !== "improved") return false;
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
  const countFor = (k: string) => k === "All" ? counts.all : k === "Regressions" ? counts.reg : k === "Improved" ? counts.imp : k === "QA Caught" ? counts.qa : counts.fail;
  useEffect(() => { setSel(0); }, [status, domain, query, aIdx, bIdx]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.tagName === "INPUT" || el.tagName === "SELECT" || el.tagName === "TEXTAREA") return;
      if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); kbNav.current = true; setSel((s) => Math.min(filtered.length - 1, s + 1)); }
      if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); kbNav.current = true; setSel((s) => Math.max(0, s - 1)); }
    };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, [filtered.length]);
  const kbNav = useRef(false);
  useEffect(() => {
    if (!kbNav.current) return; // never scroll on mount/filter reset, only on j/k navigation
    kbNav.current = false;
    rowRefs.current[sel]?.scrollIntoView({ block: "nearest" });
  }, [sel]);
  const reg = counts.reg, imp = counts.imp;
  const verdictRuns = `${shortRun(runA)} to ${shortRun(runB)}`;
  const proofKey = `${runKey(runA)}__${runKey(runB)}`;
  const proof = bundle.proof?.[`compare:${proofKey}`] ?? bundle.proof?.compare;
  const liveProof = proof ? { command: proof.command, receipt: cmp } : { command: `runlens compare --a fixtures/run_${runKey(runA)}.jsonl --b fixtures/run_${runKey(runB)}.jsonl`, receipt: cmp };
  return (
    <section aria-label="Compare runs">
      <div className="view-header">
        <div className="view-header-copy">
          <h2 className="view-title">Compare Runs</h2>
          <p className="view-sub">Task-for-task diff on one fixed manifest.</p>
        </div>
        <div data-tour="runs">
          <RunToolbar runs={bundle.runs} aIdx={aIdx} bIdx={bIdx} onA={onA} onB={onB} onSwap={onSwap} />
        </div>
      </div>
      <MetricStrip runA={runA} runB={runB} cmp={cmp} />
      <div className={`verdict ${cmp.verdict === "pass" ? "" : "fail"}`} role="status">
        <strong>{cmp.verdict.toUpperCase()}</strong><span className="sep-dot" aria-hidden="true" />{verdictRuns}: {cmp.verdict === "pass"
          ? <>PASS - {imp > 0 ? `${imp} improved, ` : ""}{reg === 0 ? "0 regressions, " : ""}{cmp.summary_b.qa_catches} defect(s) caught by independent QA gate. Success {fmtPct(cmp.summary_b.success_rate)}, coverage {fmtPct(cmp.summary_b.coverage)}.</>
          : <>FAIL - {cmp.verdict_reasons.join(", ") || "gate breach"}. Inspect regressed rows first.</>}
      </div>
      <div className="filter-bar" aria-label="Task filters">
        <div className="segmented" role="group" aria-label="Status filter">
          {FILTERS.map((f) => (
            <button key={f.key} type="button" aria-pressed={status === f.key} onClick={() => setStatus(f.key)}>{f.label} <span className="seg-count num">{countFor(f.key)}</span></button>
          ))}
        </div>
        <span className="spacer" />
        <label className="domain-select">Domain{" "}
          <select aria-label="Domain" value={domain} onChange={(e) => setDomain(e.target.value)}>
            <option value="All">All domains</option>
            {domains.filter((d) => d !== "All").map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </label>
        <span className="search-wrap"><Search size={14} className="search-icon" /><input type="search" aria-label="Search task id or title" placeholder="Search T-004 or title" value={query} onChange={(e) => setQuery(e.target.value)} /></span>
      </div>
      <div className="table-scroll" data-tour="table">
        <table aria-label="per-task run comparison">
          <thead><tr><th>Task ID</th><th>Task &amp; Domain</th><th>Run A to Run B</th><th>Latency (A to B)</th><th>Disk (A to B)</th><th>Retries / QA Gate</th><th>Inspect</th></tr></thead>
          <tbody>
            {filtered.map((d, i) => (
              <tr key={d.task_id} ref={(el) => { rowRefs.current[i] = el; }} tabIndex={i === sel ? 0 : -1} className={`task-row ${i === sel ? "selected" : ""}`} aria-selected={i === sel}
                onClick={() => onInspect(d.task_id)}
                onKeyDown={(e) => { if (e.key === "Enter") onInspect(d.task_id); }}
                onMouseEnter={() => setSel(i)}>
                <td><span className="task-id">{d.task_id}</span></td>
                <td><div className="task-title">{d.title}</div><div className="muted mono" style={{ fontSize: 11.5 }}>{d.domain}</div></td>
                <td><span className="transition-cell"><span className={`status-pill ${d.status_a}`}>{d.status_a}</span><ArrowRight size={13} /><span className={`status-pill ${d.transition}`}>{d.status_b}</span></span></td>
                <td className="latency"><span className="transition-cell">{fmtMs(d.duration_a_ms)}<ArrowRight size={13} />{fmtMs(d.duration_b_ms)}{d.latency_ratio ? <span className="latency-ratio" style={{ color: d.latency_ratio > 1.05 ? "var(--bad)" : d.latency_ratio < 0.95 ? "var(--good)" : undefined }}>{d.latency_ratio.toFixed(2)}x</span> : null}</span></td>
                <td className="num"><span className="transition-cell">{d.disk_a_mb.toFixed(1)}<ArrowRight size={13} />{d.disk_b_mb.toFixed(1)} MB</span></td>
                <td><span className="transition-cell">{d.retries_a}<ArrowRight size={13} />{d.retries_b}{d.qa_caught_b ? <span className="badge warn">QA caught in B</span> : null}</span></td>
                <td><ChevronRight size={16} className="inspect-icon" /></td>
              </tr>
            ))}
            {filtered.length === 0 ? <tr><td colSpan={7} style={{ textAlign: "center", padding: 28 }}>No tasks match these filters.</td></tr> : null}
          </tbody>
        </table>
      </div>
      <ProofDrawer title="Proof: CLI command + compare receipt" proof={liveProof} escapeTick={escapeTick} />
    </section>
  );
}
