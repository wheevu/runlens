import { useEffect, useLayoutEffect, useState } from "react";
import { ArrowRight } from "./Icons";

export interface TourStep {
  view: number;
  selector: string;
  title: string;
  body: string;
  focusTask?: string;
}

export const TOUR_STEPS: TourStep[] = [
  {
    view: 0,
    selector: '[data-tour="runs"]',
    title: "Same manifest, two runs",
    body: "Switch Run A and Run B here. Success rate, P95 latency, makespan, and workspace disk all compare the exact same task set.",
  },
  {
    view: 0,
    selector: '[data-tour="table"]',
    title: "Regressions and QA catches",
    body: "The gate fails on any regression or coverage drop. Click any row, such as T-004, to jump directly into its span timeline.",
  },
  {
    view: 1,
    selector: '[data-tour="timeline"]',
    title: "Aligned span timeline",
    body: "Run A and Run B sit side by side for one task. Click any bar to inspect the tool call, exit code, retry path, and disk delta.",
    focusTask: "T-004",
  },
  {
    view: 2,
    selector: '[data-tour="storage"]',
    title: "Measured vs modeled",
    body: "Local DuckDB and Parquet query timings are measured on disk; scroll below for the interactive CoW workspace scaling model.",
  },
  {
    view: 3,
    selector: '[data-tour="hygiene"]',
    title: "Audit before claiming a win",
    body: "Flip remediation to exclude leaked eval item T-018 and near-duplicate T-019, watching the CI gate turn from FAIL to PASS.",
  },
];

interface Rect {
  top: number;
  left: number;
  width: number;
  height: number;
}

export default function LandingTour({
  step,
  onStep,
  onClose,
}: {
  step: number;
  onStep: (next: number) => void;
  onClose: () => void;
}) {
  const current = TOUR_STEPS[step];
  const [rect, setRect] = useState<Rect | null>(null);

  useLayoutEffect(() => {
    if (!current) return;
    let raf = 0;

    const measure = () => {
      const el = document.querySelector(current.selector);
      if (!el) {
        setRect(null);
        return;
      }
      const r = el.getBoundingClientRect();
      setRect({
        top: Math.max(8, r.top - 6),
        left: Math.max(8, r.left - 6),
        width: Math.min(window.innerWidth - 16, r.width + 12),
        height: Math.min(window.innerHeight - 16, r.height + 12),
      });
    };

    const target = document.querySelector(current.selector);
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    const timer = window.setTimeout(measure, 120);
    raf = requestAnimationFrame(measure);

    const onReflow = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(measure);
    };
    window.addEventListener("resize", onReflow);
    window.addEventListener("scroll", onReflow, true);
    return () => {
      window.clearTimeout(timer);
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", onReflow);
      window.removeEventListener("scroll", onReflow, true);
    };
  }, [current, step]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); onClose(); }
      else if (e.key === "ArrowRight") {
        e.preventDefault();
        if (step < TOUR_STEPS.length - 1) onStep(step + 1);
        else onClose();
      } else if (e.key === "ArrowLeft" && step > 0) {
        e.preventDefault();
        onStep(step - 1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step, onStep, onClose]);

  if (!current) return null;

  const vw = typeof window !== "undefined" ? window.innerWidth : 1200;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  const cardW = Math.min(340, vw - 24);
  const placeAbove = rect ? rect.top + rect.height + 190 > vh && rect.top > 190 : false;
  const cardTop = rect
    ? placeAbove
      ? Math.max(16, rect.top - 178)
      : Math.min(vh - 186, rect.top + rect.height + 14)
    : Math.max(80, vh / 2 - 90);
  const cardLeft = rect
    ? Math.max(12, Math.min(vw - cardW - 12, rect.left + Math.min(rect.width / 2, 180) - cardW / 2))
    : Math.max(12, (vw - cardW) / 2);

  const isLast = step === TOUR_STEPS.length - 1;

  return (
    <div className="tour-layer" role="dialog" aria-modal="false" aria-label={`Guided tour step ${step + 1} of ${TOUR_STEPS.length}`}>
      {rect ? (
        <div
          className="tour-spotlight"
          style={{ top: rect.top, left: rect.left, width: rect.width, height: rect.height }}
          onClick={onClose}
        />
      ) : (
        <div className="tour-backdrop" onClick={onClose} />
      )}

      <div
        className={`tour-card${placeAbove ? " is-above" : " is-below"}`}
        style={{ top: cardTop, left: cardLeft, width: cardW }}
      >
        <div className="tour-head">
          <span className="tour-step">{String(step + 1).padStart(2, "0")} / {String(TOUR_STEPS.length).padStart(2, "0")}</span>
          <button type="button" className="tour-skip" onClick={onClose}>Skip</button>
        </div>
        <h3 className="tour-title">{current.title}</h3>
        <p className="tour-body">{current.body}</p>
        <div className="tour-foot">
          <button type="button" className="tour-btn" disabled={step === 0} onClick={() => onStep(step - 1)}>Back</button>
          <button
            type="button"
            className="tour-btn is-primary"
            onClick={() => (isLast ? onClose() : onStep(step + 1))}
          >
            {isLast ? "Done" : <>Next <ArrowRight size={12} /></>}
          </button>
        </div>
      </div>
    </div>
  );
}
