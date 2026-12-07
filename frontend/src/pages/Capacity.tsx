import { useEffect, useState } from "react";
import type { PageProps } from "../App";
import { post, qs, useApi } from "../lib/api";
import { inr, mshort, num, pct } from "../lib/format";
import { AiChip, Badge, Card, Kpi, PageState, StatusBadge, Table } from "../components/ui";
import { Bars, Legend } from "../components/charts";
import { ChapterIntro } from "../components/story-ui";
import { Icon } from "../components/Icon";
import { PressSchedule } from "../components/PlanBoard";

const MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const EXAMPLES = ["What if ZF pulls February forward by 25%?", "All customers +25% in January", "BMW drops 15% and we gain 3 OEE points", "Bosch +30% with 2 Sundays a month"];
const LEVER: Record<string, { l: string; k: string; c: string }> = {
  oee: { l: "Recover OEE", k: "watch", c: "#F2A541" }, move: { l: "Re-route", k: "good", c: "#22C3A6" },
  sunday: { l: "Sunday shifts", k: "violet", c: "#8B7CF6" }, unmet: { l: "Unmet", k: "crit", c: "#E5566B" },
};

export default function Capacity(_: PageProps) {
  const [cust, setCust] = useState("C-BMW");
  const [uplift, setUplift] = useState(20);
  const [month, setMonth] = useState(0);
  const [gain, setGain] = useState(0);
  const [sun, setSun] = useState(0);
  const [prompt, setPrompt] = useState("");
  const [parsed, setParsed] = useState<any>(null);
  const [parsing, setParsing] = useState(false);
  const [debounced, setDebounced] = useState({ cust, uplift, gain, sun, month });
  useEffect(() => { const t = setTimeout(() => setDebounced({ cust, uplift, gain, sun, month }), 300); return () => clearTimeout(t); }, [cust, uplift, gain, sun, month]);
  const q = qs({ uplift_customer: debounced.cust, uplift_pct: debounced.uplift, oee_gain_pts: debounced.gain, sunday_working: debounced.sun, uplift_month: debounced.month || undefined });
  const { data: d, loading, error, reload } = useApi<any>(`/api/capacity${q}`);
  const opt = useApi<any>(`/api/foresee/optimise${q}`);
  const rows = (d?.machines ?? []).map((m: any) => ({ short: m.short, ...Object.fromEntries(m.months.map((x: any, i: number) => [`m${i}`, x.load])) }));
  const over = (d?.machines ?? []).filter((m: any) => m.status === "overload");
  const tight = (d?.machines ?? []).filter((m: any) => m.status === "tight");

  const ask = async (text: string) => {
    if (!text.trim()) return;
    setPrompt(text); setParsing(true);
    try {
      const s = await post<any>("/api/foresee/scenario", { prompt: text });
      setParsed(s);
      setCust(s.uplift_customer ?? ""); setUplift(Math.round(s.uplift_pct ?? 0)); setMonth(s.uplift_month ?? 0);
      setGain(Math.round(s.oee_gain_pts ?? 0)); setSun(s.sunday_working ?? 0);
    } catch (e: any) { setParsed({ summary: e.message, mode: "engine" }); }
    setParsing(false);
  };

  return (
    <>
      <ChapterIntro kicker="Chapter 3 · Foresee — how we deliver every order" />
      <Card corners>
        <div data-story="nl" className="col" style={{ gap: 10 }}>
          <div className="nl-box">
            <Icon name="spark" size={18} />
            <input className="nl-input" value={prompt} placeholder="Ask a what-if… e.g. What if ZF pulls February forward by 25%?" onChange={(e) => setPrompt(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask(prompt)} />
            <button className="btn btn-primary" onClick={() => ask(prompt)} disabled={parsing}>{parsing ? "Reading…" : "Plan it"}</button>
          </div>
          <div className="pill-list">{EXAMPLES.map((e) => <span key={e} className="pill" onClick={() => ask(e)}>{e}</span>)}</div>
          {parsed && <div className="row" style={{ gap: 8, fontSize: 13 }}><AiChip mode={parsed.mode} /> Understood as <b>{parsed.summary}</b> — sliders set below.</div>}
          <div className="grid g-5">
            <label className="fld">Customer
              <select className="select" value={cust} onChange={(e) => setCust(e.target.value)}>
                <option value="">No change</option><option value="ALL">All customers</option>
                {(d?.customers ?? []).map((c: any) => <option key={c.code} value={c.code}>{c.name}</option>)}
              </select>
            </label>
            <label className="fld">Month
              <select className="select" value={month} onChange={(e) => setMonth(+e.target.value)}>
                <option value={0}>All 3 months</option>
                {(d?.months ?? []).map((m: string) => { const n = Number(m.slice(5, 7)); return <option key={m} value={n}>{MONTHS[n]} only</option>; })}
              </select>
            </label>
            <label className="fld">Order change: <b className="mono" style={{ color: "var(--text)" }}>{uplift > 0 ? "+" : ""}{uplift}%</b>
              <input type="range" min={-30} max={60} step={5} value={uplift} onChange={(e) => setUplift(+e.target.value)} /></label>
            <label className="fld">OEE improvement: <b className="mono" style={{ color: "var(--text)" }}>+{gain} pts</b>
              <input type="range" min={0} max={15} step={1} value={gain} onChange={(e) => setGain(+e.target.value)} /></label>
            <label className="fld">Sunday working: <b className="mono" style={{ color: "var(--text)" }}>{sun} / month</b>
              <input type="range" min={0} max={4} step={1} value={sun} onChange={(e) => setSun(+e.target.value)} /></label>
          </div>
        </div>
      </Card>
      <PageState loading={loading && !d} error={error} retry={reload}>
        {d && (
          <>
            <div className="grid g-4 stagger">
              <Kpi label="Machines overloaded" icon="alert" value={over.length} color={over.length ? "var(--crit)" : "var(--good)"} delta={over.map((m: any) => m.short).join(", ") || "none"} />
              <Kpi label="Machines tight (> 90%)" icon="clock" value={tight.length} color={tight.length ? "var(--watch)" : "var(--good)"} delta={tight.map((m: any) => m.short).slice(0, 3).join(", ") || "none"} />
              <Kpi label="Cheapest fix" icon="target" value={opt.data ? inr(opt.data.total_cost_inr) : "…"} color="var(--good)" delta={opt.data ? `${num(opt.data.unmet_h)} h left unmet` : "optimising"} />
              <Kpi label="Horizon" icon="calendar" value="3 months" delta={d.months.map(mshort).join(" · ")} />
            </div>
            <div className="grid g-main">
              <Card title="Machine load by month" sub="Required hours ÷ available hours · above the line = cannot deliver" icon="factory"
                right={<Legend items={d.months.map((m: string, i: number) => ({ l: mshort(m), c: ["#4B9BE0", "#8B7CF6", "#22C3A6"][i] }))} />}>
                <Bars data={rows} x="short" height={340} fmt={(v) => `${Math.round(v * 100)}%`} refLine={{ value: 1, label: "100% capacity" }}
                  series={d.months.map((m: string, i: number) => ({ key: `m${i}`, label: mshort(m), color: ["#4B9BE0", "#8B7CF6", "#22C3A6"][i] }))} />
              </Card>
              <Card title="Find me a plan" sub="Optimiser: cheapest mix of OEE recovery, re-routes and Sundays" icon="spark">
                {!opt.data && <div className="skeleton" style={{ height: 240 }} />}
                {opt.data && (
                  <div className="col" style={{ gap: 10 }}>
                    <div style={{ fontSize: 13.5, lineHeight: 1.5, fontWeight: 600 }}>{opt.data.text}</div>
                    {Object.keys(opt.data.mix_h ?? {}).length > 0 && (
                      <div className="mix">
                        {Object.entries(opt.data.mix_h).map(([k, v]: any) => <i key={k} title={`${LEVER[k]?.l}: ${v} h`} style={{ flex: v, background: LEVER[k]?.c }} />)}
                      </div>
                    )}
                    <div className="row wrap" style={{ gap: 6 }}>{Object.entries(opt.data.mix_h ?? {}).map(([k, v]: any) => <Badge key={k} kind={LEVER[k]?.k ?? "muted"}>{LEVER[k]?.l ?? k}: {num(v)} h</Badge>)}</div>
                    <div className="col" style={{ gap: 6, maxHeight: 250, overflow: "auto" }}>
                      {opt.data.plan.map((p: any, i: number) => (
                        <div key={i} className="opt-row" style={{ borderLeftColor: LEVER[p.lever]?.c }}>
                          <div className="grow"><div style={{ fontSize: 12.5, fontWeight: 600 }}>{p.label}</div><div className="muted" style={{ fontSize: 11 }}>{p.short} · {mshort(p.month)}</div></div>
                          <div className="right"><div className="mono" style={{ fontSize: 12 }}>{num(p.hours, 0)} h</div><div className="mono muted" style={{ fontSize: 11 }}>{p.lever === "unmet" ? "—" : inr(p.cost_inr)}</div></div>
                        </div>
                      ))}
                    </div>
                    <div className="muted" style={{ fontSize: 11 }}>{opt.data.method}</div>
                  </div>
                )}
              </Card>
            </div>
            <PressSchedule />
            <Card title="Capacity table">
              <Table rows={d.machines} max={460} cols={[
                { k: "short", l: "Machine", r: (r) => <b>{r.short}</b> }, { k: "cost_center", l: "Cost center" },
                { k: "oee_used", l: "OEE used", num: true, r: (r) => pct(r.oee_used) },
                ...d.months.map((m: string, i: number) => ({
                  k: `m${i}`, l: mshort(m), num: true,
                  r: (r: any) => <span className={r.months[i].load > 1 ? "crit" : r.months[i].load > 0.9 ? "watch" : ""}>{pct(r.months[i].load, 0)} <span className="muted">({num(r.months[i].need_h)} / {num(r.months[i].avail_h)} h)</span></span>,
                })),
                { k: "status", l: "Status", r: (r) => <StatusBadge s={r.status} /> },
              ]} />
            </Card>
          </>
        )}
      </PageState>
    </>
  );
}
