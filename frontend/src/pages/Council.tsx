import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { PageProps } from "../App";
import { post, qs, useApi } from "../lib/api";
import { dshort, inr, pct } from "../lib/format";
import { AiChip, Badge, Card, PageState } from "../components/ui";
import { ChapterIntro, DocChip } from "../components/story-ui";
import { Icon } from "../components/Icon";

/* ------------------------------------------------------------------ plain-language maps */
const ICON: Record<string, string> = { spark: "spark", wrench: "wrench", shield: "shield", calendar: "calendar", box: "box" };
const KIND: Record<string, { label: string; icon: string }> = {
  regrind: { label: "Work order", icon: "wrench" },
  pm: { label: "Work order", icon: "wrench" },
  move: { label: "Move a batch", icon: "arrow" },
  first_off: { label: "Quality check", icon: "shield" },
  pr: { label: "Purchase request", icon: "box" },
  sunday: { label: "Extra shift", icon: "calendar" },
  watch: { label: "Keep an eye on", icon: "eye" },
};
const PLURAL: Record<string, [string, string]> = {
  "Work order": ["work order", "work orders"], "Move a batch": ["batch move", "batch moves"], "Quality check": ["quality check", "quality checks"],
  "Purchase request": ["purchase request", "purchase requests"], "Extra shift": ["extra shift", "extra shifts"], "Keep an eye on": ["press to watch", "presses to watch"],
};
/** The plan in a few lines: one per kind of action, biggest value first. Built from the plan itself, so it never drifts from the cards. */
function digest(plan: any[]) {
  const by = new Map<string, { label: string; icon: string; n: number; value: number; where: string[] }>();
  plan.forEach((p) => {
    const k = KIND[p.action_type] ?? KIND.watch;
    const g = by.get(k.label) ?? { ...k, n: 0, value: 0, where: [] };
    g.n += 1; g.value += Math.max(0, p.value_inr || 0);
    const w = String(p.short ?? "").replace(/^FB \d+T\s+/, "");
    if (w && !g.where.includes(w)) g.where.push(w);
    by.set(k.label, g);
  });
  return [...by.values()].sort((a, b) => b.value - a.value).map((g) => ({
    ...g, title: `${g.n} ${PLURAL[g.label]?.[g.n > 1 ? 1 : 0] ?? g.label}`,
    where: g.where.slice(0, 2).join(", ") + (g.where.length > 2 ? ` +${g.where.length - 2}` : ""),
  }));
}
const SHIFT: Record<string, string> = { S1: "Shift 1 · 06:00–14:00", S2: "Shift 2 · 14:00–22:30", S3: "Shift 3 · 22:30–06:00" };
const when = (s?: string) => (s ? SHIFT[s] ?? s.charAt(0).toUpperCase() + s.slice(1) : "—");
const UNDO_MS = 5000;

type Decision = "approved" | "rejected";
type ItemState = { decision: Decision; executed?: any; busy?: boolean };
type Pending = { keys: string[]; decision: Decision; label: string };
type Toast = { kind: "good" | "crit" | "info"; text: string };

export default function Council({ user }: PageProps) {
  const [planDate, setPlanDate] = useState("");
  const { data: d, loading, error, reload } = useApi<any>(`/api/council${qs({ plan_date: planDate })}`);
  const [state, setState] = useState<Record<string, ItemState>>({});
  const [timeline, setTimeline] = useState<any[]>([]);
  const [pending, setPending] = useState<Pending | null>(null);
  const [toast, setToast] = useState<Toast | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [showWhy, setShowWhy] = useState(false);
  const [shown, setShown] = useState(0);
  const undoTimer = useRef<number | null>(null);
  const playTimer = useRef<number | null>(null);
  const why = useRef<HTMLDivElement | null>(null);
  const msgs = useRef<HTMLDivElement | null>(null);
  const toastTimer = useRef<number | null>(null);

  /* sync server state (executed / decided items) */
  useEffect(() => {
    if (!d) return;
    const init: Record<string, ItemState> = {};
    d.plan.forEach((p: any) => {
      if (p.executed) init[p.key] = { decision: "approved", executed: p.executed };
      else if (p.decision) init[p.key] = { decision: p.decision.decision };
    });
    setState(init);
    setTimeline(d.timeline ?? []);
    setShown(0);
  }, [d]);

  const pendingRef = useRef<Pending | null>(null);
  const planRef = useRef<any>(null);
  pendingRef.current = pending;
  planRef.current = d;
  useEffect(() => () => {
    [undoTimer, playTimer, toastTimer].forEach((t) => t.current && window.clearTimeout(t.current));
    const p = pendingRef.current, plan = planRef.current;     // leaving inside the undo window still sends the decision
    if (p && plan) plan.plan.filter((x: any) => p.keys.includes(x.key)).forEach((x: any) =>
      post("/api/council/decide", { plan_date: plan.plan_date, action_key: x.key, decision: p.decision, action: x }).catch(() => undefined));
  }, []);

  const flash = (t: Toast) => {
    setToast(t);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 4000);
  };

  /* ------------------------------------------------------------------ decisions (with an undo window) */
  const commit = async (p: Pending) => {
    const items = d.plan.filter((x: any) => p.keys.includes(x.key));
    setState((s) => ({ ...s, ...Object.fromEntries(items.map((x: any) => [x.key, { decision: p.decision, busy: true }])) }));
    let ok = 0;
    for (const x of items) {                      // sequential: keeps document numbers in order
      try {
        const r = await post<any>("/api/council/decide", { plan_date: d.plan_date, action_key: x.key, decision: p.decision, action: x });
        setState((s) => ({ ...s, [x.key]: { decision: p.decision, executed: r.executed } }));
        if (r.executed) setTimeline((t) => [{ ...r.executed, title: `${r.executed.doc_no} · ${x.action}` }, ...t]);
        ok += 1;
      } catch (e: any) {
        setState((s) => { const n = { ...s }; delete n[x.key]; return n; });
        flash({ kind: "crit", text: `${x.action}: ${e.message}` });
      }
    }
    if (ok && p.decision === "approved") flash({ kind: "good", text: `${ok} action${ok > 1 ? "s" : ""} sent — owners notified` });
  };

  const queue = (items: any[], decision: Decision) => {
    if (!items.length) return;
    if (pending) { if (undoTimer.current) window.clearTimeout(undoTimer.current); commit(pending); }
    const p: Pending = { keys: items.map((x) => x.key), decision,
      label: items.length > 1 ? `${items.length} actions ${decision}` : `“${items[0].action}” ${decision}` };
    setPending(p);
    undoTimer.current = window.setTimeout(() => { setPending(null); commit(p); }, UNDO_MS);
  };

  const undo = () => {
    if (undoTimer.current) window.clearTimeout(undoTimer.current);
    setPending(null);
    flash({ kind: "info", text: "Undone — nothing was sent" });
  };

  /* ------------------------------------------------------------------ debate replay */
  /* Plays the agents' negotiation message by message: the next speaker "types" for a time that scales with
     what it is about to say, objections and resolutions get a beat longer, and the view follows the conversation. */
  const stop = () => { if (playTimer.current) window.clearTimeout(playTimer.current); playTimer.current = null; };
  const play = (from = 0) => {
    if (!d) return;
    stop();
    setShown(from);
    const step = (i: number) => {
      if (i >= d.transcript.length) { playTimer.current = null; return; }
      const m = d.transcript[i];
      const ms = Math.min(2600, 650 + m.text.length * 9) + (m.kind === "say" ? 0 : 500);
      playTimer.current = window.setTimeout(() => { setShown(i + 1); step(i + 1); }, ms);
    };
    step(from);
  };
  const openWhy = () => {
    if (showWhy) { stop(); setShowWhy(false); return; }
    setShowWhy(true);
    play(0);
    window.setTimeout(() => why.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
  };
  const skip = () => { stop(); setShown(d?.transcript.length ?? 0); };
  useEffect(() => { msgs.current?.scrollTo({ top: msgs.current.scrollHeight, behavior: "smooth" }); }, [shown]);

  /* ------------------------------------------------------------------ derived view */
  const view = useMemo(() => {
    if (!d) return null;
    const isPending = (k: string) => !!pending?.keys.includes(k);
    const status = (p: any) => (state[p.key] || p.executed || p.decision ? "done" : isPending(p.key) ? "pending"
      : p.autonomy === "suggest" ? "suggest" : p.can_approve ? "mine" : "others");
    const groups: Record<string, any[]> = { mine: [], pending: [], others: [], suggest: [], done: [] };
    d.plan.forEach((p: any) => groups[status(p)].push(p));
    const approved = d.plan.filter((p: any) => state[p.key]?.decision === "approved");
    const sim = d.simulation ?? {};
    const live = Math.min(0.95, (sim.baseline_oee ?? 0) + approved.reduce((a: number, p: any) => a + (p.oee_pts || 0), 0) / 100);
    const resolution = [...d.transcript].reverse().find((m: any) => m.kind === "resolution" && d.story_press && m.text.startsWith("Conflict"));
    return {
      groups, sim, live,
      approvedVal: approved.reduce((a: number, p: any) => a + Math.max(0, p.value_inr || 0), 0),
      mineVal: groups.mine.reduce((a: number, p: any) => a + Math.max(0, p.value_inr || 0), 0),
      resolution,
    };
  }, [d, state, pending]);

  const agents: any[] = d?.agents ?? [];
  const agentOf = (id: string) => agents.find((a) => a.id === id);

  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && view && (
        <>
          <ChapterIntro kicker="Chapter 4 · Act — tomorrow's plan, agreed"
            right={
              <div className="row wrap" style={{ gap: 8 }}>
                <AiChip mode={d.mode} />
                <label className="cc-date" title="Plan another day">
                  <Icon name="calendar" size={13} />
                  <input type="date" value={planDate || d.plan_date} onChange={(e) => setPlanDate(e.target.value)} aria-label="Plan date" />
                </label>
              </div>
            } />

          {/* ---------------- 1 · the decision, first */}
          <section className="card cc-hero" data-story="plan">
            <div className="cc-hero-main">
              <div className="hero-k">Tomorrow · {dshort(d.plan_date)}</div>
              <div className="cc-hero-v">{inr(d.value_total_inr)}</div>
              <div className="cc-hero-s">to win back with <b>{d.plan.length} actions</b>:</div>
              <ul className="cc-digest">
                {digest(d.plan).map((g) => (
                  <li key={g.label}>
                    <span className="cc-digest-ic"><Icon name={g.icon} size={13} /></span>
                    <span className="grow"><b>{g.title}</b>{g.where && <span className="muted"> · {g.where}</span>}</span>
                    <span className="mono">{g.value > 0 ? inr(g.value) : "—"}</span>
                  </li>
                ))}
              </ul>
              <div className="cc-counts">
                <span className="c-mine"><b>{view.groups.mine.length}</b> need you</span>
                <span className="c-others"><b>{view.groups.others.length}</b> with other teams</span>
                <span className="c-done"><b>{view.groups.done.length}</b> done</span>
              </div>
              <div className="row wrap" style={{ marginTop: 16, gap: 8 }}>
                {view.groups.mine.length > 0 && (
                  <button className="btn btn-primary" onClick={() => queue(view.groups.mine, "approved")}>
                    <Icon name="check" size={15} /> Approve all {view.groups.mine.length} · {inr(view.mineVal)}
                  </button>
                )}
                <button className="btn" onClick={openWhy}>
                  <Icon name={showWhy ? "x" : "play"} size={15} /> {showWhy ? "Hide the debate" : "Watch the agents debate"}
                </button>
              </div>
            </div>
            <div className="cc-gauge" aria-label="Expected OEE tomorrow">
              <div className="cc-gauge-k">Expected OEE tomorrow</div>
              <GaugeRow label="Without the plan" v={view.sim.baseline_oee} tone="muted" />
              <GaugeRow label="With what you approved" v={view.live} tone="brand" />
              <GaugeRow label="With the full plan" v={view.sim.with_plan_oee} tone="good" ghost />
              <div className="cc-gauge-f">Approved so far <b className="mono">{inr(view.approvedVal)}</b> of {inr(d.value_total_inr)}</div>
            </div>
          </section>

          {/* ---------------- 2 · the one trade-off worth telling */}
          {view.resolution && (
            <div className="cc-conflict">
              <span className="cc-conflict-ic"><Icon name="spark" size={16} /></span>
              <div className="grow">
                <div className="cc-conflict-k">The trade-off the agents settled</div>
                <div className="cc-conflict-t">{view.resolution.text.replace(/^Conflict on /, "")}</div>
              </div>
            </div>
          )}

          {/* ---------------- 3 · the plan, grouped by who acts */}
          <Lane title="Needs your decision" sub="Approve or reject — you get 5 seconds to undo" tone="mine" items={view.groups.mine}
            empty={view.groups.done.length ? "You're all caught up." : "Nothing here needs your sign-off."}
            render={(p) => <PlanCard key={p.key} p={p} a={agentOf(p.agent)} open={open === p.key} onToggle={() => setOpen(open === p.key ? null : p.key)}
              actions={<>
                <button className="btn btn-sm btn-good" onClick={() => queue([p], "approved")}><Icon name="check" size={13} /> Approve</button>
                <button className="btn btn-sm btn-ghost" onClick={() => queue([p], "rejected")}>Reject</button>
              </>} />} />

          {view.groups.pending.length > 0 && (
            <Lane title="Sending…" tone="pending" items={view.groups.pending}
              render={(p) => <PlanCard key={p.key} p={p} a={agentOf(p.agent)} faded actions={<span className="muted cc-small">{pending?.decision}</span>} />} />
          )}

          {(view.groups.others.length > 0 || view.groups.suggest.length > 0) && (
            <Lane title="With other teams" sub={`Shown for context — your role (${user.role_name}) can't sign these`} tone="others"
              items={[...view.groups.others, ...view.groups.suggest]}
              render={(p) => <PlanCard key={p.key} p={p} a={agentOf(p.agent)} open={open === p.key} onToggle={() => setOpen(open === p.key ? null : p.key)}
                actions={<span className="cc-wait"><Icon name={p.autonomy === "suggest" ? "eye" : "clock"} size={12} />
                  {p.autonomy === "suggest" ? "Suggestion only" : `Waiting on ${(p.approvers ?? []).filter((r: string) => r !== "Plant Head").join(" / ") || "Plant Head"}`}</span>} />} />
          )}

          {view.groups.done.length > 0 && (
            <Lane title="Done" sub="Documents written and owners notified" tone="done" items={view.groups.done}
              render={(p) => {
                const st: ItemState | undefined = state[p.key] ?? (p.executed ? { decision: "approved", executed: p.executed }
                  : p.decision ? { decision: p.decision.decision } : undefined);
                return <PlanCard key={p.key} p={p} a={agentOf(p.agent)} faded={st?.decision === "rejected"} open={open === p.key}
                  onToggle={() => setOpen(open === p.key ? null : p.key)}
                  actions={st?.busy ? <span className="muted cc-small">Agent executing…</span>
                    : <Badge kind={st?.decision === "approved" ? "good" : "muted"} dot>{st?.executed?.mode === "auto" ? "auto, within policy" : st?.decision}</Badge>}
                  footer={st?.executed ? <DocChip doc={st.executed} /> : null} />;
              }} />
          )}

          {/* ---------------- 4 · the reasoning, on demand */}
          {showWhy && (() => {
            const total = d.transcript.length;
            const live = shown < total;
            const next = live ? d.transcript[shown] : null;
            const speaker = next ? agentOf(next.agent) : null;
            return (
              <div data-story="council" ref={why}>
                <Card title="The council, live" icon="agents"
                  sub={live ? `Negotiating tomorrow's plan · ${shown} of ${total}` : "Agreed — the plan above is what they settled on"}
                  right={live
                    ? <button className="btn btn-sm" onClick={skip}>Skip to the end</button>
                    : <button className="btn btn-sm" onClick={() => play(0)}><Icon name="refresh" size={13} /> Replay</button>}>
                  <div className={`cc-agents ${live ? "live" : ""}`}>
                    {agents.map((a) => (
                      <div key={a.id} className={`cc-agent ${speaker?.id === a.id ? "talking" : ""}`} style={{ ["--ac" as any]: a.color }}>
                        <span className="agent-orb sm"><Icon name={ICON[a.icon] ?? "agents"} size={14} /></span>
                        <span><b>{a.name}</b><small>{a.goal}</small></span>
                      </div>
                    ))}
                  </div>
                  <div className="cc-progress"><i style={{ width: `${(shown / Math.max(1, total)) * 100}%` }} /></div>
                  <div className="msgs" ref={msgs}>
                    {d.transcript.slice(0, shown).map((m: any, i: number) => {
                      const a = agentOf(m.agent);
                      return (
                        <div key={i} className={`msg ${m.kind}`} style={{ ["--ac" as any]: a?.color }}>
                          <span className="agent-orb sm"><Icon name={ICON[a?.icon] ?? "agents"} size={13} /></span>
                          <div className="bubble">
                            <div className="who">{a?.name}
                              {m.kind === "objection" && <span className="cc-tag t-obj">objects</span>}
                              {m.kind === "resolution" && <span className="cc-tag t-res">resolves</span>}
                            </div>
                            {m.text}
                          </div>
                        </div>
                      );
                    })}
                    {live && speaker && (
                      <div className="msg cc-typing" style={{ ["--ac" as any]: speaker.color }}>
                        <span className="agent-orb sm"><Icon name={ICON[speaker.icon] ?? "agents"} size={13} /></span>
                        <div className="bubble">
                          <div className="who">{speaker.name} {next?.kind === "objection" ? "is raising an objection" : next?.kind === "resolution" ? "is resolving" : "is thinking"}</div>
                          <span className="typing"><i /><i /><i /></span>
                        </div>
                      </div>
                    )}
                  </div>
                </Card>
              </div>
            );
          })()}

          {timeline.length > 0 && (
            <details className="card cc-log">
              <summary><Icon name="clock" size={15} /> Activity log <span className="muted">· {timeline.length} entries</span></summary>
              <div className="timeline">
                {timeline.slice(0, 20).map((t: any, i: number) => (
                  <div key={`${t.doc_no}-${i}`} className={`tl ${t.action_type === "notify" ? "tl-n" : ""}`}>
                    <span className="tl-dot" />
                    <div className="grow">
                      <div style={{ fontSize: 12.5 }}><b className="mono">{t.doc_no}</b> · {t.title}</div>
                      <div className="muted" style={{ fontSize: 11 }}>
                        {t.mode === "auto" ? "auto-executed within policy" : `by ${t.decided_by}`}
                        {t.created_at ? ` · ${new Date(t.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : ""}
                      </div>
                    </div>
                    <Badge kind={t.action_type === "notify" ? "muted" : "info"}>{t.action_type === "notify" ? "notified" : KIND[t.action_type]?.label ?? t.action_type}</Badge>
                  </div>
                ))}
              </div>
            </details>
          )}

          {/* ---------------- undo + toasts */}
          {(pending || toast) && (
            <div className="cc-toast-wrap" role="status" aria-live="polite">
              {pending ? (
                <div className="cc-toast">
                  <Icon name={pending.decision === "approved" ? "check" : "x"} size={15} />
                  <span className="grow ellipsis">{pending.label}</span>
                  <button className="btn btn-sm" onClick={undo}>Undo</button>
                  <i className="cc-toast-bar" style={{ animationDuration: `${UNDO_MS}ms` }} key={pending.keys.join()} />
                </div>
              ) : toast && (
                <div className={`cc-toast t-${toast.kind}`}>
                  <Icon name={toast.kind === "crit" ? "alert" : "check"} size={15} />
                  <span className="grow">{toast.text}</span>
                  <button className="btn btn-ghost btn-sm" onClick={() => setToast(null)} aria-label="Dismiss"><Icon name="x" size={13} /></button>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </PageState>
  );
}

/* ------------------------------------------------------------------ pieces */
function GaugeRow({ label, v, tone, ghost }: { label: string; v?: number; tone: string; ghost?: boolean }) {
  return (
    <div className={`cc-g ${ghost ? "ghost" : ""}`}>
      <span>{label}</span>
      <b className="mono">{pct(v ?? null)}</b>
      <div className="cc-g-t"><i className={`t-${tone}`} style={{ width: `${Math.max(2, (v ?? 0) * 100)}%` }} /></div>
    </div>
  );
}

function Lane({ title, sub, tone, items, render, empty }: {
  title: string; sub?: string; tone: string; items: any[]; render: (p: any) => ReactNode; empty?: string;
}) {
  return (
    <section className={`cc-lane l-${tone}`}>
      <div className="cc-lane-h">
        <h3>{title} <span className="cc-n">{items.length}</span></h3>
        {sub && <span className="muted">{sub}</span>}
      </div>
      {items.length ? <div className="cc-cards">{items.map(render)}</div> : <div className="cc-empty"><Icon name="check" size={14} /> {empty}</div>}
    </section>
  );
}

function PlanCard({ p, a, actions, footer, open, onToggle, faded }: {
  p: any; a?: any; actions?: ReactNode | null; footer?: ReactNode | null; open?: boolean; onToggle?: () => void; faded?: boolean;
}) {
  const k = KIND[p.action_type] ?? KIND.watch;
  return (
    <article className={`cc-card ${p.story ? "story" : ""} ${faded ? "faded" : ""}`} style={{ ["--ac" as any]: a?.color }}>
      <div className="cc-card-top">
        <span className="cc-kind"><Icon name={k.icon} size={12} /> {k.label}</span>
        {p.priority === 1 && <span className="cc-urgent">Urgent</span>}
        <span className="grow" />
        <b className={`mono ${p.value_inr > 0 ? "good" : "muted"}`}>{p.value_inr > 0 ? `+${inr(p.value_inr)}` : "—"}</b>
      </div>
      <div className="cc-what">{p.action}</div>
      <div className="cc-where">{p.short} · {when(p.shift)}</div>
      <div className="cc-card-f">
        {onToggle && (
          <button className="cc-more" onClick={onToggle} aria-expanded={!!open}>
            {open ? "Less" : "Why?"} <Icon name={open ? "x" : "arrow"} size={11} />
          </button>
        )}
        <span className="grow" />
        {actions}
      </div>
      {open && (
        <dl className="cc-detail">
          <dt>Why</dt><dd>{p.reason}</dd>
          <dt>Owner</dt><dd>{p.owner}</dd>
          {p.oee_pts ? <><dt>Impact</dt><dd>+{p.oee_pts} OEE points tomorrow</dd></> : null}
          <dt>Raised by</dt><dd style={{ color: a?.color }}>{a?.name}</dd>
          <dt>Creates</dt><dd>{p.sap ?? "—"}</dd>
          <dt>Can sign</dt><dd>{(p.approvers ?? []).join(", ")}</dd>
        </dl>
      )}
      {footer}
    </article>
  );
}