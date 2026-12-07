import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { compact, dshort, inr, num, oeeColor, pct, statusColor } from "../lib/format";
import { AiChip, Card, Kpi, PageState, Real } from "../components/ui";
import { Bars, Dial, Donut, HBars, Legend, Lines, Ring } from "../components/charts";
import { Icon } from "../components/Icon";

export default function Command({ go, user }: PageProps) {
  const { data: d, loading, error, reload } = useApi<any>("/api/command");
  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && (
        <>
          <Card className="brief" corners>
            <div className="row between wrap" style={{ gap: 16 }}>
              <div style={{ flex: "1.3 1 380px", minWidth: "min(100%, 280px)" }}>
                <div className="row" style={{ gap: 8, marginBottom: 8 }}>
                  <AiChip mode={d.brief.mode} />
                  <span className="muted" style={{ fontSize: 12 }}>{d.brief.headline}</span>
                </div>
                <div style={{ fontSize: 15, fontWeight: 650, marginBottom: 8 }}>Good morning. Here's what you need to know:</div>
                <ul className="brief-points">
                  {(d.brief.points ?? []).map((p: any, i: number) => (
                    <li key={i}>
                      <span className={`brief-ic t-${p.tone}`}><Icon name={p.icon} size={14} /></span>
                      <span>{p.text}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="grid g-2" style={{ gap: 10, minWidth: "min(100%, 320px)", flex: "1 1 400px", alignContent: "start" }}>
                {d.brief.actions.map((a: any, i: number) => (
                  <button key={i} className="card hover" style={{ padding: 12, textAlign: "left", cursor: "pointer", background: "rgba(255,255,255,.85)" }} onClick={() => go(a.page)}>
                    <div className="row" style={{ gap: 8, marginBottom: 4 }}>
                      <span className="badge b-info">{a.owner}</span><Icon name="arrow" size={13} />
                    </div>
                    <div style={{ fontWeight: 600, fontSize: 13 }}>{a.title}</div>
                    <div className="muted" style={{ fontSize: 11.5 }}>{a.detail}</div>
                  </button>
                ))}
              </div>
            </div>
          </Card>

          <div className="grid g-6 stagger">
            <Kpi label="Plant OEE" icon="gauge" value={pct(d.kpis.oee)} color={oeeColor(d.kpis.oee, d.kpis.oee_target)} delta={<>A {pct(d.kpis.a, 0)} · P {pct(d.kpis.p, 0)} · Q {pct(d.kpis.q, 1)}</>} />
            <Kpi label="Lost contribution" icon="bolt" value={inr(d.kpis.lost_value_inr)} color="var(--crit)" delta="Availability + performance + quality" hint="Lost minutes × SPM × part price × contribution margin (sample prices)" />
            <Kpi label="Lost machine-hours" icon="clock" value={num(d.kpis.lost_hours, 0)} delta="Non-planned, from real loss codes" />
            <Kpi label="Scrap" icon="scrap" value={compact(d.kpis.scrap_pcs)} delta={<>PPM <b className="mono">{num(d.kpis.ppm)}</b></>} color="var(--watch)" />
            <Kpi label="Punches at risk" icon="coil" value={d.kpis.tools_at_risk} color={d.kpis.tools_at_risk ? "var(--watch)" : "var(--good)"} delta="Break risk ≥ alert in the next shift" />
            <Kpi label="Coils to order" icon="box" value={d.kpis.materials_to_order} color={d.kpis.materials_to_order ? "var(--crit)" : "var(--good)"} delta="Order-by date reached (sample)" />
          </div>

          <div className="grid g-main-r">
            <Card title="Overall Equipment Effectiveness" sub={`${dshort(d.window.from)} – ${dshort(d.window.to)} · time-weighted`} right={<Real />} corners>
              <Dial value={d.kpis.oee} target={d.kpis.oee_target} size={250} sub={`${compact(d.kpis.good_pcs)} good pieces`} />
              <div className="row" style={{ justifyContent: "space-around", marginTop: 6 }}>
                {[["Availability", d.kpis.a, "#3080C3"], ["Performance", d.kpis.p, "#F2A541"], ["Quality", d.kpis.q, "#22C3A6"]].map(([l, v, c]: any) => (
                  <div key={l} className="col" style={{ alignItems: "center", gap: 4 }}>
                    <Ring value={v} color={c} size={62} label={`${Math.round(v * 100)}`} />
                    <span className="muted" style={{ fontSize: 11 }}>{l}</span>
                  </div>
                ))}
              </div>
            </Card>
            <Card title="Daily OEE trend" sub="Hover for A / P / Q" right={<Legend items={[{ l: "OEE", c: "#4B9BE0" }, { l: "Availability", c: "#22C3A6" }, { l: "Performance", c: "#F2A541" }]} />}>
              <Lines data={d.trend} x="date" xfmt={dshort} height={300} fmt={(v) => `${Math.round(v * 100)}%`} yMin={0}
                series={[{ key: "oee", label: "OEE", color: "#4B9BE0" }, { key: "a", label: "Availability", color: "#22C3A6", dashed: true }, { key: "p", label: "Performance", color: "#F2A541", dashed: true }]}
                target={{ value: d.kpis.oee_target, label: `target ${Math.round(d.kpis.oee_target * 100)}%` }} />
            </Card>
          </div>

          <div className="grid g-main">
            <Card title="Hidden-factory ledger" sub="Where the money leaks — top loss codes valued in ₹" icon="bolt"
              right={<span className="mono" style={{ color: "var(--crit)", fontWeight: 700 }}>{inr(d.ledger.total_inr)}</span>}>
              <div className="row donut-row" style={{ alignItems: "flex-start", gap: 24 }}>
                <Donut size={170} parts={d.ledger.by_category.map((c: any) => ({ label: c.category, value: c.value_inr, color: c.category === "Availability" ? "#E5566B" : c.category === "Performance" ? "#F2A541" : "#8B7CF6" }))}
                  center={<><div style={{ fontSize: 10.5 }}>by category</div><b style={{ color: "var(--text)", fontFamily: "var(--mono)" }}>{inr(d.ledger.total_inr)}</b></>} />
                <div className="grow">
                  <HBars data={d.ledger.top} label="desc" value="value_inr" fmt={inr} sub={(r) => r.code}
                    color={(r) => (r.category === "Availability" ? "#E5566B" : r.category === "Performance" ? "#F2A541" : "#8B7CF6")}
                    onClick={() => go("losses")} />
                </div>
              </div>
            </Card>
            <Card title="Machines needing attention" sub="Lowest OEE first — click to drill down" icon="gauge">
              <HBars data={d.machines.slice(0, 9)} label="short" value="oee" max={1} fmt={(v) => pct(v)} color={(r) => statusColor(r.status)}
                sub={(r) => r.cost_center} onClick={(r) => go("oee", { machine: r.machine_no })} />
            </Card>
          </div>

          <div className="grid g-2">
            <Card title="Cost centers" icon="factory">
              <div className="grid g-3" style={{ gap: 12 }}>
                {d.cost_centers.map((c: any) => (
                  <div key={c.cost_center} className="card hover" style={{ padding: 14, cursor: "pointer" }} onClick={() => go("oee")}>
                    <div className="muted" style={{ fontSize: 11, letterSpacing: ".08em", textTransform: "uppercase" }}>{c.cost_center}</div>
                    <div className="row between" style={{ marginTop: 8 }}>
                      <Ring value={c.oee} color={oeeColor(c.oee)} size={58} />
                      <div className="right">
                        <div className="mono" style={{ fontWeight: 700 }}>{c.machines} <span className="muted" style={{ fontSize: 11 }}>machines</span></div>
                        <div className="mono crit" style={{ fontSize: 12 }}>{inr(c.value_inr)}</div>
                        <div className="muted" style={{ fontSize: 11 }}>{num(c.lost_hours)} h lost</div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </Card>
            <Card title="Shift comparison" sub="S1 06:00–14:00 · S2 14:00–22:30 · S3 22:30–06:00" icon="clock"
              right={<Legend items={[{ l: "OEE", c: "#4B9BE0" }, { l: "A", c: "#22C3A6" }, { l: "P", c: "#F2A541" }]} />}>
              <Bars data={d.shifts} x="shift" height={220} fmt={(v) => `${Math.round(v * 100)}%`}
                series={[{ key: "oee", label: "OEE", color: "#4B9BE0" }, { key: "a", label: "Availability", color: "#22C3A6" }, { key: "p", label: "Performance", color: "#F2A541" }]} />
            </Card>
          </div>
        </>
      )}
    </PageState>
  );
}
