import { useMemo, useState } from "react";
import type { PageProps } from "../App";
import { qs, useApi } from "../lib/api";
import { compact, dshort, inr, num, oeeColor, pct } from "../lib/format";
import { Badge, Card, Drawer, Kpi, Loading, Note, PageState, Seg, StatusBadge, Table } from "../components/ui";
import { Bars, Legend, Ring, Waterfall } from "../components/charts";
import { Icon } from "../components/Icon";

export default function Oee({ go, params }: PageProps) {
  const [cc, setCc] = useState<string>("");
  const [shift, setShift] = useState<string>("");
  const [sel, setSel] = useState<string | null>(params.machine ?? null);
  const { data: d, loading, error, reload } = useApi<any>(`/api/oee/machines${qs({ cc, shift })}`);
  const groups = useMemo(() => {
    const g: Record<string, any[]> = {};
    (d?.machines ?? []).forEach((m: any) => { (g[m.cost_center] ??= []).push(m); });
    return g;
  }, [d]);

  return (
    <>
      <div className="row between wrap">
        <div className="row wrap">
          <Seg value={cc} onChange={setCc} options={[{ v: "", l: "All cost centers" }, { v: "Stamping-1", l: "Stamping-1" }, { v: "Stamping-2", l: "Stamping-2" }, { v: "SMG", l: "SMG" }]} />
          <Seg value={shift} onChange={setShift} options={[{ v: "", l: "All shifts" }, { v: "S1", l: "S1" }, { v: "S2", l: "S2" }, { v: "S3", l: "S3" }]} />
        </div>
      </div>
      <PageState loading={loading && !d} error={error} retry={reload}>
        {d && (
          <>
            <div className="grid g-4 stagger">
              <Kpi label="OEE" value={pct(d.plant.oee)} color={oeeColor(d.plant.oee)} icon="gauge" />
              <Kpi label="Availability" value={pct(d.plant.a)} icon="clock" color="#4B9BE0" />
              <Kpi label="Performance" value={pct(d.plant.p)} icon="bolt" color="#F2A541" />
              <Kpi label="Quality" value={pct(d.plant.q, 2)} icon="shield" color="#22C3A6" />
            </div>
            <Card title="Shop-floor map" sub="Each tile is a machine — colour = OEE vs 75% target. Click for the loss tree." icon="factory"
              right={<Legend items={[{ l: "≥ 75%", c: "#22C3A6" }, { l: "60–75%", c: "#F2A541" }, { l: "< 60%", c: "#E5566B" }]} />}>
              {Object.entries(groups).map(([g, ms]) => (
                <div key={g} style={{ marginBottom: 14 }}>
                  <div className="cc-label">{g}</div>
                  <div className="floor">
                    {ms.map((m) => (
                      <div key={m.machine_no} className="tile" style={{ ["--tc" as any]: oeeColor(m.oee) }} onClick={() => setSel(m.machine_no)}
                        role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setSel(m.machine_no)}>
                        <div className="row between">
                          <div className="grow" style={{ minWidth: 0 }}>
                            <div className="t-name" title={m.name}>{m.short}</div>
                            <div className="t-cc">{m.type}{m.tonnage ? ` · ${m.tonnage}T` : ""}</div>
                          </div>
                          <Ring value={m.oee} color={oeeColor(m.oee)} size={44} stroke={5} />
                        </div>
                        <div className="row between" style={{ marginTop: 8 }}>
                          <span className="t-oee" style={{ color: oeeColor(m.oee) }}>{pct(m.oee)}</span>
                          {m.spm_is_sample && <span className="badge b-sample" title="SPM not in map — sample SPM used">SPM*</span>}
                        </div>
                        <div className="t-apq"><span>A {pct(m.a, 0)}</span><span>P {pct(m.p, 0)}</span><span>Q {pct(m.q, 1)}</span></div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </Card>
            <div className="grid g-main">
              <Card title="Machine ranking" icon="loss">
                <Table rows={d.machines.slice().sort((a: any, b: any) => (a.oee ?? 0) - (b.oee ?? 0))} onRow={(r) => setSel(r.machine_no)} max={420}
                  cols={[
                    { k: "short", l: "Machine", r: (r) => <b>{r.short}</b> },
                    { k: "cost_center", l: "Cost center" },
                    { k: "oee", l: "OEE", num: true, r: (r) => <span style={{ color: oeeColor(r.oee) }}>{pct(r.oee)}</span> },
                    { k: "a", l: "A", num: true, r: (r) => pct(r.a, 0) }, { k: "p", l: "P", num: true, r: (r) => pct(r.p, 0) },
                    { k: "ppm", l: "PPM", num: true, r: (r) => num(r.ppm) }, { k: "lost_h", l: "Lost h", num: true, r: (r) => num(r.lost_h, 0) },
                    { k: "status", l: "Status", r: (r) => <StatusBadge s={r.status} /> },
                  ]} />
              </Card>
              <Card title="Heat-treatment furnaces" sub="Batch process — availability only (no SPM)" icon="bolt">
                <Table rows={d.batch} max={420} cols={[
                  { k: "short", l: "Furnace", r: (r) => <b>{r.short}</b> },
                  { k: "availability", l: "Availability", num: true, r: (r) => <span style={{ color: oeeColor(r.availability, 0.9) }}>{pct(r.availability)}</span> },
                  { k: "down_h", l: "Down h", num: true }, { k: "events", l: "Loss entries", num: true },
                ]} />
              </Card>
            </div>
          </>
        )}
      </PageState>
      <Drawer open={!!sel} onClose={() => setSel(null)}>{sel && <MachineDetail no={sel} go={go} />}</Drawer>
    </>
  );
}

export function MachineDetail({ no, go }: { no: string; go: PageProps["go"] }) {
  const { data: d, loading } = useApi<any>(`/api/oee/machine/${encodeURIComponent(no)}`);
  if (loading || !d) return <Loading rows={3} h={180} />;
  const m = d.machine;
  if (m.oee_mode !== "full") return (
    <div className="col" style={{ gap: 14 }}>
      <div>
        {m.cost_center && <div className="muted" style={{ fontSize: 11, letterSpacing: ".1em", textTransform: "uppercase" }}>{m.cost_center} · {m.type}</div>}
        <div style={{ fontFamily: "var(--display)", fontSize: 22, fontWeight: 700 }}>{m.name ?? no}</div>
        <div className="row wrap" style={{ gap: 6, marginTop: 4 }}><Badge kind="muted">{m.machine_no}</Badge><Badge kind="info">OEE not tracked</Badge></div>
      </div>
      <Note>
        {m.oee_mode === "batch"
          ? "Heat-treatment furnaces run in batches with no strokes per minute, so OEE isn't calculated. KERNEL AI tracks their losses and breakdowns instead."
          : "This machine isn't in the shop-floor production log or the SPM map, so OEE can't be calculated yet."}
      </Note>
      <Card title="Top losses on this machine">
        <Table rows={d.top_losses} max={300} empty="No losses logged" cols={[
          { k: "desc", l: "Loss", r: (r) => <><b>{r.desc}</b> <span className="muted">{r.code}</span></> },
          { k: "category", l: "Category" },
          { k: "amount", l: "Amount", num: true, r: (r) => `${num(r.amount)} ${r.unit}` },
          { k: "events", l: "Entries", num: true }, { k: "value_inr", l: "₹ value", num: true, r: (r) => inr(r.value_inr) },
        ]} />
      </Card>
    </div>
  );
  const dates = Array.from(new Set(d.heat.map((h: any) => h.date))) as string[];
  return (
    <div className="col" style={{ gap: 16 }}>
      <div className="row" style={{ gap: 14 }}>
        <Ring value={d.kpis.oee} color={oeeColor(d.kpis.oee)} size={74} stroke={7} />
        <div className="grow">
          <div className="muted" style={{ fontSize: 11, letterSpacing: ".1em", textTransform: "uppercase" }}>{m.cost_center} · {m.type}</div>
          <div style={{ fontFamily: "var(--display)", fontSize: 22, fontWeight: 700 }}>{m.name}</div>
          <div className="row wrap" style={{ gap: 6, marginTop: 4 }}>
            <StatusBadge s={d.status} /><Badge kind="muted">{m.machine_no}</Badge>
          </div>
        </div>
      </div>
      <div className="grid g-4" style={{ gap: 10 }}>
        <Kpi label="Availability" value={pct(d.kpis.a)} />
        <Kpi label="Performance" value={pct(d.kpis.p)} />
        <Kpi label="Quality" value={pct(d.kpis.q, 2)} />
        <Kpi label="PPM" value={num(d.kpis.ppm)} />
      </div>
      <Card title="Time-loss tree" sub="From calendar time to fully productive time">
        <Waterfall steps={d.waterfall} />
      </Card>
      <div className="grid g-2">
        <Card title="OEE by shift">
          <Bars data={d.by_shift} x="shift" height={180} fmt={(v) => `${Math.round(v * 100)}%`} series={[{ key: "oee", label: "OEE", color: "#4B9BE0" }, { key: "a", label: "A", color: "#22C3A6" }]} />
        </Card>
        <Card title="Shift heat-strip" sub="Each cell = one shift">
          <div style={{ display: "grid", gridTemplateColumns: `40px repeat(${dates.length}, 1fr)`, gap: 3, fontSize: 10 }}>
            {["S1", "S2", "S3"].flatMap((s) => [
              <div key={s + "l"} className="muted" style={{ alignSelf: "center" }}>{s}</div>,
              ...dates.map((dt) => {
                const h = d.heat.find((x: any) => x.date === dt && x.shift === s);
                return <div key={s + dt} title={h ? `${dshort(dt)} ${s}: ${pct(h.oee)} · part ${h.part_no}${h.source === "sample" ? " (unlogged shift)" : ""}` : `${dshort(dt)} ${s}: no production`}
                  style={{ height: 22, borderRadius: 4, background: h ? oeeColor(h.oee) : "rgba(26,50,88,.06)", opacity: h ? (h.source === "sample" ? 0.45 : 0.9) : 1 }} />;
              }),
            ])}
          </div>
          <div className="row between muted" style={{ fontSize: 10.5, marginTop: 6 }}><span>{dshort(dates[0])}</span><span>{dshort(dates[dates.length - 1])}</span></div>
        </Card>
      </div>
      <Card title="Top losses on this machine" right={<button className="btn btn-sm" onClick={() => go("ask", { tab: "why", machine: no })}><Icon name="spark" size={14} /> Why-Engine</button>}>
        <Table rows={d.top_losses} max={300} cols={[
          { k: "desc", l: "Loss", r: (r) => <><b>{r.desc}</b> <span className="muted">{r.code}</span></> },
          { k: "category", l: "Category" },
          { k: "amount", l: "Amount", num: true, r: (r) => `${num(r.amount)} ${r.unit}` },
          { k: "events", l: "Entries", num: true }, { k: "value_inr", l: "₹ value", num: true, r: (r) => inr(r.value_inr) },
        ]} />
      </Card>
      <Card title="Parts run">
        <Table rows={d.parts} max={240} cols={[
          { k: "part_no", l: "Part", r: (r) => <><b className="mono">{r.part_no}</b> <span className="muted">{r.part_desc}</span></> },
          { k: "spm", l: "SPM", num: true }, { k: "shifts", l: "Shifts", num: true },
          { k: "actual", l: "Produced", num: true, r: (r) => compact(r.actual) }, { k: "scrap", l: "Scrap", num: true },
        ]} />
        <div className="row" style={{ marginTop: 10 }}><button className="btn btn-sm" onClick={() => go("scrap", { machine: no })}><Icon name="shield" size={14} /> Open setup memory</button></div>
      </Card>
    </div>
  );
}