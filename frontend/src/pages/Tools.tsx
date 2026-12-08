import { useState } from "react";
import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { dshort, kcount as compact, num, pct, statusColor } from "../lib/format";
import { Badge, Card, PageState, StatusBadge, Table } from "../components/ui";
import { Bars, Lines, Ring, SpringGauge } from "../components/charts";
import { Icon } from "../components/Icon";

export default function Tools({ go }: PageProps) {
  const { data: d, loading, error, reload } = useApi<any>("/api/tools");
  const [sel, setSel] = useState<number>(0);
  const m = d?.machines?.[sel];
  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && (
        <>
          <Card className="brief">
            <div className="row wrap" style={{ gap: 18 }}>
              <div className="grow" style={{ minWidth: "min(100%, 300px)" }}>
                <div className="row wrap" style={{ gap: 8, marginBottom: 6 }}><span className="ai-chip"><span className="spark-dot" /> Weibull wear-out model · β = {d.model.beta}</span></div>
                <div style={{ fontSize: 14.5, lineHeight: 1.55 }}>
                  No vibration sensors needed. KERNEL AI counts strokes on every press (SPM × run time), learns how many strokes a punch survives
                  between <b>T01 Punch broken</b> episodes, and turns "strokes since the last break" into the probability of a break in the next shift.
                </div>
              </div>
              <div className="row wrap" style={{ gap: 18 }}>
                <div className="col" style={{ alignItems: "center", gap: 2 }}><b className="mono" style={{ fontSize: 26, color: "var(--crit)" }}>{d.machines.filter((x: any) => x.status === "critical").length}</b><span className="muted" style={{ fontSize: 11 }}>critical</span></div>
                <div className="col" style={{ alignItems: "center", gap: 2 }}><b className="mono" style={{ fontSize: 26, color: "var(--watch)" }}>{d.machines.filter((x: any) => x.status === "warning").length}</b><span className="muted" style={{ fontSize: 11 }}>warning</span></div>
                <div className="col" style={{ alignItems: "center", gap: 2 }}><b className="mono" style={{ fontSize: 26 }}>{d.machines.reduce((s: number, x: any) => s + x.failures, 0)}</b><span className="muted" style={{ fontSize: 11 }}>break episodes</span></div>
              </div>
            </div>
          </Card>

          <div className="grid g-4 stagger">
            {d.machines.map((t: any, i: number) => (
              <div key={t.machine_no} className="card hover" style={{ padding: 14, cursor: "pointer", borderColor: i === sel ? "var(--brand-2)" : undefined, boxShadow: i === sel ? "var(--glow)" : undefined }} onClick={() => setSel(i)}>
                <div className="row between"><b>{t.short}</b><StatusBadge s={t.status} /></div>
                <div className="row" style={{ alignItems: "flex-end", gap: 12, marginTop: 6 }}>
                  <SpringGauge used={t.life_used_pct ?? 0} color={statusColor(t.status)} height={120} width={64} label={pct(Math.min(1.5, t.life_used_pct ?? 0), 0)} />
                  <div className="col grow" style={{ gap: 6 }}>
                    <div className="row between"><span className="muted" style={{ fontSize: 11 }}>Risk next shift</span><Ring value={t.prob_next_shift} color={statusColor(t.status)} size={46} stroke={5} /></div>
                    <div className="row between" style={{ fontSize: 12 }}><span className="muted">Since last break</span><b className="mono">{compact(t.strokes_since_last)}</b></div>
                    <div className="row between" style={{ fontSize: 12 }}><span className="muted">Learned life</span><b className="mono">{compact(t.mean_life_strokes)}</b></div>
                    <div className="row between" style={{ fontSize: 12 }}><span className="muted">Regrind in</span><b>{t.suggested_shift}</b></div>
                  </div>
                </div>
                <div className="muted" style={{ fontSize: 11, marginTop: 6 }}>{t.learned ? `Learned from ${t.failures} break episodes` : `Few breaks (${t.failures}) — blended with nominal life`}</div>
              </div>
            ))}
          </div>

          {m && (
            <div className="grid g-main">
              <Card title={`Reliability curve — ${m.short}`} sub={`Weibull η = ${compact(m.eta)} strokes, β = ${m.beta} · the dashed line marks today's stroke count`} icon="trend">
                <Lines data={m.curve.map((c: any) => ({ ...c, now: c.strokes <= m.strokes_since_last ? c.reliability : null }))} x="strokes" xfmt={(v) => compact(v)} height={280} fmt={(v) => `${Math.round(v * 100)}%`}
                  series={[{ key: "reliability", label: "Survival probability", color: "#4B9BE0" }, { key: "now", label: "Strokes run", color: statusColor(m.status) }]} />
                <div className="grid g-4" style={{ gap: 10, marginTop: 10 }}>
                  <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>Stroke rate</div><b className="mono">{num(m.rate_per_hour)}/h</b></div>
                  <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>24-hour risk</div><b className="mono">{pct(m.prob_24h, 0)}</b></div>
                  <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>Hours to mean life</div><b className="mono">{num(m.eta_hours, 1)}</b></div>
                  <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>Avg break cost</div><b className="mono">{num(m.mean_break_min)} min</b></div>
                </div>
              </Card>
              <Card title="Recommendation" icon="spark">
                <div className="col" style={{ gap: 12 }}>
                  <div style={{ fontSize: 14, lineHeight: 1.55 }}>
                    {m.status === "ok"
                      ? <>Punch on <b>{m.short}</b> is healthy: {pct(m.prob_next_shift, 0)} break risk next shift. Keep running; KERNEL AI re-scores every shift.</>
                      : <>Plan a <b>punch regrind on {m.short} in {m.suggested_shift}</b>. It has run <b>{compact(m.strokes_since_last)}</b> strokes against a learned life of <b>{compact(m.mean_life_strokes)}</b> — a <b>{pct(m.prob_next_shift, 0)}</b> chance of breaking next shift ({pct(m.prob_24h, 0)} within 24h). A break here has cost <b>{num(m.mean_break_min)} min</b> on average plus setting scrap.</>}
                  </div>
                  <div className="row wrap">
                    <button className="btn btn-primary" onClick={() => go("council")}><Icon name="agents" size={15} /> Send to Agent Council</button>
                    <button className="btn" onClick={() => go("oee", { machine: m.machine_no })}><Icon name="gauge" size={15} /> Machine OEE</button>
                  </div>
                  <div className="divider" />
                  <div className="muted" style={{ fontSize: 12 }}>Punch-break episodes per day (all presses)</div>
                  <Bars data={d.events} x="prod_date" xfmt={dshort} height={150} series={[{ key: "events", label: "Episodes", color: "#E5566B" }]} />
                </div>
              </Card>
            </div>
          )}

          <Card title="Tool-set regrind ledger" sub="Per part tool set — strokes since last regrind vs planned regrind interval">
            <Table rows={d.tools} max={420} cols={[
              { k: "tool_id", l: "Tool set", r: (r) => <b className="mono">{r.tool_id}</b> },
              { k: "short", l: "Machine" }, { k: "tool_type", l: "Type" },
              { k: "pct", l: "Used", r: (r) => (
                <div className="row" style={{ gap: 8, minWidth: 140 }}>
                  <div className="bar-inline grow"><i style={{ width: `${Math.min(100, r.pct * 100)}%`, background: r.pct >= 0.85 ? "#E5566B" : r.pct >= 0.65 ? "#F2A541" : "#22C3A6" }} /></div>
                  <span className="mono" style={{ fontSize: 11.5 }}>{pct(r.pct, 0)}</span>
                </div>) },
              { k: "used", l: "Strokes", num: true, r: (r) => `${compact(r.used)} / ${compact(r.nominal)}` },
              { k: "days_to_regrind", l: "Days left", num: true, r: (r) => num(r.days_to_regrind, 1) },
              { k: "regrinds_in_window", l: "Regrinds (window)", num: true },
              { k: "status", l: "Status", r: (r) => <Badge kind={r.status === "plan regrind" ? "crit" : r.status === "watch" ? "watch" : "good"} dot>{r.status}</Badge> },
            ]} />
          </Card>
        </>
      )}
    </PageState>
  );
}
