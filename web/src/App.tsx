import { useEffect, useMemo, useState } from "react";
import Masthead from "./components/Masthead";
import FirstPrinciplesBanner from "./components/FirstPrinciplesBanner";
import LandingTour, { TOUR_STEPS } from "./components/LandingTour";
import CompareView from "./components/CompareView";
import TimelineView from "./components/TimelineView";
import ProfilerView from "./components/ProfilerView";
import HygieneView from "./components/HygieneView";
import { resolveComparison } from "./compare";
import { type Bundle, type CompareReceipt } from "./types";

const TOUR_STORAGE_KEY = "runlens.tour.done.v1";
const BRIEF_STORAGE_KEY = "runlens.brief.collapsed.v1";

export default function App() {
  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState(0);
  const [aIdx, setA] = useState(0);
  const [bIdx, setB] = useState(1);
  const [focusedTask, setFocusedTask] = useState("T-004");
  const [escapeTick, setEscapeTick] = useState(0);
  const [briefCollapsed, setBriefCollapsed] = useState<boolean>(() => {
    try { return localStorage.getItem(BRIEF_STORAGE_KEY) === "1"; } catch { return false; }
  });
  const [tourStep, setTourStep] = useState<number | null>(null);

  useEffect(() => {
    let alive = true;
    fetch(`${import.meta.env.BASE_URL}data/bundle.json`)
      .then((r) => { if (!r.ok) throw new Error(`bundle.json HTTP ${r.status}`); return r.json() as Promise<Bundle>; })
      .then((b) => { if (alive) setBundle(b); })
      .catch((e: unknown) => { if (alive) setError(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, []);

  // Launch the interactive landing tour once for first-time visitors after the bundle renders.
  useEffect(() => {
    if (!bundle) return;
    try {
      if (localStorage.getItem(TOUR_STORAGE_KEY)) return;
    } catch {
      return;
    }
    const t = window.setTimeout(() => setTourStep(0), 520);
    return () => window.clearTimeout(t);
  }, [bundle]);

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (tourStep !== null) return;
      const el = e.target as HTMLElement;
      if (e.key === "Escape") { setEscapeTick((t) => t + 1); return; }
      if (el.tagName === "INPUT" || el.tagName === "SELECT" || el.tagName === "TEXTAREA") return;
      if (["1", "2", "3", "4"].includes(e.key)) setView(Number(e.key) - 1);
    };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, [tourStep]);

  const comparison = useMemo((): { cmp: CompareReceipt | null; error: string | null } => {
    if (!bundle || !bundle.runs[aIdx] || !bundle.runs[bIdx]) return { cmp: null, error: null };
    try {
      return { cmp: resolveComparison(bundle, bundle.runs[aIdx]!, bundle.runs[bIdx]!), error: null };
    } catch (e: unknown) {
      return { cmp: null, error: e instanceof Error ? e.message : String(e) };
    }
  }, [bundle, aIdx, bIdx]);

  const cmp = comparison.cmp;
  const hygieneCount = bundle?.hygiene?.counts.issues_total ?? 0;
  const pickA = (n: number) => { setA(n); if (n === bIdx) setB(aIdx); };
  const pickB = (n: number) => { setB(n); if (n === aIdx) setA(bIdx); };
  const swap = () => { const a = aIdx; setA(bIdx); setB(a); };
  const inspect = (id: string) => { setFocusedTask(id); setView(1); };

  const toggleBrief = () => {
    setBriefCollapsed((prev) => {
      const next = !prev;
      try { localStorage.setItem(BRIEF_STORAGE_KEY, next ? "1" : "0"); } catch {}
      return next;
    });
  };

  const goTourStep = (next: number) => {
    const target = TOUR_STEPS[next];
    if (!target) {
      closeTour();
      return;
    }
    if (target.focusTask) setFocusedTask(target.focusTask);
    setView(target.view);
    setTourStep(next);
  };

  const startTour = () => {
    setView(0);
    setTourStep(0);
  };

  const closeTour = () => {
    setTourStep(null);
    try { localStorage.setItem(TOUR_STORAGE_KEY, "1"); } catch {}
  };

  return (
    <>
      {bundle ? <Masthead view={view} onView={setView} hygieneCount={hygieneCount} onStartTour={startTour} /> : null}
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
              <FirstPrinciplesBanner
                view={view}
                collapsed={briefCollapsed}
                onToggleCollapse={toggleBrief}
                onView={setView}
                onStartTour={startTour}
              />
              <div id="panel-0" role="tabpanel" aria-labelledby="tab-0" hidden={view !== 0}>
                {view === 0 && comparison.error ? (
                  <div className="state-box" role="alert">
                    <h2 className="view-title" style={{ marginTop: 0 }}>Comparison unavailable</h2>
                    <p className="muted">{comparison.error}</p>
                  </div>
                ) : view === 0 && cmp ? (
                  <CompareView bundle={bundle} aIdx={aIdx} bIdx={bIdx} cmp={cmp} onInspect={inspect} escapeTick={escapeTick} onA={pickA} onB={pickB} onSwap={swap} />
                ) : null}
              </div>
              <div id="panel-1" role="tabpanel" aria-labelledby="tab-1" hidden={view !== 1}>{view === 1 && bundle.runs[aIdx] && bundle.runs[bIdx] ? <TimelineView runA={bundle.runs[aIdx]!} runB={bundle.runs[bIdx]!} runs={bundle.runs} aIdx={aIdx} bIdx={bIdx} onA={pickA} onB={pickB} onSwap={swap} tasks={bundle.tasks} focusedTaskId={focusedTask} onFocusedTask={setFocusedTask} /> : null}</div>
              <div id="panel-2" role="tabpanel" aria-labelledby="tab-2" hidden={view !== 2}>{view === 2 ? <ProfilerView bundle={bundle} escapeTick={escapeTick} /> : null}</div>
              <div id="panel-3" role="tabpanel" aria-labelledby="tab-3" hidden={view !== 3}>{view === 3 ? <HygieneView bundle={bundle} escapeTick={escapeTick} /> : null}</div>
              {view === 0 && !cmp && !comparison.error ? <div className="state-box"><p className="muted">Bundle has no comparable runs.</p></div> : null}
            </>
          )}
        </div>
        <footer className="site">
          <span>runlens: offline recorded traces, measured where labeled, modeled where labeled.</span>
          <span className="footer-keys"><kbd>1</kbd>-<kbd>4</kbd> views <span className="sep-dot" aria-hidden="true" /><kbd>j</kbd>/<kbd>k</kbd> step <span className="sep-dot" aria-hidden="true" /><kbd>Esc</kbd> close</span>
        </footer>
      </main>
      {bundle && tourStep !== null ? <LandingTour step={tourStep} onStep={goTourStep} onClose={closeTour} /> : null}
    </>
  );
}
