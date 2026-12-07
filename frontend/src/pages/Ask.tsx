import { useEffect, useRef, useState, type ReactNode } from "react";
import type { PageProps } from "../App";
import { api, post, qs, useApi } from "../lib/api";
import { compact, dshort, inr, mshort, num, oeeColor, pct } from "../lib/format";
import { AiChip, Card, Kpi, Loading, Table } from "../components/ui";
import { Bars, Donut, HBars, Lines } from "../components/charts";
import { Icon } from "../components/Icon";
import { ChapterIntro, DocChip } from "../components/story-ui";

export default function Ask({ params, user }: PageProps) {
  return (
    <>
      <ChapterIntro kicker="Chapter 4 · Act — ask it, or tell it" right={<span className="muted" style={{ fontSize: 12 }}>Answers come from the plant data · actions need your confirmation</span>} />
      <Chat initial={params.q} email={user.email} role={user.role} roleName={user.role_name} />
    </>
  );
}

const ROLE_STARTERS: Record<string, string[]> = {
  maintenance: ["Which machines are under breakdown right now?", "Which punch is most likely to break in the next 24 hours?", "Top 5 breakdown causes by hours lost in October"],
  quality: ["Which part has the highest setting scrap?", "Scrap PPM by machine for October", "Which press had the most quality losses last week?"],
  planning: ["Can we deliver if BMW orders 20% more?", "What will BMW order in the next 3 months?", "Which machines are above 90% load next month?"],
  stores: ["Which coil must I order today?", "Which supplier is most often late?", "How much stock value is in coil?"],
  supervisor: ["Compare OEE of shifts S1, S2 and S3", "Which machines lost the most minutes yesterday?", "Top loss codes on MFA-1 this week"],
};

const STARTERS: { icon: string; tag: string; q: string }[] = [
  { icon: "bolt", tag: "Money", q: "Where are we losing the most money in October?" },
  { icon: "spark", tag: "Root cause", q: "Why was MFA-1 OEE low on 9 Oct?" },
  { icon: "coil", tag: "Predictive", q: "Which punch is most likely to break in the next 24 hours?" },
  { icon: "trend", tag: "Forecast", q: "What will BMW order in the next 3 months?" },
  { icon: "target", tag: "What-if", q: "Can we deliver if BMW orders 20% more?" },
  { icon: "wrench", tag: "Breakdowns", q: "Which machines are under breakdown right now?" },
];
const ACT_ICON: Record<string, string> = { regrind: "tool", pm: "wrench", pr: "box", first_off: "shield", sunday: "calendar" };

const ROUTE: Record<string, { l: string; ic: string }> = {
  engine: { l: "KERNEL analytics engine", ic: "cpu" }, "text-to-sql": { l: "SQL on the plant data", ic: "database" },
  "tool-life-model": { l: "Tool-life model", ic: "tool" }, "forecast-model": { l: "Forecast model", ic: "trend" },
  "why-engine": { l: "Why-Engine", ic: "spark" }, "capacity-model": { l: "Capacity model", ic: "factory" },
  "inventory-model": { l: "Inventory model", ic: "coil" }, "agent-action": { l: "Agent · drafted for approval", ic: "agents" },
};
const THINK = ["Reading the question", "Choosing the model or query", "Running it on the plant data", "Writing the answer"];

type Item = { q: string; quote?: string; a?: any; err?: string };
type Convo = { id: string; title: string; ts: number; items: Item[] };

const MAX_CHATS = 30;
const chatKey = (email: string) => `kernel.chats.${email}`;
const loadChats = (email: string): Convo[] => {
  try { return JSON.parse(localStorage.getItem(chatKey(email)) ?? "[]"); } catch { return []; }
};
const saveChats = (email: string, chats: Convo[]) => {
  try { localStorage.setItem(chatKey(email), JSON.stringify(chats.slice(0, MAX_CHATS))); } catch { /* storage full */ }
};
const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

function when(ts: number) {
  const d = new Date(ts), now = new Date();
  const time = d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return time;
  const y = new Date(now); y.setDate(now.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return `Yesterday ${time}`;
  return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
}

const fullQuestion = (it: Item) => (it.quote ? `Regarding "${it.quote}": ${it.q}` : it.q);
const answerText = (a: any) => (a?.points?.length ? a.points.join(" ") : a?.answer ?? "");

async function copyText(text: string) {
  try { await navigator.clipboard.writeText(text); return true; } catch {
    const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
    const ok = document.execCommand("copy"); ta.remove(); return ok;
  }
}

function CopyBtn({ text, label = "Copy", showLabel = false }: { text: () => string; label?: string; showLabel?: boolean }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className="msg-act" title={label} aria-label={label}
      onClick={async () => { if (await copyText(text())) { setDone(true); setTimeout(() => setDone(false), 1400); } }}>
      <Icon name={done ? "check" : "copy"} size={13} />{done ? "Copied" : showLabel ? "Copy" : null}
    </button>
  );
}

function Thinking() {
  const [k, setK] = useState(0);
  useEffect(() => { const t = setInterval(() => setK((x) => Math.min(x + 1, THINK.length - 1)), 900); return () => clearInterval(t); }, []);
  return (
    <div className="ak-think">
      {THINK.map((s, i) => (
        <div key={s} className={`ak-step ${i < k ? "done" : i === k ? "now" : ""}`}>
          <span className="ak-step-dot">{i < k ? <Icon name="check" size={10} /> : null}</span>{s}
        </div>
      ))}
    </div>
  );
}

function Chat({ initial, email, role, roleName }: { initial?: string; email: string; role?: string; roleName?: string }) {
  const [chats, setChats] = useState<Convo[]>(() => loadChats(email).map((c) => ({
    ...c, items: c.items.map((it) => (it.a || it.err ? it : { ...it, err: "This question was interrupted. Ask it again." })),
  })));
  const [activeId, setActiveId] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [quote, setQuote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<{ i: number; text: string } | null>(null);
  const [sel, setSel] = useState<{ text: string; x: number; y: number } | null>(null);
  const [caps, setCaps] = useState<any[]>([]);
  const list = useRef<HTMLDivElement | null>(null);
  const input = useRef<HTMLTextAreaElement | null>(null);
  const sent = useRef(false);
  const active = chats.find((c) => c.id === activeId) ?? null;
  const items = active?.items ?? [];

  useEffect(() => { saveChats(email, chats); }, [chats, email]);
  useEffect(() => { api<any>("/api/ask/capabilities").then((r) => setCaps(r.actions ?? [])).catch(() => setCaps([])); }, [role]);
  useEffect(() => {
    const el = input.current;
    if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 160)}px`; }
  }, [q]);

  const send = async (text: string, opts: { quote?: string | null; at?: number } = {}) => {
    if (!text.trim() || busy) return;
    const qt = opts.quote ?? null;
    setQ(""); setQuote(null); setSel(null); setEditing(null);
    setBusy(true);
    let id = activeId;
    let base: Item[] = active?.items ?? [];
    if (!id || !chats.some((c) => c.id === id)) {
      id = newId();
      base = [];
      const convo: Convo = { id, title: text.trim().slice(0, 80), ts: Date.now(), items: [] };
      setChats((cs) => [convo, ...cs]);
      setActiveId(id);
    }
    const keep = opts.at ?? base.length;
    const history = base.slice(0, keep).filter((x) => x.a).slice(-4).map((x) => ({ q: fullQuestion(x), a: answerText(x.a).slice(0, 600) }));
    const cid = id;
    const update = (fn: (its: Item[]) => Item[]) =>
      setChats((cs) => {
        const c = cs.find((x) => x.id === cid);
        if (!c) return cs;
        return [{ ...c, ts: Date.now(), items: fn(c.items) }, ...cs.filter((x) => x.id !== cid)];
      });
    const item: Item = { q: text.trim(), ...(qt ? { quote: qt } : {}) };
    update((its) => [...its.slice(0, keep), item]);
    try {
      const a = await post<any>("/api/ask", { question: fullQuestion(item), history });
      update((its) => its.map((x, i) => (i === its.length - 1 ? { ...x, a } : x)));
    } catch (e: any) {
      update((its) => its.map((x, i) => (i === its.length - 1 ? { ...x, err: e.message } : x)));
    }
    setBusy(false);
  };
  /** Patch one answer in the active chat (e.g. a drafted action that has now been posted or discarded). */
  const patch = (i: number, fn: (a: any) => any) =>
    setChats((cs) => cs.map((c) => (c.id !== activeId ? c : { ...c, items: c.items.map((x, j) => (j === i ? { ...x, a: fn(x.a) } : x)) })));

  useEffect(() => { if (initial && !sent.current) { sent.current = true; send(initial); } }, [initial]);
  useEffect(() => { const el = list.current; if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" }); }, [items.length, items[items.length - 1]?.a]);

  const remove = (id: string) => {
    setChats((cs) => cs.filter((c) => c.id !== id));
    if (id === activeId) setActiveId(null);
  };

  const onSelect = () => {
    const s = window.getSelection();
    const text = s?.toString().trim() ?? "";
    if (!s || !text || s.rangeCount === 0 || !list.current?.contains(s.anchorNode)) { setSel(null); return; }
    const r = s.getRangeAt(0).getBoundingClientRect();
    setSel({ text: text.slice(0, 300), x: r.left + r.width / 2, y: r.top });
  };
  useEffect(() => {
    const hide = () => setSel(null);
    const el = list.current;
    el?.addEventListener("scroll", hide);
    return () => el?.removeEventListener("scroll", hide);
  }, [activeId]);

  const askAbout = () => {
    if (!sel) return;
    setQuote(sel.text); setSel(null);
    window.getSelection()?.removeAllRanges();
    setTimeout(() => input.current?.focus(), 0);
  };
  const isAct = /^\s*(please\s+|can you\s+|could you\s+)?(raise|create|draft|make|open|book|schedule|plan|order|buy|purchase|request|put|add|place|reorder|expedite|arrange)\b/i.test(q);
  const questions = [...(ROLE_STARTERS[role ?? ""] ?? []).map((x) => ({ icon: "user", tag: "For your role", q: x })), ...STARTERS].slice(0, 6);

  return (
    <div className="ak">
      <aside className="ak-side">
        <button className="ak-new" onClick={() => { setActiveId(null); setTimeout(() => input.current?.focus(), 0); }} disabled={busy}>
          <Icon name="plus" size={14} /> New conversation
        </button>
        <div className="ak-side-h">History</div>
        <div className="ak-hist">
          {chats.length === 0 && <div className="muted" style={{ fontSize: 12, padding: "6px 8px" }}>Nothing yet. Your conversations stay on this device.</div>}
          {chats.map((c) => {
            const acted = c.items.some((x) => x.a?.proposal);
            return (
              <div key={c.id} className={`ak-hi ${c.id === activeId ? "on" : ""}`} role="button" tabIndex={0}
                onClick={() => !busy && setActiveId(c.id)} onKeyDown={(e) => e.key === "Enter" && !busy && setActiveId(c.id)}>
                <Icon name={acted ? "agents" : "chat"} size={13} />
                <div className="grow" style={{ minWidth: 0 }}>
                  <div className="ak-hi-t ellipsis" title={c.title}>{c.title}</div>
                  <div className="ak-hi-d">{when(c.ts)} · {c.items.length} {c.items.length === 1 ? "turn" : "turns"}</div>
                </div>
                <button className="ak-hi-x" onClick={(e) => { e.stopPropagation(); remove(c.id); }} aria-label="Delete conversation" title="Delete" disabled={busy}>
                  <Icon name="x" size={11} />
                </button>
              </div>
            );
          })}
        </div>
        {chats.length > 0 && (
          <button className="ak-clear" disabled={busy} onClick={() => { if (window.confirm("Delete all conversations on this device?")) { setChats([]); setActiveId(null); } }}>Clear history</button>
        )}
      </aside>

      <section className="ak-main">
        <div className="ak-scroll" ref={list} onMouseUp={onSelect} onKeyUp={onSelect}>
          {items.length === 0 && (
            <div className="ak-hello">
              <div className="ak-orb"><Icon name="spark" size={24} /></div>
              <h2>Good to see you{roleName ? `, ${roleName}` : ""}.</h2>
              <p>Ask about the plant, or tell KERNEL what to do.</p>
              <div className="ak-cols">
                <div>
                  <div className="ak-col-h"><Icon name="search" size={12} /> Ask</div>
                  <div className="ak-qs">
                    {questions.map((s) => (
                      <button key={s.q} type="button" className="ak-q" onClick={() => send(s.q)} disabled={busy}>
                        <span className="ak-q-ic"><Icon name={s.icon} size={13} /></span>
                        <span className="grow">{s.q}</span>
                        <Icon name="arrow" size={12} />
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="ak-col-h act"><Icon name="agents" size={12} /> Act <span>drafts a document · you confirm</span></div>
                  <div className="ak-acts">
                    {caps.map((c) => (
                      <button key={c.action_type} type="button" className={`ak-act ${c.can ? "" : "locked"}`} onClick={() => send(c.q)} disabled={busy}
                        title={c.can ? c.sap : "Your role can draft this, but not approve it"}>
                        <span className="ak-act-ic"><Icon name={ACT_ICON[c.action_type] ?? "agents"} size={15} /></span>
                        <span className="grow" style={{ minWidth: 0 }}>
                          <span className="ak-act-q">{c.q}</span>
                          <span className="ak-act-s">{c.sap}{c.can ? "" : " · needs an approver"}</span>
                        </span>
                        {!c.can && <Icon name="lock" size={12} />}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}
          {items.map((it, i) => (
            <div key={i} className="ak-turn">
              {editing?.i === i ? (
                <form className="q-edit" onSubmit={(e) => { e.preventDefault(); send(editing.text, { at: i, quote: it.quote }); }}>
                  <textarea className="input" autoFocus rows={2} value={editing.text} onChange={(e) => setEditing({ i, text: e.target.value })}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(editing.text, { at: i, quote: it.quote }); } if (e.key === "Escape") setEditing(null); }} />
                  <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
                    <button type="button" className="btn btn-sm" onClick={() => setEditing(null)}>Cancel</button>
                    <button type="submit" className="btn btn-sm btn-primary" disabled={busy || !editing.text.trim()}>Send</button>
                  </div>
                </form>
              ) : (
                <div className="ak-you">
                  <div className="ak-you-q">
                    {it.quote && <div className="q-quote">“{it.quote}”</div>}
                    {it.q}
                  </div>
                  <div className="msg-acts">
                    <CopyBtn text={() => it.q} label="Copy" />
                    <button type="button" className="msg-act" title="Edit and resend" aria-label="Edit" disabled={busy} onClick={() => setEditing({ i, text: it.q })}><Icon name="edit" size={13} /></button>
                  </div>
                </div>
              )}
              <div className="ak-ans">
                <div className={`ak-avatar ${it.a?.proposal ? "agent" : ""}`}><Icon name={it.a?.proposal ? "agents" : "spark"} size={14} /></div>
                <div className="ak-body">
                  {!it.a && !it.err && <Thinking />}
                  {it.err && <div className="error-box">{it.err}</div>}
                  {it.a && <Answer a={it.a} last={i === items.length - 1} busy={busy} onAsk={(t) => send(t)} onPatch={(fn) => patch(i, fn)} />}
                </div>
              </div>
            </div>
          ))}
        </div>

        {sel && (
          <button type="button" className="sel-ask" style={{ left: sel.x, top: sel.y }} onMouseDown={(e) => e.preventDefault()} onClick={askAbout}>
            <Icon name="chat" size={13} /> Ask about this
          </button>
        )}

        <form className="ak-composer" onSubmit={(e) => { e.preventDefault(); send(q, { quote }); }}>
          {quote && (
            <div className="composer-quote">
              <Icon name="chat" size={12} /><span className="ellipsis">“{quote}”</span>
              <button type="button" className="btn btn-ghost btn-sm" aria-label="Remove quote" onClick={() => setQuote(null)}><Icon name="x" size={12} /></button>
            </div>
          )}
          <div className={`ak-box ${isAct ? "act" : ""}`}>
            <span className="ak-mode">{isAct ? <><Icon name="agents" size={12} /> Act</> : <><Icon name="search" size={12} /> Ask</>}</span>
            <textarea ref={input} rows={1} className="composer-input" value={q} onChange={(e) => setQ(e.target.value)}
              placeholder={quote ? "Ask about the selected text…" : items.length ? "Follow up, or tell KERNEL what to do…" : "e.g. “Why was MFA-1 low on 9 Oct?” or “Raise a work order for MFA-1”"}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(q, { quote }); } }} />
            <button type="submit" className="ak-send" disabled={busy || !q.trim()} aria-label="Send"><Icon name={isAct ? "agents" : "send"} size={15} /></button>
          </div>
          <div className="composer-hint">Enter to send · Shift+Enter for a new line · Start with “Raise…”, “Order…” or “Schedule…” to draft an action</div>
        </form>
      </section>
    </div>
  );
}

const ABBR: Record<string, string> = { oee: "OEE", mtbf: "MTBF", mttr: "MTTR", ppm: "PPM", spm: "SPM", pct: "%", h: "(h)", qty: "qty", po: "PO", inr: "₹", "24h": "24h", a: "Availability", p: "Performance", q: "Quality", ts: "", no: "no." };
export const humanize = (k: string) =>
  k.split(/[_\s]+/).filter(Boolean).map((w, i) => ABBR[w.toLowerCase()] ?? (i === 0 ? w[0].toUpperCase() + w.slice(1) : w)).join(" ").replace(/ %/g, " %").trim();

const isoDay = /^\d{4}-\d{2}-\d{2}/;
const isoTime = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;
function xFormatter(rows: any[], x: string) {
  const vals = rows.map((r) => r[x]).filter((v) => v !== null && v !== undefined);
  if (vals.length && vals.every((v) => typeof v === "string" && isoDay.test(v))) {
    const monthly = vals.every((v: string) => v.slice(8, 10) === "01") && new Set(vals.map((v: string) => v.slice(0, 7))).size === vals.length;
    return (v: any) => (monthly ? mshort(v) : dshort(v));
  }
  if (vals.length && vals.every((v) => typeof v === "string" && /^\d{4}-\d{2}$/.test(v))) return (v: any) => mshort(`${v}-01`);
  return (v: any) => String(v ?? "—");
}
const valueFmt = (key: string) => (v: number) => (/pct$|_pct_|%/.test(key) ? `${num(v, 1)}%` : compact(v));
const cell = (v: any) => {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "number") return num(v, Number.isInteger(v) ? 0 : 1);
  if (typeof v === "string" && isoTime.test(v)) return `${dshort(v)} ${v.slice(11, 16)}`;
  if (typeof v === "string" && isoDay.test(v) && v.length === 10) return dshort(v);
  return String(v);
};
const PALETTE = ["#4B9BE0", "#8B7CF6", "#22C3A6", "#F2A541", "#E5566B", "#5BC0EB", "#FF8A5B", "#A0C5E3"];

function blocksToText(a: any): string {
  const rows: any[] = a.table?.rows ?? [];
  const out: string[] = [];
  for (const b of a.blocks ?? []) {
    if (b.type === "summary" || b.type === "next") out.push(b.type === "next" ? `Next step: ${b.text}` : b.text);
    if (b.type === "kpis") out.push(b.items.map((k: any) => `${k.label}: ${k.value}`).join("\n"));
    if (b.type === "points") out.push(b.items.map((p: string) => `• ${p}`).join("\n"));
    if (b.type === "table") out.push([b.columns.map(humanize).join("\t"), ...rows.map((r) => b.columns.map((c: string) => cell(r[c])).join("\t"))].join("\n"));
  }
  return out.length ? out.join("\n\n") : answerText(a);
}

function ChartBlock({ b, rows }: { b: any; rows: any[] }) {
  const xf = xFormatter(rows, b.x);
  const fmtY = valueFmt(b.y[0] ?? "");
  const yTitle = b.y.map(humanize).join(" / ");
  const data = rows.filter((r) => b.y.some((k: string) => typeof r[k] === "number"));
  const series = b.y.map((k: string, i: number) => ({ key: k, label: humanize(k), color: PALETTE[i % 4], dashed: k === "forecast" }));
  let body: ReactNode;
  if (b.kind === "pie") {
    const parts = data.slice(0, 8).map((r, i) => ({ label: String(xf(r[b.x])), value: +r[b.y[0]] || 0, color: PALETTE[i % PALETTE.length] }));
    const tot = parts.reduce((s, p) => s + p.value, 0) || 1;
    body = (
      <div className="pie-wrap">
        <Donut size={170} parts={parts} center={<><b style={{ fontSize: 15, color: "var(--text)" }}>{fmtY(tot)}</b><div style={{ fontSize: 10 }}>total</div></>} />
        <div className="pie-legend">
          {parts.map((p) => (
            <div key={p.label} className="row between" style={{ gap: 10 }}>
              <span className="row ellipsis" style={{ gap: 6, minWidth: 0 }}><i style={{ background: p.color }} /><span className="ellipsis" title={p.label}>{p.label}</span></span>
              <span className="mono">{fmtY(p.value)} · {Math.round((p.value / tot) * 100)}%</span>
            </div>
          ))}
        </div>
      </div>
    );
  } else if (b.kind === "hbar") {
    body = <HBars data={[...data].sort((p, q) => (+q[b.y[0]] || 0) - (+p[b.y[0]] || 0)).slice(0, 12)} label={b.x} value={b.y[0]} fmt={fmtY} color={PALETTE[0]} />;
  } else if (b.kind === "line") {
    body = <Lines data={data} x={b.x} xfmt={xf} fmt={fmtY} height={220} series={series} />;
  } else {
    body = <Bars data={data.slice(0, 20)} x={b.x} xfmt={xf} fmt={fmtY} height={220} series={series} />;
  }
  return (
    <div className="gen-block gen-chart">
      <div className="gen-title">{b.title || `${yTitle} by ${humanize(b.x).toLowerCase()}`}</div>
      {body}
      {series.length > 1 && b.kind !== "pie" && b.kind !== "hbar" && <div className="legend" style={{ marginTop: 6 }}>{series.map((s: any) => <span key={s.key}><i style={{ background: s.color }} />{s.label}</span>)}</div>}
    </div>
  );
}

const DOC_FIELDS: [string, string][] = [
  ["order_type", "Order type"], ["equipment", "Equipment"], ["functional_location", "Functional location"], ["main_work_center", "Work centre"],
  ["priority", "Priority"], ["basic_start", "Basic start"], ["material", "Material"], ["quantity", "Quantity (kg)"],
  ["delivery_date", "Delivery date"], ["fixed_vendor", "Vendor"], ["plant", "Plant"], ["machine", "Machine"], ["part_no", "Part"],
  ["gate", "Gate"], ["month", "Month"], ["crew", "Crew"], ["to_machine", "To machine"], ["from_machine", "From machine"],
];

function ActionDraft({ a, onPatch }: { a: any; onPatch: (fn: (a: any) => any) => void }) {
  const p = a.proposal;
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const doc = p.doc ?? {};
  const fields = DOC_FIELDS.filter(([k]) => doc[k] !== undefined && doc[k] !== null && doc[k] !== "").slice(0, 8);
  if (fields.length % 2) fields.pop();
  const confirm = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await post<any>("/api/agents/execute", { action: p.action, plan_date: p.plan_date });
      onPatch((x) => ({ ...x, executed: r.executed }));
    } catch (e: any) { setErr(e.message); }
    setBusy(false);
  };
  const state = a.executed ? "posted" : a.discarded ? "discarded" : "draft";
  return (
    <div className={`ak-draft s-${state}`}>
      <div className="ak-draft-h">
        <span className="ak-tcode mono">{(p.sap || "").split("·")[0].trim() || "DOC"}</span>
        <div className="grow" style={{ minWidth: 0 }}>
          <div className="ak-draft-t">{p.action.action}</div>
          <div className="ak-draft-s">{p.sap} · owner {p.owner}{p.action.short ? ` · ${p.action.short}` : ""}</div>
        </div>
        <span className={`ak-state ${state}`}>{state === "posted" ? "Posted" : state === "discarded" ? "Discarded" : "Draft"}</span>
      </div>
      <div className="ak-draft-b">
        <div>
          <div className="ak-lbl">Why KERNEL proposes it</div>
          <ul className="ak-ev">
            {p.evidence.map((e: string, i: number) => <li key={i}><Icon name="check" size={12} /><span>{e}</span></li>)}
          </ul>
        </div>
        <div>
          <div className="ak-lbl">Document preview</div>
          <dl className="ak-doc">
            {fields.map(([k, l]) => <div key={k}><dt>{l}</dt><dd className="mono">{typeof doc[k] === "number" ? num(doc[k]) : String(doc[k])}</dd></div>)}
            {doc.short_text && !doc.operations && <div className="wide"><dt>Short text</dt><dd>{doc.short_text}</dd></div>}
            {doc.operations?.[0] && <div className="wide"><dt>Operation 0010</dt><dd>{doc.operations[0].text} · {doc.operations[0].duration_min} min</dd></div>}
            {doc.checklist && <div className="wide"><dt>Checklist</dt><dd>{doc.checklist.length} checks · {doc.checklist[0]}…</dd></div>}
          </dl>
        </div>
      </div>
      <div className="ak-draft-f">
        <div className="ak-val">
          <span>{p.action_type === "pr" ? "Order value" : "Expected value"}</span>
          <b className="mono">{inr(p.value_inr)}</b>
        </div>
        <div className="ak-appr">
          <span>Approvers</span>
          <div className="row wrap" style={{ gap: 4 }}>{p.approvers.map((r: string) => <i key={r}>{r}</i>)}</div>
        </div>
        <span className="grow" />
        {state === "posted" && <DocChip doc={a.executed} />}
        {state === "discarded" && <span className="muted" style={{ fontSize: 12 }}>Nothing was posted.</span>}
        {state === "draft" && (p.can_approve ? (
          <div className="row" style={{ gap: 6 }}>
            <button className="btn btn-sm" onClick={() => onPatch((x) => ({ ...x, discarded: true }))} disabled={busy}>Discard</button>
            <button className="btn btn-sm btn-primary ak-go" onClick={confirm} disabled={busy}>
              <Icon name={busy ? "refresh" : "check"} size={13} /> {busy ? "Posting…" : "Confirm & post"}
            </button>
          </div>
        ) : <span className="ak-blocked"><Icon name="lock" size={12} /> {p.blocked}</span>)}
      </div>
      {state === "posted" && <div className="ak-posted-note"><Icon name="chat" size={12} /> {p.owner} notified (Teams, simulated) · shows in the Agent Council timeline and the Impact Ledger · SAP posting is simulated in this POC</div>}
      {err && <div className="crit" style={{ fontSize: 12, padding: "0 14px 12px" }}>{err}</div>}
    </div>
  );
}

function Answer({ a, last, busy, onAsk, onPatch }: { a: any; last: boolean; busy: boolean; onAsk: (q: string) => void; onPatch: (fn: (a: any) => any) => void }) {
  const rows: any[] = a.table?.rows ?? [];
  const r = ROUTE[a.route] ?? ROUTE.engine;
  if (a.proposal) {
    return (
      <div className="ak-a">
        <div className="ak-src"><Icon name={r.ic} size={11} /> {r.l}</div>
        <div className="ak-lead">{a.answer}</div>
        <ActionDraft a={a} onPatch={onPatch} />
      </div>
    );
  }
  const blocks: any[] = a.blocks?.length ? a.blocks : [{ type: "points", items: a.points?.length ? a.points : [a.answer] }];
  return (
    <div className="ak-a">
      <div className="ak-src"><Icon name={r.ic} size={11} /> {r.l}<AiChip mode={a.mode} />
        {a.resolved && <span className="ellipsis" style={{ maxWidth: 360 }} title={a.resolved}>· understood as “{a.resolved}”</span>}
      </div>
      {blocks.map((b, i) => {
        if (b.type === "summary") return <div key={i} className="ak-lead">{b.text}</div>;
        if (b.type === "next") return <div key={i} className="gen-next"><Icon name="arrow" size={13} /><span><b>Next step:</b> {b.text.replace(/^next step:\s*/i, "")}</span></div>;
        if (b.type === "points") return <ul key={i} className="answer-points">{b.items.map((p: string, j: number) => <li key={j} className={/^next step/i.test(p) ? "next" : ""}>{p}</li>)}</ul>;
        if (b.type === "kpis") return (
          <div key={i} className="gen-kpis">
            {b.items.map((k: any, j: number) => (
              <div key={j} className="gen-kpi" title={k.hint || undefined}>
                <div className="gen-kpi-l">{k.label}</div>
                <div className="gen-kpi-v">{k.value}</div>
                {k.hint && <div className="gen-kpi-h">{k.hint}</div>}
              </div>
            ))}
          </div>
        );
        if (b.type === "chart" && rows.length) return <ChartBlock key={i} b={b} rows={rows} />;
        if (b.type === "table" && rows.length) return (
          <div key={i} className="gen-block">
            {b.title && <div className="gen-title">{b.title} <span className="muted" style={{ fontWeight: 500 }}>· {rows.length} rows</span></div>}
            <Table rows={rows} max={320} cols={b.columns.map((k: string) => {
              const short = rows.every((r) => cell(r[k]).length <= 22);
              return { k, l: humanize(k), num: typeof rows[0][k] === "number", r: (r: any) => (short ? <span className="nowrap">{cell(r[k])}</span> : cell(r[k])) };
            })} />
          </div>
        );
        return null;
      })}
      <div className="ak-tools">
        <CopyBtn text={() => blocksToText(a)} label="Copy answer" showLabel />
        {a.sql && (
          <details className="sql-box">
            <summary><Icon name="database" size={12} /> The SQL KERNEL ran</summary>
            <pre>{a.sql}</pre>
          </details>
        )}
      </div>
      {last && (a.followups?.length > 0 || a.act_next) && (
        <div className="ak-follow">
          {a.act_next && <button type="button" className="act" disabled={busy} onClick={() => onAsk(a.act_next)}><Icon name="agents" size={12} /> {a.act_next}</button>}
          {(a.followups ?? []).map((f: string) => <button key={f} type="button" disabled={busy} onClick={() => onAsk(f)}>{f} <Icon name="arrow" size={11} /></button>)}
        </div>
      )}
    </div>
  );
}

export function Why({ machine: m0, date: d0 }: { machine?: string; date?: string }) {
  const meta = useApi<any>("/api/meta");
  const [machine, setMachine] = useState(m0 ?? "");
  const [date, setDate] = useState(d0 ?? "");
  const { data: w, loading } = useApi<any>(`/api/why${qs({ machine, date })}`);
  const machines = (meta.data?.machines ?? []).filter((x: any) => x.oee_mode === "full");
  return (
    <>
      <Card>
        <div className="row wrap">
          <Icon name="spark" /> <b>Causal Why-Engine</b>
          <span className="muted" style={{ fontSize: 12.5 }}>Picks the worst day automatically, or choose one. Compares it with every other day and converts each loss code into OEE points.</span>
          <span className="grow" />
          <select className="select" value={machine} onChange={(e) => { setMachine(e.target.value); setDate(""); }}>
            <option value="">Whole plant</option>
            {machines.map((x: any) => <option key={x.machine_no} value={x.machine_no}>{x.short}</option>)}
          </select>
          <input type="date" className="input" style={{ width: 170 }} min={meta.data?.window?.from} max={meta.data?.window?.to} value={date || w?.target?.date || ""} onChange={(e) => setDate(e.target.value)} />
        </div>
      </Card>
      {loading && !w ? <Loading rows={2} h={220} /> : w?.error ? <div className="error-box">{w.error}</div> : w && (
        <>
          <div className="grid g-4 stagger">
            <Kpi label={`OEE on ${dshort(w.target.date)}`} value={pct(w.target.oee)} color={oeeColor(w.target.oee)} delta={w.scope} />
            <Kpi label="Normal (other days)" value={pct(w.baseline.oee)} delta={`${w.baseline.days} days baseline`} />
            <Kpi label="Gap" value={`${num(w.gap_pts, 1)} pts`} color="var(--crit)" />
            <Kpi label="Explained by top drivers" value={`${num(w.explained_pts, 1)} pts`} color="var(--violet)" />
          </div>
          <Card className="brief"><div className="row" style={{ gap: 8, marginBottom: 6 }}><AiChip mode={w.mode} /></div><div style={{ fontSize: 14.5, lineHeight: 1.6 }}>{w.narrative}</div></Card>
          <div className="grid g-main">
            <Card title="Drivers of the drop" sub="OEE points lost vs a normal day" icon="loss">
              <HBars data={w.drivers} label="desc" value="oee_pts" fmt={(v) => `${v.toFixed(1)} pts`} color="#E5566B" sub={(r) => `${r.code} · +${num(r.delta)} ${r.unit}`} />
              {w.offsets.length > 0 && <div className="note" style={{ marginTop: 12 }}>Better than normal that day: {w.offsets.map((o: any) => `${o.desc} (${num(Math.abs(o.oee_pts), 1)} pts)`).join(", ")}</div>}
            </Card>
            <Card title="What if…" sub="Counterfactual: drivers held at their normal level" icon="target">
              <div className="col" style={{ gap: 10 }}>
                <div className="row between"><span className="muted">Actual</span><b className="mono" style={{ color: oeeColor(w.target.oee) }}>{pct(w.target.oee)}</b></div>
                {w.counterfactual.map((c: any, i: number) => (
                  <div key={i} className="row between" style={{ fontSize: 13 }}><span>+ fix {c.fix.replace(" at baseline", "")}</span><b className="mono good">{num(c.oee, 1)}%</b></div>
                ))}
                <div className="divider" />
                <div className="muted" style={{ fontSize: 12 }}>Evidence from the shop floor</div>
                {w.evidence.length ? w.evidence.map((e: string, i: number) => <div key={i} className="row" style={{ fontSize: 12.5 }}><Icon name="check" size={13} /> {e}</div>) : <span className="muted">—</span>}
              </div>
            </Card>
          </div>
          <Card title="OEE by day" sub="The analysed day is highlighted">
            <Bars data={w.trend} x="date" xfmt={dshort} height={200} fmt={(v) => `${Math.round(v * 100)}%`} series={[{ key: "oee", label: "OEE", color: "#4B9BE0" }]}
              highlight={(r) => r.date === w.target.date} onClick={(r) => setDate(r.date)} />
          </Card>
        </>
      )}
    </>
  );
}

export function Handover() {
  const meta = useApi<any>("/api/meta");
  const [date, setDate] = useState("");
  const [shift, setShift] = useState("S2");
  const { data: h, loading } = useApi<any>(`/api/handover${qs({ date, shift })}`);
  return (
    <>
      <Card>
        <div className="row wrap">
          <Icon name="clock" /> <b>AI shift handover</b>
          <span className="muted" style={{ fontSize: 12.5 }}>Written automatically at the end of every shift from that shift's loss entries.</span>
          <span className="grow" />
          <input type="date" className="input" style={{ width: 170 }} min={meta.data?.window?.from} max={meta.data?.window?.to} value={date || h?.date || ""} onChange={(e) => setDate(e.target.value)} />
          <div className="seg">{["S1", "S2", "S3"].map((s) => <button key={s} className={shift === s ? "on" : ""} onClick={() => setShift(s)}>{s}</button>)}</div>
        </div>
      </Card>
      {loading && !h ? <Loading rows={2} h={200} /> : h && (
        <div className="grid g-main">
          <Card title={`${dshort(h.date)} · ${h.shift} → ${h.next_shift}`} icon="chat" right={<AiChip mode={h.mode} />}>
            <div style={{ fontSize: 14.5, lineHeight: 1.65, whiteSpace: "pre-wrap" }}>{h.note}</div>
            <div className="grid g-4" style={{ gap: 10, marginTop: 14 }}>
              <Kpi label="OEE" value={pct(h.kpis.oee)} color={oeeColor(h.kpis.oee)} />
              <Kpi label="Good pcs" value={num(h.kpis.good)} />
              <Kpi label="Scrap" value={num(h.kpis.scrap)} color="var(--watch)" />
              <Kpi label="Availability" value={pct(h.kpis.a)} />
            </div>
            <div style={{ marginTop: 14 }}>
              <Table rows={h.machines} max={300} cols={[
                { k: "short", l: "Machine", r: (r) => <b>{r.short}</b> }, { k: "part_no", l: "Part" },
                { k: "oee", l: "OEE", num: true, r: (r) => <span style={{ color: oeeColor(r.oee) }}>{pct(r.oee)}</span> },
                { k: "good", l: "Good", num: true, r: (r) => num(r.good) }, { k: "top_loss", l: "Top loss" },
              ]} />
            </div>
          </Card>
          <div className="col" style={{ gap: 18 }}>
            <Card title="Open issues" icon="alert">
              {h.issues.length ? h.issues.map((x: string, i: number) => <div key={i} className="row" style={{ fontSize: 13, marginBottom: 6 }}><span className="crit">●</span> {x}</div>) : <div className="muted">No open issues</div>}
            </Card>
            <Card title={`Watch in ${h.next_shift}`} icon="eye">
              {h.risks.length ? h.risks.map((x: string, i: number) => <div key={i} className="row" style={{ fontSize: 13, marginBottom: 6 }}><span className="watch">●</span> {x}</div>) : <div className="muted">Nothing critical</div>}
            </Card>
          </div>
        </div>
      )}
    </>
  );
}
