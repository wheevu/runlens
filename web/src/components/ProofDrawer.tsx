import { useEffect, useState } from "react";
import { Check, Copy, Terminal } from "./Icons";
export default function ProofDrawer({ title, proof, escapeTick }: { title: string; proof?: { command: string; receipt: unknown }; escapeTick: number }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  useEffect(() => { if (escapeTick > 0) setOpen(false); }, [escapeTick]);
  if (!proof) return null;
  const text = `${proof.command}\n\n${JSON.stringify(proof.receipt, null, 2)}`;
  return (
    <details className="proof" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary><span className="proof-summary-title"><Terminal size={15} />{title}</span><span className="badge info">CLI proof</span></summary>
      <div className="proof-body">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center", marginBottom: 10 }}>
          <span className="eyebrow">Reproduce this receipt</span>
          <button type="button" className="pill copy-btn" onClick={() => { void navigator.clipboard?.writeText(text).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1600); }).catch(() => {}); }}>{copied ? <Check size={13} /> : <Copy size={13} />}{copied ? "Copied" : "Copy command + JSON"}</button>
        </div>
        <pre className="code-block" aria-label="CLI command and JSON receipt">{text}</pre>
      </div>
    </details>
  );
}
