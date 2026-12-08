import { useEffect, useMemo, useState, type CSSProperties } from "react";
import type { PageProps } from "../App";
import { post, qs, useApi } from "../lib/api";
import { dshort, inr, num, pct } from "../lib/format";
import { AiChip, Card, Loading } from "../components/ui";
import { AgentAction, ChapterIntro } from "../components/story-ui";
import { HowCalc, MethodTag, Step } from "../components/method";
import { Icon } from "../components/Icon";
import Scrap from "./Scrap";

/* Scrap & Quality, told as a business story:
     1 Consistency is the prize     quality is high; the same press + part sets up anywhere from good to poor
     2 Where the setups differ      press + part groups: best, normal, worst and what matching the best third is worth
     3 What makes a good setup      settings that drift from the best recipe, lubrication and first-off check
     4 Before the next setup        one recipe tool per press + part, with an ML pre-flight check, and the agents
     Details: the scrap log. */

const d = (i: number) => ({ ["--d" as any]: `${i * 60}ms` }) as CSSProperties;

export default function Quality(props: PageProps) {
  const { go } = props;
  const { data: s, error, reload } = useApi<any>("/api/quality/story");
  const [pick, setPick] = useState<string | null>(null);
  const [log, setLog] = useState(false);
  if (error && !s) return <Card><p>Scrap &amp; Quality could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  if (!s) return <><ChapterIntro kicker="Chapter 2 · Diagnose" /><Loading rows={4} h={200} /></>;
  const key = pick ?? s.groups[0]?.key;
  const k = s.kpis;
  return (
    <>
      <ChapterIntro kicker="Chapter 2 · Diagnose — right first time, every setup" />

      <Card className="sf-hero" title={<Step n={1} tags={["analytics"]}>Consistency is the prize</Step>} right={<HowCalc card="setup-win" go={go} />}>
        <div className="ls-bridge">
          <p className="ls-head">{s.headline}</p>
          <div className="mt-facts q-facts">
            <div><b className="mono good">{pct(k.good_rate, 1)}</b><span>pieces good first time ({num(k.ppm)} ppm scrap)</span></div>
            <div><b className="mono">{num(k.win_pcs)}</b><span>pieces a month to win back by setting up like the best third ({inr(k.win_inr)})</span></div>
            <div><b className="mono">{pct(k.setting_share, 0)}</b><span>of all scrap is made while setting up — not while running</span></div>
            <div><b className="mono">{num(k.co2_kg / 1000, 1)} t</b><span>CO₂ a month in scrapped steel ({num(k.steel_kg / 1000, 1)} t steel)</span></div>
          </div>
        </div>
      </Card>

      <Card title={<Step n={2} tags={["analytics"]}>Where the setups differ</Step>}
        sub={`${k.groups} press + part combinations with three or more setups. Each dot is one setup; the green line is the average of its three best.`}>
        <Groups rows={s.groups} sel={key} onPick={setPick} />
      </Card>

      <Card title={<Step n={3} tags={["analytics"]}>What makes a good setup</Step>}
        sub="Setting scrap compared with how far each setting drifted from that press + part's own best recipe."
        right={<HowCalc card="setup-drivers" go={go} />}>
        <Drivers s={s} />
      </Card>

      {key && (
        <Card title={<Step n={4} tags={["ml", "ai", "agent"]}>Before the next setup</Step>}
          sub="Pick the press and part. KERNEL AI shows the best recipe, flags only what left the best range, and predicts the setting scrap of the plan before anyone starts."
          right={<HowCalc card="preflight" go={go} />}>
          <Recipe groups={s.groups} k={key} onPick={setPick} model={s.model} role={props.user.role} />
        </Card>
      )}

      <div className="ls-details">
        <button className="btn btn-sm" onClick={() => setLog(!log)}><Icon name={log ? "x" : "layers"} size={13} /> {log ? "Hide the scrap log" : "The scrap log, by machine and day"}</button>
        <span className="muted" style={{ fontSize: 12 }}>{num(k.setups)} setups recorded · {num(k.grouped)} in groups with 3 or more · {inr(k.scrap_inr)} of scrap a month</span>
      </div>
      {log && <Scrap {...props} />}
    </>
  );
}

/* ---------------------------------------------------------------- 2 · groups */
function Groups({ rows, sel, onPick }: { rows: any[]; sel: string; onPick: (k: string) => void }) {
  const max = Math.max(...rows.map((r) => r.worst), 1);
  const x = (v: number) => `${(Math.log1p(v) / Math.log1p(max)) * 100}%`;
  return (
    <div className="q-groups">
      <div className="q-axis"><span /><span>setting scrap per setup (pieces, log scale) →</span><span>to win back</span></div>
      {rows.slice(0, 10).map((r, i) => (
        <button key={r.key} className={`q-grp ${sel === r.key ? "on" : ""}`} style={d(i)} onClick={() => onPick(r.key)}>
          <span className="q-grp-n"><b>{r.short}</b><small>part {r.part_no} · {r.setups} setups</small></span>
          <span className="q-strip">
            <i className="q-best" style={{ left: x(r.best3) }} title={`Best three average: ${r.best3} pcs`} />
            <i className="q-med" style={{ left: x(r.median) }} title={`Normal: ${r.median} pcs`} />
            {r.dots.map((v: number, j: number) => <em key={j} style={{ left: x(v) }} className={v <= r.best3 ? "g" : v > r.median * 2 ? "b" : ""} title={`${v} pcs`} />)}
          </span>
          <span className="q-grp-v"><b className="mono">{num(r.pcs_month)}</b><small>pcs a month · {inr(r.value_inr)}</small></span>
        </button>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------------- 3 · drivers */
function Drivers({ s }: { s: any }) {
  const top = s.drivers.filter((x: any) => x.times);
  return (
    <div className="q-drv">
      <div>
        <div className="ls-k">When a setting drifts more than 5 % from the best recipe</div>
        {top.map((x: any, i: number) => (
          <div key={x.param} className="q-drv-r" style={d(i)}>
            <span>{x.label}</span>
            <span className="q-times"><i style={{ width: `${Math.min(100, (x.times / 3.5) * 100)}%` }} /><b className="mono">{num(x.times, 1)}×</b></span>
            <small>the scrap of a setup that stayed on recipe · drifted in {pct(x.off_share, 0)} of setups</small>
          </div>
        ))}
      </div>
      <div className="col" style={{ gap: 14 }}>
        {s.categories.map((c: any) => {
          const best = c.rows[0];
          return (
            <div key={c.param}>
              <div className="ls-k">{c.label}</div>
              <div className="q-cat">
                {c.rows.map((r: any) => (
                  <span key={r.value} className={r.value === best.value ? "on" : ""}>
                    <b>{r.value}</b><small>{num(r.rel, 2)}× normal · {r.setups} setups</small>
                  </span>
                ))}
              </div>
            </div>
          );
        })}
        {s.names_visible ? (
          s.setters.length > 0 && <div>
            <div className="ls-k">Setters · coaching view <span className="muted" style={{ textTransform: "none", letterSpacing: 0 }}>(Quality and supervisors only)</span></div>
            <div className="q-setters">
              {s.setters.map((x: any) => (
                <span key={x.name} className={x.rel <= 0.8 ? "good" : x.rel >= 1.2 ? "watch" : ""}>{x.name} <b className="mono">{num(x.rel, 2)}×</b></span>
              ))}
            </div>
            <p className="sf-hero-how">Median setting scrap against each press + part's normal. Pair the setters on the left with those on the right.</p>
          </div>
        ) : <p className="sf-hero-how">Setter-level comparison is shown to Quality and supervisors for coaching.</p>}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- 4 · recipe + pre-flight */
function Recipe({ groups, k, onPick, model, role }: { groups: any[]; k: string; onPick: (k: string) => void; model: any; role: string }) {
  const [machine, part] = k.split("|");
  const { data: r } = useApi<any>(`/api/quality/recipe2${qs({ machine, part })}`);
  const [plan, setPlan] = useState<Record<string, any>>({});
  const [pf, setPf] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (r?.ok) { setPlan(Object.fromEntries(r.params.map((p: any) => [p.param, p.last]))); setPf(null); } }, [r]);
  const opts = useMemo(() => groups.map((g) => ({ v: g.key, l: `${g.short} · ${g.part_no}` })), [groups]);
  const check = async () => {
    setBusy(true);
    try { setPf(await post("/api/quality/preflight", { machine, part, params: plan })); } catch (e: any) { setPf({ ok: false, message: e.message }); }
    setBusy(false);
  };
  const canGate = ["plant_head", "admin", "quality", "supervisor"].includes(role);
  const canRecipe = ["plant_head", "admin", "quality"].includes(role);
  return (
    <div className="q-rec">
      <div className="q-rec-l">
        <select className="select" value={k} onChange={(e) => onPick(e.target.value)}>
          {opts.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}
        </select>
        {!r && <div className="skeleton" style={{ height: 260, marginTop: 10 }} />}
        {r && !r.ok && <div className="empty">{r.message}</div>}
        {r?.ok && (
          <>
            <div className="q-rec-sum">
              <span><b className="mono good">{r.best3}</b><small>pcs · best three</small></span>
              <span><b className="mono">{r.median}</b><small>pcs · normal</small></span>
              <span><b className={`mono ${r.last_scrap > r.median ? "crit" : ""}`}>{r.last_scrap}</b><small>pcs · last setup {dshort(r.last_date)}</small></span>
            </div>
            <table className="q-tbl">
              <thead><tr><th>Setting</th><th>Best recipe</th><th>Best range</th><th>Last setup</th><th>Plan for the next setup</th></tr></thead>
              <tbody>
                {r.params.map((p: any) => (
                  <tr key={p.param} className={p.off ? "off" : ""}>
                    <td>{p.label}</td>
                    <td className="mono"><b>{String(p.best)}</b> {p.unit}</td>
                    <td className="mono muted">{p.lo !== null ? `${p.lo} – ${p.hi}` : "—"}</td>
                    <td className="mono">{String(p.last)} {p.off && <span className="q-flag">outside</span>}</td>
                    <td>
                      {p.lo !== null
                        ? <input className="input q-in" type="number" step="any" value={plan[p.param] ?? ""} onChange={(e) => setPlan({ ...plan, [p.param]: Number(e.target.value) })} />
                        : <select className="select q-in" value={plan[p.param] ?? ""} onChange={(e) => setPlan({ ...plan, [p.param]: e.target.value })}>
                            {[...new Set([p.best, p.last, ...(p.param === "strip_lubrication" ? ["Spray 2", "Spray 3", "Roller"] : ["CMM", "Height gauge", "Vision + gauge"])])].map((v) => <option key={String(v)}>{String(v)}</option>)}
                          </select>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="row wrap" style={{ gap: 8, marginTop: 10 }}>
              <button className="btn btn-primary btn-sm" onClick={check} disabled={busy}><Icon name="spark" size={13} /> {busy ? "Checking…" : "Pre-flight check this plan"}</button>
              <button className="btn btn-sm" onClick={() => setPlan(Object.fromEntries(r.params.map((p: any) => [p.param, p.best])))}>Use the best recipe</button>
              <span className="muted" style={{ fontSize: 11.5 }}>Typical miss ±{num(model.mae, 0)} pcs vs ±{num(model.mae_base, 0)} guessing the normal ({model.n} setups, cross-validated)</span>
            </div>
          </>
        )}
      </div>
      <div className="q-rec-r">
        {pf?.ok ? (
          <div className={`q-pf v-${pf.verdict}`}>
            <div className="ls-k">Pre-flight <MethodTag m="ml" /></div>
            <div className="q-pf-big"><b className="mono">{num(pf.predicted)}</b><span>pcs expected setting scrap<br /><small>normal {pf.normal} · best {pf.best}</small></span></div>
            <div className="q-pf-v">{pf.verdict === "go" ? "Good to go" : pf.verdict === "check" ? "Check before starting" : "Change the plan first"}</div>
            <div className="ls-idea"><AiChip mode={pf.mode} /><p>{pf.text}</p></div>
            {pf.fixes.length > 0 && (
              <ul className="q-fixes">
                {pf.fixes.slice(0, 4).map((f: any) => <li key={f.param}><span>{f.label}: {String(f.now)} → <b>{String(f.to)}</b></span><b className="good mono">−{f.saves_pcs}</b></li>)}
              </ul>
            )}
          </div>
        ) : pf && !pf.ok ? <div className="empty">{pf.message}</div> : (
          <div className="q-pf idle"><Icon name="target" size={22} /><p>Change the plan on the left, then run the pre-flight check. KERNEL AI predicts the setting scrap from {model.n} past setups.</p></div>
        )}
        {r?.ok && (
          <div className="col" style={{ gap: 8, marginTop: 12 }}>
            <div className="ls-k">Act <MethodTag m="agent" /></div>
            {canGate ? <AgentAction label="Put a first-off gate on the next setup" icon="shield" action={{
              action_type: "first_off", key: `q:fo:${machine}:${part}`, machine_no: machine, short: r.short, part_no: part,
              action: `First-off gate · ${r.short} · ${part}`, target: r.best3,
              reason: `Last setup ${r.last_scrap} pcs vs best ${r.best3}; off recipe: ${r.off.join(", ") || "none"}`,
              value_inr: Math.max(0, (r.last_scrap - r.best3) * 10) }} /> : <span className="muted" style={{ fontSize: 12 }}>Quality or a supervisor sets first-off gates.</span>}
            {canRecipe ? <AgentAction label="Revise the setup recipe (SOP)" icon="edit" action={{
              action_type: "recipe", key: `q:rc:${machine}:${part}`, machine_no: machine, short: r.short, part_no: part,
              values: Object.fromEntries(r.params.map((p: any) => [p.param, p.best])), evidence: `Median of the 3 best of ${r.setups.length} setups (${r.best3} pcs)`,
              action: `Recipe revision · ${r.short} · ${part}`, reason: `Best three setups average ${r.best3} pcs vs a normal ${r.median}`, value_inr: 0 }} /> : null}
          </div>
        )}
        {r?.ok && (
          <div className="q-hist">
            <div className="ls-k">Every setup of this press + part</div>
            <div className="q-hist-r">
              {r.setups.map((x: any, i: number) => (
                <span key={i} className={x.best ? "best" : x.scrap > r.median * 2 ? "bad" : ""} title={`${dshort(x.date)} ${x.shift}${x.setter ? " · " + x.setter : ""}: ${x.scrap} pcs`}>
                  <i style={{ height: `${Math.min(100, (Math.log1p(x.scrap) / Math.log1p(Math.max(...r.setups.map((y: any) => y.scrap)))) * 100)}%` }} />
                </span>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

