import { useMemo, useState, type CSSProperties } from "react";
import type { PageProps } from "../App";
import { qs, session, useApi } from "../lib/api";
import { mshort, num, pct } from "../lib/format";
import { AiChip, Card, Loading } from "../components/ui";
import { Lines, Spark } from "../components/charts";
import { AgentAction, ChapterIntro } from "../components/story-ui";
import { HowCalc, MethodTag, Step } from "../components/method";
import { Icon } from "../components/Icon";
import Forecast from "./Forecast";

/* Demand, told as one pipeline (pieces throughout):
     1 What customers will really take   schedules vs their own track record vs order history
     2 Customer by customer              forecast · schedule · expected call-off, with neutral up/down arrows
     3 One customer in detail            the fan chart, the Truth Index, and an AI note to their buyer
     Details: the full forecast tables. */

/** pieces: 5.79 M · 842 k · 950 (no lakh/crore — those read as money) */
const pcs = (v: number | null | undefined) => v === null || v === undefined ? "—" : Math.abs(v) >= 1e6 ? `${(v / 1e6).toFixed(2)} M` : Math.abs(v) >= 1e3 ? `${(v / 1e3).toFixed(0)} k` : `${Math.round(v)}`;
const d = (i: number) => ({ ["--d" as any]: `${i * 50}ms` }) as CSSProperties;
const Arrow = ({ v }: { v: number | null }) => v === null ? <span className="muted">—</span> : (
  <span className="dm-arrow">{Math.abs(v) < 0.02 ? "→" : v > 0 ? "↑" : "↓"} {pct(Math.abs(v), 0)}</span>
);

export default function Demand(props: PageProps) {
  const { go } = props;
  const { data: s, error, reload } = useApi<any>("/api/demand/story");
  const [sel, setSel] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  if (error && !s) return <Card><p>Demand could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  if (!s) return <><ChapterIntro kicker="Chapter 3 · Foresee" /><Loading rows={3} h={200} /></>;
  const c = s.customers.find((x: any) => x.code === sel) ?? s.customers[0];
  return (
    <>
      <ChapterIntro kicker="Chapter 3 · Foresee — plan for what customers really take" />

      <Card className="sf-hero" title={<Step n={1} tags={["ml", "analytics"]}>What customers will really take</Step>} right={<HowCalc card="truth" go={go} />}>
        <div className="ls-bridge">
          <p className="ls-head">{s.headline}</p>
          <div className="dm-three">
            <div><small>Customer schedules say</small><b className="mono">{num(s.says / 1e6, 2)} M</b></div>
            <Icon name="arrow" size={16} />
            <div className="on"><small>Their track record says</small><b className="mono">{num(s.expects / 1e6, 2)} M</b></div>
            <Icon name="arrow" size={16} />
            <div><small>Order history says</small><b className="mono">{num(s.forecast / 1e6, 2)} M</b></div>
          </div>
        </div>
      </Card>

      <Card title={<Step n={2} tags={["ml"]}>Customer by customer</Step>} sub="Pieces over the next 3 months. Arrows compare the forecast with the last 3 months — up and down are neither good nor bad, just what is coming.">
        <div className="dm-tbl">
          <div className="dm-r dm-h"><span>Customer</span><span>Last 12 months</span><span className="num">Forecast</span><span className="num">vs last 3 m</span><span className="num">Schedule says</span><span className="num">Expect</span><span>Schedule accuracy</span></div>
          {s.customers.map((r: any, i: number) => (
            <button key={r.code} className={`dm-r ${c?.code === r.code ? "on" : ""}`} style={d(i)} onClick={() => setSel(r.code)}>
              <span><b>{r.name}</b><small>{r.country}</small></span>
              <span><Spark values={r.spark} w={110} h={24} color="#3080C3" /></span>
              <span className="num mono">{pcs(r.forecast)}</span>
              <span className="num"><Arrow v={r.change} /></span>
              <span className="num mono">{pcs(r.says)}</span>
              <span className="num mono"><b>{pcs(r.expects)}</b></span>
              <span className="dm-acc"><i className={r.truth >= 90 ? "g" : r.truth >= 80 ? "w" : "b"} style={{ width: `${r.truth}%` }} /><b className="mono">{r.truth}%</b></span>
            </button>
          ))}
        </div>
      </Card>

      {c && <Detail c={c} go={go} />}

      <div className="ls-details">
        <button className="btn btn-sm" onClick={() => setMore(!more)}><Icon name={more ? "x" : "layers"} size={13} /> {more ? "Hide the tables" : "Forecast tables by customer and part"}</button>
        <span className="muted" style={{ fontSize: 12 }}>Every customer uses the same pipeline: five models compete on its own history, the winner forecasts.</span>
      </div>
      {more && <Forecast {...props} />}
    </>
  );
}

function Detail({ c, go }: { c: any; go: PageProps["go"] }) {
  const { data: t } = useApi<any>(`/api/foresee/tournament${qs({ customer: c.code })}`);
  const [note, setNote] = useState(false);
  const series = useMemo(() => {
    if (!t?.ok) return [];
    const h = t.history.slice(-15).map((x: any) => ({ month: x.month, actual: x.actual }));
    const last = h[h.length - 1];
    const sched = Object.fromEntries((c.corrected ?? []).map((x: any) => [x.month, x]));
    return [...h.slice(0, -1), { ...last, p50: last.actual, p10: last.actual, p90: last.actual },
      ...t.fan.map((f: any) => ({ month: f.month, p50: f.p50, p10: f.p10, p90: f.p90, says: sched[f.month]?.customer_says, expects: sched[f.month]?.kernel_expects }))];
  }, [t, c]);
  return (
    <Card title={<Step n={3} tags={["ml", "ai"]}>{c.name}</Step>}
      sub={`${c.model} won this customer's back-test (typical error ${num(c.wape, 1)}%). The band is where 8 in 10 months have landed.`}
      right={<HowCalc card="forecast" go={go} />}>
      <div className="dm-detail">
        <div>
          {!t ? <Loading h={240} /> : (
            <Lines data={series} x="month" xfmt={mshort} height={260} fmt={pcs} band={{ lo: "p10", hi: "p90", color: "#3080C3" }}
              series={[{ key: "actual", label: "Called off", color: "#0f2238" }, { key: "p50", label: "Forecast", color: "#3080C3", dashed: true },
                { key: "says", label: "Schedule says", color: "#8B7CF6" }, { key: "expects", label: "Expect", color: "#0e9479" }]} />
          )}
        </div>
        <div className="col" style={{ gap: 12 }}>
          <div className="dm-truth">
            <div className="ls-k">Schedule accuracy by horizon <MethodTag m="analytics" /></div>
            <p>{c.text}</p>
          </div>
          {t?.change?.text && <div className="ls-idea"><AiChip mode={t.change.mode} /><p>{t.change.text}</p></div>}
          {!note ? <button className="btn btn-sm" onClick={() => setNote(true)}><Icon name="mail" size={13} /> Draft a note to their buyer</button> : <BuyerNote code={c.code} />}
        </div>
      </div>
    </Card>
  );
}

function BuyerNote({ code }: { code: string }) {
  const { data: n } = useApi<any>(`/api/demand/buyer-note${qs({ customer: code })}`);
  const [copied, setCopied] = useState(false);
  const role = session.user?.role ?? "";
  if (!n) return <Loading h={140} />;
  return (
    <div className="dm-note">
      <div className="row between"><b style={{ fontSize: 12.5 }}>{n.subject}</b><AiChip mode={n.mode} /></div>
      <pre>{n.text}</pre>
      <div className="row wrap" style={{ gap: 8 }}>
        <button className="btn btn-sm" onClick={() => { navigator.clipboard?.writeText(`${n.subject}\n\n${n.text}`); setCopied(true); }}><Icon name="copy" size={12} /> {copied ? "Copied" : "Copy"}</button>
        {["plant_head", "admin", "planning"].includes(role) && <AgentAction label="Send via Teams / e-mail" icon="send" action={{
          action_type: "notify", key: `dm:note:${code}`, short: n.subject, action: n.subject, reason: "Schedule confirmation request", value_inr: 0, message: n.text }} />}
      </div>
    </div>
  );
}
