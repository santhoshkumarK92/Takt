import { useState } from "react";
import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { dshort, inr, num, pct } from "../lib/format";
import { Badge, Card, Kpi, Table } from "../components/ui";
import { Lines, Spark } from "../components/charts";
import { AgentAction, ChapterIntro, CountUp, DetailDivider } from "../components/story-ui";
import { Icon } from "../components/Icon";
import Inventory from "./Inventory";
import { MaterialPlan } from "../components/PlanBoard";

const riskC = (p: number) => (p >= 0.5 ? "#E5566B" : p >= 0.2 ? "#F2A541" : "#22C3A6");

export default function Coil(props: PageProps) {
  const { data: d } = useApi<any>("/api/foresee/coil");
  const [sel, setSel] = useState<string | null>(null);
  const mats: any[] = d?.materials ?? [];
  const m = mats.find((x) => x.material_code === sel) ?? mats[0];
  const canPr = ["plant_head", "stores", "planning"].includes(props.user.role);
  return (
    <>
      <ChapterIntro kicker="Chapter 3 · Foresee — the right coil, on time" />
      {!d && <div className="skeleton" style={{ height: 380 }} />}
      {d && m && (
        <>
          <div className="grid g-4 stagger">
            <Kpi label="Coils at risk (≥ 30%)" icon="alert" value={mats.filter((x) => x.arrival_prob >= 0.3).length} color="var(--crit)" delta={`of ${mats.length} · risk before a new order could arrive`} />
            <Kpi label="Cash locked in excess coil" icon="coil" value={<CountUp value={d.cash_locked_inr} fmt={inr} />} color="var(--violet)" delta="Above safety + lead time + 30 days" />
            <Kpi label="Stock value" icon="box" value={inr(d.stock_value_inr)} delta={`as of ${dshort(d.as_of)}`} />
            <Kpi label="Simulated futures" icon="cpu" value={num(d.runs * mats.length)} delta={`${num(d.runs)} per coil`} />
          </div>
          <div className="grid g-main">
            <Card title="2,000 futures for one coil" sub="Stock over the next 120 days · shaded = P10–P90 of all simulated futures" icon="trend" corners
              right={<select className="select" style={{ width: 240 }} value={m.material_code} onChange={(e) => setSel(e.target.value)}>
                {mats.map((x) => <option key={x.material_code} value={x.material_code}>{x.description} · {pct(x.arrival_prob, 0)}</option>)}
              </select>}>
              <div data-story="mc">
                <div className="row" style={{ gap: 18, alignItems: "center", marginBottom: 8 }}>
                  <div className="prob" style={{ ["--pc" as any]: riskC(m.arrival_prob) }}>
                    <div className="prob-v mono"><CountUp value={m.arrival_prob * 100} fmt={(v) => `${Math.round(v)}%`} /></div>
                    <div className="muted" style={{ fontSize: 10.5, lineHeight: 1.2 }}>stock-out before a<br />new order arrives</div>
                  </div>
                  <div className="grow" style={{ fontSize: 13.5, lineHeight: 1.55 }}>
                    {m.text}
                    <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
                      Supplier <b>{m.supplier}</b> ({m.origin}) · promised {m.lead_days} d, P90 actual {m.lead_p90} d
                      {m.deterministic_stockout ? <> · a simple spreadsheet says {dshort(m.deterministic_stockout)}</> : null}
                    </div>
                  </div>
                </div>
                <Lines data={m.fan.map((f: any) => ({ date: f.date, p10: Math.max(0, f.p10), p50: Math.max(0, f.p50), p90: Math.max(0, f.p90), safety: m.safety_kg }))} yMin={0} x="date" xfmt={dshort} height={240} band={{ lo: "p10", hi: "p90", color: riskC(m.arrival_prob) }}
                  series={[{ key: "p50", label: "Median stock", color: "#3080C3" }, { key: "safety", label: "Safety stock", color: "#E5566B", dashed: true }]} fmt={(v) => `${Math.round(v / 1000)} t`} />
                <div className="row between wrap" style={{ gap: 10, marginTop: 10 }}>
                  <div style={{ fontSize: 13 }}>
                    {m.expedite ? <><Badge kind="crit">Expedite</Badge> Order-by date passed on <b>{dshort(m.risk_order_by)}</b> — order <b className="mono">{num(m.suggest_qty_kg / 1000, 1)} t</b> now and expedite.</>
                      : m.risk_order_by ? <>Order <b className="mono">{num(m.suggest_qty_kg / 1000, 1)} t</b> by <b>{dshort(m.risk_order_by)}</b> to stay above 95% service.</>
                      : <><Icon name="check" size={13} /> No order needed in the horizon.</>}
                    {m.excess_inr > 0 && <span className="muted"> · {inr(m.excess_inr)} locked in excess</span>}
                  </div>
                  {m.suggest_qty_kg > 0 && (canPr
                    ? <AgentAction key={m.material_code} label="Draft purchase requisition (ME51N)" icon="box" action={{
                        action_type: "pr", material_code: m.material_code, material_desc: m.description, qty_kg: m.suggest_qty_kg, need_by: m.risk_order_by,
                        supplier: m.supplier, price: m.price, short: m.description, action: `PR ${num(m.suggest_qty_kg / 1000, 1)} t ${m.description}`,
                        reason: `${pct(m.arrival_prob, 0)} risk of stock-out before arrival (Monte Carlo)${m.expedite ? " — expedite" : ""}`, value_inr: Math.round(m.suggest_qty_kg * m.price) }} />
                    : <span className="muted" style={{ fontSize: 12 }}><Icon name="lock" size={12} /> Stores or planning raise PRs.</span>)}
                </div>
              </div>
            </Card>
            <Card title="Every coil, ranked by risk" icon="coil">
              <div className="col" style={{ gap: 6, maxHeight: 470, overflow: "auto" }}>
                {mats.map((x) => (
                  <button key={x.material_code} className={`risk-row ${x.material_code === m.material_code ? "on" : ""}`} onClick={() => setSel(x.material_code)}>
                    <span className="risk-p mono" style={{ color: riskC(x.arrival_prob) }}>{pct(x.arrival_prob, 0)}</span>
                    <div className="grow" style={{ textAlign: "left" }}><div style={{ fontSize: 12.5, fontWeight: 600 }}>{x.description}</div><div className="muted" style={{ fontSize: 11 }}>{x.supplier} · {x.origin} · {pct(x.stockout_prob, 0)} in {d.horizon_days} d</div></div>
                    {x.expedite && <Badge kind="crit">Expedite</Badge>}
                    {x.excess_inr > 0 && <Badge kind="violet">{inr(x.excess_inr)}</Badge>}
                  </button>
                ))}
              </div>
            </Card>
          </div>
          <Card title="Supplier reliability" sub="Promised vs actual lead time over the last 24 deliveries" icon="factory">
            <Table rows={d.suppliers} max={300} cols={[
              { k: "name", l: "Supplier", r: (r) => <b>{r.name}</b> }, { k: "country", l: "Country" },
              { k: "promised_days", l: "Promised", num: true, r: (r) => `${r.promised_days} d` },
              { k: "actual_mean", l: "Actual avg / P90", num: true, r: (r) => <span className="mono">{num(r.actual_mean, 1)} / {num(r.actual_p90, 1)} d</span> },
              { k: "on_time_pct", l: "On time", num: true, r: (r) => <span className={r.on_time_pct < 85 ? "crit" : ""}>{r.on_time_pct}%</span> },
              { k: "late_mean_days", l: "Avg delay when late", num: true, r: (r) => `${num(r.late_mean_days, 1)} d` },
              { k: "history", l: "Last 24 lead times", r: (r) => <Spark values={r.history} w={140} h={26} color="#8B7CF6" /> },
            ]} />
            <div className="muted" style={{ fontSize: 11.5, marginTop: 8 }}>{d.method}</div>
          </Card>
        </>
      )}
      <MaterialPlan canPr={canPr} />
      <DetailDivider>Coil ledger · stock, cover and open POs</DetailDivider>
      <Inventory {...props} />
    </>
  );
}
