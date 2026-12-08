import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { PageProps } from "../App";
import { qs, useApi } from "../lib/api";
import { inr, num, oeeColor, pct } from "../lib/format";
import { AiChip, Card, Drawer, Loading } from "../components/ui";
import { ChapterIntro } from "../components/story-ui";
import { Icon } from "../components/Icon";
import { MachineDetail } from "./Oee";

/* Shop Floor, told as a business story. One question, answered top to bottom:
   "How much capacity is hiding on our floor, where is it, and is it realistic to get it back?"
     1 The hidden factory          presses' worth of output we are not getting, in ₹ a month
     2 Where the planned time goes plant waterfall: stops → running slow → scrap → good output
     3 The floor, press by press   one living map: sized by ₹ at stake, replay by shift, unusual shifts pinned,
                                   and the AI shift story beside it
     4 The loss nobody logs        presses running below their own best rate on the same part
     5 Every press has done better its own best (best A × best P × best Q) and the lever that closes the gap
   Money is value to win back, a month. */

type Focus = { machine?: string; date?: string; shift?: string; why?: string } | null;
const d = (i: number) => ({ ["--d" as any]: `${i * 60}ms` }) as CSSProperties;

export default function ShopFloor({ go, params }: PageProps) {
  const { data: s, error, reload } = useApi<any>("/api/shopfloor/story");
  const [sel, setSel] = useState<string | null>(params.machine ?? null);
  const [focus, setFocus] = useState<Focus>(null);
  useEffect(() => { if (params.machine) setSel(params.machine); }, [params.machine]);

  // the story panel opens on the most unusual shift KERNEL AI found
  const first = s?.anomalies?.[0];
  const current: Focus = focus ?? (first ? { machine: first.machine_no, date: first.date, shift: first.shift, why: "KERNEL AI noticed" } : {});

  if (error && !s) return <Card><p>Shop Floor could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  if (!s) return <><ChapterIntro kicker="Chapter 1 · Pulse" /><Loading rows={4} h={220} /></>;
  if (s.empty) return <Card><p className="muted">No production on record yet.</p></Card>;

  return (
    <>
      <ChapterIntro kicker="Chapter 1 · Pulse — how much capacity is hiding on the floor, where, and can we get it back?" />

      <HiddenFactory h={s.hidden} centres={s.centres} />

      <Card title={<Step n={2}>Where the planned time goes</Step>}
        sub="Every hour the presses were planned to run, and what became of it. ₹ is a month at this pace.">
        <Flow steps={s.waterfall} />
      </Card>

      <Card title={<Step n={3}>The floor, press by press</Step>}
        sub="Bigger tile = more ₹ at stake. Play the shifts, or click a tile or a shift to hear what happened.">
        <div className="sf-floor">
          <FloorMap s={s} onStory={(f) => setFocus(f)} onOpen={(no) => setSel(no)} focus={current} />
          <ShiftStory focus={current} anomalies={s.anomalies} onPick={setFocus} onOpen={(no) => setSel(no)} go={go} />
        </div>
      </Card>

      {s.speed.stories.length > 0 && (
        <Card title={<Step n={4}>The loss nobody logs</Step>}
          sub="These presses ran the same part faster in their own best shifts. Nobody logs running slow, so it never shows in the loss sheet."
          right={s.speed.more ? <button className="btn btn-sm" onClick={() => go("losses")}>{s.speed.more} more <Icon name="arrow" size={12} /></button> : null}>
          <div className="sf-speed">{s.speed.stories.map((x: any, i: number) => <SpeedStory key={x.machine_no} x={x} i={i} onOpen={() => setSel(x.machine_no)} />)}</div>
        </Card>
      )}

      <Card title={<Step n={5}>Every press has already done better</Step>}
        sub="Own best = its best availability × best speed × best quality, each from its own better shifts. Not a benchmark from outside: proof it can be done here.">
        <OwnBest presses={s.presses} target={s.target} go={go} onOpen={(no) => setSel(no)} />
      </Card>

      {(s.furnaces ?? []).length > 0 && <Furnaces rows={s.furnaces} />}

      <Drawer open={!!sel} onClose={() => setSel(null)}>{sel && <MachineDetail no={sel} go={go} />}</Drawer>
    </>
  );
}

function Step({ n, children }: { n: number; children: ReactNode }) {
  return <span className="sf-step"><span className="sf-step-n">{n}</span>{children}</span>;
}

/* ---------------------------------------------------------------- 1 · the hidden factory */
function HiddenFactory({ h, centres }: { h: any; centres: any[] }) {
  const n = h.presses as number;
  const top = centres?.[0];
  return (
    <Card className="sf-hero" title={<Step n={1}>The hidden factory</Step>}>
      <div className="sf-hero-body">
        <div>
          <p className="sf-hero-h">You run <b>{n} presses</b>. They deliver the output of <b className="sf-eff">{num(h.effective, 1)}</b>.</p>
          <div className="sf-press-row" style={{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }} aria-label={`${h.effective} of ${n} presses' worth of output`}>
            {Array.from({ length: n }, (_, i) => {
              const fill = Math.max(0, Math.min(1, h.effective - i));
              return <span key={i} className={`sf-press ${fill === 0 ? "ghost" : ""}`} style={{ ["--f" as any]: `${fill * 100}%`, ...d(i) }} />;
            })}
          </div>
          <p className="sf-hero-s">
            The outlined presses are capacity you already own and pay for{top ? <>; <b>{Math.round(top.share * 100)}%</b> of the value at stake sits in <b>{top.cost_center}</b></> : null}.
          </p>
          <p className="sf-hero-how">How it's counted: one press = an average press's {num(h.press_hours)} planned hours. {num(h.good_h)} good-output hours ÷ {num(h.press_hours)} = {num(h.effective, 1)} presses.</p>
        </div>
        <div className="sf-gets">
          {([
            ["Reach the " + pct(h.target, 0) + " target", h.to_target, h.to_target_inr, "watch"],
            ["Match each press's own best", h.to_own_best, h.to_own_best_inr, "good"],
            ["Every press at full potential", h.to_full, h.to_full_inr, "muted"],
          ] as [string, number, number, string][]).map(([l, p, v, k], i) => (
            <div key={l} className={`sf-get k-${k}`} style={d(i + 3)}>
              <span className="sf-get-l">{l}</span>
              <b className="sf-get-v">+{num(p, 1)} <small>presses</small></b>
              <span className="sf-get-r">{inr(v)} a month</span>
            </div>
          ))}
        </div>
      </div>
    </Card>
  );
}

/* ---------------------------------------------------------------- 2 · waterfall */
function Flow({ steps }: { steps: any[] }) {
  const total = steps[0]?.hours || 1;
  let left = total;
  return (
    <ul className="sf-flow">
      {steps.map((x, i) => {
        let a = 0, w = x.hours / total;
        if (x.kind === "planned") a = 0;
        else if (x.kind === "result") a = 0;
        else { left -= x.hours; a = left / total; }
        return (
          <li key={x.label} className={`k-${x.kind}`} style={d(i)}>
            <span className="sf-flow-l">{x.label}{x.unlogged_hours ? <small>{num(x.unlogged_hours)} h of it never logged</small> : null}</span>
            <span className="sf-flow-t"><i style={{ left: `${a * 100}%`, width: `${Math.max(0.4, w * 100)}%` }} /></span>
            <b className="sf-flow-h">{x.kind === "planned" || x.kind === "result" ? "" : "−"}{num(x.hours)} h</b>
            <span className="sf-flow-v">{inr(x.inr)}</span>
          </li>
        );
      })}
    </ul>
  );
}

/* ---------------------------------------------------------------- 3 · living floor map */
function FloorMap({ s, onStory, onOpen, focus }: { s: any; onStory: (f: Focus) => void; onOpen: (no: string) => void; focus: Focus }) {
  const frames: any[] = s.frames;
  const [i, setI] = useState(-1);            // -1 = the whole period
  const [play, setPlay] = useState(false);
  const t = useRef<number | null>(null);
  useEffect(() => {
    if (!play) return;
    t.current = window.setInterval(() => setI((v) => { if (v >= frames.length - 1) { setPlay(false); return v; } return v + 1; }), 380);
    return () => { if (t.current) window.clearInterval(t.current); };
  }, [play, frames.length]);

  const f = i >= 0 ? frames[i] : null;
  const pins = useMemo(() => {
    const byFrame = new Map<string, any[]>();
    const byMachine = new Map<string, number>();
    (s.anomalies ?? []).forEach((a: any) => {
      const k = `${a.date}|${a.shift}`;
      byFrame.set(k, [...(byFrame.get(k) ?? []), a]);
      byMachine.set(a.machine_no, (byMachine.get(a.machine_no) ?? 0) + 1);
    });
    return { byFrame, byMachine };
  }, [s.anomalies]);
  const framePins = f ? pins.byFrame.get(`${f.date}|${f.shift}`) ?? [] : [];
  const maxStake = Math.max(...s.presses.map((p: any) => p.stake_inr), 1);
  const start = () => { if (i < 0 || i >= frames.length - 1) setI(0); setPlay(true); };

  return (
    <div className="sf-map">
      <div className="sf-map-head">
        <button className="btn btn-primary btn-sm" onClick={() => (play ? setPlay(false) : start())}>
          <Icon name={play ? "x" : "play"} size={13} /> {play ? "Pause" : `Play ${frames.length} shifts`}
        </button>
        <button className={`btn btn-sm ${i < 0 ? "on" : ""}`} onClick={() => { setPlay(false); setI(-1); }}>Whole period</button>
        <span className="sf-map-when">{f ? <><b>{f.label}</b> · plant <b style={{ color: oeeColor(f.oee) }}>{pct(f.oee, 0)}</b></>
          : <>Whole period · plant <b style={{ color: oeeColor(s.hidden.oee) }}>{pct(s.hidden.oee, 1)}</b></>}</span>
        <span className="sf-legend"><i style={{ background: "var(--good)" }} />≥ 75% <i style={{ background: "var(--watch)" }} />60–75% <i style={{ background: "var(--crit)" }} />&lt; 60%
          <span className="sf-pin sm">!</span> unusual</span>
      </div>

      <div className="sf-tiles">
        {s.presses.map((p: any, k: number) => {
          const v = f ? f.m[p.machine_no] : p.oee;
          const size = k < 2 ? "xl" : k < 6 ? "l" : "s";
          const pin = f ? framePins.find((a: any) => a.machine_no === p.machine_no) : null;
          const nPins = pins.byMachine.get(p.machine_no) ?? 0;
          const on = focus?.machine === p.machine_no;
          const click = () => (f ? onStory({ machine: p.machine_no, date: f.date, shift: f.shift }) : onOpen(p.machine_no));
          return (
            <button key={p.machine_no} className={`sf-tile ${size} ${v == null ? "idle" : ""} ${on ? "on" : ""}`} onClick={click}
              style={{ ["--tc" as any]: v == null ? "#cfd8e3" : oeeColor(v), ["--stake" as any]: `${(p.stake_inr / maxStake) * 100}%` }}
              title={f ? `${p.short} · ${f.label}` : `${p.short}: open press details`}>
              <span className="sf-tile-n">{p.short}</span>
              <span className="sf-tile-v">{v == null ? "idle" : pct(v, 0)}</span>
              {size !== "s" && <span className="sf-tile-s">{inr(p.stake_inr)} a month at stake</span>}
              {size === "xl" && p.top_loss && <span className="sf-tile-x">Biggest stop: {p.top_loss}</span>}
              <span className="sf-tile-bar"><i /></span>
              {pin ? <span className="sf-pin" title={`Unusual: ${pct(pin.oee, 0)} vs a usual ${pct(pin.normal, 0)}`}>!</span>
                : !f && nPins > 0 ? <span className="sf-pin muted" title={`${nPins} unusual shift${nPins > 1 ? "s" : ""}`}>{nPins}</span> : null}
            </button>
          );
        })}
      </div>

      <div className="sf-strip" role="group" aria-label="Shifts">
        {frames.map((fr, k) => {
          const n = pins.byFrame.get(`${fr.date}|${fr.shift}`)?.length ?? 0;
          return (
            <button key={k} className={k === i ? "on" : ""} title={`${fr.label} · plant ${pct(fr.oee, 0)}${n ? ` · ${n} unusual` : ""}`}
              onClick={() => { setPlay(false); setI(k); onStory({ date: fr.date, shift: fr.shift }); }}>
              {n > 0 && <em />}
              <i style={{ height: `${Math.max(10, (fr.oee ?? 0) * 100)}%`, background: oeeColor(fr.oee) }} />
            </button>
          );
        })}
      </div>
      <p className="sf-hint">{f ? "Click a press to hear what happened in this shift." : "Click a press for its details, or pick a shift on the strip."}</p>
    </div>
  );
}

/* AI · what happened in one shift, written from that shift's own loss entries */
function ShiftStory({ focus, anomalies, onPick, onOpen, go }: { focus: Focus; anomalies: any[]; onPick: (f: Focus) => void; onOpen: (no: string) => void; go: PageProps["go"] }) {
  const q = qs({ machine: focus?.machine, date: focus?.date, shift: focus?.shift });
  const { data: x, loading } = useApi<any>(`/api/shopfloor/shift-story${q}`);
  const mx = Math.max(...(x?.causes ?? []).map((c: any) => c.minutes), 1);
  const others = (anomalies ?? []).filter((a) => !(a.machine_no === focus?.machine && a.date === focus?.date && a.shift === focus?.shift)).slice(0, 4);
  return (
    <aside className="sf-story">
      <span className="sf-story-k">{focus?.why ?? "What happened"} <AiChip mode={x?.mode} /></span>
      {loading && !x ? <Loading rows={2} h={60} /> : x && (
        <>
          <h3 className="sf-story-t">{x.title}</h3>
          {x.oee != null && (
            <div className="sf-story-n">
              <span><b style={{ color: oeeColor(x.oee) }}>{pct(x.oee, 0)}</b><small>this shift</small></span>
              {x.normal != null && <span><b>{pct(x.normal, 0)}</b><small>usual</small></span>}
            </div>
          )}
          <p className="sf-story-p">{x.text}</p>
          {(x.causes ?? []).length > 0 && (
            <ul className="sf-causes">
              {x.causes.map((c: any) => (
                <li key={c.label + (c.machine ?? "")}>
                  <span>{c.label}{c.machine ? <small> · {c.machine}</small> : null}</span>
                  <span className="sf-causes-t"><i style={{ width: `${(c.minutes / mx) * 100}%` }} /></span>
                  <b>{num(c.minutes)} min</b>
                </li>
              ))}
            </ul>
          )}
          <div className="sf-story-f">
            {x.machine_no && <button className="btn btn-sm" onClick={() => onOpen(x.machine_no)}>Press details</button>}
            <button className="btn btn-sm" onClick={() => go("losses", x.machine_no ? { machine: x.machine_no } : {})}><Icon name="spark" size={13} /> Why-Engine</button>
          </div>
        </>
      )}
      {others.length > 0 && (
        <div className="sf-others">
          <span className="sf-story-k">Other unusual shifts</span>
          {others.map((a) => (
            <button key={a.machine_no + a.date + a.shift} onClick={() => onPick({ machine: a.machine_no, date: a.date, shift: a.shift, why: "KERNEL AI noticed" })}>
              <span className="sf-pin sm">!</span><b>{a.short}</b><span>{a.label}</span><em>{pct(a.oee, 0)} vs {pct(a.normal, 0)}</em>
            </button>
          ))}
        </div>
      )}
    </aside>
  );
}

/* ---------------------------------------------------------------- 4 · the loss nobody logs */
function SpeedStory({ x, i, onOpen }: { x: any; i: number; onOpen: () => void }) {
  const W = 260, H = 70, xs: number[] = x.series;
  const lo = Math.min(...xs, x.best_rate) * 0.94, hi = Math.max(...xs, x.best_rate) * 1.03;
  const px = (k: number) => (xs.length > 1 ? (k * W) / (xs.length - 1) : W / 2);
  const py = (v: number) => H - 4 - ((v - lo) / (hi - lo || 1)) * (H - 8);
  return (
    <button className="sf-sp" style={d(i)} onClick={onOpen}>
      <span className="sf-sp-h"><b>{x.short}</b><small>{x.part_desc ?? x.part_no}</small></span>
      <span className="sf-sp-g"><b>{Math.round(x.gap * 100)}%</b> slower than its own best</span>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="sf-sp-c" aria-hidden="true">
        <line x1="0" x2={W} y1={py(x.best_rate)} y2={py(x.best_rate)} className="best" vectorEffect="non-scaling-stroke" />
        <polyline points={xs.map((v, k) => `${px(k).toFixed(1)},${py(v).toFixed(1)}`).join(" ")} className="line" vectorEffect="non-scaling-stroke" />
        {xs.map((v, k) => <circle key={k} cx={px(k)} cy={py(v)} r={2.6} className={v >= x.best_rate * 0.98 ? "hit" : "dot"} />)}
      </svg>
      <span className="sf-sp-n">It hit its best rate in <b>{x.best_shifts} of {x.shifts}</b> shifts</span>
      <span className="sf-sp-f"><b>{num(x.pcs_month)} pcs</b> · <b>{inr(x.inr_month)}</b> a month</span>
    </button>
  );
}

/* ---------------------------------------------------------------- 5 · own best */
function OwnBest({ presses, target, go, onOpen }: { presses: any[]; target: number; go: PageProps["go"]; onOpen: (no: string) => void }) {
  const [all, setAll] = useState(false);
  const rows = all ? presses : presses.slice(0, 6);
  return (
    <>
      <ul className="sf-ob">
        <li className="sf-ob-head"><span>Press</span><span>Today <i className="now" /> · own best <i className="best" /> · target <i className="tgt" /></span><span>Possible</span><span>At stake</span><span>First lever</span></li>
        {rows.map((p, i) => (
          <li key={p.machine_no} style={d(i)}>
            <button className="sf-ob-n" onClick={() => onOpen(p.machine_no)}><b>{p.short}</b><small>{p.cost_center}</small></button>
            <span className="sf-ob-t">
              <i className="now" style={{ width: `${p.oee * 100}%`, background: oeeColor(p.oee) }} />
              <i className="gap" style={{ left: `${p.oee * 100}%`, width: `${Math.max(0, p.own_best - p.oee) * 100}%` }} />
              <em className="tgt" style={{ left: `${target * 100}%` }} />
              <span className="lbl" style={{ left: `${p.oee * 100}%` }}>{pct(p.oee, 0)}</span>
              <span className="lbl best" style={{ left: `${p.own_best * 100}%` }}>{pct(p.own_best, 0)}</span>
            </span>
            <b className="sf-ob-p">+{Math.round((p.own_best - p.oee) * 100)} pts</b>
            <b className="sf-ob-v">{inr(p.stake_inr)}</b>
            <button className="sf-lever" onClick={() => go(p.lever_page, { machine: p.machine_no })} title={p.lever_action}>
              <b>{p.lever_label} <em>+{num(p.lever_gain_pts, 0)} pts</em></b><small>{p.lever_action}</small>
            </button>
          </li>
        ))}
      </ul>
      {presses.length > 6 && <button className="kt-more sf-more" onClick={() => setAll((v) => !v)}>{all ? "Show the top 6" : `Show all ${presses.length} presses`}</button>}
    </>
  );
}

/* ---------------------------------------------------------------- heat treatment (batch, availability only) */
function Furnaces({ rows }: { rows: any[] }) {
  const avg = rows.reduce((a, r) => a + (r.availability ?? 0), 0) / Math.max(1, rows.length);
  return (
    <details className="card sf-fur">
      <summary><Icon name="bolt" size={15} /> <b>Heat treatment</b> · {rows.length} furnaces run in batches, so they are tracked by availability · average <b>{pct(avg, 1)}</b></summary>
      <div className="sf-fur-g">
        {rows.map((r) => (
          <span key={r.machine_no}><b>{r.short}</b><em style={{ color: oeeColor(r.availability, 0.95) }}>{pct(r.availability, 1)}</em><small>{num(r.down_h, 1)} h down</small></span>
        ))}
      </div>
    </details>
  );
}