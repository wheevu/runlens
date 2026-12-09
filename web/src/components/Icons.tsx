interface IconProps { size?: number; className?: string }
function Base({ size = 14, className, children }: IconProps & { children: React.ReactNode }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" className={className}>{children}</svg>
  );
}
export function ArrowRight(p: IconProps) { return <Base {...p}><path d="M5 12h14" /><path d="m12 5 7 7-7 7" /></Base>; }
export function ArrowUpRight(p: IconProps) { return <Base {...p}><path d="M7 7h10v10" /><path d="M7 17 17 7" /></Base>; }
export function ChevronRight(p: IconProps) { return <Base {...p}><path d="m9 18 6-6-6-6" /></Base>; }
export function ChevronDown(p: IconProps) { return <Base {...p}><path d="m6 9 6 6 6-6" /></Base>; }
export function Search(p: IconProps) { return <Base {...p}><circle cx="11" cy="11" r="8" /><path d="m21 21-4.3-4.3" /></Base>; }
export function CheckCircle(p: IconProps) { return <Base {...p}><circle cx="12" cy="12" r="10" /><path d="m9 12 2 2 4-4" /></Base>; }
export function AlertTriangle(p: IconProps) { return <Base {...p}><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3" /><path d="M12 9v4" /><path d="M12 17h.01" /></Base>; }
export function XCircle(p: IconProps) { return <Base {...p}><circle cx="12" cy="12" r="10" /><path d="m15 9-6 6" /><path d="m9 9 6 6" /></Base>; }
export function ShieldCheck(p: IconProps) { return <Base {...p}><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" /><path d="m9 12 2 2 4-4" /></Base>; }
export function Terminal(p: IconProps) { return <Base {...p}><path d="m4 17 6-6-6-6" /><path d="M12 19h8" /></Base>; }
export function Copy(p: IconProps) { return <Base {...p}><rect width="14" height="14" x="8" y="8" rx="2" /><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" /></Base>; }
export function Check(p: IconProps) { return <Base {...p}><path d="M20 6 9 17l-5-5" /></Base>; }
export function Sliders(p: IconProps) { return <Base {...p}><line x1="4" x2="4" y1="21" y2="14" /><line x1="4" x2="4" y1="10" y2="3" /><line x1="12" x2="12" y1="21" y2="12" /><line x1="12" x2="12" y1="8" y2="3" /><line x1="20" x2="20" y1="21" y2="16" /><line x1="20" x2="20" y1="12" y2="3" /><line x1="2" x2="6" y1="14" y2="14" /><line x1="10" x2="14" y1="8" y2="8" /><line x1="18" x2="22" y1="16" y2="16" /></Base>; }
export function Layers(p: IconProps) { return <Base {...p}><path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z" /><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65" /><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65" /></Base>; }
export function Activity(p: IconProps) { return <Base {...p}><path d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2" /></Base>; }
export function Database(p: IconProps) { return <Base {...p}><ellipse cx="12" cy="5" rx="9" ry="3" /><path d="M3 5v14a9 3 0 0 0 18 0V5" /><path d="M3 12a9 3 0 0 0 18 0" /></Base>; }
export function Clock(p: IconProps) { return <Base {...p}><circle cx="12" cy="12" r="10" /><polyline points="12 6 12 12 16 14" /></Base>; }
export function HardDrive(p: IconProps) { return <Base {...p}><line x1="22" x2="2" y1="12" y2="12" /><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z" /><line x1="6" x2="6.01" y1="16" y2="16" /><line x1="10" x2="10.01" y1="16" y2="16" /></Base>; }
