import { useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import type { PageProps } from "../App";
import type { User } from "../lib/api";
import { post, session, useApi } from "../lib/api";
import { pct } from "../lib/format";
import { AiChip } from "../components/ui";
import { Dial, Ring } from "../components/charts";
import { Sankey } from "../components/story-ui";
import { Icon } from "../components/Icon";
import type { PageKey } from "../components/Shell";

/* Morning Brief as a newspaper: "The KERNEL Times", one edition per role, written overnight by five agents.
   Every section is a chart first and a line of text second, and every section opens the page behind it.
   No calendar dates anywhere: the demo is pitched on mock data. */

type Go = (p?: string | null, prm?: Record<string, string>) => void;

const EDITIONS = [
  { code: "plant_head", name: "Plant Head" }, { code: "supervisor", name: "Production Supervisor" },
  { code: "maintenance", name: "Maintenance" }, { code: "quality", name: "Quality" },
  { code: "planning", name: "Planning (PPC)" }, { code: "stores", name: "Stores / Purchase" }, { code: "admin", name: "Administrator" },
];
const DESK: Record<string, string> = {
  production: "#3080C3", maintenance: "#F2A541", tools: "#E07B39", quality: "#22A06B", sales: "#8B7CF6",
  capacity: "#1BA39C", stores: "#0EA5C6", system: "#64748B",
};
/** Which desk files the lead story, from the page it links to. */
const LEAD_DESK: Record<string, [string, string]> = {
  oee: ["production", "Production"], losses: ["production", "Production"], breakdowns: ["maintenance", "Maintenance"],
  tools: ["tools", "Tool room"], scrap: ["quality", "Quality"], forecast: ["sales", "Sales & demand"],
  capacity: ["capacity", "Capacity"], inventory: ["stores", "Stores"], trust: ["system", "KERNEL system"],
};
const greet = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; };
const edition = () => { const h = new Date().getHours(); return h < 12 ? "Morning edition" : h < 17 ? "Afternoon edition" : "Evening edition"; };
const d = (i: number) => ({ ["--d" as any]: `${i * 70}ms` }) as CSSProperties;

export default function Brief({ go, user }: PageProps) {
  // the role in the URL only keys the client cache, so switching "view as" never flashes another role's paper
  const { data: b, error, reload } = useApi<any>(`/api/brief/me?for=${encodeURIComponent(user.role)}`);
  const s = useApi<any>("/api/pulse/brief").data;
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

  if (error && !b) return <div className="kt"><div className="kt-press"><p>Today's edition could not be printed.</p><button className="btn" onClick={reload}>Try again</button></div></div>;
  if (!b) return <Press />;

  const lead = b.good?.[0];
  const leadDesk = LEAD_DESK[lead?.page ?? "oee"] ?? LEAD_DESK.oee;
  const k = b.kpis ?? {};
  return (
    <div className="kt">
      <Masthead b={b} user={user} open={open} />
      <Ticker items={b.ticker ?? []} open={open} />

      {/* ─── front page: lead story + right rail ─── */}
      <div className="kt-front">
        <article className="kt-lead kt-in" style={d(1)}>
          <span className="kt-kicker" style={{ ["--kc" as any]: DESK[leadDesk[0]] }}>Lead story · {leadDesk[1]}</span>
          <h1 className="kt-h1" onClick={() => open(lead?.page ?? "oee", lead?.params)}>
            {lead ? <>{lead.title}: <em>{lead.value}</em></> : "A steady night at the plant"}
          </h1>
          <Standfirst b={b} />
          <div className="kt-lead-vis">
            <button className="kt-dial" onClick={() => open("oee")} aria-label="Open Shop Floor">
              <Dial value={k.oee ?? 0} target={k.oee_target ?? 0.75} size={208} label="Plant OEE" />
              <div className="kt-rings">
                {([["Availability", k.a, "#3080C3"], ["Speed", k.p, "#F2A541"], ["Quality", k.q, "#22A06B"]] as [string, number, string][]).filter(([, v]) => Number.isFinite(v)).map(([l, v, c]) => (
                  <span key={l}><Ring value={v} color={c} size={44} label={`${Math.round(v * 100)}`} /><small>{l}</small></span>
                ))}
              </div>
            </button>
            <TrendStory trend={(b.trend ?? []).filter((x: any) => Number.isFinite(x))} target={k.oee_target ?? 0.75} onOpen={() => open("oee")} />
          </div>
        </article>

        <aside className="kt-rail">
          <Section title="Needs your signature" n={b.need?.filter((x: any) => !x.link).length || undefined} color="#E5484D" i={2}>
            {(b.need ?? []).length === 0 && <p className="kt-quiet"><Icon name="check" size={14} /> Nothing needs you this morning.</p>}
            <div className="kt-sign">
              {(b.need ?? []).map((nd: any) => {
                const st = signed[nd.key];
                const doc = st?.doc ?? nd.done?.doc_no;
                return (
                  <div key={nd.key} className={`kt-deal ${doc ? "is-signed" : ""}`} style={{ ["--ac" as any]: nd.agent?.color ?? "#3080C3" }}>
                    <div className="kt-deal-top">
                      <span className="kt-deal-ag">{nd.agent?.name ?? "KERNEL"}</span>
                      <b className="kt-deal-v">{nd.value}</b>
                    </div>
                    <button className="kt-deal-t" onClick={() => open(nd.page, nd.params)}>{nd.title}</button>
                    <span className="kt-deal-why">{nd.evidence}</span>
                    <div className="kt-deal-f">
                      {doc ? <span className="kt-posted"><Icon name="check" size={12} /> {doc} sent to SAP</span>
                        : nd.link ? <button className="btn btn-sm" onClick={() => open(nd.page, nd.params)}>{nd.verb} <Icon name="arrow" size={11} /></button>
                          : nd.can_approve && b.can_council
                            ? <button className="btn btn-primary btn-sm" disabled={st?.busy} onClick={() => sign(nd)}>{st?.busy ? "Signing…" : `Sign · ${nd.verb}`}</button>
                            : <span className="kt-lock"><Icon name="lock" size={11} /> {nd.dept} signs</span>}
                      {!nd.link && can(nd.page) && <button className="kt-link" onClick={() => open(nd.page, nd.params)}>Details</button>}
                    </div>
                    {doc && <span className="kt-stamp" aria-hidden="true">Signed</span>}
                  </div>
                );
              })}
            </div>
            {b.can_council && <button className="kt-more" onClick={() => open("council")}>All {b.meter?.plan_actions ?? ""} actions in Agent Council <Icon name="arrow" size={11} /></button>}
          </Section>

          <Section title="Weather · next 3 shifts" color="#0EA5C6" i={3}>
            <div className="kt-wx">
              {(b.forecast ?? []).map((f: any) => (
                <button key={f.shift} className={`kt-wx-c sky-${f.sky}`} onClick={() => open("capacity")}>
                  <span className="kt-wx-n">{f.name}</span>
                  <Sky kind={f.sky} />
                  <b>{f.oee != null ? pct(f.oee, 0) : "—"}</b>
                  <small>{f.note}</small>
                </button>
              ))}
            </div>
          </Section>
        </aside>
      </div>

      {/* ─── good news · on the watch ─── */}
      <div className="kt-two">
        <Section title="Good news" color="#22A06B" i={4}>
          <div className="kt-good">
            {(b.good ?? []).map((g: any, i: number) => (
              <button key={i} className="kt-gn" style={d(i)} onClick={() => open(g.page, g.params)}>
                <span className="kt-gn-ic"><Icon name={g.icon} size={15} /></span>
                <b>{g.value}</b>
                <span>{g.title}</span>
                {g.sub && <small>{g.sub}</small>}
              </button>
            ))}
          </div>
        </Section>
        <Section title="On the watch" color="#F2A541" i={5} sub="KERNEL keeps an eye on these and alerts you at the line">
          <div className="kt-watch">
            {(b.watch ?? []).map((w: any, i: number) => <Watch key={i} w={w} onOpen={() => open(w.page, w.params)} />)}
            {(b.watch ?? []).length === 0 && <p className="kt-quiet">Nothing to watch right now.</p>}
          </div>
        </Section>
      </div>

      {/* ─── the desks: one mini chart per department ─── */}
      <Section title="From the desks" color="#8B7CF6" i={6} sub="Each department in one picture, click to open">
        <div className="kt-desks">
          {(b.vitals ?? []).map((v: any, i: number) => (
            <button key={v.key} className={`kt-desk st-${v.status}`} style={{ ["--dc" as any]: DESK[v.key] ?? "#3080C3", ...d(i) }} onClick={() => open(v.page)}>
              <span className="kt-desk-h"><Icon name={v.icon} size={14} /> {v.label} desk</span>
              <b className="kt-desk-v">{v.value}</b>
              <span className="kt-desk-m">{v.metric}</span>
              <Mini v={v} />
              <small>{v.note}</small>
            </button>
          ))}
        </div>
      </Section>

      {/* ─── your day · across the teams · scoreboard ─── */}
      <div className="kt-three">
        <Section title="Your day" color="#3080C3" i={7}>
          <ul className="kt-day">
            {(b.agenda ?? []).map((a: any, i: number) => {
              const done = a.done || (a.key && signed[a.key]?.doc);
              return (
                <li key={i} className={`${done ? "done" : ""} k-${a.kind}`} style={d(i)}>
                  <span className="kt-tick">{done ? <Icon name="check" size={11} /> : null}</span>
                  <span className="kt-when">{done ? "Done" : a.when}</span>
                  <button onClick={() => open(a.page, a.params)} disabled={!can(a.page)}>{a.title}{a.value && <em> · {a.value}</em>}</button>
                </li>
              );
            })}
          </ul>
        </Section>

        <Section title="Across the teams" color="#E5484D" i={8} sub="When one team's problem lands on another">
          <div className="kt-x">
            {(b.crossteam ?? []).map((c: any, i: number) => (
              <button key={i} className={`kt-xc t-${c.tone}`} style={d(i)} onClick={() => open(c.page, c.params)}>
                <span className="kt-flow">
                  <span className="kt-team" style={{ ["--tc" as any]: DESK[c.from] }}>{c.from_label}</span>
                  <svg viewBox="0 0 60 10" className="kt-wire" aria-hidden="true"><line x1="2" y1="5" x2="52" y2="5" /><path d="M50 1 L58 5 L50 9" /></svg>
                  <span className="kt-team" style={{ ["--tc" as any]: DESK[c.to] }}>{c.to_label}</span>
                </span>
                <span className="kt-xc-body">
                  <span className="kt-xc-m"><b>{c.metric}</b><small>{c.metric_label}</small></span>
                  <span><b className="kt-xc-t">{c.title}</b><small className="kt-xc-x">{c.text}</small></span>
                </span>
              </button>
            ))}
          </div>
        </Section>

        <Section title="Scoreboard" color="#F5B400" i={9} sub="Press league by OEE">
          <ol className="kt-score">
            {(b.scoreboard ?? []).map((m: any, i: number) => (
              <li key={m.machine_no} className={i < 3 ? "top" : "low"} style={d(i)}>
                {i === 3 && <span className="kt-score-gap">· · ·</span>}
                <button onClick={() => open("oee", { machine: m.machine_no })}>
                  <span className={`kt-rank r${m.rank}`}>{m.rank}</span>
                  <span className="kt-score-n">{m.short}</span>
                  <span className="kt-score-bar"><i style={{ width: `${Math.round(m.oee * 100)}%` }} /></span>
                  <b>{pct(m.oee, 0)}</b>
                  <span className={`kt-mv ${m.move >= 0 ? "up" : "dn"}`}>{m.move >= 0 ? "▲" : "▼"}</span>
                </button>
              </li>
            ))}
          </ol>
        </Section>
      </div>

      {/* ─── follow the money ─── */}
      <Section title="Follow the money" color="#1BA39C" i={10} sub="Full capacity → good output, or value to win back → the causes worth most · hover to trace"
        right={can("losses") ? <button className="kt-more" onClick={() => open("losses")}>Open Why-Engine <Icon name="arrow" size={11} /></button> : null}>
        <div className="kt-sankey">
          {s?.sankey ? <Sankey nodes={s.sankey.nodes} links={s.sankey.links} height={340} /> : <div className="skeleton" style={{ height: 340 }} />}
        </div>
      </Section>

      <Letters b={b} user={user} go={go} open={open} />
    </div>
  );
}

/* ---------------------------------------------------------------- building blocks */
function Section({ title, sub, n, color, i, right, children }: { title: string; sub?: string; n?: number; color: string; i: number; right?: ReactNode; children: ReactNode }) {
  return (
    <section className="kt-sec kt-in" style={{ ["--sc" as any]: color, ...d(i) }}>
      <header className="kt-sec-h">
        <h2>{title}{n ? <span className="kt-count">{n}</span> : null}</h2>
        {right}
      </header>
      {sub && <p className="kt-sec-sub">{sub}</p>}
      {children}
    </section>
  );
}

function Masthead({ b, user, open }: { b: any; user: User; open: Go }) {
  const [now, setNow] = useState(new Date());
  const [speaking, setSpeaking] = useState(false);
  useEffect(() => { const t = window.setInterval(() => setNow(new Date()), 1000); return () => window.clearInterval(t); }, []);
  useEffect(() => () => { try { window.speechSynthesis?.cancel(); } catch { /* no speech */ } }, []);
  const text: string = b.headline?.text ?? "";
  const listen = () => {
    const ss = window.speechSynthesis;
    if (!ss || !text) return;
    if (speaking) { ss.cancel(); setSpeaking(false); return; }
    const u = new SpeechSynthesisUtterance(`${greet()}, ${user.role_name}. Here is your edition of the KERNEL Times. ${text}`);
    const v = ss.getVoices().find((x) => x.lang === "en-IN") ?? ss.getVoices().find((x) => x.lang.startsWith("en"));
    if (v) u.voice = v;
    u.rate = 1.02;
    u.onend = () => setSpeaking(false);
    u.onerror = () => setSpeaking(false);
    ss.cancel(); ss.speak(u); setSpeaking(true);
  };
  const switchEdition = async (role: string) => {
    try {
      const r = await post<{ token: string; user: User }>("/api/auth/view-as", { role });
      session.save(r.token, r.user);
      window.location.reload();
    } catch (e: any) { alert(e.message); }
  };
  return (
    <header className="kt-mast kt-in" style={d(0)}>
      <div className="kt-mast-top">
        <span className="kt-ed">
          {user.can_view_as ? (
            <label className="kt-ed-pick"><Icon name="eye" size={12} />
              <select value={user.role} onChange={(e) => switchEdition(e.target.value)} aria-label="Switch edition">
                {EDITIONS.map((r) => <option key={r.code} value={r.code}>{r.name} edition</option>)}
              </select>
            </label>
          ) : <b>{user.role_name} edition</b>}
        </span>
        <span className="kt-mast-mid">{edition()} · Plant 3088</span>
        <span className="kt-mast-r">
          <span className="kt-live"><i /> Live</span>
          <span className="mono">{now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
          <button className={`kt-listen ${speaking ? "on" : ""}`} onClick={listen} disabled={!text} aria-label={speaking ? "Stop reading" : "Read my edition aloud"}>
            <span className="kt-eq" aria-hidden="true"><i /><i /><i /><i /></span>{speaking ? "Stop" : "Listen"}
          </button>
        </span>
      </div>
      <div className="kt-title" aria-label="The KERNEL Times">
        <span className="kt-title-the">The</span>
        <span className="kt-title-w">{"KERNEL".split("").map((c, i) => <span key={i} style={{ animationDelay: `${120 + i * 60}ms` }}>{c}</span>)}</span>
        <span className="kt-title-w2">Times</span>
      </div>
      <div className="kt-mast-bot">
        <span className="kt-greet">{greet()}, <b>{user.role_name}</b></span>
        <span className="kt-by">
          <span className="kt-by-k">Written overnight by</span>
          {(b.relay ?? []).map((a: any) => (
            <button key={a.id} className="kt-rep" style={{ ["--ac" as any]: a.color }} onClick={() => open(a.page)} title={a.did}>
              <span className="kt-rep-ic"><Icon name={a.icon} size={12} /></span>{a.name.replace(" Agent", "")}
            </button>
          ))}
        </span>
      </div>
    </header>
  );
}

function Ticker({ items: all, open }: { items: any[]; open: Go }) {
  // never print a half-filled quote: skip anything missing or not a number
  const bad = (x: any) => x == null || /undefined|NaN/.test(String(x));
  const items = all.filter((t) => !bad(t.label) && !bad(t.value));
  if (!items.length) return null;
  const row = items.map((t, i) => (
    <button key={i} className="kt-tk" onClick={() => open(t.page, t.params)}>
      <span>{t.label}</span><b>{t.value}</b>{!bad(t.delta) && <em className={t.up ? "up" : "dn"}>{t.up ? "▲" : "▼"} {t.delta}</em>}
    </button>
  ));
  return (
    <div className="kt-ticker kt-in" style={d(1)}>
      <span className="kt-ticker-k">Markets</span>
      <div className="kt-ticker-win"><div className="kt-ticker-run">{row}{row}</div></div>
    </div>
  );
}

/** The AI editor's note, typed in with a drop cap. */
function Standfirst({ b }: { b: any }) {
  const text: string = b.headline?.text ?? "";
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (!text) return;
    let i = 0;
    const t = window.setInterval(() => { i += 2; setShown(i); if (i >= text.length) window.clearInterval(t); }, 16);
    return () => window.clearInterval(t);
  }, [text]);
  return (
    <div className="kt-stand">
      <span className="kt-stand-k">Editor's note <AiChip mode={b.headline?.mode} /></span>
      <p><span className="kt-drop">{text.slice(0, 1)}</span>{text.slice(1, shown)}<span className={`kt-caret ${shown >= text.length ? "done" : ""}`} /></p>
    </div>
  );
}

/** OEE across recent days as an animated area with the target line and the best day called out. No date labels. */
function TrendStory({ trend, target, onOpen }: { trend: number[]; target: number; onOpen: () => void }) {
  const W = 400, H = 150, pad = 8;
  const geo = useMemo(() => {
    if (trend.length < 2) return null;
    const lo = Math.min(...trend, target) - 0.06, hi = Math.max(...trend, target) + 0.04;
    const x = (i: number) => pad + (i * (W - 2 * pad)) / (trend.length - 1);
    const y = (v: number) => H - pad - ((v - lo) / (hi - lo)) * (H - 2 * pad);
    const line = trend.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
    const best = trend.indexOf(Math.max(...trend));
    return { line, area: `${line} L${x(trend.length - 1)},${H} L${x(0)},${H} Z`, ty: y(target), bx: x(best), by: y(trend[best]), best };
  }, [trend, target]);
  if (!geo) return null;
  const last = trend[trend.length - 1], first = trend[0];
  return (
    <button className="kt-trend" onClick={onOpen} aria-label="Open Shop Floor">
      <span className="kt-trend-h"><b>Plant OEE, day by day</b><span className={last >= first ? "up" : "dn"}>{last >= first ? "▲" : "▼"} {Math.abs((last - first) * 100).toFixed(1)} pts over the period</span></span>
      <div className="kt-trend-box">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id="ktArea" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3080C3" stopOpacity=".32" /><stop offset="1" stopColor="#3080C3" stopOpacity="0" /></linearGradient>
          </defs>
          <path d={geo.area} fill="url(#ktArea)" className="kt-area" />
          <line x1="0" x2={W} y1={geo.ty} y2={geo.ty} className="kt-target" vectorEffect="non-scaling-stroke" />
          <path d={geo.line} className="kt-line" pathLength={1} vectorEffect="non-scaling-stroke" />
        </svg>
        <span className="kt-target-l" style={{ top: `${(geo.ty / H) * 100}%` }}>Target {pct(target, 0)}</span>
        <span className="kt-best" style={{ left: `${(geo.bx / W) * 100}%`, top: `${(geo.by / H) * 100}%` }}><i /><b>Best day {pct(trend[geo.best], 0)}</b></span>
      </div>
    </button>
  );
}

/** Animated weather icon for a shift. */
function Sky({ kind }: { kind: string }) {
  return (
    <svg viewBox="0 0 64 48" className={`kt-sky ${kind}`} aria-hidden="true">
      {kind !== "cloud" && (
        <g className="kt-sun" transform={kind === "part" ? "translate(-8 -6)" : ""}>
          <g className="kt-rays">{Array.from({ length: 8 }, (_, i) => <line key={i} x1="32" y1="6" x2="32" y2="11" transform={`rotate(${i * 45} 32 22)`} />)}</g>
          <circle cx="32" cy="22" r="8.5" />
        </g>
      )}
      {kind !== "sun" && <path className="kt-cloud" d="M20 40 h26 a8 8 0 0 0 0-16 a11 11 0 0 0-21-3 a7.5 7.5 0 0 0-5 19 z" />}
    </svg>
  );
}

/** A department's vital sign: bars or a line, drawn in on load. */
function Mini({ v }: { v: any }) {
  const xs: number[] = (v.series ?? []).filter((x: any) => typeof x === "number");
  if (xs.length < 2 || v.unit === "flat") return <div className="kt-mini flat"><i /></div>;
  const mx = Math.max(...xs, v.target ?? 0) || 1, mn = v.unit === "bars" ? 0 : Math.min(...xs) * 0.96;
  if (v.unit === "bars") {
    const show = xs.slice(0, 14);
    return (
      <div className="kt-mini bars">
        {show.map((x, i) => <i key={i} style={{ height: `${Math.max(6, (x / mx) * 100)}%`, animationDelay: `${i * 40}ms` }} />)}
      </div>
    );
  }
  const W = 160, H = 44;
  const pts = xs.map((x, i) => `${((i * W) / (xs.length - 1)).toFixed(1)},${(H - 3 - ((x - mn) / (mx - mn || 1)) * (H - 6)).toFixed(1)}`).join(" ");
  return (
    <svg className="kt-mini line" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
      <polygon points={`0,${H} ${pts} ${W},${H}`} className="kt-mini-a" />
      <polyline points={pts} pathLength={1} className="kt-mini-l" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

const fmtW = (v: number, f: string) => f === "pct" ? pct(v, 0) : f === "ppm" ? `${Math.round(v).toLocaleString("en-IN")} PPM` : `${Math.round(v).toLocaleString("en-IN")}${f === "min" ? " min" : ""}`;

/** One watched item: where it is now, its normal, and the line where KERNEL alerts you. */
function Watch({ w, onOpen }: { w: any; onOpen: () => void }) {
  const mx = Math.max(w.now, w.normal, w.limit) * 1.18 || 1;
  const at = (v: number) => `${Math.min(100, (v / mx) * 100)}%`;
  const near = w.dir === "above" ? w.now >= w.limit * 0.85 : w.now <= w.limit * 1.1;
  return (
    <button className={`kt-w ${near ? "near" : ""}`} onClick={onOpen}>
      <span className="kt-w-h"><b>{w.title}</b><em>{fmtW(w.now, w.fmt)}</em></span>
      <span className="kt-w-bar">
        <i className="kt-w-fill" style={{ width: at(w.now) }} />
        <span className="kt-w-norm" style={{ left: at(w.normal) }} title="Normal" />
        <span className="kt-w-lim" style={{ left: at(w.limit) }}><small>alert</small></span>
      </span>
      <small className="kt-w-r">{w.rule}</small>
    </button>
  );
}

function Letters({ b, user, go, open }: { b: any; user: User; go: PageProps["go"]; open: Go }) {
  const [q, setQ] = useState("");
  const canAsk = user.pages.includes("ask");
  const inside = ([
    ["oee", "Shop Floor"], ["losses", "Why-Engine"], ["breakdowns", "Maintenance"], ["scrap", "Quality"], ["tools", "Tool Life"],
    ["forecast", "Demand"], ["capacity", "Capacity"], ["inventory", "Coil"], ["council", "Agent Council"], ["impact", "Impact Ledger"], ["trust", "Trust Center"],
  ] as [string, string][]).filter(([k]) => user.pages.includes(k));
  return (
    <footer className="kt-foot kt-in" style={d(11)}>
      {canAsk && (
        <div className="kt-letters">
          <span className="kt-foot-k">Letters to the editor</span>
          <form onSubmit={(e) => { e.preventDefault(); if (q.trim()) go("ask", { q: q.trim() }); }}>
            <Icon name="chat" size={16} />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={b.asks?.[0] ?? "Ask KERNEL anything"} aria-label="Ask KERNEL" />
            <button className="btn btn-primary btn-sm" type="submit">Ask <Icon name="send" size={12} /></button>
          </form>
          <div className="kt-asks">{(b.asks ?? []).map((a: string) => <button key={a} onClick={() => go("ask", { q: a })}>{a}</button>)}</div>
        </div>
      )}
      <div className="kt-inside">
        <span className="kt-foot-k">Inside this edition</span>
        <div>{inside.map(([k, l], i) => <button key={k} onClick={() => open(k)}><span className="kt-pg">p{i + 2}</span>{l}</button>)}</div>
      </div>
    </footer>
  );
}

/** Loading state: the press is printing today's edition. */
function Press() {
  return (
    <div className="kt">
      <div className="kt-press">
        <div className="kt-press-paper" aria-hidden="true"><i /><i /><i /><i /><i /></div>
        <p className="kt-press-t">The KERNEL Times</p>
        <p className="kt-press-s">Printing your edition. Five agents are filing their stories…</p>
      </div>
    </div>
  );
}
