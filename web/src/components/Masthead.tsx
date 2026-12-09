import { runKey, shortRun, type Run } from "../types";
import { ArrowRight, ArrowUpRight } from "./Icons";
const TABS = ["Compare", "Timeline", "Storage", "Hygiene"];
export function RunToolbar({ runs, aIdx, bIdx, onA, onB, onSwap }: { runs: Run[]; aIdx: number; bIdx: number; onA: (n: number) => void; onB: (n: number) => void; onSwap: () => void }) {
  const opts = runs.map((r, i) => <option key={r.run_id} value={i}>{shortRun(r)} ({runKey(r)})</option>);
  return (
    <div className="run-toolbar" aria-label="Run selection">
      <label>Run A <select aria-label="Run A" value={aIdx} onChange={(e) => onA(Number(e.target.value))}>{opts}</select></label>
      <button type="button" className="swap-btn" onClick={onSwap} aria-label="Swap runs">
        <ArrowRight size={14} /><ArrowRight size={14} className="swap-flip" />
      </button>
      <label>Run B <select aria-label="Run B" value={bIdx} onChange={(e) => onB(Number(e.target.value))}>{opts}</select></label>
    </div>
  );
}
export default function Masthead({ view, onView, hygieneCount }: { view: number; onView: (n: number) => void; hygieneCount: number }) {
  return (
    <header className="masthead">
      <div className="wrap masthead-inner">
        <span className="wordmark">runlens<span className="dot">.</span></span>
        <nav className="tabs" role="tablist" aria-label="Views">
          {TABS.map((label, i) => (
            <button key={label} type="button" role="tab" id={`tab-${i}`} aria-selected={view === i} aria-controls={`panel-${i}`} className="tab" onClick={() => onView(i)}>
              {label}{i === 3 && hygieneCount > 0 ? <span className="tab-badge" aria-label={`${hygieneCount} hygiene issues`}>{hygieneCount}</span> : null}
            </button>
          ))}
        </nav>
        <a className="github-link" href="https://github.com/wheevu/runlens" target="_blank" rel="noreferrer">GitHub <ArrowUpRight size={13} /></a>
      </div>
    </header>
  );
}
