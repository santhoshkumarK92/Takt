import type { CSSProperties, ReactNode } from "react";
import { createPortal } from "react-dom";
import { Icon } from "./Icon";

export function Card({ title, sub, right, children, className = "", style, icon, corners }: {
  title?: ReactNode; sub?: ReactNode; right?: ReactNode; children?: ReactNode; className?: string; style?: CSSProperties;
  icon?: string; corners?: boolean;
}) {
  return (
    <section className={`card ${className}`} style={style}>
      {corners && (<><span className="corner tl" /><span className="corner br" /></>)}
      {(title || right) && (
        <div className="card-h">
          {icon && <span className="dim"><Icon name={icon} size={16} /></span>}
          <div className="grow">
            {title && <div className="card-t">{title}</div>}
            {sub && <div className="card-s">{sub}</div>}
          </div>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export function Kpi({ label, value, delta, color, icon, hint }: {
  label: string; value: ReactNode; delta?: ReactNode; color?: string; icon?: string; hint?: string;
}) {
  return (
    <div className="card kpi" style={{ ["--kc" as any]: color ? `color-mix(in srgb, ${color} 30%, transparent)` : undefined }} title={hint}>
      <div className="kpi-l">{icon && <Icon name={icon} size={13} />}{label}</div>
      <div className="kpi-v" style={{ color: color ? `color-mix(in srgb, ${color} 78%, #0f2238)` : undefined }}>{value}</div>
      {delta !== undefined && <div className="kpi-d">{delta}</div>}
    </div>
  );
}

export function Badge({ kind = "info", children, dot }: { kind?: string; children: ReactNode; dot?: boolean }) {
  return <span className={`badge b-${kind}`}>{dot && <span className="dot" />}{children}</span>;
}

export function StatusBadge({ s }: { s?: string | null }) {
  const map: Record<string, [string, string]> = {
    good: ["good", "On target"], ok: ["good", "OK"], watch: ["watch", "Watch"], warning: ["watch", "Warning"],
    critical: ["crit", "Critical"], overload: ["crit", "Overload"], tight: ["watch", "Tight"], idle: ["muted", "Idle"],
    "Order now": ["crit", "Order now"], "Order soon": ["watch", "Order soon"], OK: ["good", "OK"], Excess: ["violet", "Excess"],
    "plan regrind": ["crit", "Plan regrind"],
  };
  const [k, l] = map[s ?? ""] ?? ["muted", s ?? "—"];
  return <Badge kind={k} dot>{l}</Badge>;
}

export const Sample = ({ label = "Sample data" }: { label?: string }) => (
  <span className="badge b-sample" title="Generated because SAP data is not accessible. Replace with real exports when available.">
    <Icon name="alert" size={11} /> {label}
  </span>
);
export const Real = ({ label = "Real data" }: { label?: string }) => (
  <span className="badge b-real" title="From KERN LIEBERS shop-floor exports"><Icon name="check" size={11} /> {label}</span>
);
export const AiChip = ({ mode }: { mode?: string }) => (
  <span className="ai-chip"><span className="spark-dot" /> {mode === "gpt-4.1" ? "KERNEL AI" : "KERNEL AI engine"}</span>
);

export function Seg<T extends string>({ value, options, onChange }: { value: T; options: { v: T; l: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="seg" role="tablist">
      {options.map((o) => (
        <button key={o.v} className={o.v === value ? "on" : ""} onClick={() => onChange(o.v)} role="tab" aria-selected={o.v === value}>{o.l}</button>
      ))}
    </div>
  );
}

export function Loading({ h = 260, rows = 1 }: { h?: number; rows?: number }) {
  return (
    <div className="col">
      {Array.from({ length: rows }).map((_, i) => <div key={i} className="skeleton" style={{ height: h }} />)}
    </div>
  );
}

export function ErrorBox({ msg, retry }: { msg: string; retry?: () => void }) {
  return (
    <div className="error-box row between">
      <span><b>Couldn't load:</b> {msg}</span>
      {retry && <button className="btn btn-sm" onClick={retry}><Icon name="refresh" size={14} /> Retry</button>}
    </div>
  );
}

export function PageState({ loading, error, retry, children }: { loading: boolean; error: string | null; retry?: () => void; children: ReactNode }) {
  if (error) return <ErrorBox msg={error} retry={retry} />;
  if (loading) return (
    <div className="col">
      <div className="grid g-4">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton" style={{ height: 104 }} />)}</div>
      <div className="grid g-main"><div className="skeleton" style={{ height: 320 }} /><div className="skeleton" style={{ height: 320 }} /></div>
    </div>
  );
  return <>{children}</>;
}

export function Table<T extends Record<string, any>>({ rows, cols, onRow, selected, max = 400, empty = "No rows" }: {
  rows: T[];
  cols: { k: string; l: ReactNode; num?: boolean; r?: (row: T) => ReactNode; w?: number | string }[];
  onRow?: (row: T) => void; selected?: (row: T) => boolean; max?: number; empty?: string;
}) {
  if (!rows?.length) return <div className="empty">{empty}</div>;
  return (
    <div className="tbl-wrap" style={{ maxHeight: max }}>
      <table className="tbl">
        <thead>
          <tr>{cols.map((c) => <th key={c.k} className={c.num ? "num" : ""} style={{ width: c.w }}>{c.l}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className={`${onRow ? "click" : ""} ${selected?.(r) ? "sel" : ""}`} onClick={() => onRow?.(r)}>
              {cols.map((c) => <td key={c.k} className={c.num ? "num" : ""}>{c.r ? c.r(r) : (r[c.k] ?? "—")}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function InlineBar({ v, max = 1, color }: { v: number; max?: number; color?: string }) {
  const w = Math.max(0, Math.min(100, (v / (max || 1)) * 100));
  return <div className="bar-inline"><i style={{ width: `${w}%`, background: color }} /></div>;
}

export function Drawer({ open, onClose, children }: { open: boolean; onClose: () => void; children: ReactNode }) {
  if (!open) return null;
  // Portal to body: .content uses container-type, which would otherwise clip position:fixed to the content box.
  return createPortal(
    <>
      <div className="drawer-bg" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true">
        <button className="btn btn-ghost btn-sm" style={{ position: "absolute", right: 16, top: 16 }} onClick={onClose} aria-label="Close">
          <Icon name="x" size={16} />
        </button>
        {children}
      </aside>
    </>,
    document.body,
  );
}

export function Note({ children }: { children: ReactNode }) {
  return <div className="note"><Icon name="alert" size={13} /> <span>{children}</span></div>;
}
