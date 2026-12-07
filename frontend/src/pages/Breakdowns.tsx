import { useMemo, useState } from "react";
import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { dshort, mshort, num } from "../lib/format";
import { Badge, Card, Drawer, Kpi, Loading, PageState, Table } from "../components/ui";
import { Bars, Donut, HBars, Legend } from "../components/charts";
import { Icon } from "../components/Icon";

const FAM_COL: Record<string, string> = {
  "Hydraulic & leaks": "#3080C3", "Electrical & drives": "#F2A541", "Spindle & axis": "#8B7CF6", "Mechanical & gearbox": "#E5566B",
  "Heating & furnace": "#FF8A5B", "Coolant & lubrication": "#22C3A6", "Pneumatic & air": "#5BC0EB", Tooling: "#A0C5E3", Other: "#7890A8",
};

export default function Breakdowns({ go, params }: PageProps) {
  const { data: d, loading, error, reload } = useApi<any>("/api/breakdowns");
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<string | null>(params.machine ?? null);
  const list = useMemo(() => (d?.list ?? []).filter((r: any) => !q || JSON.stringify(r).toLowerCase().includes(q.toLowerCase())), [d, q]);
  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && (
        <>
          <div className="row between"><span className="muted">{d.kpis.machines} machines</span></div>
          <div className="grid g-6 stagger">
            <Kpi label="Breakdowns" icon="wrench" value={d.kpis.count} />
            <Kpi label="Major (production hit)" icon="alert" value={d.kpis.major} color="var(--crit)" />
            <Kpi label="Downtime" icon="clock" value={`${num(d.kpis.hours)} h`} />
            <Kpi label="Mean time to repair" icon="refresh" value={`${d.kpis.mttr_h} h`} color="var(--watch)" />
            <Kpi label="Open / in analysis" icon="eye" value={d.kpis.open} />
            <Kpi label="Data outliers" icon="database" value={d.kpis.outliers} delta="> 7 days, excluded from MTTR" hint="Durations longer than 7 days are likely data-entry issues" />
          </div>
          <div className="grid g-main">
            <Card title="Who fails next" sub="Risk = recency × frequency × downtime · expected next failure = last + MTBF" icon="target">
              <Table rows={d.machines.slice(0, 14)} max={460} onRow={(r) => setSel(r.machine_no)} cols={[
                { k: "short", l: "Machine", r: (r) => <><b>{r.short}</b><div className="muted" style={{ fontSize: 11 }}>{r.cost_center}</div></> },
                { k: "risk", l: "Risk", r: (r) => (
                  <div className="row" style={{ gap: 8, minWidth: 120 }}>
                    <div className="bar-inline grow"><i style={{ width: `${r.risk * 100}%`, background: r.risk > 0.66 ? "#E5566B" : r.risk > 0.4 ? "#F2A541" : "#22C3A6" }} /></div>
                    <span className="mono" style={{ fontSize: 11.5 }}>{Math.round(r.risk * 100)}</span>
                  </div>) },
                { k: "count", l: "Events", num: true }, { k: "mtbf_h", l: "MTBF h", num: true, r: (r) => num(r.mtbf_h) },
                { k: "mttr_h", l: "MTTR h", num: true }, { k: "top_family", l: "Top fault", r: (r) => <span style={{ color: FAM_COL[r.top_family] }}>{r.top_family}</span> },
                { k: "next_expected", l: "Next (est.)", r: (r) => dshort(r.next_expected) },
              ]} />
            </Card>
            <Card title="Fault families" sub="Clustered from problem / cause / action text" icon="layers">
              <div className="row donut-row" style={{ alignItems: "center", gap: 16 }}>
                <Donut size={160} parts={d.families.map((f: any) => ({ label: f.fault_family, value: f.count, color: FAM_COL[f.fault_family] ?? "#7890A8" }))}
                  center={<><b style={{ color: "var(--text)", fontSize: 18 }}>{d.kpis.count}</b><div style={{ fontSize: 10 }}>events</div></>} />
                <div className="grow"><HBars data={d.families} label="fault_family" value="hours" fmt={(v) => `${num(v)} h`} color={(r) => FAM_COL[r.fault_family] ?? "#7890A8"} /></div>
              </div>
            </Card>
          </div>
          <Card title="Repeat faults — fix them for good" sub="Same machine, same fault family, two or more times" icon="refresh">
            <div className="grid g-3">
              {d.repeats.map((r: any, i: number) => (
                <div key={i} className="card hover" style={{ padding: 14, borderLeft: `3px solid ${FAM_COL[r.family] ?? "#7890A8"}` }}>
                  <div className="row between"><b>{r.short}</b><Badge kind="crit">× {r.count}</Badge></div>
                  <div style={{ color: FAM_COL[r.family], fontSize: 12.5, fontWeight: 600, marginTop: 2 }}>{r.family} · {num(r.hours)} h</div>
                  <ul style={{ margin: "8px 0", paddingLeft: 16, color: "var(--text-2)", fontSize: 12 }}>
                    {r.examples.map((e: string, j: number) => <li key={j}>{e}</li>)}
                  </ul>
                  <div className="note" style={{ color: "var(--brand-ink)" }}><Icon name="spark" size={13} /> {r.suggestion}</div>
                </div>
              ))}
            </div>
          </Card>
          <div className="grid g-main-r">
            <Card title="Monthly trend" right={<Legend items={[{ l: "All", c: "#4B9BE0" }, { l: "Major", c: "#E5566B" }]} />}>
              <Bars data={d.monthly} x="month" xfmt={(m) => mshort(m + "-01")} height={240} series={[{ key: "count", label: "Breakdowns", color: "#4B9BE0" }, { key: "major", label: "Major", color: "#E5566B" }]} />
            </Card>
            <Card title="Breakdown log" right={<input className="input" style={{ width: 220 }} placeholder="Search machine, fault, action…" value={q} onChange={(e) => setQ(e.target.value)} />}>
              <Table rows={list} max={420} onRow={(r) => setSel(r.machine_no)} cols={[
                { k: "start", l: "Start", r: (r) => <span className="nowrap">{dshort(r.start)} <span className="muted">{r.shift_code}</span></span> },
                { k: "short", l: "Machine", r: (r) => <b>{r.short}</b> },
                { k: "problem", l: "Problem", r: (r) => <span title={`Cause: ${r.potential_cause ?? "—"}\nAction: ${r.corrective_action ?? "—"}`}>{r.problem ?? "—"}</span> },
                { k: "duration_min", l: "Min", num: true, r: (r) => <span className={r.outlier ? "watch" : ""}>{num(r.duration_min)}{r.outlier ? " ⚑" : ""}</span> },
                { k: "is_major", l: "Type", r: (r) => <Badge kind={r.is_major ? "crit" : "muted"}>{r.is_major ? "Major" : "Minor"}</Badge> },
                { k: "status", l: "Status" },
              ]} />
            </Card>
          </div>
        </>
      )}
      <Drawer open={!!sel} onClose={() => setSel(null)}>{sel && <MachineHistory no={sel} go={go} />}</Drawer>
    </PageState>
  );
}

function MachineHistory({ no, go }: { no: string; go: PageProps["go"] }) {
  const { data: m, loading, error } = useApi<any>(`/api/breakdowns/machine/${encodeURIComponent(no)}`);
  if (error) return <div className="empty">{String(error)}</div>;
  if (loading || !m) return <Loading rows={3} h={160} />;
  return (
    <div className="col" style={{ gap: 16 }}>
      <div>
        <div className="muted" style={{ fontSize: 11, letterSpacing: ".1em", textTransform: "uppercase" }}>{m.cost_center ?? "—"} · Breakdown history</div>
        <div style={{ fontFamily: "var(--display)", fontSize: 22, fontWeight: 700 }}>{m.name}</div>
        <div className="row wrap" style={{ gap: 6, marginTop: 4 }}><Badge kind="muted">{m.machine_no}</Badge></div>
      </div>
      <div className="grid g-4" style={{ gap: 10 }}>
        <Kpi label="Breakdowns" value={m.count} />
        <Kpi label="Major" value={m.major} color="var(--crit)" />
        <Kpi label="MTBF" value={m.mtbf_h != null ? `${num(m.mtbf_h)} h` : "—"} />
        <Kpi label="MTTR" value={m.mttr_h != null ? `${m.mttr_h} h` : "—"} color="var(--watch)" />
      </div>
      <Card title="Fault types" sub={`${num(m.hours)} h total downtime (outliers excluded)`}>
        <div className="row wrap" style={{ gap: 6 }}>
          {m.families.map((f: any) => (
            <span key={f.family} className="badge b-muted" style={{ color: FAM_COL[f.family] ?? "var(--text-2)" }}>{f.family} × {f.count}</span>
          ))}
        </div>
        {m.suggestion && <div className="note" style={{ marginTop: 10, color: "var(--brand-ink)" }}><Icon name="spark" size={13} /> {m.suggestion}</div>}
      </Card>
      <Card title="Every breakdown on this machine">
        <Table rows={m.list} max={420} empty="No breakdowns recorded" cols={[
          { k: "start", l: "Date", r: (r) => <span className="nowrap">{dshort(r.start)} <span className="muted">{r.shift_code}</span></span> },
          { k: "problem", l: "Problem / fix", r: (r) => <><b>{r.problem ?? "—"}</b><div className="muted" style={{ fontSize: 11.5 }}>Cause: {r.potential_cause ?? "—"} · Fix: {r.corrective_action ?? "—"}</div></> },
          { k: "duration_min", l: "Min", num: true, r: (r) => <span className={r.outlier ? "watch" : ""}>{num(r.duration_min)}{r.outlier ? " ⚑" : ""}</span> },
          { k: "is_major", l: "Type", r: (r) => <Badge kind={r.is_major ? "crit" : "muted"}>{r.is_major ? "Major" : "Minor"}</Badge> },
        ]} />
      </Card>
      {m.oee_mode === "full" && (
        <button className="btn btn-sm" style={{ alignSelf: "flex-start" }} onClick={() => go("oee", { machine: no })}>
          <Icon name="gauge" size={14} /> Open machine OEE
        </button>
      )}
    </div>
  );
}
