import { Fragment, useState } from "react";
import { useApi } from "../lib/api";
import { compact, dshort, inr, mshort, num, pct } from "../lib/format";
import { Badge, Card, Kpi, Seg } from "./ui";
import { AgentAction, Mock } from "./story-ui";
import { Icon } from "./Icon";

const hhmm = (m: number) => {
  const t = (360 + Math.round(m)) % 1440;   // timeline starts 06:00
  return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
};

/** Shift-by-shift press schedule for the next 7 days (finite capacity, sequenced by coil). */
export function PressSchedule() {
  const [mode, setMode] = useState<"kernel" | "naive">("kernel");
  const { data: s } = useApi<any>(`/api/plan/schedule?mode=${mode}`);
  const [hover, setHover] = useState<any>(null);
  const H = s?.horizon_min ?? 10080;
  const k = s?.kpis;
  return (
    <Card title="Press schedule · next 7 days, shift by shift" icon="calendar" corners
      sub="Which part runs on which press, in which shift · finite capacity at each press's own OEE"
      right={<div className="row" style={{ gap: 8 }}>
        <Seg value={mode} onChange={(v) => setMode(v)} options={[{ v: "kernel", l: "KERNEL sequence" }, { v: "naive", l: "Every part, every day" }]} />
        <Mock label="Demand: mock SAP" />
      </div>}>
      <div data-story="schedule">
        {!s && <div className="skeleton" style={{ height: 420 }} />}
        {s && (
          <>
            <div className="grid g-4" style={{ marginBottom: 12 }}>
              <Kpi label="Production orders" icon="layers" value={k.orders} delta={`${k.machines} machines · ${dshort(s.days[0].day)}–${dshort(s.days[s.days.length - 1].day)}`} />
              <Kpi label="Changeovers this week" icon="refresh" value={mode === "kernel" ? k.changeovers_kernel : k.changeovers_naive}
                color={mode === "kernel" ? "var(--good)" : "var(--watch)"}
                delta={mode === "kernel" ? <><b className="mono">{k.changeovers_saved}</b> fewer than making every part every day</> : "a daily batch of every part"} />
              <Kpi label="Press-hours freed" icon="clock" value={`${num(k.hours_saved)} h`} color="var(--good)" delta="by grouping parts that share a coil" />
              <Kpi label="Orders that won't finish" icon="alert" value={k.late} color={k.late ? "var(--crit)" : "var(--good)"}
                delta={k.late ? "see the red rows" : `all fit · ${k.maintenance_blocks} maintenance stops blocked in`} />
            </div>
            <div className="gantt">
              <div className="gantt-head">
                <div className="gantt-lab" />
                <div className="gantt-days">
                  {s.days.map((d: any) => (
                    <div key={d.day} className="gantt-day"><b>{d.label}</b><div className="gantt-shifts">{s.shifts.map((x: any) => <span key={x.code}>{x.code}</span>)}</div></div>
                  ))}
                </div>
              </div>
              {s.machines.map((m: any) => (
                <div key={m.machine_no} className={`gantt-row ${m.shortfalls?.length ? "late" : ""}`}>
                  <div className="gantt-lab">
                    <b>{m.short}</b>
                    <span className="muted">{pct(m.load, 0)} busy · OEE {pct(m.oee_used, 0)}</span>
                  </div>
                  <div className="gantt-track">
                    {s.days.map((_: any, i: number) => <i key={i} className="gantt-grid" style={{ left: `${(i * 1440 / H) * 100}%` }} />)}
                    {m.blocks.map((b: any, i: number) => (
                      <span key={i} className={`gb gb-${b.type}`} onMouseEnter={() => setHover({ ...b, machine: m.short })} onMouseLeave={() => setHover(null)}
                        style={{ left: `${(b.start / H) * 100}%`, width: `${Math.max(0.12, ((b.end - b.start) / H) * 100)}%`, background: b.type === "run" ? b.color : undefined }} />
                    ))}
                  </div>
                </div>
              ))}
            </div>
            <div className="row between wrap" style={{ gap: 10, marginTop: 10 }}>
              <div className="legend">
                {s.customers.map((c: any) => <span key={c.code}><i style={{ background: c.color }} />{c.name}</span>)}
                <span><i className="lg-setup" />Changeover</span><span><i className="lg-maint" />Maintenance (from the Council)</span>
              </div>
              <div className="gantt-tip">
                {hover ? (hover.type === "run"
                  ? <><b>{hover.machine}</b> · {hover.label} · {hover.customer_name} · <b className="mono">{num(hover.qty)}</b> pcs · {hhmm(hover.start)}–{hhmm(hover.end)}</>
                  : <><b>{hover.machine}</b> · {hover.label} · {hhmm(hover.start)}–{hhmm(hover.end)}</>)
                  : <span className="muted">Hover a block for the part, customer, quantity and time</span>}
              </div>
            </div>
            <div className="muted" style={{ fontSize: 11.5, marginTop: 8 }}>{s.method}</div>
          </>
        )}
      </div>
    </Card>
  );
}

/** Material requirements: customer schedules → kg of coil per month → net of stock and POs → planned orders. */
export function MaterialPlan({ canPr }: { canPr: boolean }) {
  const [corr, setCorr] = useState<"on" | "off">("on");
  const { data: d } = useApi<any>(`/api/plan/mrp?corrected=${corr === "on"}`);
  const [open, setOpen] = useState<string | null>(null);
  const k = d?.kpis;
  return (
    <Card title="Material plan · from customer demand to coil orders" icon="layers" corners
      sub="Schedules × kg per piece → kg of coil per month → minus stock and open POs → orders, in whole coils, with release dates"
      right={<div className="row" style={{ gap: 8 }}>
        <Seg value={corr} onChange={(v) => setCorr(v)} options={[{ v: "on", l: "Corrected by Truth Index" }, { v: "off", l: "Schedules as sent" }]} />
        <Mock label="Schedules, BOM, stock & POs: mock SAP" />
      </div>}>
      <div data-story="mrp">
        {!d && <div className="skeleton" style={{ height: 360 }} />}
        {d && (
          <>
            <div className="grid g-4" style={{ marginBottom: 12 }}>
              <Kpi label="Coils to order" icon="coil" value={`${k.to_order} / ${k.materials}`} delta={`${compact(k.planned_kg)} kg · ${inr(k.planned_value_inr)}`} />
              <Kpi label="Release date already passed" icon="alert" value={k.late} color={k.late ? "var(--crit)" : "var(--good)"} delta="order now and expedite" />
              <Kpi label="Phantom demand removed" icon="target" value={corr === "on" ? `${num(k.correction_kg / 1000, 0)} t` : "—"} color="var(--violet)"
                delta={corr === "on" ? <>{inr(k.correction_inr)} of coil not bought for customers' over-calling</> : "switch on the Truth Index correction"} />
              <Kpi label="Parts without a BOM" icon="box" value={k.parts_without_bom} color={k.parts_without_bom ? "var(--watch)" : undefined} delta="need kg per piece from SAP" />
            </div>
            <div className="mrp">
              <div className="mrp-h">
                <span>Coil</span>
                {d.months.map((m: string) => <span key={m} className="right">{mshort(m)}</span>)}
                <span>Plan</span>
              </div>
              {d.materials.map((r: any) => (
                <Fragment key={r.material_code}>
                  <button className={`mrp-r s-${r.status} ${open === r.material_code ? "on" : ""}`} onClick={() => setOpen(open === r.material_code ? null : r.material_code)}>
                    <span className="mrp-name">
                      <b>{r.description}</b>
                      <span className="muted">{num(r.on_hand_kg / 1000, 1)} t on hand · safety {num(r.safety_kg / 1000, 1)} t · lead {r.lead_days} d</span>
                    </span>
                    {r.lines.map((l: any) => (
                      <span key={l.month} className="mrp-cell right">
                        <span className="mono">−{num(l.gross_kg / 1000, 1)} t</span>
                        {l.receipts_kg > 0 && <span className="mono good">+{num(l.receipts_kg / 1000, 1)} t PO</span>}
                        <span className={`mono mrp-proj ${l.projected_kg < r.safety_kg ? "crit" : ""}`}>{num(l.projected_kg / 1000, 1)} t left</span>
                      </span>
                    ))}
                    <span className="mrp-plan">
                      {r.status === "covered" ? <Badge kind="good">Covered</Badge>
                        : r.planned.map((p: any) => (
                          <span key={p.month} className={`mrp-po ${p.late ? "late" : ""}`}>
                            <b className="mono">{num(p.qty_kg / 1000, 1)} t</b> ({p.coils} coils) for {mshort(p.need_by)}
                            <span>{p.late ? <>release was {dshort(p.release)} — expedite</> : <>release by {dshort(p.release)}</>}</span>
                          </span>
                        ))}
                    </span>
                  </button>
                  {open === r.material_code && (
                    <div className="mrp-detail">
                      <div>
                        <div className="ak-lbl">Where the demand comes from</div>
                        {r.pegging.map((p: any) => (
                          <div key={p.part_no} className="row between" style={{ fontSize: 12.5, padding: "3px 0" }}>
                            <span><b className="mono">{p.part_no}</b> {p.desc} · <span className="muted">{p.customer}</span></span>
                            <span className="mono">{num(p.kg / 1000, 1)} t</span>
                          </div>
                        ))}
                      </div>
                      <div className="col" style={{ gap: 8, alignItems: "flex-start" }}>
                        <div className="ak-lbl">Next step</div>
                        {r.planned.length === 0 ? <span className="muted" style={{ fontSize: 12.5 }}><Icon name="check" size={12} /> Stock and open POs cover all three months.</span>
                          : canPr ? <AgentAction key={r.material_code} label={`Draft PR ${num(r.planned[0].qty_kg / 1000, 1)} t (ME51N)`} icon="box" action={{
                              action_type: "pr", material_code: r.material_code, material_desc: r.description, qty_kg: r.planned[0].qty_kg,
                              need_by: r.planned[0].need_by, supplier: r.supplier, price: r.price, short: r.description,
                              action: `PR ${num(r.planned[0].qty_kg / 1000, 1)} t ${r.description}`, value_inr: r.planned[0].value_inr,
                              reason: `Material plan: projected below safety stock in ${mshort(r.planned[0].need_by)}${r.planned[0].late ? " — release date passed, expedite" : ""}` }} />
                          : <span className="muted" style={{ fontSize: 12 }}><Icon name="lock" size={12} /> Stores or planning raise PRs.</span>}
                      </div>
                    </div>
                  )}
                </Fragment>
              ))}
            </div>
            <div className="muted" style={{ fontSize: 11.5, marginTop: 8 }}>Stock as of {dshort(d.as_of)}. {d.method}</div>
          </>
        )}
      </div>
    </Card>
  );
}
