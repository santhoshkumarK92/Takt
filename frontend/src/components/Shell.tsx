import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { User } from "../lib/api";
import { post, session, useApi } from "../lib/api";
import { currency, dshort } from "../lib/format";
import { Icon, Logo } from "./Icon";

export type PageKey = "command" | "oee" | "losses" | "breakdowns" | "scrap" | "tools" | "forecast" | "capacity" | "inventory"
  | "council" | "voice" | "ask" | "impact" | "trust";

export type Chapter = { n: number; key: string; label: string; q: string; color: string };
export const CHAPTERS: Chapter[] = [
  { n: 1, key: "pulse", label: "Pulse", q: "What's going well, what needs a look?", color: "#3080C3" },
  { n: 2, key: "diagnose", label: "Diagnose", q: "What do we fix first?", color: "#8B7CF6" },
  { n: 3, key: "foresee", label: "Foresee", q: "What's coming, and how do we get ahead?", color: "#E0962F" },
  { n: 4, key: "act", label: "Act", q: "Who does what, starting now", color: "#1BA39C" },
  { n: 5, key: "prove", label: "Prove", q: "What we've won, and why you can trust it", color: "#D6456B" },
];

export const PAGES: { key: PageKey; label: string; icon: string; chapter: string; title: string; sub: string; tag?: string }[] = [
  { key: "command", label: "Morning Brief", icon: "command", chapter: "pulse", title: "Morning Brief", sub: "Your personal assistant: what went well, what needs you, and what KERNEL AI is watching" },
  { key: "oee", label: "Machine OEE", icon: "gauge", chapter: "pulse", title: "Shop Floor", sub: "Plant Replay, machine OEE and the speed loss nobody logs" },
  { key: "losses", label: "Loss Analysis", icon: "spark", chapter: "diagnose", title: "Why-Engine", sub: "Causes, counterfactuals and peer twins — not more charts", tag: "AI" },
  { key: "breakdowns", label: "Breakdowns", icon: "wrench", chapter: "diagnose", title: "Maintenance Intelligence", sub: "Fix Library and technician copilot, learned from 222 breakdowns", tag: "AI" },
  { key: "scrap", label: "Scrap & Quality", icon: "shield", chapter: "diagnose", title: "Quality", sub: "Setup recipe, first-off gate, scrap in rupees and CO₂" },
  { key: "tools", label: "Tool Life Ledger", icon: "coil", chapter: "foresee", title: "Tool Life", sub: "Is it wear or something else? When should we regrind?", tag: "AI" },
  { key: "forecast", label: "Demand Forecast", icon: "trend", chapter: "foresee", title: "Demand", sub: "Model tournament, Customer Truth Index and the P10–P90 fan", tag: "ML" },
  { key: "capacity", label: "Capacity What-If", icon: "layers", chapter: "foresee", title: "Capacity", sub: "Ask a what-if in plain English — the optimiser finds the cheapest plan" },
  { key: "inventory", label: "Coil Inventory", icon: "box", chapter: "foresee", title: "Coil & Raw Material", sub: "Monte Carlo stock-out risk, cash locked in coil, supplier reliability" },
  { key: "council", label: "Agent Council", icon: "agents", chapter: "act", title: "Agent Council", sub: "Five agents negotiate tomorrow's plan — and act once you approve", tag: "Agents" },
  { key: "voice", label: "Speak-to-Log", icon: "mic", chapter: "act", title: "Speak-to-Log", sub: "Operators log losses by voice — KERNEL AI answers back in their language" },
  { key: "ask", label: "Ask KERNEL AI", icon: "chat", chapter: "act", title: "Ask KERNEL AI", sub: "Plain-English questions over plant data — with its work shown", tag: "AI" },
  { key: "impact", label: "Impact Ledger", icon: "target", chapter: "prove", title: "Impact Ledger", sub: "What KERNEL AI found, what was actioned, and how each action will be proven" },
  { key: "trust", label: "Trust Center", icon: "shield", chapter: "prove", title: "Trust Center", sub: "Data provenance, model cards, guardrails and agent autonomy" },
];

export const chapterOf = (p: PageKey) => CHAPTERS.find((c) => c.key === PAGES.find((x) => x.key === p)?.chapter) ?? CHAPTERS[0];

const ROLES = [
  { code: "plant_head", name: "Plant Head" }, { code: "supervisor", name: "Production Supervisor" },
  { code: "maintenance", name: "Maintenance Head" }, { code: "quality", name: "Quality Head" },
  { code: "planning", name: "Planning (PPC)" }, { code: "stores", name: "Stores / Purchase" }, { code: "admin", name: "Administrator" },
];

export function Shell({ user, page, go, onLogout, onUser, children }: {
  user: User; page: PageKey; go: (p: PageKey, params?: Record<string, string>) => void; onLogout: () => void;
  onUser: (u: User) => void; children: ReactNode;
}) {
  const meta = useApi<any>("/api/meta");
  const [palette, setPalette] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const [cur, setCur] = useState(currency.code);
  const ch = chapterOf(page);

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((v) => !v); }
      if (e.key === "Escape") { setPalette(false); setNavOpen(false); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  useEffect(() => { setNavOpen(false); }, [page]);
  useEffect(() => {
    document.body.classList.toggle("no-scroll", navOpen);
    return () => document.body.classList.remove("no-scroll");
  }, [navOpen]);

  const viewAs = async (role: string) => {
    try {
      const r = await post<{ token: string; user: User }>("/api/auth/view-as", { role });
      session.save(r.token, r.user);
      onUser(r.user);
    } catch (e: any) { alert(e.message); }
  };
  const toggleCur = () => { const n = cur === "INR" ? "EUR" : "INR"; currency.set(n); setCur(n); };

  const initials = user.role_name.split(/[\s/()]+/).filter(Boolean).map((s) => s[0]).join("").slice(0, 2).toUpperCase();
  return (
    <div className={`app ${navOpen ? "nav-open" : ""}`} style={{ ["--chapter" as any]: ch.color }}>
      <div className="side-scrim" onClick={() => setNavOpen(false)} />
      <aside className="sidebar" aria-label="Main navigation">
        <div className="brand">
          <Logo size={38} />
          <div className="grow">
            <div className="brand-word">PRÄZISION<br />INTELLIGENZ</div>
          </div>
          <button className="btn btn-ghost btn-icon side-close" onClick={() => setNavOpen(false)} aria-label="Close menu"><Icon name="x" size={18} /></button>
        </div>
        <nav className="side-nav">
          {CHAPTERS.map((c) => {
            const items = PAGES.filter((p) => p.chapter === c.key && user.pages.includes(p.key));
            if (!items.length) return null;
            return (
              <div className="nav-group chapter" key={c.key} style={{ ["--cc" as any]: c.color }}>
                <div className="nav-label"><span className="ch-n">{c.n}</span>{c.label}</div>
                {items.map((p) => (
                  <button key={p.key} className={`nav-item ${page === p.key ? "active" : ""}`} onClick={() => go(p.key)} title={p.sub}>
                    <Icon name={p.icon} size={17} /> {p.label}
                    {p.tag && <span className="tag">{p.tag}</span>}
                  </button>
                ))}
              </div>
            );
          })}
        </nav>
        <div className="side-foot">
          {user.can_view_as && (
            <label className="view-as">
              <span><Icon name="eye" size={13} /> View as</span>
              <select className="select" value={user.role} onChange={(e) => viewAs(e.target.value)}>
                {ROLES.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
              </select>
            </label>
          )}
          <div className="user-card">
            <div className="avatar" style={{ background: user.accent }}>{initials}</div>
            <div className="grow">
              <div style={{ fontWeight: 650, fontSize: 13 }} className="ellipsis">{user.role_name}</div>
              <div className="muted ellipsis" style={{ fontSize: 11.5 }}>{user.actor && user.actor !== user.role ? `viewing as · signed in as ${user.actor.replace("_", " ")}` : user.email}</div>
            </div>
            <button className="btn btn-ghost btn-sm" onClick={onLogout} title="Sign out" aria-label="Sign out"><Icon name="logout" size={16} /></button>
          </div>
        </div>
      </aside>

      <main className="main">
        <div className="content" key={page}>{children}</div>
      </main>
      {palette && <Palette user={user} go={go} close={() => setPalette(false)} />}
    </div>
  );
}

function Palette({ user, go, close }: { user: User; go: (p: PageKey, params?: Record<string, string>) => void; close: () => void }) {
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const ref = useRef<HTMLInputElement | null>(null);
  useEffect(() => ref.current?.focus(), []);
  const pages = useMemo(() => PAGES.filter((p) => user.pages.includes(p.key) && (p.label + p.sub).toLowerCase().includes(q.toLowerCase())), [q, user]);
  const opts: { label: string; icon: string; run: () => void; hint?: string }[] = [
    ...(q.trim().length > 3 && user.pages.includes("ask") ? [{ label: `Ask KERNEL AI: “${q}”`, icon: "spark", hint: "AI", run: () => go("ask", { q }) }] : []),
    ...pages.map((p) => ({ label: p.label, icon: p.icon, hint: chapterOf(p.key).label, run: () => go(p.key) })),
  ];
  return (
    <div className="palette-bg" onClick={close}>
      <div className="palette" onClick={(e) => e.stopPropagation()}>
        <input ref={ref} value={q} placeholder="Jump to a page, or ask a question…" onChange={(e) => { setQ(e.target.value); setI(0); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") setI((v) => Math.min(opts.length - 1, v + 1));
            if (e.key === "ArrowUp") setI((v) => Math.max(0, v - 1));
            if (e.key === "Enter" && opts[i]) { opts[i].run(); close(); }
          }} />
        <div style={{ maxHeight: 380, overflowY: "auto", padding: "6px 0" }}>
          {opts.map((o, k) => (
            <div key={o.label} className={`opt ${k === i ? "on" : ""}`} onMouseEnter={() => setI(k)} onClick={() => { o.run(); close(); }}>
              <Icon name={o.icon} size={16} /> <span className="grow">{o.label}</span> <span className="muted" style={{ fontSize: 11 }}>{o.hint}</span>
            </div>
          ))}
          {!opts.length && <div className="empty">No matches</div>}
        </div>
      </div>
    </div>
  );
}
