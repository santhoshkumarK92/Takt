import { useState } from "react";
import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { inr, num, pct } from "../lib/format";
import { Badge, Card } from "../components/ui";
import { Lines } from "../components/charts";
import { ChapterIntro, DetailDivider, STORY_PRESS } from "../components/story-ui";
import { Icon } from "../components/Icon";
import Tools from "./Tools";

const PHASE: Record<string, { c: string; l: string; k: string }> = {
  "early-life": { c: "#E5566B", l: "Early-life breaks", k: "crit" },
  random: { c: "#F2A541", l: "Random breaks", k: "watch" },
  "wear-out": { c: "#22C3A6", l: "Wear-out", k: "good" },
};
const phaseOf = (p: string) => PHASE[p] ?? (p?.startsWith("wear") ? PHASE["wear-out"] : PHASE.random);

export default function ToolLife(props: PageProps) {
  const { data: d } = useApi<any>("/api/foresee/reliability");
  const [sel, setSel] = useState<string>(STORY_PRESS);
  const ms: any[] = (d?.machines ?? []).filter((m: any) => m.beta);
  const m = ms.find((x) => x.machine_no === sel) ?? ms[0];
  return (
    <>
      <ChapterIntro kicker="Chapter 3 · Foresee — regrind before it breaks" />
      {!d && <div className="skeleton" style={{ height: 380 }} />}
      {m && (
        <div className="grid g-main">
          <Card title="Bathtub diagnosis" sub="Weibull shape β from strokes between breaks · band = 80% bootstrap interval" icon="coil" corners>
            <div data-story="bathtub" className="col" style={{ gap: 14 }}>
              <div className="pill-list">
                {ms.map((x) => <span key={x.machine_no} className={`pill ${x.machine_no === m.machine_no ? "on" : ""}`} onClick={() => setSel(x.machine_no)}>
                  <i className="pdot" style={{ background: phaseOf(x.phase).c }} />{x.short}</span>)}
              </div>
              <Bathtub beta={m.beta} lo={m.beta_lo} hi={m.beta_hi} />
              <div className="headline" style={{ borderColor: phaseOf(m.phase).c }}>
                <Badge kind={phaseOf(m.phase).k}>{phaseOf(m.phase).l}</Badge>
                <div style={{ fontSize: 14.5, lineHeight: 1.55, marginTop: 6 }}>{m.headline}</div>
              </div>
              <div className="grid g-4" style={{ gap: 10 }}>
                <Mini l="Break shifts" v={`${m.break_shifts} / ${m.shifts}`} />
                <Mini l="Mean life" v={`${num(m.mean_life / 1000, 1)}k strokes`} />
                <Mini l="Cost of a break" v={inr(m.cost_break_inr)} />
                <Mini l="Next-shift risk" v={pct(m.prob_next_shift, 0)} c={m.prob_next_shift > 0.3 ? "var(--crit)" : undefined} />
              </div>
            </div>
          </Card>
          <Card title="Optimal regrind interval" sub="Cost per 1,000 strokes for each regrind interval vs running to failure" icon="target"
            right={m.saving_month_inr > 0 ? <span className="mono good" style={{ fontWeight: 700 }}>{inr(m.saving_month_inr)}/month</span> : null}>
            <Lines data={m.curve.map((c: any) => ({ ...c, rtf: m.run_to_failure }))} x="strokes" xfmt={(v) => `${Math.round(v / 1000)}k`} height={260} fmt={(v) => `₹${Math.round(v)}`}
              series={[{ key: "cost", label: "Planned regrind", color: "#4B9BE0" }, { key: "rtf", label: "Run to failure", color: "#E5566B", dashed: true }]} xLabel="Regrind every … strokes" />
            <div className="col" style={{ gap: 6, marginTop: 10, fontSize: 13 }}>
              {m.optimum
                ? <div><Icon name="check" size={13} /> Optimum ≈ <b>{num(m.optimum.strokes / 1000, 0)}k strokes</b>{m.optimum_band ? <> (likely between {num(m.optimum_band[0] / 1000, 0)}k and {num(m.optimum_band[1] / 1000, 0)}k)</> : null} — ₹{num(m.optimum.cost, 0)} vs ₹{num(m.run_to_failure, 0)} per 1,000 strokes.</div>
                : <div><Icon name="alert" size={13} /> No interval beats running to failure here — the curve never dips below the red line. {m.phase === "early-life" ? "Fix the cause instead." : ""}</div>}
              <div className="muted" style={{ fontSize: 11.5 }}>{d.method}</div>
            </div>
          </Card>
        </div>
      )}
      {ms.length > 0 && (
        <Card title="Every press, one decision" icon="layers">
          <div className="grid g-4" style={{ gap: 10 }}>
            {ms.map((x) => (
              <button key={x.machine_no} className="decision" onClick={() => setSel(x.machine_no)} style={{ borderLeft: `3px solid ${phaseOf(x.phase).c}` }}>
                <div className="row between"><b>{x.short}</b><span className="mono">β {num(x.beta, 2)}</span></div>
                <div className="muted" style={{ fontSize: 11.5 }}>{phaseOf(x.phase).l} · {x.break_shifts} break shifts</div>
                <div style={{ fontSize: 12, marginTop: 4 }}>{x.optimum ? `Regrind every ~${Math.round(x.optimum.strokes / 1000)}k` : x.phase === "early-life" ? "Root-cause, not regrind" : "Regrind at changeover"}</div>
              </button>
            ))}
          </div>
        </Card>
      )}
      <DetailDivider>Punch life ledger · strokes, risk and regrind plan</DetailDivider>
      <Tools {...props} />
    </>
  );
}

const Mini = ({ l, v, c }: { l: string; v: string; c?: string }) => (
  <div className="mini"><div className="muted" style={{ fontSize: 10.5, textTransform: "uppercase", letterSpacing: ".06em" }}>{l}</div><div className="mono" style={{ fontWeight: 700, fontSize: 15, color: c }}>{v}</div></div>
);

/** A schematic bathtub curve with the press's β marked on it (β<1 early life · ≈1 random · >1 wear-out). */
function Bathtub({ beta, lo, hi }: { beta: number; lo: number; hi: number }) {
  const W = 560, H = 150, pad = 20;
  const bx = (b: number) => pad + (Math.min(3, Math.max(0.3, b)) - 0.3) / 2.7 * (W - pad * 2);
  const y = (x: number) => { const t = (x - pad) / (W - pad * 2); return H - 30 - 90 * (Math.pow(1 - t, 6) * 0.9 + Math.pow(t, 5) * 0.9) - 6; };
  let d = "";
  for (let x = pad; x <= W - pad; x += 6) d += `${x === pad ? "M" : "L"}${x},${y(x)} `;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} className="chart">
      <rect x={pad} y={10} width={bx(0.95) - pad} height={H - 40} fill="#E5566B" opacity={0.07} />
      <rect x={bx(0.95)} y={10} width={bx(1.15) - bx(0.95)} height={H - 40} fill="#F2A541" opacity={0.08} />
      <rect x={bx(1.15)} y={10} width={W - pad - bx(1.15)} height={H - 40} fill="#22C3A6" opacity={0.07} />
      <path d={d} fill="none" stroke="var(--muted)" strokeWidth={2} strokeDasharray="4 4" />
      <rect x={bx(lo)} y={18} width={Math.max(4, bx(hi) - bx(lo))} height={H - 56} rx={6} fill="#3080C3" opacity={0.16} />
      <line x1={bx(beta)} x2={bx(beta)} y1={14} y2={H - 30} stroke="#3080C3" strokeWidth={3} />
      <circle cx={bx(beta)} cy={y(bx(beta))} r={7} fill="#3080C3" stroke="#fff" strokeWidth={2} />
      <text x={bx(beta) + 10} y={26} fontSize={12} fontWeight={700} fill="var(--text)">β = {beta.toFixed(2)}</text>
      <text x={pad + 4} y={H - 12} fontSize={11} fill="#E5566B">Early life (β&lt;1)</text>
      <text x={bx(0.95) + 2} y={H - 12} fontSize={11} fill="#B7791F">Random</text>
      <text x={W - pad - 4} y={H - 12} fontSize={11} fill="#16876F" textAnchor="end">Wear-out (β&gt;1)</text>
    </svg>
  );
}
