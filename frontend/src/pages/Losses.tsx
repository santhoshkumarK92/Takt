import { useState } from "react";
import type { PageProps } from "../App";
import { qs, useApi } from "../lib/api";
import { compact, dshort, inr, num } from "../lib/format";
import { Card, Kpi, PageState, Seg, Table } from "../components/ui";
import { Bars, Heatmap, Legend, Pareto } from "../components/charts";
import { Icon } from "../components/Icon";

export default function Losses({ go }: PageProps) {
  const [cc, setCc] = useState("");
  const [cat, setCat] = useState("");
  const [shift, setShift] = useState("");
  const { data: d, loading, error, reload } = useApi<any>(`/api/losses${qs({ cc, category: cat, shift })}`);
  return (
    <>
      <div className="row between wrap">
        <div className="row wrap">
          <Seg value={cc} onChange={setCc} options={[{ v: "", l: "All" }, { v: "Stamping-1", l: "Stamping-1" }, { v: "Stamping-2", l: "Stamping-2" }, { v: "SMG", l: "SMG" }, { v: "Heat Treatment", l: "Heat Tr." }]} />
          <Seg value={cat} onChange={setCat} options={[{ v: "", l: "All categories" }, { v: "Availability", l: "Availability" }, { v: "Performance", l: "Performance" }, { v: "Planned", l: "Planned" }]} />
          <Seg value={shift} onChange={setShift} options={[{ v: "", l: "All shifts" }, { v: "S1", l: "S1" }, { v: "S2", l: "S2" }, { v: "S3", l: "S3" }]} />
        </div>
      </div>
      <PageState loading={loading && !d} error={error} retry={reload}>
        {d && (
          <>
            <div className="grid g-4 stagger">
              <Kpi label="Loss entries" icon="database" value={num(d.summary.events)} delta={`${d.summary.codes_used} distinct codes used`} />
              <Kpi label="Loss minutes" icon="clock" value={compact(d.summary.minutes)} delta={`${num(d.summary.minutes / 60)} machine-hours`} />
              <Kpi label="Lost contribution" icon="bolt" value={inr(d.summary.value_inr)} color="var(--crit)" delta="Non-planned losses" />
              <Kpi label="Uncoded entries" icon="alert" value={`${d.summary.uncoded_pct}%`} color={d.summary.uncoded_pct > 3 ? "var(--watch)" : "var(--good)"}
                delta={<>{d.summary.uncoded} entries — <a onClick={() => go("voice")} style={{ cursor: "pointer" }}>fix with Speak-to-Log</a></>} />
            </div>
            <Card title="Loss Pareto" sub="Minutes by loss code — the purple line is the cumulative share; bars before 80% are the vital few" icon="loss">
              <Pareto data={d.pareto.slice(0, 18)} label="desc" value="minutes" height={330} />
            </Card>
            <div className="grid g-main">
              <Card title="Machine × loss-code heatmap" sub="Non-planned minutes · top 10 codes × top 14 machines" icon="factory">
                <Heatmap rows={d.heatmap.machines} cols={d.heatmap.codes} rowLabel={(r) => r.short} colLabel={(c) => c.desc}
                  cell={(r, c) => d.heatmap.cells.find((x: any) => x.machine_no === r.machine_no && x.code === c.code)?.minutes ?? 0}
                  onCell={(r) => go("oee", { machine: r.machine_no })} />
              </Card>
              <Card title="Spikes detected" sub="Days where a code ran above mean + 2σ" icon="alert">
                <div className="col">
                  {d.spikes.length === 0 && <div className="empty">No unusual spikes</div>}
                  {d.spikes.map((s: any, i: number) => (
                    <div key={i} className="card" style={{ padding: 12, background: "rgba(229,86,107,.06)", borderColor: "rgba(229,86,107,.25)" }}>
                      <div className="row between">
                        <b style={{ fontSize: 13 }}>{s.desc}</b>
                        <span className="mono crit">{s.x}×</span>
                      </div>
                      <div className="muted" style={{ fontSize: 12 }}>{dshort(s.date)} · {num(s.minutes)} min vs typical {num(s.typical)} · {s.code}</div>
                      <button className="btn btn-sm" style={{ marginTop: 8 }} onClick={() => go("ask", { tab: "why", date: s.date })}><Icon name="spark" size={13} /> Why?</button>
                    </div>
                  ))}
                </div>
              </Card>
            </div>
            <div className="grid g-2">
              <Card title="Daily loss minutes" right={<Legend items={[{ l: "Availability", c: "#E5566B" }, { l: "Performance", c: "#F2A541" }, { l: "Planned", c: "#7890A8" }]} />}>
                <Bars data={d.trend} x="prod_date" xfmt={dshort} stacked height={250}
                  series={[{ key: "Availability", color: "#E5566B" }, { key: "Performance", color: "#F2A541" }, { key: "Planned", color: "#7890A8" }]} />
              </Card>
              <Card title="By shift" sub="Loss minutes by category" right={<Legend items={[{ l: "Availability", c: "#E5566B" }, { l: "Performance", c: "#F2A541" }, { l: "Planned", c: "#7890A8" }]} />}>
                <Bars data={d.by_shift} x="shift_code" stacked height={250}
                  series={[{ key: "Availability", color: "#E5566B" }, { key: "Performance", color: "#F2A541" }, { key: "Planned", color: "#7890A8" }]} />
              </Card>
            </div>
            <Card title="All loss codes" sub="Click a row to see which machines carry it">
              <Table rows={d.pareto} max={420} onRow={() => go("oee")} cols={[
                { k: "desc", l: "Loss", r: (r) => <><b>{r.desc}</b> <span className="muted mono">{r.code}</span></> },
                { k: "category", l: "Category" },
                { k: "minutes", l: "Minutes", num: true, r: (r) => num(r.minutes) },
                { k: "events", l: "Entries", num: true },
                { k: "share", l: "Share", num: true, r: (r) => `${(r.share * 100).toFixed(1)}%` },
                { k: "cum", l: "Cum.", num: true, r: (r) => `${(r.cum * 100).toFixed(0)}%` },
                { k: "value_inr", l: "₹ value", num: true, r: (r) => inr(r.value_inr) },
              ]} />
            </Card>
          </>
        )}
      </PageState>
    </>
  );
}
