import { useEffect, useState } from "react";
import type { PageProps } from "../App";
import { qs, useApi } from "../lib/api";
import { dshort, inr, num, oeeColor, pct } from "../lib/format";
import { AiChip, Badge, Card, Loading, Table } from "../components/ui";
import { Lines } from "../components/charts";
import { ChapterIntro, DetailDivider, STORY_PRESS } from "../components/story-ui";
import { Icon } from "../components/Icon";
import Losses from "./Losses";

type Tab = "why" | "dna" | "evidence";
const CAT_C: Record<string, string> = { Availability: "#3080C3", Performance: "#F2A541", Quality: "#22C3A6" };

export default function WhyEngine(props: PageProps) {
  const { params } = props;
  const [tab, setTab] = useState<Tab>((params.tab as Tab) ?? "why");
  useEffect(() => { if (params.tab) setTab(params.tab as Tab); }, [params.tab]);
  return (
    <>
      <ChapterIntro kicker="Chapter 2 · Diagnose — what to fix first" />
      <div className="tabs">
        <button className={tab === "why" ? "on" : ""} onClick={() => setTab("why")}><Icon name="spark" size={14} /> Why-Engine</button>
        <button className={tab === "dna" ? "on" : ""} onClick={() => setTab("dna")}><Icon name="cpu" size={14} /> Loss DNA &amp; peer twins</button>
        <button className={tab === "evidence" ? "on" : ""} onClick={() => setTab("evidence")}><Icon name="loss" size={14} /> Evidence (Pareto &amp; heatmap)</button>
      </div>
      {tab === "why" && <Why machine={params.machine ?? STORY_PRESS} date={params.date} go={props.go} />}
      {tab === "dna" && <Dna go={props.go} />}
      {tab === "evidence" && <Losses {...props} />}
      {tab !== "evidence" && <><DetailDivider>Evidence · every loss code, every machine</DetailDivider><Losses {...props} /></>}
    </>
  );
}

function Why({ machine: m0, date: d0, go }: { machine?: string; date?: string; go: PageProps["go"] }) {
  const [machine, setMachine] = useState(m0 ?? "");
  const [date, setDate] = useState(d0 ?? "");
  useEffect(() => { if (m0) setMachine(m0); }, [m0]);
  const { data: w, loading, error } = useApi<any>(`/api/diagnose/why${qs({ machine, date })}`);
  if (error) return <div className="error-box">{error}</div>;
  if (loading && !w) return <Loading rows={2} h={220} />;
  if (!w) return null;
  if (w.error) return <div className="empty">{w.error}</div>;
  const maxPts = Math.max(...(w.tree ?? []).map((t: any) => t.oee_pts), 0.1);
  return (
    <div className="col" style={{ gap: 18 }}>
      <Card corners>
        <div className="row wrap" style={{ gap: 10 }}>
          <Icon name="spark" /> <b>Why was OEE low?</b>
          <select className="select" style={{ width: 240 }} value={machine} onChange={(e) => { setMachine(e.target.value); setDate(""); }}>
            <option value="">Whole plant</option>
            {(w.machines ?? []).map((m: any) => <option key={m.machine_no} value={m.machine_no}>{m.short}</option>)}
          </select>
          <input type="date" className="input" style={{ width: 170 }} value={date || w.target.date} min="2026-10-01" max="2026-10-17" onChange={(e) => setDate(e.target.value)} />
          <span className="muted" style={{ fontSize: 12 }}>defaults to the worst day</span>
          <span className="grow" />
          <AiChip mode={w.mode} />
        </div>
        <div className="why-head">
          <div>
            <div className="hero-k">{w.scope} · {dshort(w.target.date)}</div>
            <div className="why-big"><span style={{ color: oeeColor(w.target.oee) }}>{pct(w.target.oee)}</span> <span className="muted" style={{ fontSize: 18 }}>vs {pct(w.baseline.oee)} normal</span></div>
            <div className="muted" style={{ fontSize: 12.5 }}>Gap <b className="crit">{num(w.gap_pts, 1)} pts</b> · explained by the causes below: <b>{num(w.explained_pts, 1)} pts</b></div>
          </div>
          <div className="why-narr">{w.narrative}</div>
        </div>
      </Card>

      <div className="grid g-main" data-story="why">
        <Card title="Causal tree" sub="OEE gap → loss category → the loss codes that grew vs this machine's own normal" icon="layers">
          <div className="tree">
            <div className="tree-root">
              <b>OEE −{num(w.gap_pts, 1)} pts</b>
              <span className="muted">{dshort(w.target.date)}</span>
            </div>
            <div className="tree-kids">
              {(w.tree ?? []).map((c: any) => (
                <div key={c.category} className="tree-branch" style={{ ["--tc" as any]: CAT_C[c.category] ?? "#8B7CF6" }}>
                  <div className="tree-cat">
                    <b>{c.category}</b>
                    <span className="mono">−{num(c.oee_pts, 1)} pts · {inr(c.value_inr)}</span>
                    <i style={{ width: `${(c.oee_pts / maxPts) * 100}%` }} />
                  </div>
                  {c.drivers.map((d: any) => (
                    <div key={d.code} className="tree-leaf">
                      <Badge kind="muted">{d.code}</Badge>
                      <span className="grow" style={{ fontSize: 12.5 }}>{d.desc}</span>
                      <span className="mono muted" style={{ fontSize: 11.5 }}>{num(d.baseline)} → <b style={{ color: "var(--text)" }}>{num(d.target)}</b> {d.unit}</span>
                      <span className="mono crit" style={{ fontSize: 12, minWidth: 64, textAlign: "right" }}>−{num(d.oee_pts, 1)} pts</span>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </div>
          {w.offsets?.length > 0 && (
            <div className="muted" style={{ fontSize: 12, marginTop: 10 }}>
              Better than normal that day: {w.offsets.map((o: any) => `${o.desc} (+${num(-o.oee_pts, 1)} pts)`).join(" · ")}
            </div>
          )}
        </Card>
        <div className="col" style={{ gap: 18 }}>
          <Card title="Counterfactual" sub="What OEE would have been if each cause had stayed at its normal level" icon="target">
            <div className="col" style={{ gap: 8 }}>
              <div className="cf-row"><span>Actual</span><b className="mono" style={{ color: oeeColor(w.target.oee) }}>{pct(w.target.oee)}</b></div>
              {w.counterfactual.map((c: any, i: number) => (
                <div key={i} className="cf-row good-row"><span>+ {c.fix}</span><b className="mono">{num(c.oee, 1)}%</b></div>
              ))}
              <div className="cf-row"><span className="muted">Normal (baseline, {w.baseline.days} days)</span><b className="mono">{pct(w.baseline.oee)}</b></div>
            </div>
          </Card>
          <Card title="Evidence" icon="check">
            <ul className="brief-points" style={{ margin: 0 }}>
              {w.evidence.map((e: string, i: number) => <li key={i}><span className="brief-ic t-info"><Icon name="check" size={13} /></span><span>{e}</span></li>)}
            </ul>
            {machine && <div className="row" style={{ marginTop: 10, gap: 8 }}>
              <button className="btn btn-sm" onClick={() => go("tools")}>Is it wear? <Icon name="arrow" size={12} /></button>
              <button className="btn btn-sm" onClick={() => go("breakdowns", { machine })}>What fixed it last time? <Icon name="arrow" size={12} /></button>
            </div>}
          </Card>
        </div>
      </div>
      <Card title="OEE by day" sub="The chosen day against the rest of the window" icon="trend">
        <Lines data={w.trend.map((t: any) => ({ ...t, oee: t.oee }))} x="date" xfmt={dshort} height={200} fmt={(v) => `${Math.round(v * 100)}%`}
          series={[{ key: "oee", label: "OEE", color: "#4B9BE0" }]} target={{ value: w.baseline.oee, label: "normal" }} />
        <div className="muted" style={{ fontSize: 11.5, marginTop: 6 }}>{w.method}</div>
      </Card>
    </div>
  );
}

function Dna({ go }: { go: PageProps["go"] }) {
  const { data: d, loading, error } = useApi<any>("/api/diagnose/dna");
  if (error) return <div className="error-box">{error}</div>;
  if (loading && !d) return <Loading rows={2} h={220} />;
  if (!d) return null;
  const COLORS = ["#3080C3", "#F2A541", "#22C3A6", "#8B7CF6", "#E5566B", "#1BA39C", "#C77DD8", "#7A8BA6"];
  return (
    <div className="col" style={{ gap: 18 }}>
      <Card title="Peer twins — same process, different results" sub="If this press lost time like its peers, here is the gain — and who to copy" icon="target" corners>
        <div className="grid g-2" data-story="twins">
          {d.twins.slice(0, 6).map((t: any, i: number) => (
            <div key={i} className="twin">
              <div className="row between">
                <b>{t.short}</b>
                <span className="mono good" style={{ fontWeight: 700 }}>+{num(t.oee_pts, 1)} pts · {inr(t.value_inr)}</span>
              </div>
              <div className="muted" style={{ fontSize: 12 }}>{t.code} · {t.desc}</div>
              <div className="twin-bars">
                <div><span>This press</span><i style={{ width: `${Math.min(100, (t.rate / Math.max(t.rate, 1)) * 100)}%`, background: "#E5566B" }} /><b className="mono">{num(t.rate, 1)}</b></div>
                <div><span>Peer median</span><i style={{ width: `${(t.peer_median / Math.max(t.rate, 1)) * 100}%`, background: "#F2A541" }} /><b className="mono">{num(t.peer_median, 1)}</b></div>
                <div><span>Best: {t.best_peer}</span><i style={{ width: `${(t.best_rate / Math.max(t.rate, 1)) * 100}%`, background: "#22C3A6" }} /><b className="mono">{num(t.best_rate, 1)}</b></div>
              </div>
              <div className="muted" style={{ fontSize: 11 }}>min lost per 1,000 planned min · {num(t.save_min)} min recoverable</div>
            </div>
          ))}
        </div>
      </Card>
      <Card title="Loss DNA" sub="Machines grouped by HOW they lose time, not how much — each family needs a different fix" icon="cpu">
        <div className="grid g-2">
          {d.clusters.map((c: any) => (
            <div key={c.id} className="dna">
              <div style={{ fontWeight: 650, fontSize: 13.5 }}>{c.name}</div>
              <div className="dna-bar">
                {c.profile.filter((p: any) => p.share > 0.02).map((p: any, i: number) => (
                  <i key={p.code} title={`${p.code} ${p.desc}: ${pct(p.share, 0)}`} style={{ flex: p.share, background: COLORS[d.codes.findIndex((x: any) => x.code === p.code) % COLORS.length] ?? COLORS[i] }} />
                ))}
              </div>
              <div className="pill-list" style={{ marginTop: 8 }}>
                {c.machines.map((m: any) => <span key={m.machine_no} className="pill" onClick={() => go("oee", { machine: m.machine_no })}>{m.short}</span>)}
              </div>
            </div>
          ))}
        </div>
        <div className="row wrap" style={{ gap: 10, marginTop: 12 }}>
          {d.codes.map((c: any, i: number) => <span key={c.code} className="row" style={{ gap: 5, fontSize: 11.5 }}><i style={{ width: 10, height: 10, borderRadius: 3, background: COLORS[i % COLORS.length], display: "inline-block" }} />{c.code} {c.desc.slice(0, 26)}</span>)}
        </div>
        <div className="muted" style={{ fontSize: 11.5, marginTop: 8 }}>{d.method}</div>
      </Card>
      <Card title="All twin opportunities" icon="layers">
        <Table rows={d.twins} max={320} onRow={(r) => go("losses", { machine: r.machine_no })} cols={[
          { k: "short", l: "Press", r: (r) => <b>{r.short}</b> }, { k: "desc", l: "Loss" },
          { k: "rate", l: "This / peer median", num: true, r: (r) => <span className="mono">{num(r.rate, 1)} / {num(r.peer_median, 1)}</span> },
          { k: "best_peer", l: "Copy from" }, { k: "oee_pts", l: "OEE gain", num: true, r: (r) => <span className="good">+{num(r.oee_pts, 1)} pts</span> },
          { k: "value_inr", l: "Value (17 d)", num: true, r: (r) => inr(r.value_inr) },
        ]} />
      </Card>
    </div>
  );
}
