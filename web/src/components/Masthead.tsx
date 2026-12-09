import { runKey, shortRun, type Run } from "../types";
const TABS = ["Compare Runs", "Trace Timeline", "Storage & Scaling", "Eval Hygiene"];
export default function Masthead({ view, onView, runs, aIdx, bIdx, onA, onB, hygieneCount }: { view: number; onView: (n: number) => void; runs: Run[]; aIdx: number; bIdx: number; onA: (n: number) => void; onB: (n: number) => void; hygieneCount: number }) {
  const opts = runs.map((r, i) => <option key={r.run_id} value={i}>{shortRun(r)} ({runKey(r)})</option>);
  return (
    <header className="masthead">
      <div className="wrap masthead-inner">
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span className="wordmark">runlens<span className="dot">.</span></span>
          <span className="badge">Agent Run &amp; Eval Workbench</span>
        </div>
        <nav className="tabs" role="tablist" aria-label="Views">
          {TABS.map((label, i) => (
            <button key={label} type="button" role="tab" id={`tab-${i}`} aria-selected={view === i} aria-controls={`panel-${i}`} className="tab" onClick={() => onView(i)}>
              {label}{i === 3 && hygieneCount > 0 ? <span className="tab-badge" aria-label={`${hygieneCount} hygiene issues`}>{hygieneCount}</span> : null}
            </button>
          ))}
        </nav>
        <div className="run-selectors">
          <label>Run A <select aria-label="Run A" value={aIdx} onChange={(e) => onA(Number(e.target.value))}>{opts}</select></label>
          <label>Run B <select aria-label="Run B" value={bIdx} onChange={(e) => onB(Number(e.target.value))}>{opts}</select></label>
          <span className="badge good">Offline Bundle · Verified</span>
          <a href="https://github.com/wheevu/runlens" target="_blank" rel="noreferrer">GitHub ↗</a>
        </div>
      </div>
    </header>
  );
}
