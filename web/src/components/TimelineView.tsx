import { useEffect, useMemo, useState } from "react";
import { fmtMs, shortRun, type Run, type Span, type Task } from "../types";
import { RunToolbar } from "./Masthead";
export const SPAN_STYLE: Record<string, { fill: string; stroke: string }> = {
  context_lookup: { fill: "#172230", stroke: "#85afdc" },
  model_call: { fill: "#211b2e", stroke: "#b4a2e3" },
  code_edit: { fill: "#1c2128", stroke: "#cad0dc" },
  test_exec: { fill: "#15241d", stroke: "#86c5a2" },
  qa_gate: { fill: "#272015", stroke: "#d9b46a" },
  retry_recovery: { fill: "#2a1a1a", stroke: "#e3847d" },
  resource_wait: { fill: "#1a1e26", stroke: "#7c8698" },
};
const NOTES: Record<string, string> = {
  "T-004": "QA gate catch and recovery: the patch passed unit tests, but the independent QA gate flagged an unguarded edge-case defect. The retry_recovery span rolls back to the checkpoint, the revised patch applies, tests rerun, and QA approves. This is the failure-then-fix path that only an independent gate catches.",
  "T-009": "Parallel memory-pressure throttling: in the baseline the unpaced parallel build thrashes unified memory and times out. In the optimized run an explicit resource_wait admission span paces the build before it starts, so the same task passes cleanly with bounded RAM pressure.",
  "T-015": "Context-budget regression: with a 6k context budget the cross-file contract is packed and the task passes. With a tight 2k budget, context_lookup drops the dependent header/schema file, the patch compiles against the wrong contract, and test_exec fails. Truncation cost is paid in correctness, not just latency.",
};
interface Sel { runLabel: string; taskId: string; span: Span }
const W = 920, LABEL_W = 132, H_BATCH = 300, H_SINGLE = 210;
function ticks(maxMs: number) {
  const step = maxMs <= 20000 ? 5000 : maxMs <= 60000 ? 10000 : 20000;
  const out: number[] = []; for (let t = 0; t <= maxMs; t += step) out.push(t); return out;
}
export default function TimelineView({ runA, runB, runs, aIdx, bIdx, onA, onB, onSwap, tasks, focusedTaskId, onFocusedTask }: { runA: Run; runB: Run; runs: Run[]; aIdx: number; bIdx: number; onA: (n: number) => void; onB: (n: number) => void; onSwap: () => void; tasks: Task[]; focusedTaskId: string; onFocusedTask: (id: string) => void }) {
  const [mode, setMode] = useState<"batch" | "single">(focusedTaskId ? "single" : "batch");
  const [sel, setSel] = useState<Sel | null>(null);
  const [dimKind, setDimKind] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1);
  useEffect(() => { if (focusedTaskId) { setMode("single"); } }, [focusedTaskId]);
  const rec = (run: Run, id: string) => run.records.find((r) => r.task_id === id);
  const ra = rec(runA, focusedTaskId), rb = rec(runB, focusedTaskId);
  const norm = (s: Span, r: RunRecordLike) => ({ ...s, start_ms: s.start_ms - r.start_ms, end_ms: s.end_ms - r.start_ms });
  const flat = useMemo<Sel[]>(() => {
    const out: Sel[] = [];
    if (mode === "single") {
      const raRec = runA.records.find((r) => r.task_id === focusedTaskId);
      const rbRec = runB.records.find((r) => r.task_id === focusedTaskId);
      if (raRec) raRec.spans.forEach((s) => out.push({ runLabel: shortRun(runA), taskId: focusedTaskId, span: norm(s, raRec) }));
      if (rbRec) rbRec.spans.forEach((s) => out.push({ runLabel: shortRun(runB), taskId: focusedTaskId, span: norm(s, rbRec) }));
    } else {
      runB.records.forEach((r) => r.spans.forEach((s) => out.push({ runLabel: shortRun(runB), taskId: r.task_id, span: s })));
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runA, runB, mode, focusedTaskId]);
  useEffect(() => {
    let pick: Sel | undefined;
    if (mode === "single") {
      const bSpans = flat.filter((f) => f.runLabel === shortRun(runB));
      const pool = bSpans.length ? bSpans : flat;
      pick = pool.find((f) => f.span.kind === "qa_gate") ?? pool.find((f) => f.span.kind === "retry_recovery") ?? pool.find((f) => f.span.kind === "resource_wait") ?? pool[0];
    } else {
      pick = flat.find((f) => f.taskId === focusedTaskId) ?? flat[0];
    }
    setSel(pick ?? null);
  }, [focusedTaskId, mode, runB.run_id, flat]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.tagName === "INPUT" || el.tagName === "SELECT" || el.tagName === "TEXTAREA") return;
      if (e.key === "Escape") { setSel(null); setDimKind(null); return; }
      if (e.key === "j" || e.key === "ArrowDown" || e.key === "k" || e.key === "ArrowUp") {
        e.preventDefault();
        const dir = e.key === "j" || e.key === "ArrowDown" ? 1 : -1;
        setSel((cur) => {
          const idx = cur ? flat.findIndex((f) => f.span.span_id === cur.span.span_id && f.taskId === cur.taskId && f.runLabel === cur.runLabel) : -1;
          return flat[Math.max(0, Math.min(flat.length - 1, idx + dir))] ?? null;
        });
      }
    };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, [flat]);
  const maxMs = mode === "single" ? Math.max(ra ? ra.end_ms - ra.start_ms : 0, rb ? rb.end_ms - rb.start_ms : 0, 1) : Math.max(...runB.records.map((r) => r.end_ms), 1);
  const effectiveMax = Math.min(maxMs, maxMs / Math.max(zoom, 0.001));
  const pos = (ms: number) => LABEL_W + (ms / maxMs) * (W - LABEL_W - 16) * zoom;
  const grid = ticks(maxMs).filter((t) => t <= effectiveMax);
  const bar = (s: Span, runLabel: string, taskId: string, y: number, h = 20) => {
    const st = SPAN_STYLE[s.kind] ?? SPAN_STYLE.context_lookup!;
    const left = pos(s.start_ms), width = Math.max(3, pos(s.end_ms) - left);
    const dim = dimKind !== null && dimKind !== s.kind;
    const isSel = sel?.span.span_id === s.span_id && sel.taskId === taskId && sel.runLabel === runLabel;
    return (
      <g key={`${runLabel}-${taskId}-${s.span_id}-${s.start_ms}`} className={`span-bar ${dim ? "dim" : ""}`}>
        {s.kind === "resource_wait" ? <defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill={st.fill} /><line x1="0" y1="0" x2="0" y2="6" stroke={st.stroke} strokeWidth="1.5" /></pattern></defs> : null}
        <rect x={left} y={y} width={width} height={h} rx={3} fill={s.kind === "resource_wait" ? "url(#hatch)" : st.fill} stroke={isSel ? "var(--ink)" : st.stroke} strokeWidth={isSel ? 2 : 1} tabIndex={0} role="button"
          aria-label={`${s.span_id} ${s.kind} ${s.label}: ${fmtMs(s.start_ms)} to ${fmtMs(s.end_ms)}`}
          onClick={() => setSel({ runLabel, taskId, span: s })}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSel({ runLabel, taskId, span: s }); } }} />
        {width >= 64 ? <text className="span-label" x={left + 5} y={y + h / 2 + 3.5}>{s.label.length > 22 ? `${s.label.slice(0, 21)}...` : s.label}</text> : null}
        <title>{`${s.span_id}, ${s.kind}, ${s.label} (${fmtMs(s.start_ms)} to ${fmtMs(s.end_ms)})`}</title>
      </g>
    );
  };
  const workers = Array.from(new Set(runB.records.map((r) => r.worker_id))).sort();
  return (
    <section aria-label="Trace timeline">
      <div className="view-header">
        <div className="view-header-copy">
          <h1 className="view-title">Trace Timeline</h1>
          <p className="view-sub">Aligned spans for a batch or a single task, with Run A and Run B comparable side by side.</p>
        </div>
        <RunToolbar runs={runs} aIdx={aIdx} bIdx={bIdx} onA={onA} onB={onB} onSwap={onSwap} />
      </div>
      <div className="filter-bar">
        <div className="segmented" role="group" aria-label="Timeline mode">
          <button type="button" aria-pressed={mode === "batch"} onClick={() => setMode("batch")}>Batch</button>
          <button type="button" aria-pressed={mode === "single"} onClick={() => setMode("single")}>Deep Dive</button>
        </div>
        <label className="muted task-select-label">Task{" "}
          <select aria-label="Task" value={focusedTaskId} onChange={(e) => { onFocusedTask(e.target.value); setMode("single"); }}>
            {tasks.map((t) => <option key={t.task_id} value={t.task_id}>{t.task_id} - {t.title}</option>)}
          </select>
        </label>
        <span className="spacer" />
        <span className="segmented" role="group" aria-label="Zoom">
          {[1, 2, 4].map((z) => <button key={z} type="button" aria-pressed={zoom === z} onClick={() => setZoom(z)}>{z}x</button>)}
          <button type="button" aria-pressed={zoom === 1} onClick={() => setZoom(1)}>Fit</button>
        </span>
      </div>
      <div className="legend" aria-label="Span kind legend. Activate to dim other kinds.">
        {Object.entries(SPAN_STYLE).map(([kind, st]) => (
          <button key={kind} type="button" className="legend-chip" aria-pressed={dimKind === kind} onClick={() => setDimKind(dimKind === kind ? null : kind)}>
            <span className="legend-dot" style={{ background: st.stroke }} />{kind}
          </button>
        ))}
        {dimKind ? <button type="button" className="legend-chip" onClick={() => setDimKind(null)}>Clear highlight</button> : null}
      </div>
      <div className="timeline-layout" data-tour="timeline">
        <div className="panel" style={{ overflowX: "auto", padding: 12 }}>
          <svg viewBox={`0 0 ${W} ${mode === "batch" ? H_BATCH : H_SINGLE}`} width="100%" style={{ minWidth: 640, display: "block" }} role="img" aria-label={mode === "batch" ? "Batch worker swimlanes" : `Single task ${focusedTaskId} Run A versus Run B`}>
            {grid.map((t) => <g key={t}><line x1={pos(t)} y1={28} x2={pos(t)} y2={(mode === "batch" ? H_BATCH : H_SINGLE) - 24} stroke="var(--line)" /><text className="axis-label timeline-axis" x={pos(t)} y={16} textAnchor="middle">{Math.round(t / 1000)}s</text></g>)}
            {mode === "batch" ? workers.map((w, wi) => {
              const y = 36 + wi * ((H_BATCH - 70) / Math.max(workers.length, 1));
              const recs = runB.records.filter((r) => r.worker_id === w);
              return (
                <g key={w}>
                  <text className="lane-label" x={4} y={y + 22}>{w}</text>
                  {recs.map((r) => <g key={r.task_id}>{r.spans.map((s) => bar(s, shortRun(runB), r.task_id, y + 4, 17))}</g>)}
                </g>
              );
            }) : (
              <>
                <text className="lane-label" x={4} y={52}>{shortRun(runA)} (A)</text>
                <text className="axis-label" x={4} y={68}>{ra ? `started @ ${(ra.start_ms / 1000).toFixed(1)}s` : "missing"}</text>
                <text className="lane-label" x={4} y={136}>{shortRun(runB)} (B)</text>
                <text className="axis-label" x={4} y={152}>{rb ? `started @ ${(rb.start_ms / 1000).toFixed(1)}s` : "missing"}</text>
                {(ra?.spans ?? []).map((s) => bar(norm(s, ra!), shortRun(runA), focusedTaskId, 42, 26))}
                {(rb?.spans ?? []).map((s) => bar(norm(s, rb!), shortRun(runB), focusedTaskId, 126, 26))}
                {!ra && !rb ? <text className="axis-label" x={LABEL_W} y={90}>No recorded spans for {focusedTaskId} in either run.</text> : null}
              </>
            )}
          </svg>
          <p className="muted chart-note">{mode === "single" ? `${focusedTaskId}: A ${ra ? `${ra.status}, ${fmtMs(ra.duration_ms)}, ${ra.retries} retries` : "missing"}, B ${rb ? `${rb.status}, ${fmtMs(rb.duration_ms)}, ${rb.retries} retries` : "missing"}` : `${shortRun(runB)} workers ${workers.join(", ")}`}.</p>
        </div>
        <aside className="panel inspector" aria-live="polite" aria-label="Span inspector">
          <span className="eyebrow">Span inspector</span>
          {sel ? (
            <>
              <h2 className="section-title" style={{ marginTop: 8 }}>{sel.span.label}</h2>
              <div className="muted inspector-sub"><span>{sel.taskId}</span><span className="sep-dot" aria-hidden="true" /><span>{sel.runLabel}</span></div>
              <dl>
                <dt>span_id</dt><dd className="mono">{sel.span.span_id}</dd>
                <dt>kind</dt><dd>{sel.span.kind}</dd>
                <dt>tool</dt><dd className="mono">{sel.span.tool}</dd>
                <dt>status</dt><dd>{sel.span.status}</dd>
                <dt>exit_code</dt><dd className="num">{sel.span.exit_code ?? "-"}</dd>
                <dt>window</dt><dd className="num">{fmtMs(sel.span.start_ms)} to {fmtMs(sel.span.end_ms)} ({fmtMs(sel.span.end_ms - sel.span.start_ms)})</dd>
                <dt>disk_delta</dt><dd className="num">{sel.span.disk_delta_mb.toFixed(2)} MB</dd>
              </dl>
              <p style={{ fontSize: 13.5 }}>{sel.span.summary}</p>
              <button type="button" className="pill" onClick={() => setSel(null)}>Clear selection (Esc)</button>
            </>
          ) : (
            <p className="muted" style={{ marginTop: 12 }}>Select a span to inspect its id, kind, tool, status, exit code, window, and disk delta. Try {["T-004", "T-009", "T-015"].map((id) => <button key={id} type="button" className="task-id" style={{ marginLeft: 4 }} onClick={() => { onFocusedTask(id); setMode("single"); }}>{id}</button>)} for hero traces.</p>
          )}
          {NOTES[focusedTaskId] ? <div className="note"><strong>Engineering Note - {focusedTaskId}</strong>{NOTES[focusedTaskId]}</div> : null}
        </aside>
      </div>
    </section>
  );
}
type RunRecordLike = { start_ms: number };
