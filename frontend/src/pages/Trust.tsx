import { useEffect, useMemo, useState } from "react";
import type { PageProps } from "../App";
import { post, put, useApi } from "../lib/api";
import { num } from "../lib/format";
import { AiChip, Card, Loading, Seg } from "../components/ui";
import { ChapterIntro } from "../components/story-ui";
import { MethodTag, Step } from "../components/method";
import { Icon } from "../components/Icon";
import Admin from "./Admin";

/* Trust Center, for business readers:
     1 Who may do what           every agent action in one plain sentence; admin changes the level here
     2 How each number is made   one plain card per method (the same cards open from every "How it's calculated" link)
     3 Is the data good enough?  traffic lights with what each gap affects and how to close it
     4 What happened             readable audit trail, filter + CSV
     5 The AI, in plain words    what it does, what it never does, and what happens without it
   Administration (users, assumptions, currency) sits below for Admin only. */

const KIND = [{ v: "all", l: "All" }, { v: "action", l: "Actions" }, { v: "question", l: "Questions" }, { v: "setting", l: "Settings" }, { v: "sign-in", l: "Sign-ins" }];

export default function Trust(props: PageProps) {
  const { params, user } = props;
  const { data: d, error, reload } = useApi<any>("/api/trust");
  const [busy, setBusy] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(params.card ?? null);
  const [kind, setKind] = useState("all");
  useEffect(() => {
    if (params.card) { setOpen(params.card); setTimeout(() => document.getElementById(`card-${params.card}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 300); }
  }, [params.card, d]);
  const audit = useMemo(() => (d?.audit ?? []).filter((a: any) => kind === "all" || a.kind === kind), [d, kind]);
  if (error && !d) return <Card><p>The Trust Center could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  if (!d) return <><ChapterIntro kicker="Chapter 5 · Prove" /><Loading rows={3} h={200} /></>;
  const setPolicy = async (t: string, level: string, limit: number) => {
    setBusy(t);
    try { await put(`/api/trust/policy/${t}`, { level, limit_inr: limit }); reload(); } catch (e: any) { alert(e.message); }
    setBusy(null);
  };
  const resetDemo = async () => {
    if (!window.confirm("Clear tomorrow's approved agent actions and council decisions so the demo can be run again?")) return;
    try { await post("/api/agents/reset", {}); reload(); } catch (e: any) { alert(e.message); }
  };
  const csv = () => {
    const rows = [["When", "Who", "Email", "What"], ...audit.map((a: any) => [a.ts, a.who, a.email, a.sentence])];
    const blob = new Blob([rows.map((r) => r.map((c: string) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(",")).join("\n")], { type: "text/csv" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "KERNEL AI audit trail.csv"; a.click();
  };
  const lights = { green: 0, amber: 0, red: 0 } as Record<string, number>;
  d.health.forEach((h: any) => (lights[h.status] += 1));
  return (
    <>
      <ChapterIntro kicker="Chapter 5 · Prove — why you can trust what KERNEL AI says and does" />

      <Card title={<Step n={1} tags={["rules"]}>Who may do what</Step>}
        sub="Agents draft; people approve. Only the actions below set to “runs on its own” skip a person, and only within their ₹ limit."
        right={d.can_edit ? <button className="btn btn-sm" onClick={resetDemo}><Icon name="refresh" size={12} /> Reset demo actions</button> : <span className="muted" style={{ fontSize: 11.5 }}><Icon name="lock" size={11} /> Admin changes these</span>}>
        <div className="tr-rules">
          {d.rules.map((r: any) => (
            <div key={r.action_type} className={`tr-rule l-${r.level}`}>
              <span className={`tr-lvl l-${r.level}`}>{r.level === "auto" ? "Runs on its own" : r.level === "approve" ? "Needs approval" : "Suggest only"}</span>
              <p>{r.sentence}</p>
              {d.can_edit && (
                <div className="row" style={{ gap: 8 }}>
                  <Seg value={r.level} options={d.levels.map((l: string) => ({ v: l, l: l === "auto" ? "Auto" : l === "approve" ? "Approve" : "Suggest" }))} onChange={(v) => setPolicy(r.action_type, v, r.limit_inr)} />
                  {r.level === "auto" && <input className="input mono" style={{ width: 110 }} defaultValue={r.limit_inr} title="Runs on its own only below this ₹ value (0 = no limit)"
                    onBlur={(e) => { const v = Number(e.target.value) || 0; if (v !== r.limit_inr) setPolicy(r.action_type, "auto", v); }} />}
                  {busy === r.action_type && <span className="muted" style={{ fontSize: 11 }}>saving…</span>}
                </div>
              )}
            </div>
          ))}
        </div>
      </Card>

      <Card title={<Step n={2}>How each number is made</Step>} sub="One card per method, in plain words, with a worked example from this plant's data. The same cards open from every “How it's calculated” link.">
        <div className="tr-cards">
          {d.cards.map((c: any) => (
            <div key={c.key} id={`card-${c.key}`} className={`tr-card ${open === c.key ? "on" : ""}`}>
              <button className="tr-card-h" onClick={() => setOpen(open === c.key ? null : c.key)}>
                <MethodTag m={c.method} /><b>{c.title}</b><Icon name={open === c.key ? "x" : "arrow"} size={12} />
              </button>
              <p className="tr-s">{c.sentence}</p>
              {open === c.key && (
                <div className="tr-more">
                  <div><span>Example from this plant</span>{c.example}</div>
                  <div><span>How sure</span>{c.accuracy}</div>
                  <div><span>Good to know</span>{c.limits}</div>
                  <details><summary>Show the method</summary><p className="mono">{c.technical}</p></details>
                </div>
              )}
            </div>
          ))}
        </div>
      </Card>

      <Card title={<Step n={3} tags={["rules"]}>Is the data good enough?</Step>}
        sub={`Data ${d.window}. ${lights.green} green · ${lights.amber} amber · ${lights.red} red — each says what it affects and how to close it.`}>
        <div className="tr-health">
          {d.health.map((h: any) => (
            <div key={h.key} className={`tr-h s-${h.status}`}>
              <span className="tr-dot" />
              <div className="grow"><b>{h.label}</b><small>{h.affects}</small></div>
              <b className="mono">{h.value}</b>
              <span className="tr-fix">{h.fix}</span>
            </div>
          ))}
        </div>
      </Card>

      <Card title={<Step n={4}>What happened</Step>} sub="Every sign-in, question, approval and setting change, newest first."
        right={<div className="row" style={{ gap: 8 }}><Seg value={kind} options={KIND} onChange={setKind} /><button className="btn btn-sm" onClick={csv}><Icon name="copy" size={12} /> CSV</button></div>}>
        <div className="tr-audit">
          {audit.length === 0 && <div className="empty">Nothing yet.</div>}
          {audit.slice(0, 120).map((a: any, i: number) => (
            <div key={i} className={`tr-a k-${a.kind}`}>
              <span className="mono muted">{a.ts.slice(5, 16)}</span>
              <span className="tr-a-dot" />
              <span className="grow">{a.sentence}</span>
              <span className="muted" style={{ fontSize: 11 }}>{a.email}</span>
            </div>
          ))}
        </div>
      </Card>

      <Card title={<Step n={5} tags={["ai"]}>The AI, in plain words</Step>} right={<AiChip mode={d.llm ? "gpt-4.1" : "engine"} />}>
        <div className="tr-ai">
          <div><div className="ls-k">What it does</div><ul>{d.ai.does.map((x: string) => <li key={x}><Icon name="check" size={12} /> {x}</li>)}</ul></div>
          <div><div className="ls-k">What it never does</div><ul className="never">{d.ai.never.map((x: string) => <li key={x}><Icon name="shield" size={12} /> {x}</li>)}</ul></div>
          <div><div className="ls-k">Without it</div><p>{d.ai.fallback}</p><p className="muted" style={{ fontSize: 12 }}>Model: Azure OpenAI GPT-4.1 · {d.llm ? "connected" : "not connected — KERNEL AI engine is writing the sentences"}.</p></div>
        </div>
      </Card>

      {user.role === "admin" && (
        <>
          <div className="detail-divider"><span>Administration · users, assumptions, display currency, data tables</span></div>
          <Admin {...props} />
        </>
      )}
      <p className="sf-hero-how" style={{ textAlign: "center", margin: "6px 0 18px" }}>{num(d.tables.reduce((a: number, t: any) => a + t.rows, 0))} rows across {d.tables.length} tables · ₹ figures can be shown in € from the top bar.</p>
    </>
  );
}
