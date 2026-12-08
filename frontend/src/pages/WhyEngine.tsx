import { useEffect, useMemo, useState, type CSSProperties } from "react";
import type { PageProps } from "../App";
import { post, qs, session, useApi } from "../lib/api";
import { dshort, inr, num, oeeColor, pct } from "../lib/format";
import { AiChip, Card, Loading, Table } from "../components/ui";
import { Lines } from "../components/charts";
import { AgentAction, ChapterIntro } from "../components/story-ui";
import { HowCalc, MethodTag, Month, Step } from "../components/method";
import { Icon } from "../components/Icon";
import Losses from "./Losses";

/* Loss Analysis, told as a business story:
     1 What the loss sheet explains   bridge from Shop Floor's "value to win back" to what the crews logged
     2 The fix list                    each cause ranked by what is RECOVERABLE (machines brought to their type's typical
                                       level), the twin to learn from, "What would fix this?" (AI) and the agent that acts
     3 Where it sits                   machine × cause, ₹ a month
     4 Why did a day go wrong?         Why-Engine on the plant's worst day, in plain words, unexplained part shown honestly
     5 One loss sets off the next      loss chains and their true cost
     6 Planned stops                   same code written two ways merged into one line
     Details: every code, every entry. */

const d = (i: number) => ({ ["--d" as any]: `${i * 60}ms` }) as CSSProperties;
const tidy = (x: string) => (x && x === x.toUpperCase() ? x[0] + x.slice(1).toLowerCase() : x);
const plural = (t: string) => (t.toLowerCase().endsWith("s") ? `${t.toLowerCase()}es` : `${t.toLowerCase()}s`);
const KIND: Record<string, string> = {
  setup: "Changeover", material: "Material", tool: "Tooling", breakdown: "Breakdown", people: "People",
  speed: "Speed", quality: "Quality", other: "Other",
};

export default function WhyEngine(props: PageProps) {
  const { go, params } = props;
  const { data: s, error, reload } = useApi<any>("/api/losses/story");
  const [details, setDetails] = useState(params.tab === "evidence");
  if (error && !s) return <Card><p>Loss Analysis could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  if (!s) return <><ChapterIntro kicker="Chapter 2 · Diagnose" /><Loading rows={4} h={200} /></>;
  return (
    <>
      <ChapterIntro kicker="Chapter 2 · Diagnose — what to fix first, and who on our own floor already does it better" />

      <Bridge s={s} go={go} />

      <Card title={<Step n={2} tags={["analytics", "ai", "agent"]}>The fix list — biggest prize first</Step>}
        sub="Recoverable = what each machine wins back by matching the typical machine of its own type. Not a dream target: someone on this floor already does it."
        right={<HowCalc card="recoverable" go={go} />}>
        <FixList rows={s.fixes} />
      </Card>

      <Card title={<Step n={3} tags={["analytics"]}>Where it sits</Step>} sub="Each machine against the eight biggest causes, ₹ a month. Darker = more value to win back.">
        <Matrix m={s.matrix} go={go} />
      </Card>

      <Card title={<Step n={4} tags={["analytics", "ai"]}>Why did a day go wrong?</Step>}
        sub="The Why-Engine compares a day with the normal of all other days and turns every change into OEE points and ₹."
        right={<HowCalc card="why" go={go} />}>
        <Why days={s.unusual_days} machine={params.machine} date={params.date} go={go} />
      </Card>

      {s.chains.length > 0 && (
        <Card title={<Step n={5} tags={["analytics"]}>One loss sets off the next</Step>}
          sub="When the first happens in a shift, the second becomes far more likely in the next shift on the same machine. Fix the first, and part of the second goes too."
          right={<HowCalc card="chains" go={go} />}>
          <Chains rows={s.chains} />
        </Card>
      )}

      <Card title={<Step n={6}>Planned stops</Step>}
        sub={`Time the plan gives away on purpose: ${num(s.planned.hours)} h a month. Not a fault — but worth asking whether each one has to be this long.`}>
        <Planned p={s.planned} />
      </Card>

      <div className="ls-details">
        <button className="btn btn-sm" onClick={() => setDetails(!details)}>
          <Icon name={details ? "x" : "layers"} size={13} /> {details ? "Hide the details" : "Every code and every entry"}
        </button>
        <span className="muted" style={{ fontSize: 12 }}>{num(s.codes.length)} codes · {pct(s.uncoded.share)} of entries have no code ({inr(s.uncoded.value_inr)} a month)</span>
      </div>
      {details && (
        <>
          <Card title="Every code" sub="₹ and hours are a month at this pace.">
            <Table rows={s.codes} max={460} cols={[
              { k: "code", l: "Code", w: 74, r: (r: any) => <span className="mono">{r.code}</span> },
              { k: "desc", l: "Cause" },
              { k: "category", l: "Type" },
              { k: "hours", l: "Hours", num: true, r: (r: any) => num(r.hours, 1) },
              { k: "value_inr", l: "₹ a month", num: true, r: (r: any) => inr(r.value_inr) },
              { k: "recoverable_inr", l: "Recoverable", num: true, r: (r: any) => r.recoverable_inr ? <b className="good">{inr(r.recoverable_inr)}</b> : <span className="muted">—</span> },
              { k: "machines", l: "Machines", num: true },
            ]} />
          </Card>
          <Losses {...props} />
        </>
      )}
    </>
  );
}

/* ---------------------------------------------------------------- 1 · bridge */
function Bridge({ s, go }: { s: any; go: PageProps["go"] }) {
  const b = s.bridge;
  const top = Math.max(b.gap_inr, b.logged_inr) || 1;
  const w = (v: number) => `${Math.max(2, (v / top) * 100)}%`;
  return (
    <Card className="sf-hero" title={<Step n={1} tags={["analytics"]}>What the loss sheet explains</Step>}>
      <div className="ls-bridge">
        <div>
          <p className="ls-head">{s.headline}</p>
          <div className="ls-cats">
            {s.categories.map((c: any) => (
              <span key={c.category} className={`ls-cat k-${c.category}`}><i />{c.category} <b>{inr(c.value_inr)}</b><small>{c.hours > 0 ? `${num(c.hours)} h` : `${num(c.pcs)} pcs`}</small></span>
            ))}
          </div>
        </div>
        <ol className="ls-bars">
          <li style={d(0)}>
            <span>Shop Floor: value to win back</span>
            <div className="ls-bar"><i className="k-gap" style={{ width: w(b.gap_inr) }} /></div>
            <b>{inr(b.gap_inr)}</b>
            <button className="howcalc" onClick={() => go("oee")}>Shop Floor <Icon name="arrow" size={11} /></button>
          </li>
          <li style={d(1)}>
            <span>Written in the loss sheet</span>
            <div className="ls-bar"><i className="k-logged" style={{ width: w(b.logged_inr) }} /></div>
            <b>{inr(b.logged_inr)}</b>
            <small>{pct(b.share, 0)} explained</small>
          </li>
          <li style={d(2)}>
            <span>Within reach (typical level)</span>
            <div className="ls-bar"><i className="k-rec" style={{ width: w(s.recoverable_inr) }} /></div>
            <b className="good">{inr(s.recoverable_inr)}</b>
            <small>a month</small>
          </li>
        </ol>
      </div>
      <p className="sf-hero-how">
        The other {inr(b.unlogged_inr)} a month is mostly running slow and scrap pieces, which crews don't log as a cause — Shop Floor shows it.
        ₹ a month = the {s.days}-day window × 30 ÷ {s.days}.
      </p>
    </Card>
  );
}

/* ---------------------------------------------------------------- 2 · fix list */
function FixList({ rows }: { rows: any[] }) {
  const [open, setOpen] = useState<string | null>(rows[0]?.code ?? null);
  const max = Math.max(...rows.map((r) => r.recoverable_inr), 1);
  return (
    <ol className="ls-fix">
      {rows.map((r, i) => (
        <li key={r.code} className={open === r.code ? "on" : ""} style={d(i)}>
          <button className="ls-fix-h" onClick={() => setOpen(open === r.code ? null : r.code)}>
            <span className="ls-rank">{i + 1}</span>
            <span className="ls-fix-n">
              <b>{r.desc}</b>
              <small><span className={`ls-kind k-${r.kind}`}>{KIND[r.kind] ?? r.kind}</span> {num(r.hours, 0)} h a month · {r.machines} machines · {r.shifts} shifts hit</small>
            </span>
            <span className="ls-fix-bar"><i style={{ width: `${(r.recoverable_inr / max) * 100}%` }} /><em style={{ width: `${Math.min(100, (r.value_inr / max) * 100)}%` }} /></span>
            <span className="ls-fix-v"><Month v={r.recoverable_inr} /><small>of {inr(r.value_inr)}</small></span>
            <Icon name={open === r.code ? "x" : "arrow"} size={13} />
          </button>
          {open === r.code && <FixBody r={r} />}
        </li>
      ))}
    </ol>
  );
}

function FixBody({ r }: { r: any }) {
  const [idea, setIdea] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const t = r.twin;
  const role = session.user?.role ?? "";
  const ask = async () => {
    setBusy(true);
    try { setIdea(await post("/api/losses/fix-idea", { code: r.code, machine: t?.machine_no })); } catch (e: any) { setIdea({ text: e.message }); }
    setBusy(false);
  };
  const action = r.action === "pm"
    ? { action_type: "pm", key: `loss:pm:${r.code}:${t?.machine_no ?? r.top[0]?.machine_no}`, machine_no: t?.machine_no ?? r.top[0]?.machine_no,
        short: t?.short ?? r.top[0]?.short, shift: "S3", priority: 2, value_inr: Math.round((t?.gain_inr ?? r.recoverable_inr) / 2),
        action: `Root-cause check: ${r.desc}`.slice(0, 60), reason: `${r.desc}: ${inr(r.value_inr)} a month; ${inr(r.recoverable_inr)} recoverable` }
    : t ? { action_type: "transfer", key: `loss:kz:${r.code}:${t.machine_no}`, machine_no: t.machine_no, short: t.short, to_short: t.short,
        peer: t.peer, peer_short: t.peer_short, loss: r.desc, value_inr: t.gain_inr,
        action: `Copy ${t.peer_short}'s way: ${r.desc}`.slice(0, 60),
        reason: `${t.short} needs ${num(t.rate)} ${t.unit === "min" ? "min" : "pcs"} of ${r.desc.toLowerCase()} per 1,000 planned min; ${t.peer_short} needs ${num(t.peer_rate)}` }
    : null;
  const canAct = ["plant_head", "admin", "supervisor", "maintenance"].includes(role);
  return (
    <div className="ls-fix-b">
      <div className="ls-where">
        <div className="ls-k">Where it sits</div>
        {r.top.map((m: any) => (
          <div key={m.machine_no} className="ls-where-r"><span>{m.short}</span><b className="mono">{inr(m.value_inr)}</b></div>
        ))}
      </div>
      <div className="ls-twin">
        <div className="ls-k">Learn from</div>
        {t ? (
          <>
            <div className="ls-twin-pair">
              <span className="ls-press">{t.short}<small>{num(t.rate)} {t.unit === "min" ? "min" : "pcs"}</small></span>
              <Icon name="arrow" size={14} />
              <span className="ls-press best">{t.peer_short}<small>{num(t.peer_rate)} {t.unit === "min" ? "min" : "pcs"}</small></span>
            </div>
            <p>per 1,000 planned minutes · typical for {plural(t.type)} is {num(t.median)}. Getting {t.short} to typical: <b className="good">{inr(t.gain_inr)} a month</b>.</p>
          </>
        ) : <p className="muted">No fair comparison: fewer than three machines of this type have this cause.</p>}
        <p className="ls-what"><Icon name="target" size={13} /> {r.what}</p>
      </div>
      <div className="ls-act">
        <div className="ls-k">Act</div>
        {!idea && <button className="btn btn-sm" onClick={ask} disabled={busy}><Icon name="spark" size={13} /> {busy ? "Thinking…" : "What would fix this?"}</button>}
        {idea && <div className="ls-idea"><div className="row" style={{ gap: 6 }}><AiChip mode={idea.mode} /><MethodTag m="ai" /></div><p>{idea.text}</p></div>}
        {action && (canAct
          ? <AgentAction action={action} label={action.action_type === "pm" ? "Raise a root-cause work order" : `Start a copy-the-twin task`} icon="agents" />
          : <span className="muted" style={{ fontSize: 12 }}>A supervisor or maintenance lead can start the {action.action_type === "pm" ? "work order" : "improvement task"}.</span>)}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- 3 · matrix */
function Matrix({ m, go }: { m: any; go: PageProps["go"] }) {
  const rows = m.rows.filter((r: any) => r.cells.some((v: number) => v > 0));
  const rest = m.rows.length - rows.length;
  const max = Math.max(...rows.flatMap((r: any) => r.cells), 1);
  return (
    <div className="ls-mx-wrap">
      <table className="ls-mx">
        <thead>
          <tr><th>Machine</th>{m.cols.map((c: any) => <th key={c.code} title={c.desc}><span>{c.desc}</span></th>)}<th className="num">All causes</th></tr>
        </thead>
        <tbody>
          {rows.map((r: any) => (
            <tr key={r.machine_no}>
              <th><button className="linkish" onClick={() => go("oee", { machine: r.machine_no })}>{r.short}</button></th>
              {r.cells.map((v: number, i: number) => {
                const a = v / max;
                return (
                  <td key={i} className={a > 0.45 ? "hot" : ""} style={{ ["--a" as any]: a.toFixed(3) }} title={`${r.short} · ${m.cols[i].desc}: ${inr(v)} a month`}>
                    {v >= max * 0.04 ? inr(v).replace("₹", "") : ""}
                  </td>
                );
              })}
              <td className="num mono"><b>{inr(r.total)}</b></td>
            </tr>
          ))}
        </tbody>
      </table>
      {rest > 0 && <p className="sf-hero-how">{rest} other machines (grinding, CNC, VMC) have none of these eight causes; their own causes are in the details below.</p>}
    </div>
  );
}

/* ---------------------------------------------------------------- 4 · why */
function Why({ days, machine: m0, date: d0, go }: { days: any[]; machine?: string; date?: string; go: PageProps["go"] }) {
  const [machine, setMachine] = useState(m0 ?? "");
  const [date, setDate] = useState(d0 ?? "");
  useEffect(() => { if (m0) setMachine(m0); if (d0) setDate(d0); }, [m0, d0]);
  const { data: w, loading } = useApi<any>(`/api/diagnose/why${qs({ machine, date })}`);
  const trend = useMemo(() => (w?.trend ?? []).map((t: any) => ({ ...t, oee: t.oee * 100 })), [w]);
  if (loading && !w) return <Loading h={220} />;
  if (!w) return null;
  if (w.error) return <div className="empty">{w.error}</div>;
  const unexplained = Math.max(0, (w.gap_pts ?? 0) - (w.explained_pts ?? 0));
  const above = (w.gap_pts ?? 0) <= 0;
  return (
    <div className="ls-why">
      <div className="ls-why-pick">
        <select className="select" value={machine} onChange={(e) => { setMachine(e.target.value); setDate(""); }}>
          <option value="">Whole plant</option>
          {(w.machines ?? []).map((m: any) => <option key={m.machine_no} value={m.machine_no}>{m.short}</option>)}
        </select>
        {!machine && days.length > 0 && (
          <div className="ls-chips">
            <span className="muted">Unusual days:</span>
            {days.map((x) => (
              <button key={x.date} className={`chip ${x.kind === "low" ? "k-low" : "k-high"} ${w.target.date === x.date ? "on" : ""}`} onClick={() => setDate(x.date)}>
                {dshort(x.date)} <b>{pct(x.oee, 0)}</b>
              </button>
            ))}
          </div>
        )}
        <input type="date" className="input" value={date || w.target.date} min={w.trend?.[0]?.date} max={w.trend?.[w.trend.length - 1]?.date} onChange={(e) => setDate(e.target.value)} />
      </div>
      <div className="ls-why-grid">
        <div>
          <div className="ls-k">{w.scope} · {dshort(w.target.date)}</div>
          <div className="ls-big"><span style={{ color: oeeColor(w.target.oee) }}>{pct(w.target.oee)}</span> <span className="muted" style={{ fontSize: 17 }}>vs {pct(w.baseline.oee)} on a normal day</span></div>
          <div className="ls-narr"><div className="row" style={{ gap: 6, marginBottom: 6 }}><AiChip mode={w.mode} /></div>{w.narrative}</div>
          <Lines data={trend} x="date" series={[{ key: "oee", label: "OEE %", color: "#3080C3" }]} height={150} target={{ value: 75, label: "Target" }} xfmt={dshort} fmt={(v) => `${v.toFixed(0)}%`} />
        </div>
        <div>
          <div className="ls-k">{above ? "Better than normal — what helped" : `What made the ${num(w.gap_pts, 1)}-point gap`}</div>
          <ul className="ls-drivers">
            {(w.drivers ?? []).map((x: any) => (
              <li key={x.code + x.desc}>
                <span className="grow"><b>{tidy(x.desc)}</b><small>{num(x.target)} {x.unit} instead of the usual {num(x.baseline)} ({x.category.toLowerCase()})</small></span>
                <span className="mono crit">−{num(x.oee_pts, 1)} pts</span>
              </li>
            ))}
            {unexplained >= 0.5 && (
              <li className="ls-unexp">
                <span className="grow"><b>Not in the loss sheet</b><small>Running slower than rated speed, or stops nobody wrote down. Shop Floor's speed stories show where.</small></span>
                <span className="mono">−{num(unexplained, 1)} pts</span>
              </li>
            )}
          </ul>
          {w.counterfactual?.length > 0 && (
            <p className="ls-cf">If the top {w.counterfactual.length} had stayed normal, the day would have closed at <b className="good">{num(w.counterfactual[w.counterfactual.length - 1].oee, 1)}%</b>.</p>
          )}
          {w.evidence?.length > 0 && <div className="ls-evi">{w.evidence.map((e: string, i: number) => <span key={i}><Icon name="check" size={11} /> {e}</span>)}</div>}
          {machine && <div className="row" style={{ gap: 8, marginTop: 10 }}>
            <button className="btn btn-sm" onClick={() => go("tools")}>Is it tool wear? <Icon name="arrow" size={12} /></button>
            <button className="btn btn-sm" onClick={() => go("breakdowns", { machine })}>What fixed it last time? <Icon name="arrow" size={12} /></button>
          </div>}
        </div>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- 5 · chains */
function Chains({ rows }: { rows: any[] }) {
  const groups = useMemo(() => {
    const g = new Map<string, any>();
    rows.forEach((c) => {
      const x = g.get(c.from) ?? { from: c.from, desc: c.from_desc, total: 0, next: [] as any[] };
      x.total += c.extra_inr; x.next.push(c); g.set(c.from, x);
    });
    return [...g.values()].sort((a, b) => b.total - a.total);
  }, [rows]);
  return (
    <div className="ls-chains">
      {groups.map((g, i) => (
        <div key={g.from} className="ls-chain" style={d(i)}>
          <span className="ls-node">{tidy(g.desc)}<small>then, in the next shift…</small></span>
          <div className="ls-next">
            {g.next.map((c: any) => (
              <div key={c.to} className="ls-next-r" title={`Seen ${c.hits} times: ${pct(c.chance, 0)} of shifts after it, vs a normal ${pct(c.normal, 0)}`}>
                <b className="mono">{num(c.lift, 1)}×</b>
                <span className="grow">{tidy(c.to_desc)} <small>{pct(c.chance, 0)} vs a normal {pct(c.normal, 0)}</small></span>
                <span className="mono muted">{inr(c.extra_inr)}</span>
              </div>
            ))}
          </div>
          <span className="ls-chain-v"><small>Fixing it also wins back about</small><b className="good">{inr(g.total)}</b><small>a month on top</small></span>
        </div>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------------- 6 · planned stops */
function Planned({ p }: { p: any }) {
  const max = Math.max(...p.rows.map((r: any) => r.hours), 1);
  return (
    <>
      <ul className="ls-plan">
        {p.rows.slice(0, 10).map((r: any) => (
          <li key={r.desc}>
            <span className="grow">{r.desc}{r.spellings > 1 && <small> · written {r.spellings} ways, merged</small>}</span>
            <span className="ls-plan-bar"><i style={{ width: `${(r.hours / max) * 100}%` }} /></span>
            <b className="mono">{num(r.hours)} h</b>
            <span className="mono muted">{inr(r.value_inr)}</span>
          </li>
        ))}
      </ul>
      {p.merged > 0 && <p className="sf-hero-how">{p.merged} planned codes were written in more than one way in the sheet (e.g. "Lunch breaks" and "LUNCH BREAKS"); they are counted once here.</p>}
    </>
  );
}
