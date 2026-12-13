import { useMemo, useState } from "react";
import type { Bundle, StorageReceipt } from "../types";
import ProofDrawer from "./ProofDrawer";
import { AlertTriangle, CheckCircle, ShieldCheck } from "./Icons";
const MB = 1024 * 1024;
function barRow(label: string, value: number, max: number, color: string, display: string, slaPct?: number) {
  const pct = max > 0 ? Math.max(1.5, (value / max) * 100) : 0;
  return (
    <div className="bar-row" key={label}>
      <span className="bar-label">{label}</span>
      <span className="bar-track" role="img" aria-label={`${label}: ${display}`}><span className="bar-fill" style={{ display: "block", width: `${Math.min(100, pct)}%`, background: color }} />{slaPct !== undefined ? <span className="sla-line" style={{ left: `${slaPct}%` }} /> : null}</span>
      <span className="num" style={{ textAlign: "right" }}>{display}</span>
    </div>
  );
}
const CH = { w: 640, h: 360, l: 68, r: 24, t: 28, b: 40 };
export default function ProfilerView({ bundle, escapeTick }: { bundle: Bundle; escapeTick: number }) {
  const st: StorageReceipt = bundle.storage ?? ({} as StorageReceipt);
  const q = st.query_ms ?? {};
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
  const slaPct = Math.min(100, (15 / latMax) * 100);
  const jsonlMB = (st.disk_bytes_jsonl ?? 0) / MB;
  const parqMB = st.disk_bytes_parquet ? st.disk_bytes_parquet / MB : null;
  const ratio = st.compression_ratio_x ?? (parqMB && jsonlMB ? jsonlMB / parqMB : null);
  const [n, setN] = useState(8);
  const [cacheMB, setCacheMB] = useState(600);
  const ev = useMemo(() => {
    const delta = 18;
    const naiveGB = (n * cacheMB) / 1024;
    const cowGB = (cacheMB + n * delta) / 1024;
    const rssPer = 0.62;
    const unpacedGB = n * rssPer;
    const thrash = unpacedGB > 16;
    const makespanNaive = 42 + n * 3.1;
    const makespanCow = 18 + n * 1.15;
    return { naiveGB, cowGB, unpacedGB, thrash, makespanNaive, makespanCow };
  }, [n, cacheMB]);
  const env = st.environment ?? {};
  const duckShort = (env.duckdb_version ?? "").split(/\s+/)[0] ?? "";
  const machine = env.machine === "arm64" ? "Apple arm64" : (env.machine ?? "");
  const pyShort = env.python_version ? env.python_version.split(".").slice(0, 2).join(".") : "";
  const pw = CH.w - CH.l - CH.r, ph = CH.h - CH.t - CH.b;
  const yMax = Math.max(1, (16 * cacheMB) / 1024);
  const cx = (v: number) => CH.l + ((v - 1) / 15) * pw;
  const cy = (gb: number) => CH.t + ph - (gb / yMax) * ph;
  const naiveAt = (v: number) => (v * cacheMB) / 1024;
  const cowAt = (v: number) => (cacheMB + v * 18) / 1024;
  const pts = (f: (v: number) => number) => Array.from({ length: 16 }, (_, i) => `${cx(i + 1)},${cy(f(i + 1))}`).join(" ");
  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * yMax);
  return (
    <section aria-label="Storage and scaling profiler">
      <div className="view-header">
        <div className="view-header-copy">
          <h1 className="view-title">Storage &amp; Scaling</h1>
          <p className="view-sub">Measured telemetry storage evidence, then a clearly labeled model for parallel-agent scaling.</p>
        </div>
      </div>
      <div className="panel" data-tour="storage">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <h2 className="section-title">Telemetry Query &amp; Storage Footprint</h2>
          <span className="badge good">Measured locally</span>
        </div>
        <p className="muted" style={{ fontSize: 13 }}>Backend: <span className="mono">{st.backend_used ?? "jsonl-scan"}</span><span className="sep-dot" aria-hidden="true" />Provenance: <span className="mono">{st.provenance ?? "-"}</span><span className="sep-dot" aria-hidden="true" />{st.backend_note ?? ""}</p>
        <p className="eyebrow" style={{ margin: "16px 0 4px" }}>Query latency - p50 ms</p>
        {jsonl !== null ? (
          <div className="lat-grid">
            <div className="bar-row sla-header-row" aria-hidden="true">
              <span />
              <span className="sla-tag-wrap"><span className="sla-tag" style={{ left: `${slaPct}%` }}>15 ms SLA</span></span>
              <span />
            </div>
            {barRow("JSONL scan", jsonl, latMax, "var(--muted)", `${jsonl.toFixed(0)} ms`, slaPct)}
            {cold !== null ? barRow("Parquet + DuckDB (cold CLI)", cold, latMax, "var(--info)", `${cold.toFixed(0)} ms`, slaPct) : null}
            {warm !== null ? barRow("Parquet + DuckDB (warm)", warm, latMax, "var(--good)", `${warm.toFixed(0)} ms`, slaPct) : null}
          </div>
        ) : <p className="muted">No JSONL latency recorded in this bundle.</p>}
        <p className="eyebrow" style={{ margin: "18px 0 8px" }}>On-disk footprint</p>
        {barRow("JSONL", jsonlMB, Math.max(jsonlMB, parqMB ?? 0), "var(--muted)", `${jsonlMB.toFixed(1)} MB`)}
        {parqMB !== null ? barRow("Hive-partitioned Parquet", parqMB, Math.max(jsonlMB, parqMB), "var(--info)", `${parqMB.toFixed(1)} MB`) : null}
        <div className="meta-strip">
          {ratio ? <span>{ratio.toFixed(1)}x smaller</span> : null}
          <span className={st.equivalence_verified ? "meta-good" : "meta-warn"}>{st.equivalence_verified ? <><ShieldCheck size={13} /> Row-for-row verified</> : <><AlertTriangle size={13} /> Equivalence not verified</>}</span>
          {duckShort ? <span>DuckDB {duckShort}</span> : null}
          {machine ? <span>{machine}</span> : null}
          {pyShort ? <span>Python {pyShort}</span> : null}
        </div>
        {!st.duckdb_available ? <div className="note" style={{ borderColor: "var(--warn-border)", background: "var(--warn-bg)" }}><strong style={{ color: "var(--warn)" }}>Degraded: DuckDB unavailable at bundle build time</strong>Only the measured JSONL scan is shown. DuckDB/Parquet bars are absent because no timings were invented - rerun <span className="mono">runlens bench-storage</span> on a host with the DuckDB CLI to populate them.</div> : null}
      </div>
      <div className="panel" data-tour="storage">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <h2 className="section-title">Parallel Agent Workspace Scaling</h2>
          <span className="badge warn">Modeled from measured baselines</span>
        </div>
        <p className="muted" style={{ fontSize: 13.5 }}>Modeled from measured M1 per-agent baselines, not measured 16-agent hardware data. Anchors: APFS CoW cache cloning measured at 4.7x-13.3x smaller workspaces; 4.45x mixed-session makespan improvement with RAM pacing.</p>
        <div className="scaling-layout">
          <div className="scaling-controls">
            <label className="eyebrow" htmlFor="agents">Concurrent coding agents N = <strong className="num slider-readout">{n}</strong></label>
            <input id="agents" type="range" min={1} max={16} step={1} value={n} onChange={(e) => setN(Number(e.target.value))} aria-valuetext={`${n} agents`} />
            <div className="segmented" style={{ marginTop: 8 }} role="group" aria-label="Build cache size per repo">
              {[200, 600, 1200].map((c) => <button key={c} type="button" aria-pressed={cacheMB === c} onClick={() => setCacheMB(c)}>{c === 1200 ? "1.2 GB" : `${c} MB`}</button>)}
            </div>
            <dl className="summary-rows">
              <div><dt>Naive disk</dt><dd className="num">{ev.naiveGB.toFixed(2)} GB</dd></div>
              <div><dt>CoW disk</dt><dd className="num">{ev.cowGB.toFixed(2)} GB</dd></div>
              <div><dt>Makespan, paced</dt><dd className="num" style={{ color: "var(--good)" }}>{ev.makespanCow.toFixed(0)}s</dd></div>
              <div><dt>Makespan, unpaced</dt><dd className="num">{ev.makespanNaive.toFixed(0)}s</dd></div>
              <div><dt>Projected RSS (unpaced)</dt><dd className="num">{ev.unpacedGB.toFixed(1)} GB</dd></div>
            </dl>
            <p>{ev.thrash ? <span className="badge bad"><AlertTriangle size={12} /> Thrash threshold exceeded (&gt;16 GB)</span> : <span className="badge good"><CheckCircle size={12} /> Within 16 GB unified memory</span>}</p>
            <p className="muted" style={{ fontSize: 13 }}>Delta per agent ~18 MB of mutable files on top of one shared cache.</p>
          </div>
          <div className="scaling-chart">
            <svg viewBox={`0 0 ${CH.w} ${CH.h}`} width="100%" role="img" aria-label={`Disk scaling curves at N=${n}`} style={{ display: "block" }}>
              <rect x={CH.l} y={CH.t} width={pw} height={ph} fill="none" stroke="var(--line)" />
              {yTicks.map((t) => (
                <g key={t}>
                  <line x1={CH.l} y1={cy(t)} x2={CH.l + pw} y2={cy(t)} stroke="var(--line)" strokeWidth={0.7} />
                  <text className="axis-label num" x={CH.l - 8} y={cy(t) + 4} textAnchor="end">{t.toFixed(1)}</text>
                </g>
              ))}
              {[1, 4, 8, 12, 16].map((v) => <text key={v} className="axis-label num" x={cx(v)} y={CH.t + ph + 18} textAnchor="middle">{v}</text>)}
              <text className="axis-label" x={CH.l + pw / 2} y={CH.h - 6} textAnchor="middle">Concurrent agents (N)</text>
              <text className="axis-label" transform={`rotate(-90 18 ${CH.t + ph / 2})`} x={18} y={CH.t + ph / 2} textAnchor="middle">Workspace disk (GB)</text>
              <polygon points={`${pts(naiveAt)} ${Array.from({ length: 16 }, (_, i) => `${cx(16 - i)},${cy(cowAt(16 - i))}`).join(" ")}`} fill="rgba(227, 132, 125, 0.08)" />
              <polyline points={pts(naiveAt)} fill="none" stroke="var(--bad)" strokeWidth={2} />
              <polyline points={pts(cowAt)} fill="none" stroke="var(--good)" strokeWidth={2} />
              <line x1={cx(n)} y1={CH.t} x2={cx(n)} y2={CH.t + ph} stroke="var(--muted)" strokeWidth={1} strokeDasharray="4 4" />
              <circle cx={cx(n)} cy={cy(naiveAt(n))} r={5} fill="var(--bad)" stroke="var(--bg)" strokeWidth={1.5} />
              <circle cx={cx(n)} cy={cy(cowAt(n))} r={5} fill="var(--good)" stroke="var(--bg)" strokeWidth={1.5} />
              <text className="axis-label num" x={cx(n)} y={Math.max(CH.t + 12, cy(naiveAt(n)) - 12)} textAnchor="middle">N={n}</text>
              <g>
                <line x1={CH.l + 12} y1={CH.t + 14} x2={CH.l + 36} y2={CH.t + 14} stroke="var(--bad)" strokeWidth={2} />
                <text className="axis-label" x={CH.l + 42} y={CH.t + 18}>Naive O(N x cache)</text>
                <line x1={CH.l + 12} y1={CH.t + 32} x2={CH.l + 36} y2={CH.t + 32} stroke="var(--good)" strokeWidth={2} />
                <text className="axis-label" x={CH.l + 42} y={CH.t + 36}>CoW O(cache + N x delta)</text>
              </g>
            </svg>
            <p className="muted chart-note">Disk GB vs N at the selected cache size; dots mark the current N.</p>
          </div>
        </div>
        <details className="formula">
          <summary>Formula transparency</summary>
          <p>Naive disk = N x cache. CoW disk = cache + N x delta (delta = 18 MB modeled per-agent mutable delta). Unpaced RSS approx. N x 0.62 GB; thrash risk begins above 16 GB unified memory, where RAM-paced admission serializes starts instead of oversubscribing. Makespan model: unpaced approx. 42 + 3.1N s, paced/CoW approx. 18 + 1.15N s, anchored to locally measured per-agent baselines and the 4.45x mixed-session makespan measurement.</p>
        </details>
      </div>
      <ProofDrawer title="Proof: storage benchmark receipt" proof={bundle.proof?.storage} escapeTick={escapeTick} />
    </section>
  );
}
