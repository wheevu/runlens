import { useMemo, useState, type ReactNode } from "react";
import type { Bundle, Task } from "../types";
import ProofDrawer from "./ProofDrawer";
function words(text: string) { return text.toLowerCase().replace(/[^a-z0-9_ ]/g, " ").split(/\s+/).filter(Boolean); }
function Highlighted({ a, b, kind }: { a: string; b: string; kind: "bad" | "warn" }) {
  const bWords = new Set(words(b));
  return <>{a.split(/(\s+)/).map((tok, i) => bWords.has(tok.toLowerCase().replace(/[^a-z0-9_]/g, "")) && /[a-z0-9]/i.test(tok) ? <mark key={i} className={kind === "bad" ? "hl-bad" : "hl-warn"}>{tok}</mark> : <span key={i}>{tok}</span>)}</>;
}
export default function HygieneView({ bundle, escapeTick }: { bundle: Bundle; escapeTick: number }) {
  const h = bundle.hygiene;
  const [remediated, setRemediated] = useState(false);
  const [sel, setSel] = useState<{ title: string; a: Task | undefined; b: Task | undefined; score: number | null; kind: "bad" | "warn"; note: string } | null>(null);
  const byId = useMemo(() => new Map([...bundle.tasks, ...bundle.train_tasks].map((t) => [t.task_id, t])), [bundle]);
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
  const leakList = (checks?.train_eval_leakage ?? []).map((l, i) => (
    <button key={i} type="button" className="finding" aria-expanded={sel?.title === `Leakage ${l.eval_task_id}`} onClick={() => setSel({ title: `Leakage ${l.eval_task_id}`, a: byId.get(l.eval_task_id), b: byId.get(l.train_task_id), score: l.score, kind: "bad", note: `${l.kind} overlap between eval ${l.eval_task_id} and train ${l.train_task_id}. Jaccard ${l.score.toFixed(2)}. Contaminated eval items inflate scores; exclude the eval item.` })}>
      <span className="badge bad">BLOCKER</span><span><span className="task-id">{l.eval_task_id}</span> ≈ <span className="task-id">{l.train_task_id}</span> · score {l.score.toFixed(2)} · {l.kind}</span>
    </button>
  ));
  const nearList = (checks?.near_duplicates ?? []).map((d, i) => (
    <button key={i} type="button" className="finding" aria-expanded={sel?.title === `Near duplicate ${d.task_ids.join(" / ")}`} onClick={() => setSel({ title: `Near duplicate ${d.task_ids.join(" / ")}`, a: byId.get(d.task_ids[0] ?? ""), b: byId.get(d.task_ids[1] ?? ""), score: d.score, kind: "warn", note: `Near-duplicate pair inside eval (5-word shingle Jaccard ${d.score.toFixed(2)}). Double-counts one skill and effectively shrinks the eval set; keep one.` })}>
      <span className="badge warn">WARNING</span><span>{d.task_ids.map((id) => <span key={id} className="task-id">{id}</span>).reduce<ReactNode[]>((acc, n, j) => [...acc, ...(j ? [" ≈ "] : []), n], [])} · score {d.score.toFixed(2)}</span>
    </button>
  ));
  const schemaList = (checks?.schema_and_licensing ?? []).map((s, i) => (
    <div key={i} className="finding" style={{ cursor: "default" }}><span className={`badge ${s.severity === "warning" ? "warn" : "bad"}`}>{s.severity.toUpperCase()}</span><span><span className="task-id">{s.task_id}</span> · {s.issue}</span></div>
  ));
  const exactList = ((checks?.exact_duplicates ?? []) as unknown[]).map((d, i) => <div key={i} className="finding"><span className="badge bad">BLOCKER</span><span>{JSON.stringify(d)}</span></div>);
  const flakeList = ((checks?.seed_flakiness ?? []) as unknown[]).map((d, i) => <div key={i} className="finding"><span className="badge warn">FLAKY</span><span>{JSON.stringify(d)}</span></div>);
  return (
    <section aria-label="Eval hygiene audit">
      <h1 className="view-title">Eval Hygiene</h1>
      <p className="view-sub">Dataset audit catching planted train/test leakage, near-duplicates, and licensing gaps before they invalidate benchmark claims. Click a leakage or near-duplicate finding for a side-by-side prompt comparison.</p>
      <div className="summary-strip" role="status" aria-label="Hygiene summary">
        <div className="metric"><div className="eyebrow">Eval tasks</div><div className="kpi-value" style={{ fontSize: 24 }}>{remaining}<span className="muted" style={{ fontSize: 15 }}>/{bundle.tasks.length}</span></div><div className="secondary">{remediated ? "after remediation" : "raw fixture"}</div></div>
        <div className="metric"><div className="eyebrow">Train ref tasks</div><div className="kpi-value" style={{ fontSize: 24 }}>{h?.counts.train_tasks ?? bundle.train_tasks.length}</div></div>
        <div className="metric"><div className="eyebrow">Blockers</div><div className="kpi-value num" style={{ fontSize: 24, color: blockers ? "var(--bad)" : "var(--good)" }}>{blockers}</div></div>
        <div className="metric"><div className="eyebrow">Warnings</div><div className="kpi-value num" style={{ fontSize: 24, color: warnings ? "var(--warn)" : "var(--ink)" }}>{warnings}</div></div>
        <div className="metric"><div className="eyebrow">CI gate verdict</div><div className="kpi-value" style={{ fontSize: 24, color: verdict === "pass" ? "var(--good)" : "var(--bad)" }}>{verdict.toUpperCase()}</div></div>
      </div>
      <div className="panel" style={{ display: "flex", gap: 14, alignItems: "center", flexWrap: "wrap" }}>
        <button type="button" className="pill" aria-pressed={remediated} onClick={() => setRemediated(!remediated)}>Simulate clean remediation</button>
        <span className="muted" style={{ fontSize: 13.5 }}>Exclude T-018 (leakage) and T-019 (near-duplicate) + patch T-020 license. {remediated ? <><strong style={{ color: "var(--good)" }}>Gate flips to PASS - 18/20 clean eval tasks remain.</strong></> : "Raw fixture gate is FAIL until applied."}</span>
      </div>
      <div className="panel">
        <h2 className="section-title">Grouped findings</h2>
        {group("Train/Eval Leakage", leakList.length ? leakList : null, "No leakage detected.")}
        {group("Near Duplicates", nearList.length ? nearList : null, "No near-duplicates detected.")}
        {group("Exact Duplicates", exactList.length ? exactList : null, "No exact duplicates (SHA-256 of normalized prompt) detected.")}
        {group("Schema & Licensing", schemaList.length ? schemaList : null, "All tasks carry required fields and a license tag.")}
        {group("Seed Flakiness", flakeList.length ? flakeList : null, "No flaky-seed task (pass on one seed, fail on another) detected.")}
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
          <p className="mono muted" style={{ marginTop: 10, fontSize: 11.5 }}>sha256 A: {sel.a ? (bundle.fixtures_hashes[sel.a.task_id] ?? "-") : "-"} · sha256 B: {sel.b ? (bundle.fixtures_hashes[sel.b.task_id] ?? "-") : "-"}</p>
        </div>
      ) : null}
      <ProofDrawer title="Proof: CLI command + hygiene receipt" proof={bundle.proof?.hygiene} escapeTick={escapeTick} />
    </section>
  );
}
