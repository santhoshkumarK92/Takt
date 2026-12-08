import { useState, type CSSProperties } from "react";
import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { inr, num } from "../lib/format";
import { Card, Loading } from "../components/ui";
import { ChapterIntro, CountUp } from "../components/story-ui";
import { HowCalc, MethodTag, Step } from "../components/method";
import { Icon } from "../components/Icon";

/* Impact Ledger — one funnel, a month at a time, nothing counted twice:
     1 What is within reach      Shop Floor's nested ladder (target ⊂ own best ⊂ full potential)
     2 What we've committed      approved / automatic actions and the ₹ each expects, by department
     3 What is proven            before vs after on each action's own metric, 30 days later
                                 (+ clearly labelled DEMO verdicts, hideable, until live actions have run 30 days)
     4 Working capital           one-off money in stock, kept apart from the monthly figures
   POC: no payback figure. */

const d = (i: number) => ({ ["--d" as any]: `${i * 80}ms` }) as CSSProperties;
const TYPE_ICON: Record<string, string> = { regrind: "tool", pm: "wrench", pr: "box", first_off: "shield", sunday: "calendar", move: "arrow",
  transfer: "copy", spares: "box", recipe: "edit", report: "layers" };

export default function Impact({ go, user }: PageProps) {
  const { data: s, error, reload } = useApi<any>("/api/impact");
  const [demo, setDemo] = useState(true);
  const [docs, setDocs] = useState(false);
  if (error && !s) return <Card><p>The Impact Ledger could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  if (!s) return <><ChapterIntro kicker="Chapter 5 · Prove" /><Loading rows={3} h={200} /></>;
  const full = s.ladder[s.ladder.length - 1].value_inr || 1;
  const acts = s.actions.filter((a: any) => a.type !== "report");
  const documents = s.actions.filter((a: any) => a.type === "report");
  return (
    <>
      <ChapterIntro kicker="Chapter 5 · Prove — what's within reach, what we've committed, what is proven" />

      <Card className="sf-hero" title={<Step n={1} tags={["analytics"]}>What is within reach</Step>} right={<HowCalc card="oee" go={go} />}>
        <p className="ls-head">{s.headline}</p>
        <div className="im-ladder">
          {s.ladder.map((l: any, i: number) => (
            <div key={l.key} className={`im-step k-${l.key}`} style={d(i)}>
              <div className="im-bar"><i style={{ width: `${(l.value_inr / full) * 100}%` }} /></div>
              <div className="im-lab"><b>{l.label}</b><small>{l.note}</small></div>
              <b className="mono im-v"><CountUp value={l.value_inr} fmt={inr} /><small> /month</small></b>
            </div>
          ))}
        </div>
        <p className="sf-hero-how">The three steps are nested — each includes the one above — so they are never added together. The fix list on Loss Analysis ({inr(s.fixlist_inr)} a month) is the first, most concrete slice.</p>
      </Card>

      <Card title={<Step n={2} tags={["agent"]}>What we've committed</Step>}
        sub={`Actions approved by a person or run automatically within their limits — ${s.scope}.`}>
        {acts.length === 0 ? (
          <div className="im-empty">
            <Icon name="agents" size={20} />
            <div><b>Nothing committed yet.</b><p>Every approved action lands here with the ₹ it expects and the metric it will be judged on. Start from a fix on Loss Analysis, a likely failure on Breakdowns, or ask KERNEL AI.</p></div>
            <div className="row wrap" style={{ gap: 8 }}>
              <button className="btn btn-sm" onClick={() => go("losses")}>Loss Analysis <Icon name="arrow" size={11} /></button>
              <button className="btn btn-sm" onClick={() => go("ask")}>Ask KERNEL AI <Icon name="arrow" size={11} /></button>
            </div>
          </div>
        ) : (
          <>
            <div className="im-commit">
              <div><small>Expected, a month</small><b className="mono">{inr(s.committed_inr)}</b><span>{s.committed_n} actions with a ₹ value</span></div>
              <div className="im-owners">{s.by_owner.map((o: any) => <span key={o.owner}>{o.owner} <b className="mono">{inr(o.value_inr)}</b></span>)}</div>
            </div>
            <div className="im-list">
              {acts.map((a: any, i: number) => (
                <div key={a.doc_no ?? i} className="im-row">
                  <span className="im-ic"><Icon name={TYPE_ICON[a.type] ?? "agents"} size={14} /></span>
                  <div className="grow" style={{ minWidth: 0 }}>
                    <b className="ellipsis">{a.title}</b>
                    <small>{a.doc_no} · {a.label} · {a.mode === "auto" ? "ran automatically" : `approved by ${a.by ?? a.owner}`} · {a.at}</small>
                  </div>
                  <div className="im-metric">{a.metric ? <><small>Judged on</small>{a.metric}{a.before !== null ? <em> · before {num(a.before, 1)} {a.unit}</em> : null}</> : <small>—</small>}</div>
                  <span className="im-v2 mono">{a.expected_inr ? inr(a.expected_inr) : "—"}</span>
                  <span className="im-st">Measuring · verdict 30 days after</span>
                </div>
              ))}
            </div>
          </>
        )}
        {documents.length > 0 && (
          <div className="ls-details" style={{ margin: "12px 0 0" }}>
            <button className="btn btn-sm" onClick={() => setDocs(!docs)}><Icon name="layers" size={12} /> {docs ? "Hide" : "Show"} {documents.length} document{documents.length > 1 ? "s" : ""} KERNEL AI wrote</button>
            <span className="muted" style={{ fontSize: 12 }}>Reports and exports are logged as actions too; they carry no ₹ of their own.</span>
          </div>
        )}
        {docs && <div className="im-list" style={{ marginTop: 8 }}>{documents.map((a: any) => (
          <div key={a.doc_no} className="im-row"><span className="im-ic"><Icon name="layers" size={14} /></span><div className="grow"><b>{a.title}</b><small>{a.doc_no} · {a.by ?? a.owner} · {a.at}</small></div></div>
        ))}</div>}
      </Card>

      <Card title={<Step n={3} tags={["analytics"]}>What is proven</Step>}
        sub="30 days after an action, KERNEL AI compares its own metric with the level before it. Only a measured change counts."
        right={<label className="im-toggle"><input type="checkbox" checked={demo} onChange={(e) => setDemo(e.target.checked)} /> Show demo examples</label>}>
        <div className="im-proven">
          <div className="im-pv"><small>Proven from live actions</small><b className="mono">{inr(s.proven_live_inr)}</b>
            <span>{acts.length ? `${acts.length} actions are being measured.` : "Nothing to measure yet."} The data window ends before any of them could show a result.</span></div>
          {demo && <div className="im-pv demo"><small>Demo examples <span className="demo-tag">Demo</span></small><b className="mono">{inr(s.proven_demo_inr)}</b>
            <span>What the ledger shows once actions have run for 30 days. Illustrative — not plant results.</span></div>}
        </div>
        {demo && (
          <div className="im-demo">
            {s.demo.map((x: any, i: number) => (
              <div key={i} className={`im-card v-${x.verdict.replace(/\s/g, "").toLowerCase()}`} style={d(i)}>
                <div className="row between" style={{ gap: 8 }}><span className="demo-tag">Demo</span><span className="im-verdict">{x.verdict}</span></div>
                <b>{x.title}</b>
                <div className="im-ba">
                  <span><small>Before</small>{num(x.before, 1)}</span><Icon name="arrow" size={14} /><span><small>After</small>{num(x.after, 1)}</span>
                  <em>{x.unit}</em>
                </div>
                <small className="muted">{x.metric}</small>
                {x.verified_inr > 0 && <div className="im-ver">Verified <b className="mono">{inr(x.verified_inr)}</b> a month</div>}
                {x.lesson && <p className="im-lesson">{x.lesson}</p>}
              </div>
            ))}
          </div>
        )}
        <p className="sf-hero-how">An honest ledger shows what didn't work too: “No change” means the next action is a different one, not a bigger version of the same.</p>
      </Card>

      {s.working_capital && (user.role === "plant_head" || user.role === "admin" || user.role === "stores" || user.role === "planning") && (
        <Card title={<Step n={4} tags={["analytics"]}>Working capital — one-off, not monthly</Step>} right={<HowCalc card="cash" go={go} />}>
          <div className="cl-money">
            <div><div className="ls-k">Stock beyond need</div><b className="mono">{inr(s.working_capital.cash_locked_inr)}</b><p>Cash that can be released by using stock before buying more.</p></div>
            {s.working_capital.top && <div className="cl-top"><div className="ls-k">Mostly one material</div><b>{s.working_capital.top}</b><p><b className="mono">{inr(s.working_capital.top_inr)}</b> of it.</p></div>}
            {s.working_capital.phantom_inr ? <div><div className="ls-k">Steel not to buy</div><b className="mono">{inr(s.working_capital.phantom_inr)}</b><p>Schedule volume customers' track record says won't be called off.</p></div> : null}
          </div>
        </Card>
      )}
      <p className="sf-hero-how" style={{ textAlign: "center", margin: "4px 0 18px" }}><MethodTag m="rules" /> This is a proof of concept: no licence cost or payback is shown.</p>
    </>
  );
}
