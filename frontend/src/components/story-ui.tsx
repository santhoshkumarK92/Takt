/* Story-mode building blocks: count-up hero numbers, the loss Sankey, chapter intro, agent action card. */
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { post } from "../lib/api";
import { inr } from "../lib/format";
import { useWidth } from "./charts";
import { Icon } from "./Icon";

export function CountUp({ value, fmt = (v: number) => String(Math.round(v)), ms = 1400 }: { value: number; fmt?: (v: number) => string; ms?: number }) {
  const [v, setV] = useState(0);
  const start = useRef<number | null>(null);
  useEffect(() => {
    let raf = 0;
    start.current = null;
    const step = (t: number) => {
      if (start.current === null) start.current = t;
      const k = Math.min(1, (t - start.current) / ms);
      setV(value * (1 - Math.pow(1 - k, 3)));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, ms]);
  return <>{fmt(v)}</>;
}

/** "Chapter N · what we do" heading at the top of a page — the story voice. */
export function ChapterIntro({ kicker, right }: { kicker: string; right?: ReactNode }) {
  return (
    <div className="ch-intro">
      <div className="grow">
        <div className="ch-kicker">{kicker}</div>
      </div>
      {right}
    </div>
  );
}

export const Mock = ({ label = "Mock SAP data" }: { label?: string }) => (
  <span className="badge b-sample" title="SAP is not connected in the POC — these tables are generated in SAP's shape. Replace with real exports."><Icon name="alert" size={11} /> {label}</span>
);

type SNode = { id: string; label: string; col: number; color: string; code?: string; muted?: boolean };
type SLink = { s: string; t: string; v: number };

export function Sankey({ nodes, links, height = 360, fmt = inr }: { nodes: SNode[]; links: SLink[]; height?: number; fmt?: (v: number) => string }) {
  const { ref, w } = useWidth(900);
  const [hover, setHover] = useState<string | null>(null);
  const cols = [0, 1, 2];
  const val = (id: string) => Math.max(links.filter((l) => l.s === id).reduce((a, l) => a + l.v, 0), links.filter((l) => l.t === id).reduce((a, l) => a + l.v, 0));
  const nodeW = 12, gap = 10, padT = 8, padB = 8;
  const colX = [8, w * 0.36, w * 0.66];
  const pos: Record<string, { x: number; y: number; h: number; out: number; inn: number }> = {};
  cols.forEach((c) => {
    const ns = nodes.filter((n) => n.col === c);
    const total = ns.reduce((a, n) => a + val(n.id), 0) || 1;
    const avail = height - padT - padB - gap * (ns.length - 1);
    let y = padT;
    ns.forEach((n) => {
      const h = Math.max(3, (val(n.id) / total) * avail);
      pos[n.id] = { x: colX[c], y, h, out: 0, inn: 0 };
      y += h + gap;
    });
  });
  const totalSrc = val(nodes.find((n) => n.col === 0)?.id ?? "") || 1;
  const paths = links.map((l, i) => {
    const a = pos[l.s], b = pos[l.t];
    if (!a || !b) return null;
    const ha = (l.v / val(l.s)) * a.h, hb = (l.v / val(l.t)) * b.h;
    const y0 = a.y + a.out + ha / 2, y1 = b.y + b.inn + hb / 2;
    a.out += ha; b.inn += hb;
    const x0 = a.x + nodeW, x1 = b.x, mx = (x0 + x1) / 2;
    const tn = nodes.find((n) => n.id === l.t)!;
    const on = hover === null || hover === l.t || hover === l.s;
    return (
      <path key={i} d={`M${x0},${y0} C${mx},${y0} ${mx},${y1} ${x1},${y1}`} stroke={tn.color} strokeWidth={Math.max(1.5, (ha + hb) / 2)} fill="none"
        className="sankey-link" style={{ opacity: on ? (tn.id === "good" ? 0.18 : 0.38) : 0.06, animationDelay: `${i * 60}ms` }}
        onMouseEnter={() => setHover(l.t)} onMouseLeave={() => setHover(null)}>
        <title>{`${tn.label}: ${fmt(l.v)}`}</title>
      </path>
    );
  });
  return (
    <div ref={ref} style={{ width: "100%" }}>
      <svg width={w} height={height} className="chart" role="img" aria-label="Loss Sankey">
        {paths}
        {nodes.map((n) => {
          const p = pos[n.id];
          if (!p) return null;
          const right = n.col === 2;
          const v = val(n.id);
          return (
            <g key={n.id} onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)} style={{ cursor: "default" }}>
              <rect x={p.x} y={p.y} width={nodeW} height={p.h} rx={3} fill={n.color} opacity={n.muted ? 0.5 : 1} />
              <text x={right ? p.x + nodeW + 8 : p.x + nodeW + 8} y={p.y + p.h / 2 - (p.h > 26 ? 6 : 0)} dominantBaseline="middle"
                fontSize={n.col === 2 ? 11.5 : 12.5} fontWeight={n.col < 2 ? 650 : 500} fill="var(--text)" stroke="#fff" strokeWidth={3.5} paintOrder="stroke">{n.label}</text>
              {p.h > 26 || n.col < 2 ? (
                <text x={p.x + nodeW + 8} y={p.y + p.h / 2 + (p.h > 26 ? 9 : 13)} dominantBaseline="middle" fontSize={11} fill="var(--muted)" className="mono" stroke="#fff" strokeWidth={3} paintOrder="stroke">
                  {fmt(v)} · {((v / totalSrc) * 100).toFixed(1)}%
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/** A button that asks an agent to execute one action (needs the right role). Shows the resulting SAP-shaped document. */
export function AgentAction({ action, label, icon = "agents", done: done0 }: { action: Record<string, any>; label: string; icon?: string; done?: any }) {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<any>(done0 ?? null);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setBusy(true); setErr(null);
    try { const r = await post<any>("/api/agents/execute", { action }); setDone(r.executed); } catch (e: any) { setErr(e.message); }
    setBusy(false);
  };
  if (done) return <DocChip doc={done} />;
  return (
    <div className="col" style={{ gap: 6 }}>
      <button className="btn btn-primary btn-sm" onClick={run} disabled={busy}><Icon name={icon} size={14} /> {busy ? "Agent working…" : label}</button>
      {err && <span className="crit" style={{ fontSize: 11.5 }}>{err}</span>}
    </div>
  );
}

export function DocChip({ doc }: { doc: any }) {
  const [open, setOpen] = useState(false);
  const p = doc.payload ?? {};
  return (
    <div className="doc-chip">
      <button className="row" style={{ gap: 8, background: "none", border: 0, cursor: "pointer", padding: 0, color: "inherit" }} onClick={() => setOpen(!open)}>
        <span className="doc-ok"><Icon name="check" size={12} /></span>
        <b className="mono">{doc.doc_no}</b>
        <span className="muted" style={{ fontSize: 11.5 }}>{p.sap_tcode ?? p.type ?? "document"} · {doc.mode === "auto" ? "auto-executed" : `approved${doc.decided_by || doc.by ? " by " + (doc.decided_by || doc.by) : ""}`}</span>
        <Icon name={open ? "x" : "eye"} size={12} />
      </button>
      {open && (
        <pre className="doc-json">{JSON.stringify(p, null, 2)}</pre>
      )}
    </div>
  );
}

/** The press we follow through the whole story (MFA-1). Pages default to it when no machine is chosen. */
export const STORY_PRESS = "3088-S-00201706";

/** A quiet divider before the classic drill-down that sits under each new chapter page. */
export function DetailDivider({ children = "The detail behind it" }: { children?: ReactNode }) {
  return <div className="detail-divider"><span>{children}</span></div>;
}
