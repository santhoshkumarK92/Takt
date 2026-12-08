import { useEffect, useMemo, useState, type CSSProperties } from "react";
import type { PageProps } from "../App";
import { post, qs, session, useApi } from "../lib/api";
import { inr, mshort, num, pct } from "../lib/format";
import { AiChip, Card, Loading } from "../components/ui";
import { AgentAction, ChapterIntro } from "../components/story-ui";
import { HowCalc, MethodTag, Step } from "../components/method";
import { Icon } from "../components/Icon";
import { PressSchedule } from "../components/PlanBoard";

/* Capacity, told as a business story:
     1 Can we deliver?            opens on the baseline (today's forecast). One explicit scenario banner when you change anything.
     2 Where it's tight           machine × month load heatmap
     3 Who would be let down      pieces at risk by customer and month
     4 The cheapest way through   LP optimiser: OEE recovery, re-routing, Sundays — with the agents to act
     Details: this week's press schedule, shift by shift. */

const MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const EXAMPLES = ["What if ZF pulls February forward by 25%?", "All customers +25% in January", "BMW drops 15% and we gain 3 OEE points", "Bosch +30% with 2 Sundays a month"];
const LEVER: Record<string, { l: string; c: string }> = {
  oee: { l: "Recover OEE", c: "#F2A541" }, move: { l: "Move to another press", c: "#22C3A6" },
  sunday: { l: "Sunday shifts", c: "#8B7CF6" }, unmet: { l: "Still short", c: "#E5566B" },
};
type Sc = { cust: string; uplift: number; month: number; gain: number; sun: number };
const BASE: Sc = { cust: "", uplift: 0, month: 0, gain: 0, sun: 0 };
const d = (i: number) => ({ ["--d" as any]: `${i * 40}ms` }) as CSSProperties;

export default function Capacity({ go }: PageProps) {
  const [sc, setSc] = useState<Sc>(BASE);
  const [deb, setDeb] = useState<Sc>(BASE);
  const [prompt, setPrompt] = useState("");
  const [parsed, setParsed] = useState<any>(null);
  const [parsing, setParsing] = useState(false);
  const [week, setWeek] = useState(false);
  useEffect(() => { const t = setTimeout(() => setDeb(sc), 300); return () => clearTimeout(t); }, [sc]);
  const q = qs({ uplift_customer: deb.cust || undefined, uplift_pct: deb.uplift || undefined, oee_gain_pts: deb.gain || undefined, sunday_working: deb.sun || undefined, uplift_month: deb.month || undefined });
  const { data: cap, error, reload } = useApi<any>(`/api/capacity${q}`);
  const opt = useApi<any>(`/api/foresee/optimise${q}`);
  const isBase = JSON.stringify(sc) === JSON.stringify(BASE);
  const custName = (c: string) => c === "ALL" ? "All customers" : (cap?.customers ?? []).find((x: any) => x.code === c)?.name ?? c;
  const label = isBase ? "Baseline — today's forecast, today's OEE, Sundays off" : [
    sc.cust && sc.uplift ? `${custName(sc.cust)} ${sc.uplift > 0 ? "+" : ""}${sc.uplift}%${sc.month ? ` in ${MONTHS[sc.month]}` : ""}` : null,
    sc.gain ? `+${sc.gain} OEE points` : null, sc.sun ? `${sc.sun} Sunday${sc.sun > 1 ? "s" : ""} a month` : null,
  ].filter(Boolean).join(" · ") || "Scenario";

  const ask = async (text: string) => {
    if (!text.trim()) return;
    setPrompt(text); setParsing(true);
    try {
      const s = await post<any>("/api/foresee/scenario", { prompt: text });
      setParsed(s);
      setSc({ cust: s.uplift_customer ?? "", uplift: Math.round(s.uplift_pct ?? 0), month: s.uplift_month ?? 0, gain: Math.round(s.oee_gain_pts ?? 0), sun: s.sunday_working ?? 0 });
    } catch (e: any) { setParsed({ summary: e.message, mode: "engine" }); }
    setParsing(false);
  };

  if (error && !cap) return <Card><p>Capacity could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  const over = (cap?.machines ?? []).filter((m: any) => m.status === "overload");
  const tight = (cap?.machines ?? []).filter((m: any) => m.status === "tight");
  return (
    <>
      <ChapterIntro kicker="Chapter 3 · Foresee — can we deliver every order, and what is the cheapest way if not?" />

      <Card className="sf-hero" title={<Step n={1} tags={["analytics", "ai"]}>Can we deliver?</Step>} right={<HowCalc card="capacity" go={go} />}>
        <div className={`cp-banner ${isBase ? "base" : "scn"}`}>
          <Icon name={isBase ? "check" : "spark"} size={15} />
          <span><b>{isBase ? "You are looking at the baseline." : "You are looking at a what-if:"}</b> {label}</span>
          {!isBase && <button className="btn btn-sm" onClick={() => { setSc(BASE); setParsed(null); setPrompt(""); }}><Icon name="refresh" size={12} /> Back to baseline</button>}
        </div>
        {cap ? (
          <p className="ls-head" style={{ marginTop: 14 }}>
            {over.length === 0 && tight.length === 0 ? "Yes — every machine stays under 90% load for the next three months."
              : over.length === 0 ? `Yes, but ${tight.length} machine${tight.length > 1 ? "s run" : " runs"} above 90%: ${tight.map((m: any) => m.short).join(", ")}.`
              : `Not without help: ${over.map((m: any) => m.short).join(", ")} ${over.length > 1 ? "go" : "goes"} over 100%. The cheapest way through costs ${opt.data ? inr(opt.data.total_cost_inr) : "…"}.`}
          </p>
        ) : <Loading h={40} />}
        <div className="nl-box">
          <Icon name="spark" size={18} />
          <input className="nl-input" value={prompt} placeholder="Ask a what-if… e.g. What if ZF pulls February forward by 25%?" onChange={(e) => setPrompt(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask(prompt)} />
          <button className="btn btn-primary" onClick={() => ask(prompt)} disabled={parsing}>{parsing ? "Reading…" : "Try it"}</button>
        </div>
        <div className="row wrap" style={{ gap: 6, marginTop: 8 }}>{EXAMPLES.map((e) => <button key={e} className="chip" onClick={() => setPrompt(e)}>{e}</button>)}</div>
        {parsed && <div className="row" style={{ gap: 8, fontSize: 13, marginTop: 8 }}><AiChip mode={parsed.mode} /> Understood as <b>{parsed.summary}</b></div>}
        <div className="cp-sliders">
          <label className="fld">Customer
            <select className="select" value={sc.cust} onChange={(e) => setSc({ ...sc, cust: e.target.value })}>
              <option value="">No change</option><option value="ALL">All customers</option>
              {(cap?.customers ?? []).map((c: any) => <option key={c.code} value={c.code}>{c.name}</option>)}
            </select>
          </label>
          <label className="fld">Month
            <select className="select" value={sc.month} onChange={(e) => setSc({ ...sc, month: +e.target.value })}>
              <option value={0}>All 3 months</option>
              {(cap?.months ?? []).map((m: string) => { const n = Number(m.slice(5, 7)); return <option key={m} value={n}>{MONTHS[n]} only</option>; })}
            </select>
          </label>
          <label className="fld">Order change <b className="mono">{sc.uplift > 0 ? "+" : ""}{sc.uplift}%</b>
            <input type="range" min={-30} max={60} step={5} value={sc.uplift} onChange={(e) => setSc({ ...sc, uplift: +e.target.value })} /></label>
          <label className="fld">OEE improvement <b className="mono">+{sc.gain} pts</b>
            <input type="range" min={0} max={15} step={1} value={sc.gain} onChange={(e) => setSc({ ...sc, gain: +e.target.value })} /></label>
          <label className="fld">Sunday working <b className="mono">{sc.sun} / month</b>
            <input type="range" min={0} max={4} step={1} value={sc.sun} onChange={(e) => setSc({ ...sc, sun: +e.target.value })} /></label>
        </div>
      </Card>

      {!cap ? <Loading rows={2} h={240} /> : (
        <>
          <Card title={<Step n={2} tags={["analytics"]}>Where it's tight</Step>}
            sub="Hours each machine needs ÷ hours it has, per month, at its own OEE. Red = more work than time.">
            <Heat cap={cap} />
          </Card>

          <Card title={<Step n={3} tags={["analytics"]}>Who would be let down</Step>}
            sub="Pieces that could not be made on time if nothing changes, shared over the customers whose parts run on the overloaded machines.">
            <Risk rows={cap.delivery_risk ?? []} />
          </Card>

          <Card title={<Step n={4} tags={["optimiser", "agent"]}>The cheapest way through</Step>}
            sub="The optimiser tries every mix of OEE recovery, moving parts to a sister press and Sunday shifts, and picks the cheapest that closes every gap."
            right={<HowCalc card="optimiser" go={go} />}>
            <Plan opt={opt.data} sugg={cap.suggestions} />
          </Card>
        </>
      )}

      <div className="ls-details">
        <button className="btn btn-sm" onClick={() => setWeek(!week)}><Icon name={week ? "x" : "calendar"} size={13} /> {week ? "Hide this week's schedule" : "This week's press schedule, shift by shift"}</button>
        <span className="muted" style={{ fontSize: 12 }}>The 3-month view above plans months; the schedule sequences the coming week.</span>
      </div>
      {week && <PressSchedule />}
    </>
  );
}

function Heat({ cap }: { cap: any }) {
  const col = (v: number) => v > 1 ? `rgba(214,69,92,${Math.min(0.95, 0.35 + (v - 1) * 2)})` : v > 0.9 ? "rgba(196,122,18,.55)" : `rgba(48,128,195,${0.08 + v * 0.35})`;
  return (
    <div className="cp-heat">
      <div className="cp-hr cp-hh"><span /> {cap.months.map((m: string) => <span key={m}>{mshort(m)}</span>)}<span>OEE used</span></div>
      {cap.machines.map((m: any, i: number) => (
        <div key={m.machine_no} className="cp-hr" style={d(i)}>
          <span className="cp-hn">{m.short}</span>
          {m.months.map((x: any) => (
            <span key={x.month} className="cp-cell" style={{ background: col(x.load ?? 0), color: (x.load ?? 0) > 0.9 ? "#fff" : "var(--text)" }}
              title={`${m.short} · ${mshort(x.month)}: needs ${num(x.need_h)} h of ${num(x.avail_h)} h`}>
              {pct(x.load, 0)}
            </span>
          ))}
          <span className="mono muted" style={{ fontSize: 12 }}>{pct(m.oee_used, 0)}</span>
        </div>
      ))}
    </div>
  );
}

function Risk({ rows }: { rows: any[] }) {
  const by = useMemo(() => {
    const g = new Map<string, any>();
    rows.forEach((r) => { const x = g.get(r.code) ?? { name: r.name, pcs: 0, months: [] as any[] }; x.pcs += r.pcs; x.months.push(r); g.set(r.code, x); });
    return [...g.values()].sort((a, b) => b.pcs - a.pcs);
  }, [rows]);
  if (!by.length) return <div className="cp-ok"><Icon name="check" size={16} /> Every customer's pieces fit in the time available.</div>;
  const max = Math.max(...by.map((x) => x.pcs), 1);
  return (
    <div className="cp-risk">
      {by.map((x, i) => (
        <div key={x.name} className="cp-risk-r" style={d(i)}>
          <b>{x.name}</b>
          <span className="cp-risk-bar"><i style={{ width: `${(x.pcs / max) * 100}%` }} /></span>
          <span className="mono">{num(x.pcs)} pcs</span>
          <small>{x.months.map((m: any) => `${mshort(m.month)} ${num(m.pcs)}`).join(" · ")}</small>
        </div>
      ))}
    </div>
  );
}

function Plan({ opt, sugg }: { opt: any; sugg: any[] }) {
  const role = session.user?.role ?? "";
  const canMove = ["plant_head", "admin", "planning"].includes(role);
  if (!opt) return <Loading h={200} />;
  const moves = sugg.filter((s) => s.type === "move");
  return (
    <div className="cp-plan">
      <div>
        <p className="ls-head" style={{ fontSize: 17, margin: "0 0 10px" }}>{opt.text}</p>
        {Object.keys(opt.mix_h ?? {}).length > 0 && (
          <>
            <div className="mix">{Object.entries(opt.mix_h).map(([k, v]: any) => <i key={k} title={`${LEVER[k]?.l}: ${v} h`} style={{ flex: v, background: LEVER[k]?.c }} />)}</div>
            <div className="row wrap" style={{ gap: 10, margin: "8px 0 12px", fontSize: 12 }}>
              {Object.entries(opt.mix_h).map(([k, v]: any) => <span key={k}><i className="cp-dot" style={{ background: LEVER[k]?.c }} />{LEVER[k]?.l ?? k}: <b className="mono">{num(v)} h</b></span>)}
            </div>
          </>
        )}
        <div className="col" style={{ gap: 6 }}>
          {opt.plan.map((p: any, i: number) => (
            <div key={i} className="opt-row" style={{ borderLeftColor: LEVER[p.lever]?.c }}>
              <div className="grow"><div style={{ fontSize: 12.5, fontWeight: 600 }}>{p.label}</div><div className="muted" style={{ fontSize: 11 }}>{p.short} · {mshort(p.month)}</div></div>
              <div className="right"><div className="mono" style={{ fontSize: 12 }}>{num(p.hours, 0)} h</div><div className="mono muted" style={{ fontSize: 11 }}>{p.lever === "unmet" ? "—" : inr(p.cost_inr)}</div></div>
            </div>
          ))}
        </div>
        {opt.plan.length > 0 && <div className="cp-total"><span>Total cost of the plan</span><b className="mono">{inr(opt.total_cost_inr)}</b></div>}
      </div>
      <div className="col" style={{ gap: 10 }}>
        <div className="ls-k">Act <MethodTag m="agent" /></div>
        {moves.length === 0 && opt.plan.length === 0 && <p className="muted" style={{ fontSize: 12.5, margin: 0 }}>Nothing to change — the plan fits.</p>}
        {moves.slice(0, 3).map((m: any) => (
          <div key={m.part_no + m.month} className="cp-act">
            <p>{m.text}</p>
            {canMove ? <AgentAction label="Re-sequence the order (CO02)" icon="arrow" action={{
              action_type: "move", key: `cap:mv:${m.part_no}:${m.month}`, machine_no: m.to_machine, from_machine: m.machine_no, short: m.to_short,
              part_no: m.part_no, qty: m.qty, shift: "S1", action: `Move ${num(m.qty)} pcs of ${m.part_no} to ${m.to_short}`, reason: m.text, value_inr: 0 }} />
              : <span className="muted" style={{ fontSize: 12 }}>Planning re-sequences orders.</span>}
          </div>
        ))}
        {opt.plan.filter((p: any) => p.lever === "sunday").slice(0, 2).map((p: any) => (
          <div key={p.machine_no + p.month} className="cp-act">
            <p>{p.label} in {mshort(p.month)}: {num(p.hours, 0)} h for {inr(p.cost_inr)}.</p>
            {canMove ? <AgentAction label="Request the Sunday roster" icon="calendar" action={{
              action_type: "sunday", key: `cap:su:${p.machine_no}:${p.month}`, machine_no: p.machine_no, short: p.short, month: p.month.slice(0, 7),
              sundays: Math.max(1, Math.ceil(p.hours / 21)), action: `Sunday shift on ${p.short} (${mshort(p.month)})`, reason: p.label, value_inr: p.cost_inr }} /> : null}
          </div>
        ))}
        <p className="sf-hero-how">{opt.method}</p>
      </div>
    </div>
  );
}
