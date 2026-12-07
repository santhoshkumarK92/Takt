import { useState } from "react";
import type { PageProps } from "../App";
import { qs, useApi } from "../lib/api";
import { compact, dshort, inr, num, pct } from "../lib/format";
import { Badge, Card, Kpi, Loading, PageState, Table } from "../components/ui";
import { Bars, Donut, Legend } from "../components/charts";
import { Icon } from "../components/Icon";

export default function Scrap({ params }: PageProps) {
  const { data: d, loading, error, reload } = useApi<any>("/api/scrap");
  const first = d?.coach?.rows?.find((r: any) => !params.machine || r.machine_no === params.machine) ?? d?.coach?.rows?.[0];
  const [pick, setPick] = useState<{ machine: string; part: string } | null>(null);
  const cur = pick ?? (first ? { machine: first.machine_no, part: first.part_no } : null);
  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && (
        <>
          <div className="row between"><span className="muted">Quality losses are recorded in <b>pieces</b></span></div>
          <div className="grid g-6 stagger">
            <Kpi label="Scrap pieces" icon="scrap" value={compact(d.kpis.pieces)} color="var(--watch)" />
            <Kpi label="Setting scrap (Q03)" icon="settings" value={compact(d.kpis.setting)} delta={pct(d.kpis.setting / Math.max(1, d.kpis.pieces), 0) + " of all scrap"} color="var(--crit)" />
            <Kpi label="Process scrap (Q01)" icon="factory" value={compact(d.kpis.process)} />
            <Kpi label="PPM" icon="target" value={num(d.kpis.ppm)} hint="Scrap ÷ produced × 1,000,000" />
            <Kpi label="Scrap value" icon="bolt" value={inr(d.kpis.value_inr)} delta="Part prices × margin" />
            <Kpi label="Steel lost" icon="box" value={`${num(d.kpis.steel_kg)} kg`} delta="From BOM weights" />
          </div>
          <div className="grid g-main-r">
            <Card title="Scrap by type" icon="layers">
              <div className="row donut-row" style={{ gap: 16 }}>
                <Donut size={170} parts={d.by_type.map((t: any) => ({ label: t.type, value: t.pieces, color: t.code === "Q03" ? "#E5566B" : t.code === "Q01" ? "#F2A541" : "#8B7CF6" }))}
                  center={<><b style={{ color: "var(--text)", fontSize: 18, fontFamily: "var(--mono)" }}>{compact(d.kpis.pieces)}</b><div style={{ fontSize: 10 }}>pieces</div></>} />
                <div className="col grow">
                  {d.by_type.map((t: any) => (
                    <div key={t.code} className="row between" style={{ fontSize: 13 }}>
                      <span><i style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, marginRight: 8, background: t.code === "Q03" ? "#E5566B" : t.code === "Q01" ? "#F2A541" : "#8B7CF6" }} />{t.type}</span>
                      <b className="mono">{num(t.pieces)}</b>
                    </div>
                  ))}
                </div>
              </div>
              <div className="note" style={{ marginTop: 14 }}>Setting scrap is created during setups, not normal running — that is where AI coaching pays back fastest.</div>
            </Card>
            <Card title="Scrap hotspots by machine" right={<Legend items={[{ l: "Setting", c: "#E5566B" }, { l: "Process", c: "#F2A541" }, { l: "Inspected", c: "#8B7CF6" }]} />}>
              <Bars data={d.by_machine.slice(0, 12)} x="short" stacked height={270}
                series={[{ key: "setting", label: "Setting", color: "#E5566B" }, { key: "process", label: "Process", color: "#F2A541" }, { key: "inspected", label: "Inspected", color: "#8B7CF6" }]} />
            </Card>
          </div>
          <div className="grid g-main">
            <Card title="Setting-Scrap Coach" sub="Target = what your best crews achieve on this part (40th percentile of past setups)" icon="target"
              right={<Badge kind="violet">{num(d.coach.total_potential_pcs)} pcs avoidable</Badge>}>
              <Table rows={d.coach.rows} max={460} onRow={(r) => setPick({ machine: r.machine_no, part: r.part_no })}
                selected={(r) => cur?.machine === r.machine_no && cur?.part === r.part_no}
                cols={[
                  { k: "short", l: "Machine", r: (r) => <b>{r.short}</b> },
                  { k: "part_no", l: "Part", r: (r) => <><span className="mono">{r.part_no}</span> <span className="muted">{r.part_desc}</span></> },
                  { k: "setups", l: "Setups", num: true },
                  { k: "target", l: "Target", num: true },
                  { k: "last", l: "Last", num: true, r: (r) => <span className={r.last_over ? "crit" : "good"}>{r.last}</span> },
                  { k: "avg", l: "Avg", num: true }, { k: "best", l: "Best", num: true },
                  { k: "saving_potential_pcs", l: "Avoidable", num: true },
                ]} />
            </Card>
            <Card title="Setup Memory" sub="The best previous setup for this part on this machine" icon="spark">
              {cur ? <Memory machine={cur.machine} part={cur.part} /> : <div className="empty">Pick a row</div>}
            </Card>
          </div>
          <div className="grid g-2">
            <Card title="Daily scrap" right={<Legend items={[{ l: "Q03 setting", c: "#E5566B" }, { l: "Q01 process", c: "#F2A541" }]} />}>
              <Bars data={d.daily} x="prod_date" xfmt={dshort} stacked height={220} series={[{ key: "Q03", label: "Setting", color: "#E5566B" }, { key: "Q01", label: "Process", color: "#F2A541" }, { key: "Q02", label: "Inspected", color: "#8B7CF6" }]} />
            </Card>
            <Card title="By shift">
              <Bars data={d.by_shift} x="shift" height={220} series={[{ key: "pieces", label: "All scrap", color: "#F2A541" }, { key: "setting", label: "Setting", color: "#E5566B" }]} />
            </Card>
          </div>
        </>
      )}
    </PageState>
  );
}

function Memory({ machine, part }: { machine: string; part: string }) {
  const { data: m, loading } = useApi<any>(`/api/scrap/setup-memory${qs({ machine, part })}`);
  if (loading || !m) return <Loading h={300} />;
  if (!m.best) return <div className="empty">{m.advice}</div>;
  return (
    <div className="col" style={{ gap: 12 }}>
      <div className="card" style={{ padding: 12, background: "rgba(34,195,166,.08)", borderColor: "rgba(34,195,166,.35)" }}>
        <div className="row between"><b>{m.machine.short} · {m.part_no}</b><Badge kind="good">Best: {m.best.scrap} pcs</Badge></div>
        <div className="muted" style={{ fontSize: 12 }}>{dshort(m.best.date)} {m.best.shift} · setter {m.best.operator}</div>
      </div>
      <div className="grid g-2" style={{ gap: 8 }}>
        {Object.entries(m.best.params).map(([k, v]) => {
          const diff = m.diffs.find((x: any) => x.param === k);
          return (
            <div key={k} className="card" style={{ padding: "8px 10px", borderColor: diff ? "rgba(242,165,65,.45)" : undefined }}>
              <div className="muted" style={{ fontSize: 10.5, textTransform: "uppercase", letterSpacing: ".05em" }}>{k.replace(/_/g, " ")}</div>
              <div className="mono" style={{ fontWeight: 700 }}>{String(v)}</div>
              {diff && <div className="watch" style={{ fontSize: 10.5 }}>worst setup used {diff.worst}</div>}
            </div>
          );
        })}
      </div>
      <div className="note" style={{ color: "var(--brand-ink)" }}><Icon name="spark" size={13} /> {m.advice}</div>
      <Table rows={m.history} max={200} cols={[
        { k: "date", l: "Date", r: (r) => `${dshort(r.date)} ${r.shift}` }, { k: "operator", l: "Setter" },
        { k: "scrap", l: "Scrap", num: true }, { k: "setup_min", l: "Setup min", num: true, r: (r) => num(r.setup_min) },
      ]} />
    </div>
  );
}
