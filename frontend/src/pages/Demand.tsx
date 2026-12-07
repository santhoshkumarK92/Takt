import { useState } from "react";
import type { PageProps } from "../App";
import { qs, useApi } from "../lib/api";
import { compact, mshort, num } from "../lib/format";
import { AiChip, Badge, Card } from "../components/ui";
import { Legend, Lines } from "../components/charts";
import { ChapterIntro, DetailDivider } from "../components/story-ui";
import { Icon } from "../components/Icon";
import Forecast from "./Forecast";

export default function Demand(props: PageProps) {
  const { data: t } = useApi<any>("/api/foresee/truth");
  const meta = useApi<any>("/api/meta");
  const [cust, setCust] = useState("C-BMW");
  const { data: g, loading } = useApi<any>(`/api/foresee/tournament${qs({ customer: cust })}`);
  const [open, setOpen] = useState<string | null>(null);
  const series = g?.ok ? [
    ...g.history.slice(-18).map((h: any) => ({ month: h.month, actual: h.actual })),
    ...g.fan.map((f: any, i: number) => ({ month: f.month, p50: f.p50, p10: f.p10, p90: f.p90, ...(i === 0 ? {} : {}) })),
  ] : [];
  if (g?.ok && series.length > g.fan.length) {
    const k = series.length - g.fan.length - 1;
    series[k] = { ...series[k], p50: series[k].actual, p10: series[k].actual, p90: series[k].actual };
  }
  const best = g?.ok ? g.leaderboard.filter((b: any) => b.wape !== null) : [];
  const maxW = Math.max(...best.map((b: any) => b.wape), 1);
  return (
    <>
      <ChapterIntro kicker="Chapter 3 · Foresee — plan for what customers really take" />
      <Card title="Customer Truth Index" sub="How close each customer's 8-week schedule is to what they finally call off · VDA treats &lt; 90% as poor" icon="target" corners>
        <div data-story="truth">
          {!t && <div className="skeleton" style={{ height: 220 }} />}
          <div className="truth-grid">
            {t?.customers.map((c: any) => {
              const col = c.truth_index >= 90 ? "#22C3A6" : c.truth_index >= 80 ? "#F2A541" : "#E5566B";
              return (
                <button key={c.code} className={`truth ${open === c.code ? "on" : ""}`} onClick={() => setOpen(open === c.code ? null : c.code)} style={{ ["--tc" as any]: col }}>
                  <div className="row between"><b>{c.name}</b><span className="muted" style={{ fontSize: 11 }}>{c.country}</span></div>
                  <div className="truth-v mono">{c.truth_index}<span>%</span></div>
                  <div className="truth-bar"><i style={{ width: `${c.truth_index}%` }} /><em style={{ left: "90%" }} /></div>
                  <div style={{ fontSize: 11.5 }}><Badge kind={c.grade === "Reliable" ? "good" : c.grade === "Watch" ? "watch" : "crit"}>{c.grade}</Badge> <span className="mono">{c.bias_8w > 0 ? "+" : ""}{c.bias_8w}% bias</span></div>
                </button>
              );
            })}
          </div>
          {open && (() => {
            const c = t.customers.find((x: any) => x.code === open);
            return (
              <div className="grid g-2" style={{ marginTop: 14 }}>
                <div className="col" style={{ gap: 8 }}>
                  <div style={{ fontSize: 13.5, lineHeight: 1.5 }}>{c.text}</div>
                  <div className="row wrap" style={{ gap: 8 }}>
                    {c.horizons.map((h: any) => <span key={h.horizon} className="badge b-muted">{h.horizon}: {h.accuracy_pct}% · {h.bias_pct > 0 ? "+" : ""}{h.bias_pct}%</span>)}
                  </div>
                  <div style={{ fontSize: 13 }}>Next months: customer says <b className="mono">{compact(c.says)}</b> pcs → KERNEL expects <b className="mono">{compact(c.expects)}</b> pcs.</div>
                </div>
                <Lines data={c.corrected} x="month" xfmt={mshort} height={150} area={false}
                  series={[{ key: "customer_says", label: "Customer says", color: "#8B7CF6", dashed: true }, { key: "kernel_expects", label: "KERNEL expects", color: "#3080C3" }]} />
              </div>
            );
          })()}
          {t && <div className="muted" style={{ fontSize: 11.5, marginTop: 10 }}>{t.method} Click a customer for detail.</div>}
        </div>
      </Card>

      <Card title="Model tournament" sub="Rolling back-test, last 6 month-ends · the winner forecasts with a P10–P90 band" icon="trend"
        right={<div className="row" style={{ gap: 8 }}>
          <select className="select" style={{ width: 200 }} value={cust} onChange={(e) => setCust(e.target.value)}>
            <option value="">All customers</option>
            {(meta.data?.customers ?? []).map((c: any) => <option key={c.code} value={c.code}>{c.name}</option>)}
          </select>
        </div>}>
        <div data-story="tournament">
          {loading && !g && <div className="skeleton" style={{ height: 300 }} />}
          {g && !g.ok && <div className="empty">Not enough history for this series.</div>}
          {g?.ok && (
            <div className="grid g-main-r">
              <div className="col" style={{ gap: 8 }}>
                {g.leaderboard.map((b: any, i: number) => (
                  <div key={b.key} className={`lb ${b.key === g.winner.key ? "win" : ""}`}>
                    <span className="lb-n">{i + 1}</span>
                    <div className="grow">
                      <div className="row between"><b style={{ fontSize: 13 }}>{b.model}</b><span className="mono" style={{ fontSize: 12.5 }}>{b.wape === null ? "n/a" : `${num(b.wape, 1)}%`}</span></div>
                      <div className="lb-bar"><i style={{ width: `${b.wape === null ? 0 : (b.wape / maxW) * 100}%` }} /></div>
                      <div className="muted" style={{ fontSize: 11 }}>{b.desc}{b.bias !== null && b.bias !== undefined ? ` · bias ${b.bias > 0 ? "+" : ""}${num(b.bias, 1)}%` : ""}</div>
                    </div>
                    {b.key === g.winner.key && <Icon name="check" size={16} />}
                  </div>
                ))}
                <div className="muted" style={{ fontSize: 11 }}>What matters is the margin over the seasonal-naive benchmark.{!g.chronos && " Amazon Chronos (foundation model) joins when installed on the server."}</div>
              </div>
              <div className="col" style={{ gap: 10 }}>
                <div className="row between"><Legend items={[{ l: "Actual", c: "#7A8BA6" }, { l: `${g.winner.model} P50`, c: "#3080C3" }, { l: "P10–P90", c: "#9cc4e8" }]} /></div>
                <Lines data={series} x="month" xfmt={mshort} height={240} yMin={Math.floor(Math.min(...series.map((r: any) => r.actual ?? r.p10 ?? Infinity)) * 0.8 / 1000) * 1000} band={{ lo: "p10", hi: "p90", color: "#4B9BE0" }}
                  series={[{ key: "actual", label: "Actual", color: "#7A8BA6" }, { key: "p50", label: "Forecast P50", color: "#3080C3", dashed: true }]} />
                <div className="why-changed">
                  <div className="row between"><b><Icon name="spark" size={13} /> Why the forecast changed</b><AiChip mode={g.change.mode} /></div>
                  <div style={{ fontSize: 13, lineHeight: 1.55, marginTop: 4 }}>{g.change.text}</div>
                  <div className="row" style={{ gap: 8, marginTop: 6 }}>
                    <span className="badge b-muted mono">{g.change.delta_pcs > 0 ? "+" : ""}{num(g.change.delta_pcs)} pcs vs last month</span>
                    <span className="badge b-muted mono">last month {g.change.last_surprise_pct > 0 ? "+" : ""}{g.change.last_surprise_pct}% vs expected</span>
                  </div>
                </div>
              </div>
            </div>
          )}
          {g?.ok && <div className="muted" style={{ fontSize: 11.5, marginTop: 10 }}>{g.method}</div>}
        </div>
      </Card>
      <DetailDivider>Forecast by customer and part</DetailDivider>
      <Forecast {...props} />
    </>
  );
}
