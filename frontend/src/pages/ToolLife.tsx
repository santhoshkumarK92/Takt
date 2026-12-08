import { useState, type CSSProperties } from "react";
import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { inr, kcount, num, pct } from "../lib/format";
import { Card, Loading } from "../components/ui";
import { Lines } from "../components/charts";
import { AgentAction, ChapterIntro } from "../components/story-ui";
import { HowCalc, MethodTag, Step } from "../components/method";
import { Icon } from "../components/Icon";
import Tools from "./Tools";

/* Tool Life, told as one decision for the next 24 hours:
     Regrind now · Fix the cause (regrinding won't help) · Leave it
   Each press has its own failure pattern (β): wears out, random, or early. The same β is used by the Morning Brief and
   the Agent Council, so every page tells the same story. Details: punch life ledger and nominal-life tool sets. */

const COL: Record<string, { t: string; s: string; c: string; icon: string }> = {
  regrind: { t: "Regrind now", s: "Wears out and close to its usual life — plan it before it breaks", c: "var(--crit)", icon: "tool" },
  cause: { t: "Fix the cause", s: "Breaks early or at random — more regrinds won't help", c: "var(--watch)", icon: "wrench" },
  leave: { t: "Leave it", s: "Low risk in the next 24 hours", c: "var(--good)", icon: "check" },
};
const d = (i: number) => ({ ["--d" as any]: `${i * 60}ms` }) as CSSProperties;

export default function ToolLife(props: PageProps) {
  const { go, user } = props;
  const { data: b, error, reload } = useApi<any>("/api/tools/board");
  const [sel, setSel] = useState<string | null>(null);
  const [ledger, setLedger] = useState(false);
  if (error && !b) return <Card><p>Tool Life could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  if (!b) return <><ChapterIntro kicker="Chapter 3 · Foresee" /><Loading rows={3} h={200} /></>;
  const cur = b.rows.find((r: any) => r.machine_no === sel) ?? b.rows[0];
  const canAct = ["plant_head", "admin", "maintenance", "supervisor"].includes(user.role);
  return (
    <>
      <ChapterIntro kicker="Chapter 3 · Foresee — regrind before it breaks, and know when regrinding won't help" />

      <Card className="sf-hero" title={<Step n={1} tags={["ml"]}>The next 24 hours</Step>} right={<HowCalc card="toollife" go={go} />}>
        <p className="ls-head">{b.headline}</p>
        <div className="tl-board">
          {(["regrind", "cause", "leave"] as const).map((k) => (
            <div key={k} className={`tl-col k-${k}`}>
              <div className="tl-col-h"><Icon name={COL[k].icon} size={15} /><b>{COL[k].t}</b><span className="mono">{b.counts[k]}</span></div>
              <small>{COL[k].s}</small>
              {b.rows.filter((r: any) => r.decision === k).map((r: any, i: number) => (
                <button key={r.machine_no} className={`tl-card ${cur?.machine_no === r.machine_no ? "on" : ""}`} style={d(i)} onClick={() => setSel(r.machine_no)}>
                  <span className="tl-card-n"><b>{r.short}</b><small>{r.pattern ? `${r.pattern} · β ${num(r.beta, 2)}` : "not enough breaks yet"}</small></span>
                  <span className="tl-p"><b className="mono">{pct(r.p24, 0)}</b><small>break in 24 h</small></span>
                  <span className="tl-life"><i style={{ width: `${Math.min(100, (r.life_used ?? 0) * 100)}%`, background: (r.life_used ?? 0) > 1 ? "var(--crit)" : undefined }} /></span>
                </button>
              ))}
            </div>
          ))}
        </div>
        <p className="sf-hero-how">₹ at stake in the next 24 hours across the presses that need action: <b>{inr(b.risk_inr)}</b> (chance of a break × what a break costs).</p>
      </Card>

      {cur && (
        <Card title={<Step n={2} tags={["ml", "agent"]}>{cur.short}: why this decision</Step>}
          sub="The curve is the chance the punch is still whole after a number of strokes, learned from this press's own breaks.">
          <div className="tl-detail">
            <div>
              <p className="tl-why">{cur.why}</p>
              <div className="mt-facts">
                <div><b className="mono">{kcount(cur.since)}</b><span>strokes since the last break</span></div>
                <div><b className="mono">{kcount(cur.mean_life)}</b><span>strokes a punch usually lasts here</span></div>
                <div><b className="mono">{inr(cur.break_inr)}</b><span>what a break costs · a planned regrind {inr(cur.regrind_inr)}</span></div>
              </div>
              {cur.optimum && <p className="sf-hero-how" style={{ marginTop: 10 }}><Icon name="target" size={12} /> Best regrind interval for this press: about <b>{kcount(cur.optimum.strokes)}</b> strokes — about {inr(cur.saving_month_inr)} a month cheaper than running to a break.</p>}
              <div className="row wrap" style={{ gap: 8, marginTop: 12 }}>
                {canAct && cur.decision === "regrind" && <AgentAction label={`Book the regrind (${cur.shift ?? "next shift"})`} icon="tool" action={{
                  action_type: "regrind", key: `tl:rg:${cur.machine_no}`, machine_no: cur.machine_no, short: cur.short, shift: cur.shift ?? "S3",
                  action: "Planned punch regrind (90 min)", priority: cur.p24 > 0.5 ? 1 : 2, value_inr: Math.max(0, cur.risk_inr - cur.regrind_inr),
                  reason: `${pct(cur.p24, 0)} chance of a punch break in the next 24 h` }} />}
                {canAct && cur.decision === "cause" && <AgentAction label="Raise a root-cause work order" icon="wrench" action={{
                  action_type: "pm", key: `tl:pm:${cur.machine_no}`, machine_no: cur.machine_no, short: cur.short, shift: "S3", priority: 1,
                  action: "Root-cause check: punch-die alignment, guide clearance, strip", value_inr: cur.risk_inr,
                  reason: `Failure pattern β ${num(cur.beta, 2)} (${cur.pattern}): breaks are not wear-driven` }} />}
                {canAct && cur.decision === "leave" && <AgentAction label="Alert me when the risk passes 35%" icon="eye" action={{
                  action_type: "watch", key: `tl:wt:${cur.machine_no}`, machine_no: cur.machine_no, short: cur.short, metric: "Punch break risk (24 h)",
                  condition: `> ${pct(b.alert, 0)}`, action: `Watch punch risk on ${cur.short}`, reason: "Low risk now", value_inr: 0 }} />}
                {!canAct && <span className="muted" style={{ fontSize: 12 }}><Icon name="lock" size={12} /> Maintenance or a supervisor acts on tool decisions.</span>}
              </div>
            </div>
            <div>
              <Lines data={cur.curve.map((c: any) => ({ ...c, reliability: c.reliability * 100 }))} x="strokes" xfmt={(v) => kcount(v)} height={220} yMin={0}
                fmt={(v) => `${Math.round(v)}%`} series={[{ key: "reliability", label: "Still whole", color: "#3080C3" }]} xLabel="Strokes since the last break" />
              <div className="tl-mark">Now: <b className="mono">{kcount(cur.since)}</b> strokes <MethodTag m="ml" title={`Weibull, β = ${cur.beta} (${cur.beta_source})`} /></div>
            </div>
          </div>
        </Card>
      )}

      <div className="ls-details">
        <button className="btn btn-sm" onClick={() => setLedger(!ledger)}><Icon name={ledger ? "x" : "layers"} size={13} /> {ledger ? "Hide the ledger" : "Punch life ledger and tool sets"}</button>
        <span className="muted" style={{ fontSize: 12 }}>Tool sets use the toolroom's nominal life (strokes per regrind), not the learned one.</span>
      </div>
      {ledger && <Tools {...props} />}
    </>
  );
}
