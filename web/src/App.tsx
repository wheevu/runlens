import { useEffect, useMemo, useState } from "react";
import Masthead from "./components/Masthead";
import CompareView from "./components/CompareView";
import TimelineView from "./components/TimelineView";
import ProfilerView from "./components/ProfilerView";
import HygieneView from "./components/HygieneView";
import { compareRuns, type Bundle } from "./types";
export default function App() {
  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState(0);
  const [aIdx, setA] = useState(0);
  const [bIdx, setB] = useState(1);
  const [focusedTask, setFocusedTask] = useState("T-004");
  const [escapeTick, setEscapeTick] = useState(0);
  useEffect(() => {
    let alive = true;
    fetch(`${import.meta.env.BASE_URL}data/bundle.json`)
      .then((r) => { if (!r.ok) throw new Error(`bundle.json HTTP ${r.status}`); return r.json() as Promise<Bundle>; })
      .then((b) => { if (alive) setBundle(b); })
      .catch((e: unknown) => { if (alive) setError(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, []);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (e.key === "Escape") { setEscapeTick((t) => t + 1); return; }
      if (el.tagName === "INPUT" || el.tagName === "SELECT" || el.tagName === "TEXTAREA") return;
      if (["1", "2", "3", "4"].includes(e.key)) setView(Number(e.key) - 1);
    };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, []);
  const cmp = useMemo(() => {
    if (!bundle || !bundle.runs[aIdx] || !bundle.runs[bIdx]) return null;
    return compareRuns(bundle.runs[aIdx]!, bundle.runs[bIdx]!, bundle.tasks);
  }, [bundle, aIdx, bIdx]);
  const hygieneCount = bundle?.hygiene?.counts.issues_total ?? 0;
  const pickA = (n: number) => { setA(n); if (n === bIdx) setB(aIdx); };
  const pickB = (n: number) => { setB(n); if (n === aIdx) setA(bIdx); };
  const inspect = (id: string) => { setFocusedTask(id); setView(1); };
  return (
    <>
      {bundle ? <Masthead view={view} onView={setView} runs={bundle.runs} aIdx={aIdx} bIdx={bIdx} onA={pickA} onB={pickB} hygieneCount={hygieneCount} /> : null}
      <main className="wrap">
        <div aria-live="polite">
          {error ? (
            <div className="state-box" role="alert">
              <h1 className="view-title" style={{ marginTop: 0 }}>Bundle failed to load</h1>
              <p className="muted">Could not load <span className="mono">data/bundle.json</span>: {error}</p>
              <p className="muted">Generate it with <span className="mono">runlens build-bundle --fixtures fixtures/ --out web/public/data/bundle.json</span>, then reload.</p>
              <button type="button" className="pill active" onClick={() => location.reload()}>Retry</button>
            </div>
          ) : !bundle ? (
            <div className="state-box" role="status"><p className="eyebrow">Loading bundle</p><p className="muted">Reading recorded runs, hygiene audit, and storage receipt from data/bundle.json...</p></div>
          ) : (
            <>
              <div id="panel-0" role="tabpanel" aria-labelledby="tab-0" hidden={view !== 0}>{view === 0 && cmp ? <CompareView bundle={bundle} aIdx={aIdx} bIdx={bIdx} cmp={cmp} onInspect={inspect} escapeTick={escapeTick} /> : null}</div>
              <div id="panel-1" role="tabpanel" aria-labelledby="tab-1" hidden={view !== 1}>{view === 1 && bundle.runs[aIdx] && bundle.runs[bIdx] ? <TimelineView runA={bundle.runs[aIdx]!} runB={bundle.runs[bIdx]!} tasks={bundle.tasks} focusedTaskId={focusedTask} onFocusedTask={setFocusedTask} /> : null}</div>
              <div id="panel-2" role="tabpanel" aria-labelledby="tab-2" hidden={view !== 2}>{view === 2 ? <ProfilerView bundle={bundle} escapeTick={escapeTick} /> : null}</div>
              <div id="panel-3" role="tabpanel" aria-labelledby="tab-3" hidden={view !== 3}>{view === 3 ? <HygieneView bundle={bundle} escapeTick={escapeTick} /> : null}</div>
              {view === 0 && !cmp ? <div className="state-box"><p className="muted">Bundle has no comparable runs.</p></div> : null}
            </>
          )}
        </div>
        <footer className="site">
          runlens - offline recorded traces (sanitized fixtures), measured backend evidence where labeled, modeled projections where labeled. Keyboard: 1-4 switch views, j/k step rows/spans, Esc closes drawings and selections.
          {bundle ? <span className="mono"> · generated_by: {bundle.generated_by}</span> : null}
        </footer>
      </main>
    </>
  );
}
