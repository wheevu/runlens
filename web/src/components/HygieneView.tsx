import { useMemo, useState, type ReactNode } from "react";
import type { Bundle, Task } from "../types";
import ProofDrawer from "./ProofDrawer";
import { CheckCircle, ChevronDown, ChevronRight } from "./Icons";
function words(text: string) { return text.toLowerCase().replace(/[^a-z0-9_ ]/g, " ").split(/\s+/).filter(Boolean); }
function Highlighted({ a, b, kind }: { a: string; b: string; kind: "bad" | "warn" }) {
  const bWords = new Set(words(b));
  return <>{a.split(/(\s+)/).map((tok, i) => bWords.has(tok.toLowerCase().replace(/[^a-z0-9_]/g, "")) && /[a-z0-9]/i.test(tok) ? <mark key={i} className={kind === "bad" ? "hl-bad" : "hl-warn"}>{tok}</mark> : <span key={i}>{tok}</span>)}</>;
}
type SelState = { title: string; a: Task | undefined; b: Task | undefined; score: number | null; kind: "bad" | "warn"; note: string };
export default function HygieneView({ bundle, escapeTick }: { bundle: Bundle; escapeTick: number }) {
  const h = bundle.hygiene;
  const byId = useMemo(() => new Map([...bundle.tasks, ...bundle.train_tasks].map((t) => [t.task_id, t])), [bundle]);
  const [remediated, setRemediated] = useState(false);
  const [sel, setSel] = useState<SelState | null>(() => {
    const first = bundle.hygiene?.checks?.train_eval_leakage?.[0];
    if (!first) return null;
    const m = new Map([...bundle.tasks, ...bundle.train_tasks].map((t) => [t.task_id, t]));
    return { title: `Leakage ${first.eval_task_id}`, a: m.get(first.eval_task_id), b: m.get(first.train_task_id), score: first.score, kind: "bad", note: `${first.kind} overlap between eval ${first.eval_task_id} and train ${first.train_task_id}. Jaccard ${first.score.toFixed(2)}. Contaminated eval items inflate scores; exclude the eval item.` };
  });
  const checks = h?.checks;
  const excluded = new Set(["T-018", "T-019"]);
  const remaining = remediated ? bundle.tasks.filter((t) => !excluded.has(t.task_id)).length : bundle.tasks.length;
  const blockers = remediated ? 0 : (h?.counts.blockers ?? 0);
  const warnings = remediated ? 0 : (h?.counts.warnings ?? 0);
  const verdict = blockers === 0 ? "pass" : "fail";
  const group = (title: string, items: ReactNode, empty: string) => (
    <div key={title} style={{ marginBottom: 18 }}>
      <h3 className="card-title">{title}</h3>
      {items ?? <p className="muted" style={{ fontSize: 13 }}>{empty}</p>}
    </div>
  );
  const taskLabel = (id: string) => byId.get(id)?.title;
  const leakList = (checks?.train_eval_leakage ?? []).map((l, i) => {
    const expanded = sel?.title === `Leakage ${l.eval_task_id}`;
    const title = taskLabel(l.eval_task_id);
    return (
      <button key={i} type="button" className="finding" aria-expanded={expanded} onClick={() => setSel({ title: `Leakage ${l.eval_task_id}`, a: byId.get(l.eval_task_id), b: byId.get(l.train_task_id), score: l.score, kind: "bad", note: `${l.kind} overlap between eval ${l.eval_task_id} and train ${l.train_task_id}. Jaccard ${l.score.toFixed(2)}. Contaminated eval items inflate scores; exclude the eval item.` })}>
        <span className="badge bad">BLOCKER</span>
        {expanded ? <ChevronDown size={15} className="finding-chevron" /> : <ChevronRight size={15} className="finding-chevron" />}
        <span><span className="task-id">{l.eval_task_id}</span>{title ? <span className="finding-title">, {title}</span> : null}<span className="muted"> - train <span className="task-id">{l.train_task_id}</span>, score <span className="num">{l.score.toFixed(2)}</span>, {l.kind}</span></span>
      </button>
    );
  });
  const nearList = (checks?.near_duplicates ?? []).map((d, i) => {
    const expanded = sel?.title === `Near duplicate ${d.task_ids.join(" / ")}`;
    const firstId = d.task_ids[0] ?? "";
    const title = taskLabel(firstId);
    return (
      <button key={i} type="button" className="finding" aria-expanded={expanded} onClick={() => setSel({ title: `Near duplicate ${d.task_ids.join(" / ")}`, a: byId.get(d.task_ids[0] ?? ""), b: byId.get(d.task_ids[1] ?? ""), score: d.score, kind: "warn", note: `Near-duplicate pair inside eval (5-word shingle Jaccard ${d.score.toFixed(2)}). Double-counts one skill and effectively shrinks the eval set; keep one.` })}>
        <span className="badge warn">WARNING</span>
        {expanded ? <ChevronDown size={15} className="finding-chevron" /> : <ChevronRight size={15} className="finding-chevron" />}
        <span>{d.task_ids.map((id, j) => <span key={id}>{j ? <span className="muted"> / </span> : null}<span className="task-id">{id}</span>{j === 0 && title ? <span className="finding-title">, {title}</span> : null}</span>)}<span className="muted"> - score <span className="num">{d.score.toFixed(2)}</span></span></span>
      </button>
    );
  });
  const schemaList = (checks?.schema_and_licensing ?? []).map((s, i) => (
    <div key={i} className="finding" style={{ cursor: "default" }}><span className={`badge ${s.severity === "warning" ? "warn" : "bad"}`}>{s.severity.toUpperCase()}</span><span><span className="task-id">{s.task_id}</span>, {s.issue}</span></div>
  ));
  const exactList = ((checks?.exact_duplicates ?? []) as unknown[]).map((d, i) => <div key={i} className="finding"><span className="badge bad">BLOCKER</span><span>{JSON.stringify(d)}</span></div>);
  const flakeList = ((checks?.seed_flakiness ?? []) as unknown[]).map((d, i) => <div key={i} className="finding"><span className="badge warn">FLAKY</span><span>{JSON.stringify(d)}</span></div>);
  const passing: string[] = [];
  if (!exactList.length) passing.push("Exact duplicates: 0");
  if (!flakeList.length) passing.push("Seed flakiness: 0");
  return (
    <section aria-label="Eval hygiene audit">
      <div className="view-header">
        <div className="view-header-copy">
          <h1 className="view-title">Eval Hygiene</h1>
          <p className="view-sub">Dataset audit catching leakage, near-duplicates, and licensing gaps before they invalidate claims.</p>
        </div>
      </div>
      <div className="remediation-bar" data-tour="hygiene">
        <button type="button" role="switch" aria-checked={remediated} aria-label="Simulate clean remediation" className={`switch ${remediated ? "on" : ""}`} onClick={() => setRemediated(!remediated)}><span className="switch-knob" /></button>
        <span className="remediation-label">Simulate remediation</span>
        <span className="muted" style={{ fontSize: 13 }}>Exclude T-018 (leakage) and T-019 (near-duplicate) + patch T-020 license. {remediated ? <strong style={{ color: "var(--good)" }}>Gate flips to PASS - 18/20 clean eval tasks remain.</strong> : "Raw fixture gate is FAIL until applied."}</span>
      </div>
      <div className="summary-strip" role="status" aria-label="Hygiene summary">
        <div className="metric"><div className="eyebrow">Eval tasks</div><div className="kpi-value" style={{ fontSize: 24 }}>{remaining}<span className="muted" style={{ fontSize: 15 }}>/{bundle.tasks.length}</span></div><div className="secondary">{remediated ? "after remediation" : "raw fixture"}</div></div>
        <div className="metric"><div className="eyebrow">Train ref tasks</div><div className="kpi-value" style={{ fontSize: 24 }}>{h?.counts.train_tasks ?? bundle.train_tasks.length}</div></div>
        <div className="metric"><div className="eyebrow">Blockers</div><div className="kpi-value num" style={{ fontSize: 24, color: blockers ? "var(--bad)" : "var(--good)" }}>{blockers}</div></div>
        <div className="metric"><div className="eyebrow">Warnings</div><div className="kpi-value num" style={{ fontSize: 24, color: warnings ? "var(--warn)" : "var(--ink)" }}>{warnings}</div></div>
        <div className="metric"><div className="eyebrow">CI gate verdict</div><div className="kpi-value" style={{ fontSize: 24, color: verdict === "pass" ? "var(--good)" : "var(--bad)" }}>{verdict.toUpperCase()}</div></div>
      </div>
      <div className="panel">
        <h2 className="section-title">Grouped findings</h2>
        {group("Train/Eval Leakage", leakList.length ? leakList : null, "No leakage detected.")}
        {group("Near Duplicates", nearList.length ? nearList : null, "No near-duplicates detected.")}
        {exactList.length ? group("Exact Duplicates", exactList, "No exact duplicates detected.") : null}
        {group("Schema & Licensing", schemaList.length ? schemaList : null, "All tasks carry required fields and a license tag.")}
        {flakeList.length ? group("Seed Flakiness", flakeList, "No flaky-seed task detected.") : null}
        {passing.length ? (
          <div className="passing-bar" aria-label="Passing checks">
            <span className="passing-title">Passing checks</span>
            {passing.map((p) => <span key={p} className="passing-item"><CheckCircle size={14} />{p}</span>)}
          </div>
        ) : null}
      </div>
      {sel ? (
        <div className="panel" aria-live="polite">
          <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
            <h2 className="section-title">{sel.title} {sel.score !== null ? <span className="badge warn">Jaccard {sel.score.toFixed(2)}</span> : null}</h2>
            <button type="button" className="pill" onClick={() => setSel(null)}>Close comparison</button>
          </div>
          <p className="muted" style={{ fontSize: 13.5 }}>{sel.note} Highlighted words appear in both prompts.</p>
          <div className="diff-cols">
            <div className="diff-panel"><div className="eyebrow" style={{ marginBottom: 8 }}>{sel.a?.task_id ?? "?"} - {sel.a?.title ?? "missing"} ({sel.a?.split ?? ""})</div>{sel.a ? <Highlighted a={sel.a.prompt} b={sel.b?.prompt ?? ""} kind={sel.kind} /> : <span className="muted">Task not present in bundle.</span>}</div>
            <div className="diff-panel"><div className="eyebrow" style={{ marginBottom: 8 }}>{sel.b?.task_id ?? "?"} - {sel.b?.title ?? "missing"} ({sel.b?.split ?? ""})</div>{sel.b ? <Highlighted a={sel.b.prompt} b={sel.a?.prompt ?? ""} kind={sel.kind} /> : <span className="muted">Task not present in bundle.</span>}</div>
          </div>
          <p className="mono muted hash-line" style={{ marginTop: 10, fontSize: 11.5 }}><span>sha256 A: {sel.a ? (bundle.fixtures_hashes[sel.a.task_id] ?? "-") : "-"}</span><span className="sep-dot" aria-hidden="true" /><span>sha256 B: {sel.b ? (bundle.fixtures_hashes[sel.b.task_id] ?? "-") : "-"}</span></p>
        </div>
      ) : null}
      <ProofDrawer title="Proof: CLI command + hygiene receipt" proof={bundle.proof?.hygiene} escapeTick={escapeTick} />
    </section>
  );
}
