/* Shared story pieces for the chapter pages:
   - MethodTag: a small chip that says HOW a number was made (AI, ML, Analytics, Optimiser, Simulation, Rules, Agent)
   - HowCalc:   an ⓘ link that opens the plain-language card for that method in the Trust Center
   - Step:      the numbered section heading used down every story page
   - Month:     "₹4.6 L a month" — one way to write money everywhere */
import { useEffect, useState, type ReactNode } from "react";
import type { Nav } from "../App";
import { session, useApi } from "../lib/api";
import { inr } from "../lib/format";
import { Icon } from "./Icon";

export type Method = "ai" | "ml" | "analytics" | "optimiser" | "simulation" | "rules" | "agent";

const META: Record<Method, { l: string; t: string }> = {
  ai: { l: "AI", t: "GPT-4.1 writes the sentence from numbers KERNEL AI calculated. It adds no numbers of its own." },
  ml: { l: "ML", t: "A model learned from this plant's own history." },
  analytics: { l: "Analytics", t: "Straight calculation on the logged data — no model involved." },
  optimiser: { l: "Optimiser", t: "A solver tries every combination and picks the cheapest one that works." },
  simulation: { l: "Simulation", t: "Thousands of possible futures are played out to measure the risk." },
  rules: { l: "Rules", t: "Fixed business rules the plant agreed on." },
  agent: { l: "Agent", t: "Drafts a document (SAP-shaped) for a person to approve. Nothing posts without the right role." },
};

export function MethodTag({ m, title }: { m: Method; title?: string }) {
  return <span className={`mtag mt-${m}`} title={title ?? META[m].t}>{META[m].l}</span>;
}

/** ⓘ "How it's calculated": a plain-language card in place (every role), with a link into the Trust Center for those who see it. */
export function HowCalc({ card, go, children = "How it's calculated" }: { card: string; go: Nav; children?: ReactNode }) {
  const [open, setOpen] = useState(false);
  const { data } = useApi<any>(open ? "/api/trust/cards" : null);
  const c = data?.cards?.find((x: any) => x.key === card);
  const canTrust = (session.user?.pages ?? []).includes("trust");
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [open]);
  return (
    <span className="howcalc-wrap">
      <button className={`howcalc ${open ? "on" : ""}`} onClick={() => setOpen(!open)} title="How is this number made?" aria-expanded={open}>
        <Icon name="eye" size={12} /> {children}
      </button>
      {open && (
        <div className="howcalc-pop" role="dialog">
          {!c ? <div className="skeleton" style={{ height: 90 }} /> : (
            <>
              <div className="row between" style={{ gap: 8 }}><b>{c.title}</b><MethodTag m={c.method} /></div>
              <p>{c.sentence}</p>
              <p className="howcalc-ex"><span>Example</span>{c.example}</p>
              <p className="howcalc-lim"><span>Good to know</span>{c.limits}</p>
              <div className="row between" style={{ gap: 8 }}>
                {canTrust ? <button className="linkish howcalc-more" onClick={() => go("trust", { card })}>Full card in the Trust Center <Icon name="arrow" size={11} /></button> : <span />}
                <button className="btn btn-sm" onClick={() => setOpen(false)}>Close</button>
              </div>
            </>
          )}
        </div>
      )}
    </span>
  );
}

export function Step({ n, children, tags }: { n: number; children: ReactNode; tags?: Method[] }) {
  return (
    <span className="sf-step"><span className="sf-step-n">{n}</span>{children}
      {tags?.map((t) => <MethodTag key={t} m={t} />)}
    </span>
  );
}

export const month = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${inr(v)} a month`);

export function Month({ v, strong = true }: { v: number | null | undefined; strong?: boolean }) {
  return <span className="mo">{strong ? <b>{inr(v)}</b> : inr(v)}<small> /month</small></span>;
}

/** One headline sentence at the top of a page, with the method tag next to it. */
export function Lead({ children, m = "analytics", right }: { children: ReactNode; m?: Method; right?: ReactNode }) {
  return (
    <div className="lead-line">
      <p>{children}</p>
      <div className="row" style={{ gap: 8 }}><MethodTag m={m} />{right}</div>
    </div>
  );
}
