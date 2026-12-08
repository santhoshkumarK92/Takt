import { useMemo, useState, type CSSProperties } from "react";
import type { PageProps } from "../App";
import { post, useApi } from "../lib/api";
import { dshort, inr, mshort, num, pct } from "../lib/format";
import { AiChip, Badge, Card, Loading } from "../components/ui";
import { AgentAction, ChapterIntro } from "../components/story-ui";
import { HowCalc, MethodTag, Month, Step } from "../components/method";
import { Icon } from "../components/Icon";
import Breakdowns from "./Breakdowns";

/* Breakdowns, told as a business story:
     1 What breakdowns cost us        ₹ a month on the production machines; repair time and time between failures by month
     2 The same fault, again          repeat offenders with the gaps between failures
     3 Who is likely to fail next     Weibull per fault family → chance in the next 7 days × repair time × ₹/min
     4 The fix that worked last time  Fix Library (real fixes only) + how long each kind of fix holds + the copilot
     5 Act                            work order with the fix that held longest, spares reservation, records to close out
     Details: the full breakdown log. */

const d = (i: number) => ({ ["--d" as any]: `${i * 60}ms` }) as CSSProperties;
const ASKS = ["hydraulic oil leaking from the bed", "main drive fault alarm", "feeder not feeding the coil", "spindle overheating", "coolant leakage"];

export default function Maintenance(props: PageProps) {
  const { go, user } = props;
  const { data: s, error, reload } = useApi<any>("/api/breakdowns/story");
  const [log, setLog] = useState(!!props.params.machine);
  if (error && !s) return <Card><p>Breakdowns could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  if (!s) return <><ChapterIntro kicker="Chapter 2 · Diagnose" /><Loading rows={4} h={200} /></>;
  const canWo = ["plant_head", "admin", "maintenance", "supervisor"].includes(user.role);
  const canSpares = ["plant_head", "admin", "maintenance", "stores"].includes(user.role);
  return (
    <>
      <ChapterIntro kicker="Chapter 2 · Diagnose — what breakdowns cost, who fails next, and the fix that held last time" />

      <Cost s={s} go={go} />

      {s.repeats.length > 0 && (
        <Card title={<Step n={2} tags={["analytics"]}>The same fault, again and again</Step>}
          sub="Same machine, same kind of fault, three times or more. Each dot is a failure; the numbers are the days it held in between.">
          <Repeats rows={s.repeats} canWo={canWo} />
        </Card>
      )}

      <Card title={<Step n={3} tags={["ml"]}>Who is likely to fail next</Step>}
        sub="The chance of a breakdown in the next 7 days, learned from the gaps between past failures of the same kind. Sorted by ₹ at risk."
        right={<HowCalc card="reliability" go={go} />}>
        <NextUp rows={s.next} model={s.model} canWo={canWo} canSpares={canSpares} />
      </Card>

      <Card title={<Step n={4} tags={["ml", "ai"]}>The fix that worked last time</Step>}
        sub="Past breakdown notes grouped by symptom. Notes with no real fix (“in analysis”, “no problem found”) are left out."
        right={<HowCalc card="fixlib" go={go} />}>
        <div className="mt-grid">
          <Library lib={s.library} dur={s.durability} />
          <div className="col" style={{ gap: 14 }}>
            <Durability rows={s.durability} />
            <Copilot />
          </div>
        </div>
      </Card>

      {s.closeout.length > 0 && (
        <Card title={<Step n={5} tags={["rules"]}>Close the loop</Step>}
          sub="Breakdowns still open or without a confirmed fix. Every closed record makes the Fix Library and the failure forecast smarter.">
          <CloseOut rows={s.closeout} />
        </Card>
      )}

      <div className="ls-details">
        <button className="btn btn-sm" onClick={() => setLog(!log)}><Icon name={log ? "x" : "layers"} size={13} /> {log ? "Hide the log" : "The full breakdown log"}</button>
        <span className="muted" style={{ fontSize: 12 }}>{s.cost.machines} machines · {dshort(s.cost.from)} – {dshort(s.cost.to)}{s.cost.capped ? ` · ${s.cost.capped} records longer than 7 days were capped` : ""}</span>
      </div>
      {log && <Breakdowns {...props} />}
    </>
  );
}

/* ---------------------------------------------------------------- 1 · cost */
function Cost({ s, go }: { s: any; go: PageProps["go"] }) {
  const c = s.cost;
  const tmax = Math.max(...s.trend.map((t: any) => t.mttr_h), 1);
  const bmax = Math.max(...s.trend.map((t: any) => t.mtbf_h), 1);
  return (
    <Card className="sf-hero" title={<Step n={1} tags={["analytics"]}>What breakdowns cost us</Step>} right={<HowCalc card="breakdown-cost" go={go} />}>
      <div className="ls-bridge">
        <div>
          <p className="ls-head">{s.headline}</p>
          <div className="mt-facts">
            <div><b className="mono">{num(c.press_hours)} h</b><span>a month on the {c.press_machines} production machines</span></div>
            <div><b className="mono">{num(c.press_count, 0)}</b><span>breakdowns a month there ({pct(c.major_share, 0)} stop production, plant-wide)</span></div>
            <div><b className="mono">{num(c.all_hours)} h</b><span>a month across all {c.machines} machines in the log</span></div>
          </div>
          <p className="sf-hero-how">Only production machines carry a ₹ value: their minutes are valued at what they earn per running minute. A month = the {c.span_days}-day log × 30 ÷ {c.span_days}.</p>
        </div>
        <div>
          <div className="ls-k">By month · repair time and time between failures</div>
          <div className="mt-trend">
            {s.trend.map((t: any, i: number) => (
              <div key={t.month} className={`mt-mo ${t.partial ? "partial" : ""}`} style={d(i)} title={`${t.count} breakdowns, ${num(t.hours)} h${t.partial ? ` · only ${t.days} days so far` : ""}`}>
                <div className="mt-bars">
                  <i className="r" style={{ height: `${(t.mttr_h / tmax) * 100}%` }}><em>{num(t.mttr_h, 1)} h</em></i>
                  <i className="b" style={{ height: `${(t.mtbf_h / bmax) * 100}%` }}><em>{num(t.mtbf_h / 24, 0)} d</em></i>
                </div>
                <span>{mshort(t.month)}{t.partial && <small> · {t.days} d</small>}</span>
              </div>
            ))}
          </div>
          <div className="mt-leg"><span><i className="r" /> Repair time (lower is better)</span><span><i className="b" /> Days between failures (higher is better)</span></div>
        </div>
      </div>
    </Card>
  );
}

/* ---------------------------------------------------------------- 2 · repeats */
function Repeats({ rows, canWo }: { rows: any[]; canWo: boolean }) {
  return (
    <div className="mt-rep">
      {rows.map((r, i) => (
        <div key={r.machine_no + r.family} className="mt-rep-r" style={d(i)}>
          <div className="mt-rep-n"><b>{r.short}</b><small>{r.family}</small></div>
          <div className="mt-dots">
            {Array.from({ length: Math.min(r.count, 12) }).map((_, j) => <i key={j} />)}
            <span className="mono">{r.count}×</span>
            {r.gaps_days.length > 0 && <small>held {r.gaps_days.join(" · ")} days</small>}
          </div>
          <div className="mt-rep-f">{r.best_fix ? <><span className="ls-k" style={{ margin: 0 }}>Held longest</span>{r.best_fix.fix} <em>({r.best_fix.held_days} d)</em></> : <span className="muted">No fix written yet</span>}</div>
          <div className="mt-rep-v">{r.press && r.value_inr > 0 ? <Month v={r.value_inr} /> : <span className="muted" style={{ fontSize: 12 }}>{num(r.hours, 0)} h logged</span>}</div>
          <div>
            {canWo && <AgentAction label="Root-cause order" icon="wrench" action={{
              action_type: "pm", key: `bd:pm:${r.machine_no}:${r.family}`, machine_no: r.machine_no, short: r.short, shift: "S3", priority: 1,
              action: `Root cause: repeat ${r.family.toLowerCase()} (${r.count}×)`, value_inr: Math.round(r.value_inr / 2),
              reason: `${r.count} ${r.family.toLowerCase()} breakdowns; ${r.best_fix ? `fix that held longest: ${r.best_fix.fix}` : "no fix recorded"}` }} />}
          </div>
        </div>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------------- 3 · who next */
function NextUp({ rows, model, canWo, canSpares }: { rows: any[]; model: any[]; canWo: boolean; canSpares: boolean }) {
  const [open, setOpen] = useState<number | null>(0);
  return (
    <>
      <div className="mt-model">
        {model.map((m) => (
          <span key={m.family} className="chip" title={`Weibull β = ${m.beta}, from ${m.gaps} gaps between failures`}>
            {m.family}: <b>{m.pattern}</b>
          </span>
        ))}
      </div>
      <ol className="mt-next">
        {rows.map((x, i) => (
          <li key={x.machine_no + x.family} className={open === i ? "on" : ""} style={d(i)}>
            <button className="mt-next-h" onClick={() => setOpen(open === i ? null : i)}>
              <span className="ls-rank">{i + 1}</span>
              <span className="ls-fix-n"><b>{x.short}</b><small>{x.family} · last one {num(x.days_since, 0)} days ago · usual gap {num(x.typical_gap_days, 0)} d{x.overdue ? " · past its usual gap" : ""}</small></span>
              <span className="mt-p"><i style={{ width: `${x.p7 * 100}%` }} /><b className="mono">{pct(x.p7, 0)}</b></span>
              <span className="ls-fix-v"><b className="mono">{x.press ? inr(x.risk_inr) : `${num(x.mttr_h, 1)} h`}</b><small>{x.press ? "at risk, next 7 days" : "usual repair time"}</small></span>
              <Icon name={open === i ? "x" : "arrow"} size={13} />
            </button>
            {open === i && (
              <div className="mt-next-b">
                <div>
                  <div className="ls-k">The fix that held longest here</div>
                  <p>{x.best_fix ? <>{x.best_fix.fix} <span className="muted">— held {x.best_fix.held_days} days ({dshort(x.best_fix.date)})</span></> : "No fix recorded for this fault on this machine."}</p>
                  {x.spares.length > 0 && <>
                    <div className="ls-k" style={{ marginTop: 10 }}>Parts these fixes usually need</div>
                    <div className="row wrap" style={{ gap: 6 }}>{x.spares.map((p: any) => <Badge key={p.part} kind="muted">{p.part} · {p.times}×</Badge>)}</div>
                  </>}
                </div>
                <div className="col" style={{ gap: 8, alignItems: "flex-start" }}>
                  {canWo ? <AgentAction label="Plan an inspection (IW31)" icon="wrench" action={{
                    action_type: "pm", key: `bd:next:${x.machine_no}:${x.family}`, machine_no: x.machine_no, short: x.short, shift: "S3", priority: x.p7 > 0.3 ? 1 : 2,
                    action: `Inspect ${x.family.toLowerCase()} before it fails`, value_inr: x.risk_inr,
                    reason: `${pct(x.p7, 0)} chance of a ${x.family.toLowerCase()} breakdown in 7 days${x.best_fix ? `; apply: ${x.best_fix.fix}` : ""}` }} />
                    : <span className="muted" style={{ fontSize: 12 }}><Icon name="lock" size={12} /> Maintenance or a supervisor plans inspections.</span>}
                  {x.spares.length > 0 && (canSpares ? <AgentAction label="Reserve the spares (MB21)" icon="box" action={{
                    action_type: "spares", key: `bd:sp:${x.machine_no}:${x.family}`, machine_no: x.machine_no, short: x.short,
                    items: x.spares.slice(0, 3).map((p: any) => ({ part: p.part, qty: 1, unit_inr: p.unit_inr })),
                    value_inr: x.spares.slice(0, 3).reduce((a: number, p: any) => a + p.unit_inr, 0),
                    action: `Spares for ${x.family.toLowerCase()}: ${x.spares.slice(0, 3).map((p: any) => p.part).join(", ")}`,
                    reason: `Ready before the likely ${x.family.toLowerCase()} breakdown on ${x.short}` }} />
                    : <span className="muted" style={{ fontSize: 12 }}>Stores or maintenance reserves spares.</span>)}
                </div>
              </div>
            )}
          </li>
        ))}
      </ol>
    </>
  );
}

/* ---------------------------------------------------------------- 4 · library */
function Library({ lib, dur }: { lib: any; dur: any[] }) {
  const [fam, setFam] = useState("All");
  const fams = useMemo(() => ["All", ...Array.from(new Set<string>(lib.entries.map((e: any) => e.family)))], [lib]);
  const rows = lib.entries.filter((e: any) => fam === "All" || e.family === fam);
  const durMap = Object.fromEntries(dur.map((x) => [x.type, x]));
  return (
    <div>
      <div className="row wrap" style={{ gap: 6, marginBottom: 10 }}>
        {fams.slice(0, 7).map((x) => <button key={x} className={`chip ${fam === x ? "on" : ""}`} onClick={() => setFam(x)}>{x}</button>)}
        <span className="grow" /><AiChip mode={lib.mode} />
      </div>
      <div className="fix-grid">
        {rows.slice(0, 8).map((e: any) => {
          const du = durMap[e.fix_type];
          return (
            <div key={e.id} className="fix">
              <div className="row between"><Badge kind="muted">{e.family}</Badge><span className="mono muted" style={{ fontSize: 11 }}>{e.occurrences}× · {num(e.avg_hours, 1)} h avg</span></div>
              <div className="fix-s">{e.symptom}</div>
              <div className="fix-l"><span>Cause</span>{e.cause}</div>
              <div className="fix-l good-l"><span>Fix</span>{e.fix}</div>
              {du && <div className="mt-hold"><span className={`mt-ft ${du.back_30d > 0.45 ? "weak" : ""}`}>{e.fix_type}</span> fixes like this came back within 30 days {pct(du.back_30d, 0)} of the time</div>}
              <div className="muted" style={{ fontSize: 11.5 }}>{e.machines.slice(0, 3).join(", ")}{e.machines.length > 3 ? "…" : ""}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Durability({ rows }: { rows: any[] }) {
  const r = rows.filter((x) => x.back_30d !== null && x.type !== "Other");
  return (
    <div className="mt-dur">
      <div className="ls-k">How long each kind of fix holds <MethodTag m="analytics" /></div>
      {r.map((x) => (
        <div key={x.type} className="mt-dur-r">
          <span>{x.type}</span>
          <span className="mt-p"><i className={x.back_30d > 0.45 ? "bad" : ""} style={{ width: `${x.back_30d * 100}%` }} /><b className="mono">{pct(x.back_30d, 0)}</b></span>
          <small>{x.fixes} fixes · median {num(x.median_days, 0)} d to the next</small>
        </div>
      ))}
      <p className="sf-hero-how">Share of fixes where the same fault came back on the same machine within 30 days.</p>
    </div>
  );
}

function Copilot() {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState<any>(null);
  const ask = async (text: string) => {
    if (!text.trim()) return;
    setQ(text); setBusy(true);
    try { setR(await post("/api/diagnose/copilot", { question: text })); } catch (e: any) { setR({ answer: e.message, matches: [] }); }
    setBusy(false);
  };
  return (
    <div className="mt-cop">
      <div className="ls-k">Ask the copilot <MethodTag m="ai" /></div>
      <div className="row" style={{ gap: 8 }}>
        <input className="input" value={q} placeholder="Describe the symptom, e.g. “MFA-3 hydraulic leak”" onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask(q)} />
        <button className="btn btn-primary" onClick={() => ask(q)} disabled={busy} aria-label="Ask"><Icon name="send" size={14} /></button>
      </div>
      <div className="row wrap" style={{ gap: 6, marginTop: 8 }}>{ASKS.map((a) => <button key={a} className="chip" onClick={() => setQ(a)}>{a}</button>)}</div>
      {busy && <div className="skeleton" style={{ height: 80, marginTop: 10 }} />}
      {r && !busy && (
        <div className="col" style={{ gap: 6, marginTop: 10 }}>
          <div className="ls-idea"><AiChip mode={r.mode} /><p>{r.answer}</p></div>
          {r.matches?.slice(0, 3).map((x: any) => (
            <div key={x.issue_id} className="match">
              <div className="row between" style={{ fontSize: 11.5 }}><b>{x.short}</b><span className="muted">{dshort(x.date)} · {num(x.hours, 1)} h</span></div>
              <div style={{ fontSize: 12.5 }}>{x.problem}</div>
              <div className="muted" style={{ fontSize: 12 }}>→ {x.fix || "no fix written"}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- 5 · close out */
function CloseOut({ rows }: { rows: any[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, 6);
  return (
    <>
      <div className="mt-close">
        {shown.map((r) => (
          <div key={r.issue_id} className="mt-close-r">
            <span className="mono muted">{dshort(r.date)}</span>
            <b>{r.short}</b>
            <span className="grow">{r.problem}</span>
            <Badge kind={r.why === "still open" ? "watch" : "muted"}>{r.why}</Badge>
          </div>
        ))}
      </div>
      {rows.length > 6 && <button className="btn btn-sm" style={{ marginTop: 8 }} onClick={() => setAll(!all)}>{all ? "Show fewer" : `All ${rows.length}`}</button>}
    </>
  );
}
