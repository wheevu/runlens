import { useMemo, useState } from "react";
import type { Bundle, StorageReceipt } from "../types";
import ProofDrawer from "./ProofDrawer";
const MB = 1024 * 1024;
function barRow(label: string, value: number, max: number, color: string, display: string) {
  const pct = max > 0 ? Math.max(1.5, (value / max) * 100) : 0;
  return (
    <div className="bar-row" key={label}>
      <span>{label}</span>
      <span className="bar-track" role="img" aria-label={`${label}: ${display}`}><span className="bar-fill" style={{ display: "block", width: `${Math.min(100, pct)}%`, background: color }} /></span>
      <span className="num" style={{ textAlign: "right" }}>{display}</span>
    </div>
  );
}
export default function ProfilerView({ bundle, escapeTick }: { bundle: Bundle; escapeTick: number }) {
  const st: StorageReceipt = bundle.storage ?? ({} as StorageReceipt);
  const q = st.query_ms ?? {};
  // query_ms shape: { backend: { query: { p50_ms, p95_ms } } } (storage.py).
  // Representative latency = counts_by_table p50 for that backend.
  const lat = (name: string) => {
    const entry = Object.entries(q).find(([k]) => k.toLowerCase().includes(name))?.[1];
    if (!entry) return null;
    const perQuery = entry.counts_by_table ?? Object.values(entry)[0];
    return perQuery?.p50_ms ?? null;
  };
  const jsonl = lat("jsonl") ?? lat("scan");
  const cold = lat("cold");
  const warm = lat("warm") ?? lat("duckdb");
  const latMax = Math.max(15, jsonl ?? 0, cold ?? 0, warm ?? 0) * 1.15;
  const jsonlMB = (st.disk_bytes_jsonl ?? 0) / MB;
  const parqMB = st.disk_bytes_parquet ? st.disk_bytes_parquet / MB : null;
  const ratio = st.compression_ratio_x ?? (parqMB && jsonlMB ? jsonlMB / parqMB : null);
  const [n, setN] = useState(8);
  const [cacheMB, setCacheMB] = useState(600);
  const ev = useMemo(() => {
    const delta = 18; // MB of per-agent mutable delta on top of shared cache (modeled anchor)
    const naiveGB = (n * cacheMB) / 1024;
    const cowGB = (cacheMB + n * delta) / 1024;
    const rssPer = 0.62; // GB modeled per agent
    const unpacedGB = n * rssPer;
    const thrash = unpacedGB > 16;
    const makespanNaive = 42 + n * 3.1;
    const makespanCow = 18 + n * 1.15;
    return { naiveGB, cowGB, unpacedGB, thrash, makespanNaive, makespanCow };
  }, [n, cacheMB]);
  const line = (f: (x: number) => number, color: string, label: string) => {
    const path = Array.from({ length: 17 }, (_, i) => i).map((i) => `${70 + (i / 16) * 500},${150 - (f(i) / Math.max(1, f(16), f(1))) * 120}`).join(" ");
    return <g key={label}><polyline points={`${70},${150 - (f(1) / Math.max(f(16), f(1))) * 120} ${path.split(" ").slice(1).join(" ")}`} fill="none" stroke={color} strokeWidth={2} /><text className="axis-label" x={580} y={150 - (f(16) / Math.max(f(16), f(1))) * 120 + 4}>{label}</text></g>;
  };
  return (
    <section aria-label="Storage and scaling profiler">
      <h1 className="view-title">Storage &amp; Scaling</h1>
      <p className="view-sub">Measured telemetry storage evidence first, then a clearly labeled model for parallel-agent workspace scaling. The two must never be confused.</p>
      <div className="panel">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <h2 className="section-title">Panel A - Query latency &amp; on-disk footprint</h2>
          <span className="badge good">Measured locally</span>
        </div>
        <p className="muted" style={{ fontSize: 13 }}>Backend: <span className="mono">{st.backend_used ?? "jsonl-scan"}</span> · Provenance: <span className="mono">{st.provenance ?? "-"}</span> · {st.backend_note ?? ""}</p>
        <p className="eyebrow" style={{ margin: "16px 0 8px" }}>Query latency - p50 ms (15 ms interactive SLA dashed)</p>
        {jsonl !== null ? barRow("JSONL scan", jsonl, latMax, "var(--muted)", `${jsonl.toFixed(0)} ms`) : <p className="muted">No JSONL latency recorded in this bundle.</p>}
        {cold !== null ? barRow("Parquet + DuckDB (cold CLI)", cold, latMax, "var(--info)", `${cold.toFixed(0)} ms`) : null}
        {warm !== null ? barRow("Parquet + DuckDB (warm daemon)", warm, latMax, "var(--good)", `${warm.toFixed(0)} ms`) : null}
        {jsonl !== null ? (
          <div className="bar-row" aria-hidden="true" style={{ marginTop: -6 }}>
            <span />
            <span className="bar-track sla-track">
              <span className="sla-mark" style={{ left: `${Math.min(100, (15 / latMax) * 100)}%` }} />
            </span>
            <span className="num muted" style={{ fontSize: 12 }}>15 ms SLA</span>
          </div>
        ) : null}
        <p className="muted" style={{ fontSize: 12.5 }}>Dashed marker: 15 ms interactive SLA target on the same bar scale.</p>
        <p className="eyebrow" style={{ margin: "18px 0 8px" }}>On-disk footprint</p>
        {barRow("JSONL", jsonlMB, Math.max(jsonlMB, parqMB ?? 0), "var(--muted)", `${jsonlMB.toFixed(1)} MB`)}
        {parqMB !== null ? barRow("Hive-partitioned Parquet", parqMB, Math.max(jsonlMB, parqMB), "var(--info)", `${parqMB.toFixed(1)} MB`) : null}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10 }}>
          {ratio ? <span className="badge good">{ratio.toFixed(1)}x smaller</span> : null}
          <span className={`badge ${st.equivalence_verified ? "good" : "warn"}`}>{st.equivalence_verified ? "Row-for-row equivalence verified" : "Equivalence not verified"}</span>
          <span className="badge">{Object.entries(st.environment ?? {}).map(([k, v]) => `${k}: ${v}`).join(" · ") || "environment n/a"}</span>
        </div>
        {!st.duckdb_available ? <div className="note" style={{ borderColor: "var(--warn-border)", background: "var(--warn-bg)" }}><strong style={{ color: "var(--warn)" }}>Degraded: DuckDB unavailable at bundle build time</strong>Only the measured JSONL scan is shown. DuckDB/Parquet bars are absent because no timings were invented - rerun <span className="mono">runlens bench-storage</span> on a host with the DuckDB CLI to populate them.</div> : null}
      </div>
      <div className="panel">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <h2 className="section-title">Panel B - Parallel agent workspace scaling simulator</h2>
          <span className="badge warn">Modeled from measured baselines</span>
        </div>
        <p className="muted" style={{ fontSize: 13.5 }}>Modeled from measured M1 per-agent baselines - not measured 16-agent hardware data. Anchors: APFS CoW cache cloning measured at 4.7x-13.3x smaller workspaces; 4.45x mixed-session makespan improvement with RAM pacing.</p>
        <label className="eyebrow" htmlFor="agents">Concurrent coding agents N = {n}</label>
        <input id="agents" type="range" min={1} max={16} step={1} value={n} onChange={(e) => setN(Number(e.target.value))} aria-valuetext={`${n} agents`} />
        <div className="filter-bar" style={{ marginTop: 8 }} role="group" aria-label="Build cache size per repo">
          {[200, 600, 1200].map((c) => <button key={c} type="button" className="pill" aria-pressed={cacheMB === c} onClick={() => setCacheMB(c)}>{c === 1200 ? "1.2 GB" : `${c} MB`} cache / repo</button>)}
          <span className="num muted">N={n} · cache {cacheMB} MB</span>
        </div>
        <div className="two-col">
          <div>
            <h3 className="card-title">Workspace disk</h3>
            {barRow("Naive worktree O(N x cache)", ev.naiveGB, Math.max(ev.naiveGB, ev.cowGB), "var(--bad)", `${ev.naiveGB.toFixed(2)} GB`)}
            {barRow("APFS CoW O(cache + N x delta)", ev.cowGB, Math.max(ev.naiveGB, ev.cowGB), "var(--good)", `${ev.cowGB.toFixed(2)} GB`)}
            <p className="muted" style={{ fontSize: 13 }}>Delta per agent ~18 MB of mutable files on top of one shared cache.</p>
          </div>
          <div>
            <h3 className="card-title">Makespan &amp; RAM pressure</h3>
            <p className="num">RAM-paced makespan <strong style={{ color: "var(--good)" }} className="num">{ev.makespanCow.toFixed(0)}s</strong> vs unpaced <span className="num">{ev.makespanNaive.toFixed(0)}s</span></p>
            <p className="num">Projected RSS (unpaced): <strong style={{ color: ev.thrash ? "var(--bad)" : "var(--ink)" }}>{ev.unpacedGB.toFixed(1)} GB</strong> {ev.thrash ? <span className="badge bad">Thrash threshold exceeded (&gt;16 GB)</span> : <span className="badge good">Within 16 GB unified memory</span>}</p>
            <svg viewBox="0 0 620 180" width="100%" role="img" aria-label={`Disk scaling curves at N=${n}`} style={{ display: "block", marginTop: 8 }}>
              <line x1={70} y1={150} x2={570} y2={150} stroke="var(--line-strong)" /><line x1={70} y1={30} x2={70} y2={150} stroke="var(--line-strong)" />
              {line((i) => (i * cacheMB) / 1024, "var(--bad)", "Naive O(N*cache)")}
              {line((i) => (cacheMB + i * 18) / 1024, "var(--good)", "CoW O(cache+N*delta)")}
              <circle cx={70 + (n / 16) * 500} cy={150 - ((n * cacheMB) / 1024) / Math.max(1, (16 * cacheMB) / 1024) * 120} r={5} fill="var(--bad)" />
              <circle cx={70 + (n / 16) * 500} cy={130} r={5} fill="var(--good)" />
              <text className="axis-label" x={70} y={170}>1</text><text className="axis-label" x={540} y={170}>16 agents</text>
              <text className="axis-label" x={70 + (n / 16) * 500} y={100} textAnchor="middle">N={n}</text>
            </svg>
            <p className="muted" style={{ fontSize: 12.5 }}>Curves show disk GB vs N at the selected cache size; dots mark the current N.</p>
          </div>
        </div>
        <details className="formula">
          <summary>Formula transparency</summary>
          <p>Naive disk = N × cache. CoW disk = cache + N × delta (delta = 18 MB modeled per-agent mutable delta). Unpaced RSS ≈ N × 0.62 GB; thrash risk begins above 16 GB unified memory, where RAM-paced admission serializes starts instead of oversubscribing. Makespan model: unpaced ≈ 42 + 3.1N s, paced/CoW ≈ 18 + 1.15N s, anchored to locally measured per-agent baselines and the 4.45x mixed-session makespan measurement.</p>
        </details>
      </div>
      <ProofDrawer title="Proof: storage benchmark receipt" proof={bundle.proof?.storage} escapeTick={escapeTick} />
    </section>
  );
}
