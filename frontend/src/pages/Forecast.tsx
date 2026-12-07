import { useState } from "react";
import type { PageProps } from "../App";
import { post, qs, useApi } from "../lib/api";
import { compact, mshort, num } from "../lib/format";
import { AiChip, Card, Loading, PageState, Table } from "../components/ui";
import { Bars, Legend, Lines, Spark } from "../components/charts";
import { Icon } from "../components/Icon";

export default function Forecast({ go }: PageProps) {
  const { data: ov, loading, error, reload } = useApi<any>("/api/forecast");
  const [cust, setCust] = useState<string>("");
  const [part, setPart] = useState<string>("");
  const [prompt, setPrompt] = useState("What will BMW order in the next 3 months?");
  const [answer, setAnswer] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { data: f, loading: fl } = useApi<any>(`/api/forecast/series${qs({ customer: cust, part })}`);

  const ask = async () => {
    setBusy(true);
    try {
      const r = await post<any>("/api/forecast/prompt", { prompt });
      setAnswer(r.answer);
      const c = ov?.customers?.find((x: any) => r.forecast?.label?.startsWith(x.name));
      setCust(c?.code ?? "");
      setPart("");
    } catch (e: any) { setAnswer(e.message); }
    setBusy(false);
  };

  const chart = f ? [...f.series.map((s: any) => ({ month: s.month, actual: s.actual, fitted: s.fitted })),
    ...f.forecast.map((x: any) => ({ month: x.month, forecast: x.value, lo: x.lo, hi: x.hi }))] : [];
  if (f?.series?.length && chart.length) {
    const last = f.series.length - 1;
    chart[last] = { ...chart[last], forecast: f.series[last].actual };
  }
  const parts = (ov?.parts ?? []).filter((p: any) => !cust || p.customer_code === cust);

  return (
    <PageState loading={loading && !ov} error={error} retry={reload}>
      {ov && (
        <>
          <Card className="brief">
            <div className="row wrap" style={{ gap: 12 }}>
              <span className="row" style={{ gap: 8 }}><Icon name="spark" /> <b>Ask the forecaster</b></span>
              <input className="input grow" style={{ minWidth: "min(100%, 260px)" }} value={prompt} onChange={(e) => setPrompt(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask()} />
              <button className="btn btn-primary" onClick={ask} disabled={busy}><Icon name="send" size={14} /> {busy ? "Forecasting…" : "Forecast"}</button>
            </div>
            {answer && <div style={{ marginTop: 12, fontSize: 14, lineHeight: 1.55 }}><AiChip /> &nbsp;{answer}</div>}
          </Card>

          <div className="grid g-4 stagger">
            {ov.customers.map((c: any) => (
              <div key={c.code} className="card hover" style={{ padding: 14, cursor: "pointer", borderColor: cust === c.code ? "var(--brand-2)" : undefined, boxShadow: cust === c.code ? "var(--glow)" : undefined }}
                onClick={() => { setCust(cust === c.code ? "" : c.code); setPart(""); }}>
                <div className="row between"><b>{c.name}</b><span className="muted" style={{ fontSize: 11 }}>{c.country}</span></div>
                <div className="row between wrap" style={{ marginTop: 6 }}>
                  <div>
                    <div className="muted" style={{ fontSize: 10.5 }}>NEXT 3 MONTHS</div>
                    <div className="mono" style={{ fontWeight: 700, fontSize: 18 }}>{compact(c.next3)}</div>
                    <div style={{ fontSize: 11.5 }} className={c.change_pct >= 0 ? "good" : "crit"}>{c.change_pct >= 0 ? "▲" : "▼"} {Math.abs(c.change_pct)}% vs last 3</div>
                  </div>
                  <Spark values={c.spark} split={12} w={110} h={44} />
                </div>
                <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>YoY {c.growth_yoy_pct}% · back-test error {c.mape}%</div>
              </div>
            ))}
          </div>

          <div className="grid g-main">
            <Card title={f?.label ?? "Forecast"} sub="Actual vs fitted vs 3-month forecast with 90% band" icon="trend"
              right={<div className="row">
                <select className="select" value={cust} onChange={(e) => { setCust(e.target.value); setPart(""); }}>
                  <option value="">All customers</option>
                  {ov.customers.map((c: any) => <option key={c.code} value={c.code}>{c.name}</option>)}
                </select>
                <select className="select" value={part} onChange={(e) => setPart(e.target.value)} style={{ maxWidth: 220 }}>
                  <option value="">All parts</option>
                  {parts.map((p: any) => <option key={p.part_no} value={p.part_no}>{p.part_no} · {p.part_desc}</option>)}
                </select>
              </div>}>
              {fl && !f ? <Loading h={320} /> : f && (
                <>
                  <Lines data={chart} x="month" xfmt={mshort} height={330} split={f.series.length} maxLabels={14}
                    band={{ lo: "lo", hi: "hi", color: "#8B7CF6" }}
                    series={[{ key: "actual", label: "Actual", color: "#4B9BE0" }, { key: "fitted", label: "Model fit", color: "#A0C5E3", dashed: true }, { key: "forecast", label: "Forecast", color: "#8B7CF6", dashed: true }]} />
                  <Legend items={[{ l: "Actual", c: "#4B9BE0" }, { l: "Model fit", c: "#A0C5E3", dashed: true }, { l: "Forecast", c: "#8B7CF6", dashed: true }, { l: "90% band", c: "rgba(139,124,246,.35)" }]} />
                </>
              )}
            </Card>
            <Card title="Model card" icon="cpu">
              {f?.model && (
                <div className="col" style={{ gap: 12 }}>
                  <div className="muted" style={{ fontSize: 12.5 }}>{f.model.type}</div>
                  <div className="grid g-2" style={{ gap: 10 }}>
                    <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>Trend / month</div><b className="mono">{f.model.slope_per_month >= 0 ? "+" : ""}{compact(f.model.slope_per_month)}</b></div>
                    <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>R²</div><b className="mono">{f.model.r2}</b></div>
                    <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>Back-test error (MAPE)</div><b className="mono">{f.model.backtest_mape_pct}%</b></div>
                    <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>Year-on-year</div><b className="mono">{f.model.growth_yoy_pct}%</b></div>
                  </div>
                  <div className="muted" style={{ fontSize: 12 }}>Seasonal index by month (1.00 = average)</div>
                  <Bars data={Object.entries(f.model.seasonal).map(([m, v]) => ({ m, v }))} x="m" height={150} fmt={(v) => v.toFixed(2)}
                    series={[{ key: "v", label: "Index", color: "#8B7CF6" }]} />
                  <div className="row wrap">
                    <div className="mono" style={{ fontSize: 13 }}>Next 3 months: <b>{num(f.next3_total)}</b> pcs</div>
                    <button className="btn btn-sm" onClick={() => go("capacity")}><Icon name="layers" size={13} /> Check capacity</button>
                  </div>
                </div>
              )}
            </Card>
          </div>
          {f && (
            <Card title="Forecast vs customer schedules" sub="Firm releases for next month, planned after that">
              <Table rows={f.forecast.map((x: any) => {
                const s = f.schedules.filter((y: any) => y.month === x.month);
                const q = s.reduce((a: number, b: any) => a + b.qty, 0);
                return { ...x, sched: q, firm: s.map((y: any) => y.firmness).join(", ") };
              })} cols={[
                { k: "month", l: "Month", r: (r) => mshort(r.month) },
                { k: "value", l: "Forecast", num: true, r: (r) => num(r.value) },
                { k: "lo", l: "Low", num: true, r: (r) => num(r.lo) }, { k: "hi", l: "High", num: true, r: (r) => num(r.hi) },
                { k: "sched", l: "Customer schedule", num: true, r: (r) => num(r.sched) },
                { k: "firm", l: "Firmness" },
              ]} />
            </Card>
          )}
        </>
      )}
    </PageState>
  );
}
