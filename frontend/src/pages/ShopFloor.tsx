import { useEffect, useMemo, useRef, useState } from "react";
import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { dshort, inr, num, oeeColor, pct } from "../lib/format";
import { Card, Real, Sample, Table } from "../components/ui";
import { Bars, Legend, Ring } from "../components/charts";
import { ChapterIntro } from "../components/story-ui";
import { Icon } from "../components/Icon";
import Oee from "./Oee";

export default function ShopFloor(props: PageProps) {
  const { data: d } = useApi<any>("/api/pulse/replay");
  const meta = useApi<any>("/api/meta");
  return (
    <>
      <ChapterIntro kicker="Chapter 1 · Pulse — every press, shift by shift" right={<div className="row"><Real label="Losses: real" /><Sample label="Counts: derived" /></div>} />
      {d ? <Replay d={d} machines={meta.data?.machines ?? []} thread={d.thread} go={props.go} /> : <div className="skeleton" style={{ height: 360 }} />}
      {d && (
        <div className="grid g-main">
          <Card title="Hidden speed loss" sub={d.speed.method} icon="bolt" right={<span className="mono crit" style={{ fontWeight: 700 }}>{inr(d.speed.total_inr)}</span>}>
            <div data-story="speed">
              <Table rows={d.speed.rows} max={360} onRow={(r) => props.go("oee", { machine: r.machine_no })} cols={[
                { k: "short", l: "Press", r: (r) => <b className="nowrap">{r.short}</b> }, { k: "part_no", l: "Part", r: (r) => <span className="mono" style={{ fontSize: 11.5 }}>{String(r.part_no).split(" ")[0].slice(0, 10)}</span> },
                { k: "gap", l: "Gap", num: true, r: (r) => <span className="crit mono">{pct(r.gap, 0)}</span> },
                { k: "rate", l: "Avg / best rate", num: true, r: (r) => <span className="mono">{num(r.avg_rate, 1)} / {num(r.best_rate, 1)}</span> },
                { k: "lost_pcs", l: "Pcs lost", num: true, r: (r) => num(r.lost_pcs) },
                { k: "value_inr", l: "Value", num: true, r: (r) => inr(r.value_inr) },
              ]} />
            </div>
          </Card>
          <Card title="Shift comparison" sub="S1 06:00–14:00 · S2 14:00–22:30 · S3 22:30–06:00" icon="clock"
            right={<Legend items={[{ l: "OEE", c: "#4B9BE0" }, { l: "A", c: "#22C3A6" }, { l: "P", c: "#F2A541" }]} />}>
            <Bars data={d.shifts} x="shift" height={190} fmt={(v) => `${Math.round(v * 100)}%`}
              series={[{ key: "oee", label: "OEE", color: "#4B9BE0" }, { key: "a", label: "Availability", color: "#22C3A6" }, { key: "p", label: "Performance", color: "#F2A541" }]} />
            <div className="grid g-3" style={{ gap: 8, marginTop: 10 }}>
              {d.cost_centers.map((c: any) => (
                <div key={c.cost_center} className="card" style={{ padding: 10 }}>
                  <div className="muted" style={{ fontSize: 10.5, letterSpacing: ".08em", textTransform: "uppercase" }}>{c.cost_center}</div>
                  <div className="row between" style={{ marginTop: 4 }}><Ring value={c.oee} color={oeeColor(c.oee)} size={44} /><div className="right"><div className="mono crit" style={{ fontSize: 12 }}>{inr(c.value_inr)}</div><div className="muted" style={{ fontSize: 11 }}>{num(c.lost_hours)} h lost</div></div></div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
      <Oee {...props} />
    </>
  );
}

function Replay({ d, machines, thread, go }: { d: any; machines: any[]; thread: any; go: PageProps["go"] }) {
  const frames: any[] = d.frames;
  const [i, setI] = useState(frames.length - 1);
  const [play, setPlay] = useState(false);
  const t = useRef<number | null>(null);
  useEffect(() => {
    if (!play) return;
    t.current = window.setInterval(() => setI((v) => { if (v >= frames.length - 1) { setPlay(false); return v; } return v + 1; }), 420);
    return () => { if (t.current) window.clearInterval(t.current); };
  }, [play, frames.length]);
  const ids = useMemo(() => {
    const seen = new Set<string>();
    frames.forEach((f) => Object.keys(f.m).forEach((k) => seen.add(k)));
    const mm = new Map(machines.map((m: any) => [m.machine_no, m]));
    return Array.from(seen).map((k) => mm.get(k) ?? { machine_no: k, short: k, cost_center: "" })
      .sort((a: any, b: any) => (a.cost_center + a.short).localeCompare(b.cost_center + b.short));
  }, [frames, machines]);
  const f = frames[i];
  const start = () => { if (i >= frames.length - 1) setI(0); setPlay(true); };
  return (
    <Card title="Plant Replay" sub="Every machine, shift by shift, 1–17 Oct · colour = OEE in that shift" icon="play" corners
      right={<Legend items={[{ l: "≥ 75%", c: "#22C3A6" }, { l: "60–75%", c: "#F2A541" }, { l: "< 60%", c: "#E5566B" }, { l: "not run", c: "#d5dde8" }]} />}>
      <div data-story="replay">
        <div className="replay-head">
          <button className="btn btn-primary" onClick={() => (play ? setPlay(false) : start())}><Icon name={play ? "x" : "play"} size={14} /> {play ? "Pause" : "Play 17 days"}</button>
          <div className="replay-when"><b className="mono">{dshort(f.date)}</b> · {f.shift}</div>
          <div className="replay-oee">Plant <b className="mono" style={{ color: oeeColor(f.oee) }}>{pct(f.oee, 0)}</b></div>
          <input type="range" className="grow" min={0} max={frames.length - 1} value={i} onChange={(e) => { setPlay(false); setI(+e.target.value); }} />
        </div>
        <div className="replay-grid">
          {ids.map((m: any) => {
            const v = f.m[m.machine_no];
            const isThread = thread && m.machine_no === thread.machine_no;
            return (
              <button key={m.machine_no} className={`rtile ${isThread ? "thread" : ""}`} onClick={() => go("oee", { machine: m.machine_no })}
                style={{ ["--tc" as any]: v === undefined || v === null ? "#d5dde8" : v >= 0.75 ? "#22C3A6" : v >= 0.6 ? "#F2A541" : "#E5566B" }}>
                <span className="rt-n">{m.short}</span>
                <span className="rt-v mono">{v === undefined || v === null ? "—" : `${Math.round(v * 100)}%`}</span>
              </button>
            );
          })}
        </div>
        <div className="replay-strip">
          {frames.map((fr, k) => (
            <i key={k} className={k === i ? "on" : ""} title={`${dshort(fr.date)} ${fr.shift} · ${pct(fr.oee, 0)}`} onClick={() => { setPlay(false); setI(k); }}
              style={{ height: `${Math.max(8, (fr.oee ?? 0) * 46)}px`, background: (fr.oee ?? 0) >= 0.75 ? "#22C3A6" : (fr.oee ?? 0) >= 0.6 ? "#F2A541" : "#E5566B" }} />
          ))}
        </div>
        {thread?.short && <div className="muted" style={{ fontSize: 12, marginTop: 8 }}><span className="thread-dot" /> Outlined: <b>{thread.short}</b> — the press we follow through the story.</div>}
      </div>
    </Card>
  );
}
