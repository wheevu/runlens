import { ArrowRight } from "./Icons";

const PILLARS = [
  { num: "01", title: "Diff", desc: "Compare two runs on the same manifest; fail on any regression or coverage loss." },
  { num: "02", title: "Trace", desc: "Inspect aligned tool calls, QA gate catches, and memory-pacing waits." },
  { num: "03", title: "Storage", desc: "Measured local JSONL vs Parquet/DuckDB latency plus CoW disk scaling." },
  { num: "04", title: "Hygiene", desc: "Flag train/eval leakage, near-duplicates, and missing task licenses." },
];

export default function FirstPrinciplesBanner({
  view,
  collapsed,
  onToggleCollapse,
  onView,
  onStartTour,
}: {
  view: number;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onView: (n: number) => void;
  onStartTour: () => void;
}) {
  if (collapsed) {
    return (
      <div className="brief-collapsed">
        <span className="brief-collapsed-text">
          <strong>runlens</strong>: offline agent run diffing, span tracing, storage profiling, and eval hygiene.
        </span>
        <div className="brief-actions">
          <button type="button" className="brief-link" onClick={onStartTour}>Guided tour</button>
          <button type="button" className="brief-link" onClick={onToggleCollapse}>Show overview</button>
        </div>
      </div>
    );
  }

  return (
    <section className="brief" aria-label="What runlens is">
      <div className="brief-head">
        <div>
          <h1 className="brief-title">Verify agent runs from first principles.</h1>
          <p className="brief-lead">
            Coding-agent changes regress quietly. <code>runlens</code> compares two recorded runs task-for-task,
            traces where time and memory went, and audits the eval set before a number is trusted.
          </p>
        </div>
        <div className="brief-actions">
          <button type="button" className="brief-tour-btn" onClick={onStartTour}>
            Guided tour <ArrowRight size={12} />
          </button>
          <button type="button" className="brief-link" onClick={onToggleCollapse}>Hide</button>
        </div>
      </div>

      <div className="brief-grid">
        {PILLARS.map((p, idx) => (
          <button
            key={p.num}
            type="button"
            className={`brief-card${view === idx ? " is-active" : ""}`}
            onClick={() => onView(idx)}
          >
            <div className="brief-card-top">
              <span className="brief-num">{p.num}</span>
              <span className="brief-card-title">{p.title}</span>
            </div>
            <p className="brief-card-desc">{p.desc}</p>
          </button>
        ))}
      </div>
    </section>
  );
}
