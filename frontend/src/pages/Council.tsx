import { useEffect, useRef, useState } from "react";
import type { PageProps } from "../App";
import { post, qs, useApi } from "../lib/api";
import { dshort, inr, pct } from "../lib/format";
import { AiChip, Badge, Card, PageState } from "../components/ui";
import { ChapterIntro, DocChip } from "../components/story-ui";
import { Icon } from "../components/Icon";

const SEATS: Record<string, { x: number; y: number }> = {
  coordinator: { x: 50, y: 9 }, maintenance: { x: 12, y: 40 }, planning: { x: 88, y: 40 }, quality: { x: 26, y: 86 }, supply: { x: 74, y: 86 },
};
const ICON: Record<string, string> = { spark: "spark", wrench: "wrench", shield: "shield", calendar: "calendar", box: "box" };
const ROLE: Record<string, string> = { maintenance: "Maintenance", supervisor: "Supervisor", planning: "Planning", quality: "Quality", stores: "Stores", plant_head: "Plant Head", admin: "Admin" };
const AUTO: Record<string, { k: string; l: string }> = { auto: { k: "good", l: "Auto" }, approve: { k: "info", l: "Needs approval" }, suggest: { k: "muted", l: "Suggest only" } };

export default function Council({ user }: PageProps) {
  const [planDate, setPlanDate] = useState<string>("");
  const { data: d, loading, error, reload } = useApi<any>(`/api/council${qs({ plan_date: planDate })}`);
  const [shown, setShown] = useState(0);
  const [running, setRunning] = useState(false);
  const [state, setState] = useState<Record<string, { decision: string; executed?: any; busy?: boolean }>>({});
  const [timeline, setTimeline] = useState<any[]>([]);
  const timer = useRef<number | null>(null);
  const list = useRef<HTMLDivElement | null>(null);

  useEffect(() => () => { if (timer.current) window.clearInterval(timer.current); }, []);
  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" }); }, [shown]);
  useEffect(() => {
    if (!d) return;
    const init: Record<string, any> = {};
    d.plan.forEach((p: any) => {
      if (p.executed) init[p.key] = { decision: "approved", executed: p.executed };
      else if (p.decision) init[p.key] = { decision: p.decision.decision };
    });
    setState(init);
    setTimeline(d.timeline ?? []);
  }, [d]);

  const convene = () => {
    if (!d) return;
    setShown(0); setRunning(true);
    if (timer.current) window.clearInterval(timer.current);
    let i = 0;
    timer.current = window.setInterval(() => {
      i += 1; setShown(i);
      if (i >= d.transcript.length) { window.clearInterval(timer.current!); setRunning(false); }
    }, 1100);
  };

  const decide = async (p: any, decision: "approved" | "rejected") => {
    setState((s) => ({ ...s, [p.key]: { decision, busy: true } }));
    try {
      const r = await post<any>("/api/council/decide", { plan_date: d.plan_date, action_key: p.key, decision, action: p });
      setState((s) => ({ ...s, [p.key]: { decision, executed: r.executed } }));
      if (r.executed) setTimeline((t) => [{ ...r.executed, title: `${r.executed.doc_no} · ${p.action}` }, ...t]);
    } catch (e: any) {
      setState((s) => { const n = { ...s }; delete n[p.key]; return n; });
      alert(e.message);
    }
  };

  const agents: any[] = d?.agents ?? [];
  const talking = d && shown > 0 && shown <= d.transcript.length ? d.transcript[shown - 1].agent : running ? "coordinator" : null;
  const done = d && shown >= d.transcript.length;
  const sim = d?.simulation;
  const approvedVal = d ? d.plan.filter((p: any) => state[p.key]?.decision === "approved").reduce((a: number, p: any) => a + (p.value_inr || 0), 0) : 0;

  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && (
        <>
          <ChapterIntro kicker="Chapter 4 · Act — tomorrow's plan, agreed" />
          <div className="row between wrap">
            <div className="row wrap">
              <span className="window-chip"><Icon name="calendar" size={13} /> Plan for {dshort(d.plan_date)}</span>
              <input type="date" className="input" style={{ width: 170 }} value={planDate || d.plan_date} onChange={(e) => setPlanDate(e.target.value)} />
              <AiChip mode={d.mode} />
            </div>
            {sim && (
              <div className="sim">
                <span className="muted">If the plan runs:</span>
                <b className="mono">{pct(sim.baseline_oee)}</b><Icon name="arrow" size={14} /><b className="mono good">{pct(sim.with_plan_oee)}</b>
                <Badge kind="good">+{sim.oee_pts} pts · {inr(sim.value_inr)}</Badge>
              </div>
            )}
          </div>
          <div className="grid g-main-r" data-story="council">
            <Card title="The council" sub="Four specialists and a coordinator" icon="agents">
              <div className="council-stage">
                <div className="round-table" />
                <div className="round-core">KERNEL<br />COUNCIL</div>
                {agents.map((a) => {
                  const s = SEATS[a.id] ?? { x: 50, y: 50 };
                  return (
                    <div key={a.id} className={`agent-seat ${talking === a.id ? "talking" : ""}`} style={{ left: `calc(${s.x}% - 65px)`, top: `calc(${s.y}% - 28px)`, ["--ac" as any]: a.color }}>
                      <div className="agent-orb"><Icon name={ICON[a.icon] ?? "agents"} size={22} /></div>
                      <div className="an" style={{ color: `color-mix(in srgb, ${a.color} 78%, #0f2238)` }}>{a.name}</div>
                    </div>
                  );
                })}
              </div>
              <div className="col" style={{ gap: 7 }}>
                {agents.map((a) => <div key={a.id} className="row" style={{ fontSize: 12, alignItems: "flex-start" }}><span style={{ width: 8, height: 8, borderRadius: 4, background: a.color, marginTop: 5, flexShrink: 0 }} /><span><b style={{ color: `color-mix(in srgb, ${a.color} 78%, #0f2238)` }}>{a.name}</b> <span className="muted">{a.goal}</span></span></div>)}
              </div>
              <button className="btn btn-primary" style={{ width: "100%", justifyContent: "center", marginTop: 14 }} onClick={convene} disabled={running}>
                <Icon name="play" size={15} /> {running ? "Council in session…" : shown ? "Replay the debate" : "Convene the council"}
              </button>
            </Card>
            <Card title="Debate transcript" sub="Watch for the conflict on MFA-1 — the most-broken punch on one of the most-loaded presses" icon="chat">
              <div className="msgs" ref={list}>
                {shown === 0 && <div className="empty"><Icon name="agents" size={28} /><div style={{ marginTop: 8 }}>Press <b>Convene the council</b> to watch the agents negotiate tomorrow's plan.</div></div>}
                {d.transcript.slice(0, shown).map((m: any, i: number) => {
                  const a = agents.find((x) => x.id === m.agent);
                  return (
                    <div key={i} className={`msg ${m.kind}`} style={{ ["--ac" as any]: a?.color }}>
                      <div className="agent-orb" style={{ width: 30, height: 30, flexShrink: 0, ["--ac" as any]: a?.color }}><Icon name={ICON[a?.icon] ?? "agents"} size={14} /></div>
                      <div className="bubble">
                        <div className="who">{a?.name}{m.kind === "objection" ? " · objection" : m.kind === "resolution" ? " · resolution" : ""}</div>
                        {m.text}
                      </div>
                    </div>
                  );
                })}
                {running && <div className="msg"><div className="bubble"><span className="typing"><i /><i /><i /></span></div></div>}
              </div>
            </Card>
          </div>
          <Card title="Agreed plan — approve and it acts" sub={done || shown === 0 ? d.summary : "Plan forms as the agents agree…"} icon="check"
            right={<div className="col right" style={{ gap: 2 }}><span className="mono" style={{ color: "var(--good)", fontWeight: 700 }}>Expected value {inr(d.value_total_inr)}</span><span className="muted mono" style={{ fontSize: 11 }}>approved so far {inr(approvedVal)}</span></div>}>
            <div className="grid g-3" data-story="plan">
              {d.plan.map((p: any) => {
                const a = agents.find((x) => x.id === p.agent);
                const st = state[p.key];
                const au = AUTO[p.autonomy] ?? AUTO.approve;
                return (
                  <div key={p.key} className={`plan-card ${st?.decision ?? ""} ${p.story ? "story" : ""}`} style={{ ["--ac" as any]: a?.color, opacity: !done && shown > 0 ? 0.5 : 1 }}>
                    <div className="row between">
                      <div className="row" style={{ gap: 6 }}>
                        <Badge kind={p.priority === 1 ? "crit" : p.priority === 2 ? "watch" : "muted"}>P{p.priority} · {p.shift}</Badge>
                        <Badge kind={au.k}>{au.l}</Badge>
                      </div>
                      <span className="mono" style={{ color: p.value_inr >= 0 ? "var(--good)" : "var(--crit)", fontSize: 12.5 }}>{inr(p.value_inr)}</span>
                    </div>
                    <div style={{ fontWeight: 650 }}>{p.action}</div>
                    <div className="muted" style={{ fontSize: 12 }}>{p.short} · {p.owner}{p.oee_pts ? ` · +${p.oee_pts} OEE pts` : ""}</div>
                    <div style={{ fontSize: 12, color: "var(--text-2)" }}>{p.reason}</div>
                    <div className="muted" style={{ fontSize: 11 }}><Icon name="database" size={11} /> {p.sap} · approvers: {(p.approvers ?? []).map((r: string) => ROLE[r] ?? r).join(", ")}</div>
                    <div className="row" style={{ marginTop: 4, gap: 6 }}>
                      <span style={{ fontSize: 11, color: a?.color, fontWeight: 650 }}>{a?.name}</span>
                      <span className="grow" />
                      {st?.executed ? null
                        : st?.busy ? <span className="muted" style={{ fontSize: 12 }}>Agent executing…</span>
                        : st ? <Badge kind={st.decision === "approved" ? "good" : "muted"} dot>{st.decision}</Badge>
                        : p.autonomy === "suggest" ? <span className="muted" style={{ fontSize: 11 }}>Suggestion only (Trust Center)</span>
                        : p.can_approve ? (
                          <>
                            <button className="btn btn-sm btn-good" onClick={() => decide(p, "approved")}><Icon name="check" size={13} /> Approve</button>
                            <button className="btn btn-sm btn-crit" onClick={() => decide(p, "rejected")} aria-label="Reject"><Icon name="x" size={13} /></button>
                          </>
                        ) : <span className="muted" style={{ fontSize: 11 }}><Icon name="lock" size={11} /> {(p.approvers ?? []).map((r: string) => ROLE[r] ?? r).slice(0, 2).join(" / ")} approves</span>}
                    </div>
                    {st?.executed && <DocChip doc={st.executed} />}
                  </div>
                );
              })}
            </div>
          </Card>
          <Card title="Action timeline" sub={`What the agents did — documents written and owners notified (${user.role_name} view)`} icon="clock">
            {timeline.length === 0 ? <div className="empty">No actions yet — approve a plan item above.</div> : (
              <div className="timeline">
                {timeline.slice(0, 14).map((t: any, i: number) => (
                  <div key={`${t.doc_no}-${i}`} className={`tl ${t.action_type === "notify" ? "tl-n" : ""}`}>
                    <span className="tl-dot" />
                    <div className="grow">
                      <div style={{ fontSize: 12.5 }}><b className="mono">{t.doc_no}</b> · {t.title}</div>
                      <div className="muted" style={{ fontSize: 11 }}>{t.mode === "auto" ? "auto-executed within policy" : `approved by ${t.decided_by}`} · {t.created_at ? new Date(t.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""}</div>
                    </div>
                    <Badge kind={t.action_type === "notify" ? "muted" : "info"}>{t.action_type}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </>
      )}
    </PageState>
  );
}
