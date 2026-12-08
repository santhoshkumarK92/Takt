import { useEffect, useRef, useState, type ReactNode } from "react";
import type { PageProps } from "../App";
import { api, post, qs, session, useApi } from "../lib/api";
import { compact, dshort, inr, mshort, num, oeeColor, pct } from "../lib/format";
import { AiChip, Card, Kpi, Loading, Table } from "../components/ui";
import { Bars, Donut, HBars, Lines } from "../components/charts";
import { Icon } from "../components/Icon";
import { ChapterIntro, DocChip } from "../components/story-ui";
import { MethodTag, type Method } from "../components/method";

export default function Ask({ params, user }: PageProps) {
  return (
    <>
      <ChapterIntro kicker="Chapter 4 · Act — ask it, tell it, or have it write the document" right={<span className="muted" style={{ fontSize: 12 }}>Answers come from the plant data · actions need your confirmation</span>} />
      <Chat initial={params.q} email={user.email} role={user.role} roleName={user.role_name} />
    </>
  );
}

const ACT_ICON: Record<string, string> = { regrind: "tool", pm: "wrench", pr: "box", first_off: "shield", sunday: "calendar", move: "arrow",
  watch: "eye", notify: "send", spares: "box", transfer: "copy", recipe: "edit", report: "layers" };
const API_BASE = (import.meta as any).env?.VITE_API_BASE ?? "";

/** Generated documents are behind the login: fetch with the token, then hand the browser a file. */
async function downloadDoc(doc: any) {
  const r = await fetch(API_BASE + doc.url, { headers: { Authorization: `Bearer ${session.token ?? ""}` } });
  if (!r.ok) throw new Error(r.status === 404 ? "This document has expired — ask for it again." : r.statusText);
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url; a.download = doc.filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

const ROUTE: Record<string, { l: string; ic: string }> = {
  engine: { l: "KERNEL AI analytics engine", ic: "cpu" }, "text-to-sql": { l: "SQL on the plant data", ic: "database" },
  "tool-life-model": { l: "Tool-life model", ic: "tool" }, "forecast-model": { l: "Forecast model", ic: "trend" },
  "why-engine": { l: "Why-Engine", ic: "spark" }, "capacity-model": { l: "Capacity model", ic: "factory" },
  "inventory-model": { l: "Inventory model", ic: "coil" }, "agent-action": { l: "Agent · drafted for approval", ic: "agents" },
  document: { l: "Agent · document", ic: "layers" },
};
const METHOD: Record<string, Method> = {
  engine: "analytics", "text-to-sql": "analytics", "why-engine": "analytics", "tool-life-model": "ml", "forecast-model": "ml",
  "capacity-model": "optimiser", "inventory-model": "simulation", "agent-action": "agent", document: "agent",
};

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
  return <div className="ak-dots" role="status" aria-label="KERNEL AI is thinking"><i /><i /><i /></div>;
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
  const [lib, setLib] = useState<any>(null);
  const [libOpen, setLibOpen] = useState<boolean>(() => localStorage.getItem("kernel.askLib2") === "open");
  const toggleLib = () => setLibOpen((v) => { localStorage.setItem("kernel.askLib2", v ? "closed" : "open"); return !v; });
  const list = useRef<HTMLDivElement | null>(null);
  const lastTurn = useRef<HTMLDivElement | null>(null);
  const input = useRef<HTMLTextAreaElement | null>(null);
  const sent = useRef(false);
  const active = chats.find((c) => c.id === activeId) ?? null;
  const items = active?.items ?? [];

  useEffect(() => { saveChats(email, chats); }, [chats, email]);
  useEffect(() => { api<any>("/api/ask/library").then(setLib).catch(() => setLib(null)); }, [role]);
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
  // a new question scrolls to the bottom; when its answer arrives, scroll to the START of that turn so it reads top-down
  const lastDone = !!(items[items.length - 1]?.a || items[items.length - 1]?.err);
  useEffect(() => {
    const el = list.current;
    if (!el) return;
    if (lastDone && lastTurn.current) el.scrollTo({ top: lastTurn.current.offsetTop - 12, behavior: "smooth" });
    else el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [items.length, lastDone]);

  /** Prompt library and chips put the text in the box — the user edits it, then sends. */
  const insert = (text: string) => {
    setQ(text); setSel(null);
    setTimeout(() => { const el = input.current; if (el) { el.focus(); el.setSelectionRange(text.length, text.length); } }, 0);
  };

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
  const isDoc = /\b(pdf|excel|xlsx|spreadsheet|report|export|download)\b/i.test(q) && !/^\s*(what|which|why|how|when|where|who|is|are|show|list)\b/i.test(q);
  const isAct = isDoc || /^\s*(please\s+|can you\s+|could you\s+|kindly\s+)?(raise|create|draft|make|open|book|schedule|plan|order|buy|purchase|request|put|add|place|reorder|expedite|arrange|move|reserve|copy|start|alert|send|notify|tell|watch|revise|give|export|generate|write|prepare)\b/i.test(q);
  const last = items[items.length - 1]?.a;

  return (
    <div className={`ak v2 ${libOpen ? "" : "lib-off"}`}>
      <aside className="ak-side">
        <button className="ak-new" onClick={() => { setActiveId(null); setTimeout(() => input.current?.focus(), 0); }} disabled={busy}>
          <Icon name="plus" size={14} /> New conversation
        </button>
        <button type="button" className={`ak-new ak-libbtn ${libOpen ? "on" : ""}`} onClick={toggleLib} aria-pressed={libOpen}>
          <Icon name="layers" size={14} /> {libOpen ? "Hide prompt library" : "Prompt library"}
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
              <p>Ask about the plant, tell KERNEL AI what to do, or have it write a PDF or Excel file.<br />Pick any idea — it lands in the box so you can change it before sending.</p>
              <div className="ak-ideas">
                {(lib?.mine ?? []).slice(0, 6).map((x: any) => (
                  <button key={x.q} type="button" className={`ak-idea k-${x.kind}`} onClick={() => send(x.q)} disabled={busy}>
                    <span className="ak-q-ic"><Icon name={x.kind === "act" ? ACT_ICON[x.action_type] ?? "agents" : x.icon ?? "search"} size={13} /></span>
                    <span className="grow">{x.q}</span>
                    <span className="ak-idea-k">{x.kind === "act" ? "Act" : x.kind === "doc" ? (x.format === "pdf" ? "PDF" : "Excel") : "Ask"}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {items.map((it, i) => (
            <div key={i} className="ak-turn" ref={i === items.length - 1 ? lastTurn : undefined}>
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
                  {it.a && <Answer a={it.a} q={fullQuestion(it)} last={i === items.length - 1} busy={busy} onAsk={(t) => send(t)} onPatch={(fn) => patch(i, fn)} />}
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
            <span className="ak-mode">{isDoc ? <><Icon name="layers" size={12} /> Document</> : isAct ? <><Icon name="agents" size={12} /> Act</> : <><Icon name="search" size={12} /> Ask</>}</span>
            <textarea ref={input} rows={1} className="composer-input" value={q} onChange={(e) => setQ(e.target.value)}
              placeholder={quote ? "Ask about the selected text…" : items.length ? "Follow up, tell KERNEL AI what to do, or ask for a PDF / Excel…" : "Ask a question, give an instruction, or ask for a document…"}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(q, { quote }); } }} />
            <button type="submit" className="ak-send" disabled={busy || !q.trim()} aria-label="Send"><Icon name={isAct ? "agents" : "send"} size={15} /></button>
          </div>
          <div className="composer-hint">Enter to send · Shift+Enter for a new line · “Raise…”, “Order…”, “Alert me…” draft an action · “… as a PDF / in Excel” writes a document</div>
        </form>
      </section>

      {libOpen
        ? <Library lib={lib} onPick={(t) => send(t)} onClose={toggleLib} busy={busy} />
        : <button type="button" className="ak-lib-open" onClick={toggleLib} aria-label="Open prompt library" title="Open prompt library"><Icon name="layers" size={13} /> Prompts</button>}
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
  ["metric", "Watches"], ["condition", "Alert when"], ["notify", "Notifies"], ["channel", "Channel"], ["to", "To"], ["subject", "Subject"],
  ["sap_tcode", "Transaction"], ["movement_type", "Movement type"], ["requirement_date", "Needed on"], ["cost_center", "Cost centre"],
  ["type", "Document"], ["due", "Review on"], ["qty_pcs", "Quantity (pcs)"], ["approver", "Approver"],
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
          <div className="ak-lbl">Why KERNEL AI proposes it</div>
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
            {doc.items?.length > 0 && <div className="wide"><dt>Items</dt><dd>{doc.items.map((x: any) => `${x.qty ?? 1} × ${x.part}`).join(" · ")}</dd></div>}
            {doc.steps?.length > 0 && <div className="wide"><dt>Steps</dt><dd>{doc.steps.join(" → ")}</dd></div>}
            {doc.new_values && <div className="wide"><dt>New recipe</dt><dd>{Object.entries(doc.new_values).map(([k, v]) => `${humanize(k)} ${v}`).join(" · ")}</dd></div>}
            {doc.body && <div className="wide"><dt>Message</dt><dd>{doc.body}</dd></div>}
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

function Answer({ a, q, last, busy, onAsk, onPatch }: { a: any; q: string; last: boolean; busy: boolean; onAsk: (q: string) => void; onPatch: (fn: (a: any) => any) => void }) {
  const rows: any[] = a.table?.rows ?? [];
  const r = ROUTE[a.route] ?? ROUTE.engine;
  const m = METHOD[a.route] ?? "analytics";
  if (a.document) {
    return (
      <div className="ak-a">
        <div className="ak-src"><Icon name={r.ic} size={11} /> {r.l}<MethodTag m="agent" /></div>
        <div className="ak-lead">{a.answer}</div>
        <DocCard doc={a.document} />
      </div>
    );
  }
  if (a.proposal) {
    return (
      <div className="ak-a">
        <div className="ak-src"><Icon name={r.ic} size={11} /> {r.l}<MethodTag m="agent" /></div>
        <div className="ak-lead">{a.answer}</div>
        <ActionDraft a={a} onPatch={onPatch} />
      </div>
    );
  }
  const blocks: any[] = a.blocks?.length ? a.blocks : [{ type: "points", items: a.points?.length ? a.points : [a.answer] }];
  return (
    <div className="ak-a">
      <div className="ak-src"><Icon name={r.ic} size={11} /> {r.l}<MethodTag m={m} /><AiChip mode={a.mode} />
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
        {a.route !== "agent-action" && <ExportBtns a={a} q={q} onPatch={onPatch} />}
        {a.sql && (
          <details className="sql-box">
            <summary><Icon name="database" size={12} /> The SQL KERNEL AI ran</summary>
            <pre>{a.sql}</pre>
          </details>
        )}
      </div>
      {a.exported && <DocCard doc={a.exported} />}
      {last && (a.followups?.length > 0 || a.act_next) && (
        <div className="ak-follow">
          {a.act_next && <button type="button" className="act" disabled={busy} onClick={() => onAsk(a.act_next)}><Icon name="agents" size={12} /> {a.act_next}</button>}
          {(a.followups ?? []).map((f: string) => <button key={f} type="button" disabled={busy} onClick={() => onAsk(f)}>{f} <Icon name="arrow" size={11} /></button>)}
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- prompt library (right) */
function Library({ lib, onPick, onClose, busy }: { lib: any; onPick: (q: string) => void; onClose: () => void; busy: boolean }) {
  const [tab, setTab] = useState<"mine" | "ask" | "act" | "docs">("mine");
  const rows: any[] = lib ? lib[tab] ?? [] : [];
  return (
    <aside className="ak-lib">
      <div className="ak-lib-h"><Icon name="layers" size={13} /> Prompt library<button type="button" className="ak-lib-x" onClick={onClose} aria-label="Close prompt library" title="Close"><Icon name="x" size={13} /></button></div>
      <div className="ak-lib-tabs" role="tablist">
        {([["mine", "For you"], ["ask", "Ask"], ["act", "Act"], ["docs", "Documents"]] as const).map(([k, l]) => (
          <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k as any)} role="tab" aria-selected={tab === k}>{l}</button>
        ))}
      </div>
      <p className="ak-lib-tip">Click a prompt to run it straight away.</p>
      <div className="ak-lib-list">
        {!lib && <Loading h={60} rows={4} />}
        {rows.map((x: any) => {
          const kind = x.kind ?? (tab === "act" ? "act" : tab === "docs" ? "doc" : "ask");
          return (
            <button key={x.q} type="button" className={`ak-lib-i k-${kind} ${x.can === false ? "locked" : ""}`} onClick={() => onPick(x.q)} disabled={busy}
              title={x.can === false ? "Your role can draft this; an approver posts it" : x.sap ?? ""}>
              <span className="ak-lib-ic"><Icon name={kind === "act" ? ACT_ICON[x.action_type] ?? "agents" : kind === "doc" ? "layers" : x.icon ?? "search"} size={13} /></span>
              <span className="grow">
                <span className="ak-lib-q">{x.q}</span>
                <span className="ak-lib-s">{kind === "act" ? `${x.sap}${x.can === false ? " · needs an approver" : ""}` : kind === "doc" ? (x.format === "pdf" ? "PDF document" : "Excel workbook") : x.tag}</span>
              </span>
              <Icon name="send" size={11} />
            </button>
          );
        })}
      </div>
    </aside>
  );
}

function DocCard({ doc }: { doc: any }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const get = async () => { setBusy(true); setErr(null); try { await downloadDoc(doc); } catch (e: any) { setErr(e.message); } setBusy(false); };
  const kb = doc.size ? `${Math.max(1, Math.round(doc.size / 1024))} KB` : "";
  return (
    <div className={`ak-docf f-${doc.format}`}>
      <span className="ak-docf-ic">{doc.format === "pdf" ? "PDF" : "XLS"}</span>
      <div className="grow" style={{ minWidth: 0 }}>
        <div className="ak-docf-t ellipsis" title={doc.filename}>{doc.filename}</div>
        <div className="ak-docf-s">{kb}{doc.sections?.length ? ` · ${doc.sections.length} sections` : ""}{doc.rows ? ` · ${num(doc.rows)} rows` : ""}{doc.doc_no ? ` · logged as ${doc.doc_no}` : ""}</div>
        {err && <div className="crit" style={{ fontSize: 11.5 }}>{err}</div>}
      </div>
      <button type="button" className="btn btn-primary btn-sm" onClick={get} disabled={busy}><Icon name="arrow" size={12} /> {busy ? "Preparing…" : "Download"}</button>
    </div>
  );
}

function ExportBtns({ a, q, onPatch }: { a: any; q: string; onPatch: (fn: (a: any) => any) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const go = async (format: "pdf" | "xlsx") => {
    setBusy(format);
    try {
      const r = await post<any>("/api/ask/export", { answer: { blocks: a.blocks, points: a.points, answer: a.answer, table: a.table }, question: q, format });
      onPatch((x) => ({ ...x, exported: r.document }));
    } catch { /* the DocCard shows errors on download */ }
    setBusy(null);
  };
  return (
    <>
      <button type="button" className="msg-act" onClick={() => go("pdf")} disabled={!!busy} title="Save this answer as a PDF"><Icon name="layers" size={13} />{busy === "pdf" ? "Making…" : "PDF"}</button>
      {(a.table?.rows?.length ?? 0) > 0 && <button type="button" className="msg-act" onClick={() => go("xlsx")} disabled={!!busy} title="Save this answer's table as Excel"><Icon name="layers" size={13} />{busy === "xlsx" ? "Making…" : "Excel"}</button>}
    </>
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
