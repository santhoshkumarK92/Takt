import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import type { PageProps } from "../App";
import type { User } from "../lib/api";
import { post, useApi } from "../lib/api";
import { inr, num } from "../lib/format";
import { AiChip } from "../components/ui";
import { Dial, Ring } from "../components/charts";
import { Sankey } from "../components/story-ui";
import { Icon } from "../components/Icon";
import type { PageKey } from "../components/Shell";

/* Morning Brief as "The KERN LIEBERS Times": one edition per role, laid out as a newspaper front page.

   ┌──────────────────────────── masthead ────────────────────────────┐
   │ LEAD STORY (headline)                     │ YOUR DECISIONS TODAY   │
   │ [dial photo] │ editor's paragraph         │  …up to three, ₹ each │
   │              │ GOOD NEWS (bright spots)   │                        │
   ├───────────── IN FIGURES (four numbers, ruled) ───────────────────┤
   │ MAIN CHART (role's own picture)           │ FORECAST · 72 HOURS    │
   ├─────────────────────────── ASK KERNEL AI ───────────────────────────┤

   Every fact has one home: the dial owns its metric, the paragraph only explains the dial and the opportunity,
   figures never repeat the dial, and the forecast never repeats a decision. Money is value to win back.
   No calendar dates (mock data). Role switching lives in the sidebar. */

type Go = (p?: string | null, prm?: Record<string, string>) => void;

const TONE: Record<string, string> = { good: "#16885a", watch: "#b86e0e", crit: "#c0392b", info: "#14233a" };
const greet = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; };
const edition = () => { const h = new Date().getHours(); return h < 12 ? "Morning edition" : h < 17 ? "Afternoon edition" : "Evening edition"; };
const d = (i: number) => ({ ["--d" as any]: `${i * 70}ms` }) as CSSProperties;

const fmtUnit = (v: number, unit?: string) =>
  unit === "inr" ? inr(v) : unit === "%" ? `${v}%` : unit === "min" ? `${num(v)} min` : unit === "h" ? `${num(v)} h`
    : unit === "pcs" ? `${num(v)} pcs` : unit === "days" ? `${num(v)} d` : num(v);

export default function Brief({ go, user }: PageProps) {
  // the role in the URL only keys the client cache, so a role switch never flashes another role's paper
  const { data: b, error, reload } = useApi<any>(`/api/brief/me?for=${encodeURIComponent(user.role)}`);
  const [signed, setSigned] = useState<Record<string, { busy?: boolean; doc?: string }>>({});
  const can = (p?: string | null) => !!p && user.pages.includes(p);
  const open: Go = (p, prm) => { if (p && can(p)) go(p as PageKey, prm); };

  const sign = async (nd: any) => {
    setSigned((v) => ({ ...v, [nd.key]: { busy: true } }));
    try {
      const r = await post<any>("/api/council/decide", { plan_date: b.plan_date, action_key: nd.key, decision: "approved", action: nd.item });
      setSigned((v) => ({ ...v, [nd.key]: { doc: r.executed?.doc_no ?? "Posted" } }));
    } catch (e: any) {
      setSigned((v) => { const n = { ...v }; delete n[nd.key]; return n; });
      alert(e.message);
    }
  };

  if (error && !b) return <div className="kt"><div className="error-box"><p>Today's edition could not be printed.</p><button className="btn" onClick={reload}>Try again</button></div></div>;
  if (!b) return null;

  const lead = b.lead;
  const g = b.gauge;
  const dec = b.decide ?? { items: [] };
  const openItems = (dec.items ?? []).filter((x: any) => !x.link && !x.done && !signed[x.key]?.doc).length;
  const forecast: any[] = b.forecast ?? [];
  return (
    <div className="kt">
      <Masthead b={b} user={user} />

      <div className="kt-paper kt-in" style={d(1)}>
        {/* ─── front page: lead story │ decisions ─── */}
        <div className="kt-row">
          <article className="kt-col kt-lead2">
            <span className="kt-colh">Lead story</span>
            <h1 className="kt-h1" onClick={() => open(lead?.page, lead?.params)}>
              {lead ? <>{lead.title}: <em>{lead.value}</em></> : "A steady night at the plant"}
            </h1>
            {lead?.sub && <p className="kt-deck">{lead.sub}</p>}
            <div className={`kt-lead-body ${g ? "" : "no-photo"}`}>
              {g && (
                <figure className="kt-photo">
                  <button className="kt-dial" onClick={() => open(g.page)} disabled={!g.page} aria-label={`Open ${g.label}`}>
                    <Dial value={g.value} target={g.target} size={230} label={g.label} />
                  </button>
                  {(g.rings ?? []).length > 0 && (
                    <div className="kt-rings">
                      {g.rings.map((r: any) => (
                        <span key={r.label}><Ring value={r.value} color={r.color} size={44} label={`${Math.round(r.value * 100)}`} /><small>{r.label}</small></span>
                      ))}
                    </div>
                  )}
                  <figcaption>{g.caption}</figcaption>
                </figure>
              )}
              <div className="kt-copy">
                <p className="kt-byline">From the KERNEL AI desk <AiChip mode={b.headline?.mode} /></p>
                <p className="kt-para">{b.headline?.text}</p>
                {(b.bright ?? []).length > 0 && (
                  <>
                    <span className="kt-subh">Good news</span>
                    <ul className="kt-goodlist">
                      {b.bright.map((x: any, i: number) => (
                        <li key={i} style={d(i)}>
                          <button onClick={() => open(x.page, x.params)} disabled={!can(x.page)}>
                            <b>{x.value}</b>
                            <span><strong>{x.title}</strong>{x.sub && <small>{x.sub}</small>}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            </div>
          </article>

          <aside className="kt-col kt-rule">
            <span className="kt-colh">{dec.title ?? "Your decisions today"}{openItems ? <span className="kt-count">{openItems}</span> : null}</span>
            {dec.sub && <p className="kt-colsub">{dec.sub}</p>}
            {(dec.items ?? []).length === 0 && <p className="kt-quiet"><Icon name="check" size={14} /> Nothing needs you this morning.</p>}
            <ol className="kt-dlist">
              {(dec.items ?? []).map((nd: any, i: number) => {
                const st = signed[nd.key];
                const doc = st?.doc ?? nd.done?.doc_no;
                return (
                  <li key={nd.key} className={doc ? "is-signed" : ""} style={{ ["--ac" as any]: nd.agent?.color ?? "#3080C3", ...d(i) }}>
                    <div className="kt-dl-top"><span className="kt-dl-ag">{nd.agent?.name ?? "KERNEL AI"}</span><b className="kt-dl-v">{nd.value}</b></div>
                    <button className="kt-dl-t" onClick={() => open(nd.page, nd.params)}>{nd.title}</button>
                    <span className="kt-dl-why">{nd.link ? nd.where : nd.evidence}</span>
                    <div className="kt-dl-f">
                      {doc ? <span className="kt-posted"><Icon name="check" size={12} /> {doc} sent to SAP</span>
                        : nd.link ? <button className="btn btn-sm" disabled={!can(nd.page)} onClick={() => open(nd.page, nd.params)}>{nd.verb} <Icon name="arrow" size={11} /></button>
                          : nd.can_approve && b.can_council
                            ? <button className="btn btn-primary btn-sm" disabled={st?.busy} onClick={() => sign(nd)}>
                                {st?.busy ? "Approving…" : String(nd.verb).toLowerCase() === "approve" ? "Approve" : `Approve · ${nd.verb}`}
                              </button>
                            : <span className="kt-lock"><Icon name="lock" size={11} /> {nd.signer} approves</span>}
                      {!nd.link && can(nd.page) && <button className="kt-link" onClick={() => open(nd.page, nd.params)}>Details</button>}
                    </div>
                  </li>
                );
              })}
            </ol>
            {b.can_council && dec.total > (dec.items ?? []).length && (
              <button className="kt-more" onClick={() => open("council")}>All {dec.total} in Agent Council <Icon name="arrow" size={11} /></button>
            )}
          </aside>
        </div>

        {/* ─── in figures ─── */}
        {(b.figures ?? []).length > 0 && (
          <div className="kt-row kt-figrow">
            <span className="kt-colh kt-span">In figures</span>
            <div className="kt-strip">
              {b.figures.map((v: any, i: number) => <Figure key={v.key} v={v} i={i} onOpen={() => open(v.page, v.params)} />)}
            </div>
          </div>
        )}

        {/* ─── main chart │ forecast ─── */}
        <div className={`kt-row ${forecast.length ? "" : "kt-row-1col"}`}>
          {b.chart && <MainChart c={b.chart} open={open} can={can} />}
          {forecast.length > 0 && (
            <aside className="kt-col kt-rule">
              <span className="kt-colh">Forecast · next 72 hours</span>
              <p className="kt-colsub">What KERNEL AI is keeping an eye on for you</p>
              <ul className="kt-flist">
                {forecast.map((r: any, i: number) => (
                  <li key={i} style={d(i)}>
                    <button onClick={() => open(r.page, r.params)} disabled={!can(r.page)}>
                      <span className="kt-fl-m" style={{ color: TONE[r.tone] ?? TONE.watch }}><b>{r.metric}</b><small>{r.metric_label}</small></span>
                      <span className="kt-fl-x"><strong>{r.title}</strong><small>{r.text}</small></span>
                    </button>
                  </li>
                ))}
              </ul>
            </aside>
          )}
        </div>

        <AskBox asks={b.asks ?? []} canAsk={can("ask")} go={go} />
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- building blocks */
function Masthead({ b, user }: { b: any; user: User }) {
  const [now, setNow] = useState(new Date());
  const [speaking, setSpeaking] = useState(false);
  useEffect(() => { const t = window.setInterval(() => setNow(new Date()), 1000); return () => window.clearInterval(t); }, []);
  useEffect(() => () => { try { window.speechSynthesis?.cancel(); } catch { /* no speech */ } }, []);
  const text: string = [b.lead ? `${b.lead.title}: ${b.lead.value}.` : "", b.headline?.text ?? ""].join(" ").trim();
  const listen = () => {
    const ss = window.speechSynthesis;
    if (!ss || !text) return;
    if (speaking) { ss.cancel(); setSpeaking(false); return; }
    const u = new SpeechSynthesisUtterance(`${greet()}, ${user.role_name}. Here is your edition of the KERN LIEBERS Times. ${text}`);
    const v = ss.getVoices().find((x) => x.lang === "en-IN") ?? ss.getVoices().find((x) => x.lang.startsWith("en"));
    if (v) u.voice = v;
    u.rate = 1.02;
    u.onend = () => setSpeaking(false);
    u.onerror = () => setSpeaking(false);
    ss.cancel(); ss.speak(u); setSpeaking(true);
  };
  return (
    <header className="kt-mast kt-in" style={d(0)}>
      <div className="kt-mast-top">
        <span className="kt-ed"><b>{user.role_name} edition</b></span>
        <span className="kt-mast-mid">{edition()} · Plant 3088</span>
        <span className="kt-mast-r">
          <span className="mono">{now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
          <button className={`kt-listen ${speaking ? "on" : ""}`} onClick={listen} disabled={!text} aria-label={speaking ? "Stop reading" : "Read my edition aloud"}>
            <span className="kt-eq" aria-hidden="true"><i /><i /><i /><i /></span>{speaking ? "Stop" : "Listen"}
          </button>
        </span>
      </div>
      <div className="kt-title" aria-label="The KERN LIEBERS Times">
        <span className="kt-title-the">The</span>
        <span className="kt-title-w">{"KERN LIEBERS".split("").map((c, i, arr) => <span key={i} style={{ animationDelay: `${120 + i * 45}ms`, backgroundPosition: `${Math.round((i / (arr.length - 1)) * 100)}% 0` }}>{c === " " ? " " : c}</span>)}</span>
        <span className="kt-title-w2">Times</span>
      </div>
      <div className="kt-mast-bot">
        <span className="kt-greet">{greet()}, <b>{user.role_name}</b></span>
      </div>
    </header>
  );
}

/** One number in the "In figures" strip: label, value, the change that matters, a small trend and what it means. */
function Figure({ v, i, onOpen }: { v: any; i: number; onOpen: () => void }) {
  return (
    <button className="kt-fg" style={{ ["--dc" as any]: TONE[v.tone] ?? TONE.info, ...d(i) }} onClick={onOpen} disabled={!v.page}>
      <span className="kt-fg-l">{v.label}</span>
      <span className="kt-fg-row">
        <b className="kt-fg-v">{v.value}</b>
        <Spark xs={v.spark ?? []} kind={v.spark_kind} target={v.target} />
      </span>
      {v.delta && <span className={`kt-fig-d ${v.delta_good ? "up" : "dn"}`}>{v.delta}</span>}
      <small>{v.sub}</small>
    </button>
  );
}

/** A small trend: bars or a line, drawn in on load. Nothing at all when there is no trend to show. */
function Spark({ xs, kind, target }: { xs: number[]; kind?: string; target?: number | null }) {
  const vals = xs.filter((x) => typeof x === "number" && Number.isFinite(x));
  if (vals.length < 2) return null;
  if (kind === "bars") {
    const mx = Math.max(...vals, target ?? 0) || 1;
    return (
      <span className="kt-spark bars" aria-hidden="true">
        {vals.slice(0, 18).map((x, i) => <i key={i} style={{ height: `${Math.max(8, (x / mx) * 100)}%`, animationDelay: `${i * 40}ms` }} />)}
      </span>
    );
  }
  const mx = Math.max(...vals, target ?? -Infinity), mn = Math.min(...vals, target ?? Infinity) * 0.96;
  const W = 120, H = 34;
  const y = (x: number) => (H - 3 - ((x - mn) / (mx - mn || 1)) * (H - 6)).toFixed(1);
  const pts = vals.map((x, i) => `${((i * W) / (vals.length - 1)).toFixed(1)},${y(x)}`).join(" ");
  return (
    <svg className="kt-spark line" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
      {target != null && <line x1="0" x2={W} y1={y(target)} y2={y(target)} className="kt-mini-t" vectorEffect="non-scaling-stroke" />}
      <polyline points={pts} pathLength={1} className="kt-mini-l" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** The role's main picture. Plant head: the ₹ flow (with a Top-5 view); other roles: their own breakdown. */
function MainChart({ c, open, can }: { c: any; open: Go; can: (p?: string | null) => boolean }) {
  const [view, setView] = useState<"flow" | "top">("flow");
  return (
    <section className="kt-col">
      <div className="kt-colh-row">
        <span className="kt-colh">{c.title}</span>
        <span className="kt-chart-r">
          {c.kind === "sankey" && (
            <span className="kt-toggle" role="tablist" aria-label="Chart view">
              <button role="tab" aria-selected={view === "flow"} className={view === "flow" ? "on" : ""} onClick={() => setView("flow")}>Flow</button>
              <button role="tab" aria-selected={view === "top"} className={view === "top" ? "on" : ""} onClick={() => setView("top")}>Top 5</button>
            </span>
          )}
          {can(c.page) && <button className="kt-more" onClick={() => open(c.page)}>Open <Icon name="arrow" size={11} /></button>}
        </span>
      </div>
      {c.sub && <p className="kt-colsub">{c.sub}</p>}
      {c.kind === "sankey" && view === "flow" && <div className="kt-sankey"><Sankey nodes={c.nodes} links={c.links} height={300} /></div>}
      {((c.kind === "sankey" && view === "top") || c.kind === "bars") && <HBars items={c.items ?? []} unit={c.unit} />}
      {c.kind === "months" && <Months items={c.items ?? []} />}
      {c.kind === "cover" && <Cover items={c.items ?? []} />}
    </section>
  );
}

function HBars({ items, unit }: { items: any[]; unit?: string }) {
  const mx = Math.max(...items.map((x) => x.value || 0), unit === "%" ? 100 : 0) || 1;
  if (!items.length) return <p className="kt-quiet">Nothing to show yet.</p>;
  return (
    <ul className="kt-hb rank">
      {items.map((x, i) => (
        <li key={i} style={d(i)}>
          <span className="kt-hb-l" title={x.label}>{x.label}</span>
          <span className="kt-hb-t"><i style={{ width: `${Math.max(2, (x.value / mx) * 100)}%` }} /></span>
          <b className="kt-hb-v">{fmtUnit(x.value, unit)}</b>
          {x.note && <small className="kt-hb-n">{x.note}</small>}
        </li>
      ))}
    </ul>
  );
}

/** Hours needed per month against hours available. */
function Months({ items }: { items: any[] }) {
  const mx = Math.max(...items.map((x) => Math.max(x.need || 0, x.avail || 0))) || 1;
  return (
    <ul className="kt-hb">
      {items.map((x, i) => {
        const over = x.avail && x.need > x.avail;
        return (
          <li key={i} style={d(i)} className={over ? "over" : ""}>
            <span className="kt-hb-l">{x.label}</span>
            <span className="kt-hb-t">
              <i style={{ width: `${(x.need / mx) * 100}%` }} />
              <em className="kt-hb-tick" style={{ left: `${(x.avail / mx) * 100}%` }} title="Hours available" />
            </span>
            <b className="kt-hb-v">{x.load != null ? `${Math.round(x.load * 100)}%` : "—"}</b>
            <small className="kt-hb-n">{num(x.need)} h needed of {num(x.avail)} h available</small>
          </li>
        );
      })}
    </ul>
  );
}

/** How long each coil lasts against how long a new order takes to arrive. */
function Cover({ items }: { items: any[] }) {
  const mx = Math.max(...items.map((x) => Math.max(x.cover || 0, x.lead || 0))) * 1.05 || 1;
  return (
    <ul className="kt-hb">
      {items.map((x, i) => {
        const short = x.cover < x.lead;
        const gap = x.lead - x.cover;
        return (
          <li key={i} style={d(i)} className={short ? "over" : "ok"}>
            <span className="kt-hb-l" title={x.label}>{x.label}</span>
            <span className="kt-hb-t">
              <i style={{ width: `${(x.cover / mx) * 100}%` }} />
              <em className="kt-hb-tick" style={{ left: `${(x.lead / mx) * 100}%` }} title="Supplier lead time" />
            </span>
            <b className="kt-hb-v">{x.cover} d</b>
            <small className="kt-hb-n">{short ? `Runs out ${gap} day${gap === 1 ? "" : "s"} before a new order lands` : `Lasts past the ${x.lead}-day lead time`}</small>
          </li>
        );
      })}
    </ul>
  );
}

function AskBox({ asks, canAsk, go }: { asks: string[]; canAsk: boolean; go: PageProps["go"] }) {
  const [q, setQ] = useState("");
  if (!canAsk) return null;
  return (
    <div className="kt-row kt-askrow">
      <div className="kt-letters">
        <span className="kt-colh">Ask KERNEL AI</span>
        <form onSubmit={(e) => { e.preventDefault(); if (q.trim()) go("ask", { q: q.trim() }); }}>
          <Icon name="chat" size={16} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={asks[0] ?? "Ask about your plant"} aria-label="Ask KERNEL AI" />
          <button className="btn btn-primary btn-sm" type="submit">Ask <Icon name="send" size={12} /></button>
        </form>
        <div className="kt-asks">{asks.map((a) => <button key={a} onClick={() => go("ask", { q: a })}>{a}</button>)}</div>
      </div>
    </div>
  );
}

/** Loading state. */