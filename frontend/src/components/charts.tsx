/* Hand-built SVG charts — no chart library, tuned to the KERNEL AI look. */
import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { compact } from "../lib/format";

export function useWidth(initial = 640) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [w, setW] = useState(initial);
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((e) => setW(Math.max(160, Math.floor(e[0].contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return { ref, w };
}

function niceMax(v: number) {
  if (!isFinite(v) || v <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

const polar = (cx: number, cy: number, r: number, deg: number) => {
  const a = ((deg - 90) * Math.PI) / 180;
  return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
};
const arc = (cx: number, cy: number, r: number, a0: number, a1: number) => {
  const [x0, y0] = polar(cx, cy, r, a0);
  const [x1, y1] = polar(cx, cy, r, a1);
  return `M${x0},${y0} A${r},${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1},${y1}`;
};

/* ---------------------------------------------------------------- Precision dial (micrometer style) */
export function Dial({ value, target = 0.75, size = 220, label = "OEE", sub, dark = false }: { value: number | null; target?: number; size?: number; label?: string; sub?: ReactNode; dark?: boolean }) {
  const ink = dark ? "#E8F1FB" : "#1A3258", faint = dark ? "rgba(232,241,251,.16)" : "rgba(26,50,88,.16)", track = dark ? "rgba(232,241,251,.08)" : "rgba(26,50,88,.07)";
  const v = Math.max(0, Math.min(1, value ?? 0));
  const cx = size / 2, cy = size / 2, r = size * 0.4;
  const A0 = -120, A1 = 120, span = A1 - A0;
  const ang = A0 + span * v;
  const tgt = A0 + span * target;
  const col = v >= target ? "#22C3A6" : v >= target - 0.15 ? "#F2A541" : "#E5566B";
  const ticks = Array.from({ length: 41 }, (_, i) => i);
  const [nx, ny] = polar(cx, cy, r - 14, ang);
  const [tx0, ty0] = polar(cx, cy, r + 4, tgt);
  const [tx1, ty1] = polar(cx, cy, r + 16, tgt);
  return (
    <svg width="100%" viewBox={`0 0 ${size} ${size * 0.86}`} className="chart" role="img" aria-label={`${label} ${(v * 100).toFixed(1)}%`}>
      <defs>
        <linearGradient id="dialg" x1="0" x2="1">
          <stop offset="0" stopColor="#3080C3" />
          <stop offset="1" stopColor={col} />
        </linearGradient>
        <filter id="glow"><feGaussianBlur stdDeviation="3" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
      </defs>
      {ticks.map((i) => {
        const a = A0 + (span * i) / 40;
        const major = i % 4 === 0;
        const [x0, y0] = polar(cx, cy, r + 8, a);
        const [x1, y1] = polar(cx, cy, r + (major ? 16 : 12), a);
        return <line key={i} x1={x0} y1={y0} x2={x1} y2={y1} stroke={a <= ang ? col : faint} strokeWidth={major ? 2 : 1} opacity={a <= ang ? 0.95 : 1} />;
      })}
      <path d={arc(cx, cy, r, A0, A1)} stroke={track} strokeWidth={12} fill="none" strokeLinecap="round" />
      <path d={arc(cx, cy, r, A0, Math.max(A0 + 0.5, ang))} stroke="url(#dialg)" strokeWidth={12} fill="none" strokeLinecap="round" filter="url(#glow)" />
      <line x1={tx0} y1={ty0} x2={tx1} y2={ty1} stroke={ink} strokeWidth={2.5} />
      <line x1={cx} y1={cy} x2={nx} y2={ny} stroke={ink} strokeWidth={2} strokeLinecap="round" opacity={0.85} />
      <circle cx={cx} cy={cy} r={5} fill={ink} />
      <text x={cx} y={cy + r * 0.46} textAnchor="middle" style={{ fill: dark ? "#FFFFFF" : "#0F2238", fontSize: size * 0.15, fontFamily: "var(--mono)", fontWeight: 700 }}>
        {value === null ? "—" : (v * 100).toFixed(1)}<tspan style={{ fontSize: size * 0.07, fill: dark ? "#8FD0FF" : "#3080C3" }}>%</tspan>
      </text>
      <text x={cx} y={cy + r * 0.72} textAnchor="middle" style={{ fontSize: 11, letterSpacing: ".14em", fill: dark ? "#A9C3DE" : "#6B819A" }}>{label.toUpperCase()}</text>
      <text x={tx1} y={ty1 - 4} textAnchor="middle" style={{ fontSize: 9.5, fill: dark ? "#C6D6E8" : "#3D5571" }}>target {(target * 100).toFixed(0)}</text>
      {sub && <text x={cx} y={size * 0.84} textAnchor="middle" style={{ fontSize: 11, fill: "#3D5571" }}>{sub}</text>}
    </svg>
  );
}

/* ---------------------------------------------------------------- Ring */
export function Ring({ value, size = 56, stroke = 6, color = "#3080C3", label }: { value: number | null; size?: number; stroke?: number; color?: string; label?: ReactNode }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(1, value ?? 0));
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
      <circle cx={size / 2} cy={size / 2} r={r} stroke="rgba(26,50,88,.09)" strokeWidth={stroke} fill="none" />
      <circle cx={size / 2} cy={size / 2} r={r} stroke={color} strokeWidth={stroke} fill="none" strokeLinecap="round"
        strokeDasharray={`${c * v} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} style={{ filter: `drop-shadow(0 1px 2px ${color}66)` }} />
      <text x="50%" y="50%" dominantBaseline="central" textAnchor="middle" style={{ fill: "#1A3258", fontSize: size * 0.24, fontFamily: "var(--mono)", fontWeight: 700 }}>
        {label ?? (value === null ? "—" : Math.round(v * 100))}
      </text>
    </svg>
  );
}

/* ---------------------------------------------------------------- Bars (grouped or stacked) */
export type Series = { key: string; label?: string; color: string; dashed?: boolean };

const CHAR_W = 6.2;
const clip = (t: string, n: number) => (t.length > n ? t.slice(0, Math.max(1, n - 1)) + "…" : t);

/** Decide how x tick labels are drawn so they never collide with each other or the y axis. */
function xTicks(labels: string[], iw: number, maxLabels: number) {
  const n = Math.max(1, labels.length);
  const slot = iw / n;
  const longest = Math.max(1, ...labels.map((l) => l.length));
  const flatChars = Math.max(3, Math.floor((slot - 6) / CHAR_W));
  if (longest <= flatChars) return { every: Math.max(1, Math.ceil(n / maxLabels)), rotate: false, chars: longest };
  const fitFlat = Math.floor(iw / (Math.min(longest, 12) * CHAR_W + 10));
  if (n <= 8 && fitFlat >= n) return { every: 1, rotate: false, chars: Math.max(4, flatChars) };
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.min(maxLabels, Math.floor(iw / 18)))));
  return { every, rotate: true, chars: Math.min(longest, 16) };
}

export function Bars({ data, x, series, height = 240, stacked = false, fmt = compact, onClick, xfmt, maxLabels = 18, highlight, refLine, xLabel, yLabel }: {
  data: any[]; x: string; series: Series[]; height?: number; stacked?: boolean; fmt?: (v: number) => string;
  onClick?: (d: any) => void; xfmt?: (v: any) => string; maxLabels?: number; highlight?: (d: any) => boolean;
  refLine?: { value: number; label: string }; xLabel?: string; yLabel?: string;
}) {
  const { ref, w } = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const labels = data.map((d) => String(xfmt ? xfmt(d[x]) : d[x] ?? ""));
  const max = useMemo(() => niceMax(Math.max(1e-9, refLine?.value ?? 0, ...data.map((d) => stacked ? series.reduce((s, k) => s + Math.max(0, +d[k.key] || 0), 0) : Math.max(...series.map((k) => +d[k.key] || 0))))), [data, series, stacked, refLine]);
  const yTickW = Math.max(...[0, 0.5, 1].map((t) => fmt(max * t).length)) * CHAR_W + 10;
  const padL0 = Math.max(36, yTickW) + (yLabel ? 16 : 0);
  const probe = xTicks(labels, Math.max(60, w - padL0 - 10), maxLabels);
  const textW = probe.chars * CHAR_W;
  const bw0 = Math.max(1, (w - padL0 - 10) / Math.max(1, data.length));
  const pad = {
    l: probe.rotate ? Math.max(padL0, Math.ceil(textW * 0.77 - bw0 / 2 + 6)) : padL0,
    r: 10, t: 10,
    b: (probe.rotate ? Math.ceil(textW * 0.64) + 18 : 24) + (xLabel ? 18 : 0),
  };
  const iw = Math.max(40, w - pad.l - pad.r), ih = Math.max(40, height - pad.t - pad.b);
  const tk = xTicks(labels, iw, maxLabels);
  const bw = iw / Math.max(1, data.length);
  const gap = Math.min(10, bw * 0.25);
  const tipLeft = hover === null ? 0 : Math.max(0, Math.min(w - 190, pad.l + hover * bw + bw / 2 + 12));
  return (
    <div ref={ref} style={{ width: "100%", position: "relative" }}>
      <svg width={w} height={ih + pad.t + pad.b} className="chart" onMouseLeave={() => setHover(null)}>
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={w - pad.r} y1={pad.t + ih * (1 - t)} y2={pad.t + ih * (1 - t)} className={t === 0 ? "axis" : "grid-l"} />
            <text x={pad.l - 6} y={pad.t + ih * (1 - t) + 3} textAnchor="end">{fmt(max * t)}</text>
          </g>
        ))}
        {yLabel && <text className="axis-title" transform={`translate(11 ${pad.t + ih / 2}) rotate(-90)`} textAnchor="middle">{yLabel}</text>}
        {xLabel && <text className="axis-title" x={pad.l + iw / 2} y={pad.t + ih + pad.b - 4} textAnchor="middle">{xLabel}</text>}
        {hover !== null && <rect x={pad.l + hover * bw} y={pad.t} width={bw} height={ih} fill="rgba(48,128,195,.07)" rx={4} />}
        {data.map((d, i) => {
          const x0 = pad.l + i * bw + gap / 2;
          const inner = bw - gap;
          let acc = 0;
          const hl = highlight?.(d);
          const cx = x0 + inner / 2, ty = pad.t + ih + 14;
          return (
            <g key={i} style={{ cursor: onClick ? "pointer" : undefined }} onClick={() => onClick?.(d)} onMouseEnter={() => setHover(i)}>
              {series.map((s, j) => {
                const v = Math.max(0, +d[s.key] || 0);
                const h = (v / max) * ih;
                const bx = stacked ? x0 : x0 + (inner / series.length) * j;
                const bW = stacked ? inner : inner / series.length - 1;
                const by = pad.t + ih - h - (stacked ? acc : 0);
                if (stacked) acc += h;
                return (
                  <rect key={s.key} x={bx} y={by} width={Math.max(1, bW)} height={Math.max(0, h)} rx={Math.min(4, bW / 3)}
                    fill={s.color} opacity={hl === false ? 0.35 : s.dashed ? 0.5 : hover === null || hover === i ? 0.92 : 0.55} stroke={s.dashed ? s.color : undefined} strokeDasharray={s.dashed ? "3 2" : undefined} />
                );
              })}
              <rect x={pad.l + i * bw} y={pad.t} width={bw} height={ih} fill="transparent" />
              {i % tk.every === 0 && (
                <text x={cx} y={ty} textAnchor={tk.rotate ? "end" : "middle"} transform={tk.rotate ? `rotate(-40 ${cx} ${ty})` : undefined}>
                  {clip(labels[i], tk.chars)}
                </text>
              )}
            </g>
          );
        })}
        {refLine && (
          <g>
            <line x1={pad.l} x2={w - pad.r} y1={pad.t + ih * (1 - refLine.value / max)} y2={pad.t + ih * (1 - refLine.value / max)} stroke="#1A3258" strokeWidth={1.4} strokeDasharray="6 4" opacity={0.75} />
            <text x={w - pad.r} y={pad.t + ih * (1 - refLine.value / max) - 5} textAnchor="end" style={{ fill: "#1A3258" }}>{refLine.label}</text>
          </g>
        )}
      </svg>
      {hover !== null && data[hover] && (
        <div className="chart-tip" style={{ left: tipLeft }}>
          <div style={{ fontWeight: 650, marginBottom: 4, maxWidth: 240, whiteSpace: "normal" }}>{labels[hover]}</div>
          {series.map((s) => (
            <div key={s.key} className="row between" style={{ gap: 12 }}>
              <span><i style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, background: s.color, marginRight: 6 }} />{s.label ?? s.key}</span>
              <b className="mono">{fmt(+data[hover][s.key] || 0)}</b>
            </div>
          ))}
          {stacked && series.length > 1 && (
            <div className="row between" style={{ gap: 12, borderTop: "1px solid var(--line)", marginTop: 4, paddingTop: 4 }}>
              <span className="muted">Total</span><b className="mono">{fmt(series.reduce((t, s) => t + (+data[hover][s.key] || 0), 0))}</b>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- Horizontal bar list */
export function HBars({ data, label, value, color = "#3080C3", fmt = compact, max: mx, onClick, sub }: {
  data: any[]; label: string; value: string; color?: string | ((d: any) => string); fmt?: (v: number) => string; max?: number;
  onClick?: (d: any) => void; sub?: (d: any) => ReactNode;
}) {
  const max = mx ?? Math.max(1e-9, ...data.map((d) => +d[value] || 0));
  return (
    <div className="col" style={{ gap: 9 }}>
      {data.map((d, i) => {
        const c = typeof color === "function" ? color(d) : color;
        return (
          <div key={i} className="hbar-row" style={{ cursor: onClick ? "pointer" : undefined }} onClick={() => onClick?.(d)} title={`${d[label]}: ${fmt(+d[value] || 0)}`}>
            <div className="row between" style={{ fontSize: 12.5, marginBottom: 4, alignItems: "flex-start" }}>
              <span className="ellipsis" style={{ maxWidth: "70%" }} title={String(d[label])}>{d[label]}{sub && <span className="muted"> · {sub(d)}</span>}</span>
              <span className="mono" style={{ color: `color-mix(in srgb, ${c} 78%, #0f2238)` }}>{fmt(+d[value] || 0)}</span>
            </div>
            <div className="bar-inline" style={{ height: 7 }}>
              <i style={{ width: `${Math.max(1.5, ((+d[value] || 0) / max) * 100)}%`, background: `linear-gradient(90deg, ${c}88, ${c})`, boxShadow: `0 1px 4px ${c}44` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

/* ---------------------------------------------------------------- Line / area with optional band */
export function Lines({ data, x, series, height = 240, fmt = compact, band, target, xfmt, yMin, area = true, maxLabels = 12, split, xLabel, yLabel }: {
  data: any[]; x: string; series: Series[]; height?: number; fmt?: (v: number) => string; band?: { lo: string; hi: string; color: string };
  target?: { value: number; label: string }; xfmt?: (v: any) => string; yMin?: number; area?: boolean; maxLabels?: number; split?: number;
  xLabel?: string; yLabel?: string;
}) {
  const { ref, w } = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const pad = { l: 46 + (yLabel ? 16 : 0), r: 14, t: 12, b: 30 + (xLabel ? 18 : 0) };
  const iw = w - pad.l - pad.r, ih = height - pad.t - pad.b;
  const vals = data.flatMap((d) => [...series.map((s) => d[s.key]), band ? d[band.hi] : null, target?.value]).filter((v) => v !== null && v !== undefined && isFinite(v)) as number[];
  const lo = yMin ?? 0;
  const hi = niceMax(Math.max(...vals, lo + 1e-9));
  const X = (i: number) => pad.l + (data.length <= 1 ? iw / 2 : (iw * i) / (data.length - 1));
  const Y = (v: number) => pad.t + ih - ((v - lo) / (hi - lo)) * ih;
  const path = (k: string) => {
    let d = "", started = false;
    data.forEach((r, i) => {
      const v = r[k];
      if (v === null || v === undefined || !isFinite(v)) { started = false; return; }
      d += `${started ? "L" : "M"}${X(i)},${Y(v)} `;
      started = true;
    });
    return d;
  };
  const tickLabels = data.map((r) => String(xfmt ? xfmt(r[x]) : r[x] ?? ""));
  const tickW = Math.max(1, ...tickLabels.map((l) => l.length)) * CHAR_W + 14;
  const every = Math.ceil(data.length / Math.max(2, Math.min(maxLabels, Math.floor(iw / tickW))));
  return (
    <div ref={ref} style={{ width: "100%", position: "relative" }}>
      <svg width={w} height={height} className="chart" onMouseLeave={() => setHover(null)}>
        <defs>
          {series.map((s) => (
            <linearGradient key={s.key} id={`ga-${s.key}`} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor={s.color} stopOpacity={0.35} />
              <stop offset="1" stopColor={s.color} stopOpacity={0} />
            </linearGradient>
          ))}
        </defs>
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={w - pad.r} y1={pad.t + ih * (1 - t)} y2={pad.t + ih * (1 - t)} className={t === 0 ? "axis" : "grid-l"} />
            <text x={pad.l - 6} y={pad.t + ih * (1 - t) + 3} textAnchor="end">{fmt(lo + (hi - lo) * t)}</text>
          </g>
        ))}
        {split !== undefined && split < data.length && (
          <g>
            <rect x={X(split)} y={pad.t} width={Math.max(0, w - pad.r - X(split))} height={ih} fill="rgba(109,93,224,.06)" />
            <text x={X(split) + 6} y={pad.t + 12} style={{ fill: "#5A4BC9" }}>forecast</text>
          </g>
        )}
        {band && (() => {
          const pts = data.map((r, i) => (r[band.hi] !== undefined && r[band.hi] !== null ? [X(i), Y(r[band.hi]), Y(r[band.lo])] : null)).filter(Boolean) as number[][];
          if (pts.length < 1) return null;
          const d = `M${pts.map((p) => `${p[0]},${p[1]}`).join(" L")} L${pts.slice().reverse().map((p) => `${p[0]},${p[2]}`).join(" L")} Z`;
          return <path d={d} fill={band.color} opacity={0.18} />;
        })()}
        {target && (
          <g>
            <line x1={pad.l} x2={w - pad.r} y1={Y(target.value)} y2={Y(target.value)} stroke="#1A3258" strokeDasharray="5 5" opacity={0.5} />
            <text x={w - pad.r} y={Y(target.value) - 5} textAnchor="end" style={{ fill: "#1A3258" }}>{target.label}</text>
          </g>
        )}
        {series.map((s) => (
          <g key={s.key}>
            {area && !s.dashed && <path d={`${path(s.key)} L${X(data.length - 1)},${Y(lo)} L${X(0)},${Y(lo)} Z`.replace(/^M/, "M")} fill={`url(#ga-${s.key})`} opacity={data.some((d) => d[s.key] == null) ? 0 : 1} />}
            <path d={path(s.key)} fill="none" stroke={s.color} strokeWidth={2.2} strokeDasharray={s.dashed ? "6 5" : undefined} strokeLinejoin="round" strokeLinecap="round" style={{ filter: `drop-shadow(0 1px 2px ${s.color}44)` }} />
            {data.map((r, i) => (r[s.key] !== null && r[s.key] !== undefined && (hover === i || data.length < 25)) ? (
              <circle key={i} cx={X(i)} cy={Y(r[s.key])} r={hover === i ? 4.5 : 2.6} fill="#FFFFFF" stroke={s.color} strokeWidth={2} />
            ) : null)}
          </g>
        ))}
        {data.map((r, i) => (
          <g key={i}>
            <rect x={X(i) - iw / Math.max(1, data.length) / 2} y={pad.t} width={iw / Math.max(1, data.length)} height={ih} fill="transparent" onMouseEnter={() => setHover(i)} />
            {i % every === 0 && <text x={X(i)} y={pad.t + ih + 18} textAnchor={i === 0 && data.length > 1 ? "start" : i === data.length - 1 && data.length > 1 ? "end" : "middle"}>{tickLabels[i]}</text>}
          </g>
        ))}
        {hover !== null && <line x1={X(hover)} x2={X(hover)} y1={pad.t} y2={pad.t + ih} stroke="rgba(26,50,88,.25)" />}
        {yLabel && <text className="axis-title" transform={`translate(11 ${pad.t + ih / 2}) rotate(-90)`} textAnchor="middle">{yLabel}</text>}
        {xLabel && <text className="axis-title" x={pad.l + iw / 2} y={height - 4} textAnchor="middle">{xLabel}</text>}
      </svg>
      {hover !== null && data[hover] && (
        <div className="chart-tip" style={{ left: Math.max(0, Math.min(w - 170, X(hover) + 10)) }}>
          <div className="muted" style={{ marginBottom: 4 }}>{xfmt ? xfmt(data[hover][x]) : data[hover][x]}</div>
          {series.map((s) => data[hover][s.key] !== null && data[hover][s.key] !== undefined && (
            <div key={s.key} className="row between"><span><i style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, background: s.color, marginRight: 6 }} />{s.label ?? s.key}</span><b className="mono">{fmt(data[hover][s.key])}</b></div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- Waterfall (time loss tree) */
export function Waterfall({ steps, height = 260 }: { steps: { label: string; minutes: number; kind: string }[]; height?: number }) {
  const { ref, w } = useWidth();
  const pad = { l: 50, r: 10, t: 16, b: 50 };
  const iw = w - pad.l - pad.r, ih = height - pad.t - pad.b;
  const total = Math.max(1, steps[0]?.minutes ?? 1);
  const colors: Record<string, string> = { total: "#3080C3", planned: "#7890A8", Availability: "#E5566B", Performance: "#F2A541", Quality: "#8B7CF6", result: "#22C3A6" };
  let run = total;
  const bw = iw / steps.length;
  return (
    <div ref={ref}>
      <svg width={w} height={height} className="chart">
        {[0, 0.5, 1].map((t) => <line key={t} x1={pad.l} x2={w - pad.r} y1={pad.t + ih * (1 - t)} y2={pad.t + ih * (1 - t)} className={t === 0 ? "axis" : "grid-l"} />)}
        {[0, 0.5, 1].map((t) => <text key={t} x={pad.l - 6} y={pad.t + ih * (1 - t) + 3} textAnchor="end">{compact((total * t) / 60)}h</text>)}
        {steps.map((s, i) => {
          let top: number, h: number;
          if (s.kind === "total" || s.kind === "result") { h = (Math.abs(s.minutes) / total) * ih; top = pad.t + ih - h; }
          else { const v = Math.abs(s.minutes); top = pad.t + ih - (run / total) * ih; h = (v / total) * ih; run -= v; }
          const x0 = pad.l + i * bw + bw * 0.18;
          return (
            <g key={i} className="hov">
              <rect x={x0} y={top} width={bw * 0.64} height={Math.max(1, h)} rx={5} fill={colors[s.kind] ?? "#3080C3"} opacity={0.92}>
                <title>{`${s.label}: ${Math.round(Math.abs(s.minutes))} min`}</title>
              </rect>
              <text x={x0 + bw * 0.32} y={top - 5} textAnchor="middle" style={{ fill: "#1A3258", fontFamily: "var(--mono)", fontSize: 10.5 }}>
                {s.kind === "total" || s.kind === "result" ? "" : "−"}{compact(Math.abs(s.minutes) / 60)}h
              </text>
              <foreignObject x={pad.l + i * bw} y={height - pad.b + 6} width={bw} height={44}>
                <div style={{ fontSize: 10.5, color: "#6B819A", textAlign: "center", lineHeight: 1.2, padding: "0 2px" }}>{s.label}</div>
              </foreignObject>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ---------------------------------------------------------------- Pareto */
export function Pareto({ data, label, value, height = 280, onClick, fmt = compact }: { data: any[]; label: string; value: string; height?: number; onClick?: (d: any) => void; fmt?: (v: number) => string }) {
  const { ref, w } = useWidth();
  const pad = { l: 46, r: 40, t: 14, b: 70 };
  const iw = w - pad.l - pad.r, ih = height - pad.t - pad.b;
  const tot = data.reduce((s, d) => s + (+d[value] || 0), 0) || 1;
  const max = niceMax(Math.max(...data.map((d) => +d[value] || 0), 1));
  const bw = iw / Math.max(1, data.length);
  let cum = 0;
  const pts = data.map((d, i) => { cum += +d[value] || 0; return [pad.l + i * bw + bw / 2, pad.t + ih - (cum / tot) * ih] as const; });
  const cut = pts.findIndex((_, i) => data.slice(0, i + 1).reduce((s, d) => s + (+d[value] || 0), 0) / tot >= 0.8);
  return (
    <div ref={ref}>
      <svg width={w} height={height} className="chart">
        {[0, 0.5, 1].map((t) => <line key={t} x1={pad.l} x2={w - pad.r} y1={pad.t + ih * (1 - t)} y2={pad.t + ih * (1 - t)} className={t === 0 ? "axis" : "grid-l"} />)}
        {[0, 0.5, 1].map((t) => <text key={t} x={pad.l - 6} y={pad.t + ih * (1 - t) + 3} textAnchor="end">{fmt(max * t)}</text>)}
        {[0, 0.8, 1].map((t) => <text key={t} x={w - pad.r + 6} y={pad.t + ih * (1 - t) + 3}>{t * 100}%</text>)}
        <line x1={pad.l} x2={w - pad.r} y1={pad.t + ih * 0.2} y2={pad.t + ih * 0.2} stroke="#8B7CF6" strokeDasharray="4 4" opacity={0.5} />
        {data.map((d, i) => {
          const h = ((+d[value] || 0) / max) * ih;
          return (
            <g key={i} className="hov" style={{ cursor: onClick ? "pointer" : undefined }} onClick={() => onClick?.(d)}>
              <rect x={pad.l + i * bw + bw * 0.15} y={pad.t + ih - h} width={bw * 0.7} height={h} rx={4}
                fill={i <= cut ? "url(#pg)" : "rgba(120,144,168,.45)"}>
                <title>{`${d[label]}: ${fmt(+d[value] || 0)} (${(((+d[value] || 0) / tot) * 100).toFixed(1)}%)`}</title>
              </rect>
              <text x={pad.l + i * bw + bw / 2} y={height - pad.b + 12} textAnchor="end" transform={`rotate(-40 ${pad.l + i * bw + bw / 2} ${height - pad.b + 12})`}>
                {String(d[label]).slice(0, 18)}
              </text>
            </g>
          );
        })}
        <defs><linearGradient id="pg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#4B9BE0" /><stop offset="1" stopColor="#1A3258" /></linearGradient></defs>
        <path d={`M${pts.map((p) => p.join(",")).join(" L")}`} fill="none" stroke="#8B7CF6" strokeWidth={2.2} />
        {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={2.8} fill="#FFFFFF" stroke="#8B7CF6" strokeWidth={1.8} />)}
      </svg>
    </div>
  );
}

/* ---------------------------------------------------------------- Heatmap */
export function Heatmap({ rows, cols, cell, rowLabel, colLabel, color = "48,128,195", fmt = compact, onCell }: {
  rows: any[]; cols: any[]; cell: (r: any, c: any) => number; rowLabel: (r: any) => string; colLabel: (c: any) => string;
  color?: string; fmt?: (v: number) => string; onCell?: (r: any, c: any) => void;
}) {
  const vals = rows.flatMap((r) => cols.map((c) => cell(r, c)));
  const max = Math.max(1e-9, ...vals);
  return (
    <div className="tbl-wrap" style={{ border: 0 }}>
      <table style={{ borderCollapse: "separate", borderSpacing: 3, fontSize: 11.5, width: "100%" }}>
        <thead>
          <tr>
            <th />
            {cols.map((c, i) => <th key={i} style={{ fontWeight: 500, color: "var(--muted)", padding: "0 2px 6px", fontSize: 10.5, verticalAlign: "bottom", minWidth: 46 }} title={colLabel(c)}>
              <div style={{ writingMode: "vertical-rl", transform: "rotate(180deg)", maxHeight: 110, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", margin: "0 auto" }}>{colLabel(c)}</div>
            </th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <td style={{ whiteSpace: "nowrap", paddingRight: 8, color: "var(--text-2)" }}>{rowLabel(r)}</td>
              {cols.map((c, j) => {
                const v = cell(r, c);
                const a = v > 0 ? 0.12 + 0.88 * Math.sqrt(v / max) : 0.03;
                return (
                  <td key={j} onClick={() => onCell?.(r, c)} title={`${rowLabel(r)} · ${colLabel(c)}: ${fmt(v)}`}
                    style={{ background: `rgba(${color},${a})`, borderRadius: 6, height: 30, textAlign: "center", fontFamily: "var(--mono)", fontSize: 10.5, color: a > 0.55 ? "#fff" : "var(--text-2)", cursor: onCell ? "pointer" : undefined }}>
                    {v > 0 ? fmt(v) : ""}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------------------------------------------------------------- Sparkline */
export function Spark({ values, color = "#4B9BE0", split, w = 120, h = 34 }: { values: number[]; color?: string; split?: number; w?: number; h?: number }) {
  if (!values.length) return null;
  const max = Math.max(...values), min = Math.min(...values);
  const X = (i: number) => (w * i) / Math.max(1, values.length - 1);
  const Y = (v: number) => h - 3 - ((v - min) / Math.max(1e-9, max - min)) * (h - 6);
  const pts = values.map((v, i) => `${X(i)},${Y(v)}`);
  const s = split ?? values.length;
  return (
    <svg width={w} height={h}>
      <polyline points={pts.slice(0, s).join(" ")} fill="none" stroke={color} strokeWidth={1.8} />
      {s < values.length && <polyline points={pts.slice(s - 1).join(" ")} fill="none" stroke="#8B7CF6" strokeWidth={1.8} strokeDasharray="3 3" />}
      <circle cx={X(values.length - 1)} cy={Y(values[values.length - 1])} r={2.5} fill={s < values.length ? "#8B7CF6" : color} />
    </svg>
  );
}

/* ---------------------------------------------------------------- Spring gauge (tool life) */
export function SpringGauge({ used, color = "#3080C3", label, height = 150, width = 74 }: { used: number; color?: string; label?: ReactNode; height?: number; width?: number }) {
  const u = Math.max(0, Math.min(1.2, used));
  const free = height - 30;
  const coilH = free * (1 - 0.62 * Math.min(1, u));        // spring compresses as life is used
  const top = 14 + (free - coilH);
  const turns = 7;
  let d = `M${width / 2},${top}`;
  for (let i = 0; i < turns; i++) {
    const y0 = top + (coilH / turns) * i;
    const y1 = y0 + coilH / turns / 2;
    const y2 = y0 + coilH / turns;
    d += ` C${width * 0.98},${y0} ${width * 0.98},${y1} ${width / 2},${y1} C${width * 0.02},${y1} ${width * 0.02},${y2} ${width / 2},${y2}`;
  }
  return (
    <svg width={width} height={height + 18} role="img" aria-label={`Tool life used ${(u * 100).toFixed(0)}%`}>
      <defs>
        <linearGradient id={`sg-${color.replace(/[^a-z0-9]/gi, "")}`} x1="0" x2="1">
          <stop offset="0" stopColor="#9FB3C8" /><stop offset=".5" stopColor={color} /><stop offset="1" stopColor="#9FB3C8" />
        </linearGradient>
      </defs>
      <rect x={6} y={top - 8} width={width - 12} height={6} rx={2} fill="url(#steelp)" stroke="rgba(26,50,88,.25)" />
      <path d={d} fill="none" stroke={`url(#sg-${color.replace(/[^a-z0-9]/gi, "")})`} strokeWidth={4} strokeLinecap="round" style={{ filter: `drop-shadow(0 1px 2px ${color}66)` }} />
      <rect x={6} y={height - 14} width={width - 12} height={6} rx={2} fill="#9FB3C8" opacity={0.7} />
      <defs><linearGradient id="steelp" x1="0" x2="1"><stop offset="0" stopColor="#7D93AA" /><stop offset=".5" stopColor="#E9F1F8" /><stop offset="1" stopColor="#7D93AA" /></linearGradient></defs>
      <text x={width / 2} y={height + 12} textAnchor="middle" style={{ fill: color, fontFamily: "var(--mono)", fontSize: 12, fontWeight: 700 }}>
        {label ?? `${Math.round(u * 100)}%`}
      </text>
    </svg>
  );
}

/* ---------------------------------------------------------------- Donut */
export function Donut({ parts, size = 150, center }: { parts: { label: string; value: number; color: string }[]; size?: number; center?: ReactNode }) {
  const tot = parts.reduce((s, p) => s + Math.max(0, p.value), 0) || 1;
  const r = size / 2 - 12;
  let a = 0;
  return (
    <svg width={size} height={size}>
      {parts.map((p, i) => {
        const a0 = a, a1 = a + (Math.max(0, p.value) / tot) * 360;
        a = a1;
        if (a1 - a0 < 0.5) return null;
        return <path key={i} d={arc(size / 2, size / 2, r, a0 + 1, Math.max(a0 + 1.2, a1 - 1))} stroke={p.color} strokeWidth={16} fill="none" strokeLinecap="butt"><title>{`${p.label}: ${compact(p.value)}`}</title></path>;
      })}
      <foreignObject x={size * 0.2} y={size * 0.3} width={size * 0.6} height={size * 0.4}>
        <div style={{ textAlign: "center", fontSize: 12, color: "#3D5571", lineHeight: 1.2 }}>{center}</div>
      </foreignObject>
    </svg>
  );
}

export const Legend = ({ items }: { items: { l: string; c: string; dashed?: boolean }[] }) => (
  <div className="legend">{items.map((i) => <span key={i.l}><i style={{ background: i.dashed ? "transparent" : i.c, border: i.dashed ? `1.5px dashed ${i.c}` : undefined }} />{i.l}</span>)}</div>
);
