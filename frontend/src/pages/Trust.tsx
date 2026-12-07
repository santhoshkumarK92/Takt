import { useState } from "react";
import type { PageProps } from "../App";
import { post, put, useApi } from "../lib/api";
import { currency, inr, num } from "../lib/format";
import { Badge, Card, PageState, Seg, Table } from "../components/ui";
import { ChapterIntro, DetailDivider } from "../components/story-ui";
import { Icon } from "../components/Icon";
import Admin from "./Admin";

const ROLE: Record<string, string> = { maintenance: "Maintenance", supervisor: "Supervisor", planning: "Planning", quality: "Quality", stores: "Stores", plant_head: "Plant Head", admin: "Admin" };

export default function Trust(props: PageProps) {
  const { data: d, loading, error, reload } = useApi<any>("/api/trust");
  const [rate, setRate] = useState(String(currency.rate));
  const [busy, setBusy] = useState<string | null>(null);
  const setPolicy = async (t: string, level: string, limit: number) => {
    setBusy(t);
    try { await put(`/api/trust/policy/${t}`, { level, limit_inr: limit }); reload(); } catch (e: any) { alert(e.message); }
    setBusy(null);
  };
  const resetDemo = async () => {
    if (!window.confirm("Clear tomorrow's approved agent actions and council decisions so the Agent Council demo can be run again?")) return;
    try { await post("/api/agents/reset", {}); alert("Demo reset — the Agent Council is fresh again."); reload(); } catch (e: any) { alert(e.message); }
  };
  const isAdmin = props.user.role === "admin";
  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && (
        <>
          <ChapterIntro kicker="Chapter 5 · Prove — why you can trust it" />
          <div data-story="trust">
            <Card title="Agent autonomy" sub="Suggest → needs approval → auto within a ₹ limit · per action type" icon="agents"
              right={d.can_edit ? null : <span className="muted" style={{ fontSize: 11.5 }}><Icon name="lock" size={11} /> Admin edits</span>}>
              <div className="col" style={{ gap: 8 }}>
                {d.policies.map((p: any) => (
                  <div key={p.action_type} className="pol">
                    <div className="grow">
                      <div style={{ fontWeight: 600, fontSize: 13 }}>{p.label}</div>
                      <div className="muted" style={{ fontSize: 11 }}>{p.sap} · {(p.approvers ?? []).map((r: string) => ROLE[r] ?? r).join(", ") || "—"}</div>
                    </div>
                    {d.can_edit ? (
                      <>
                        <Seg value={p.level} options={d.levels.map((l: string) => ({ v: l, l: l[0].toUpperCase() + l.slice(1) }))} onChange={(v) => setPolicy(p.action_type, v, p.limit_inr)} />
                        {p.level === "auto" && (
                          <input className="input mono" style={{ width: 100 }} defaultValue={p.limit_inr} title="Auto-execute only below this value (₹, 0 = no limit)"
                            onBlur={(e) => { const v = Number(e.target.value) || 0; if (v !== p.limit_inr) setPolicy(p.action_type, "auto", v); }} />
                        )}
                      </>
                    ) : <Badge kind={p.level === "auto" ? "good" : p.level === "approve" ? "info" : "muted"}>{p.level}{p.level === "auto" && p.limit_inr ? ` < ${inr(p.limit_inr)}` : ""}</Badge>}
                    {busy === p.action_type && <span className="muted" style={{ fontSize: 11 }}>saving…</span>}
                  </div>
                ))}
                {d.can_edit && (
                  <button className="btn btn-sm" style={{ alignSelf: "flex-start", marginTop: 4 }} onClick={resetDemo}><Icon name="refresh" size={13} /> Reset demo actions</button>
                )}
              </div>
            </Card>
</div>
          <Card title="Model cards" sub="What each model does, what data it uses, how it is validated and where it stops" icon="cpu">
            <div className="grid g-2">
              {d.models.map((m: any) => (
                <div key={m.name} className="mcard">
                  <div className="row between"><b>{m.name}</b><Badge kind="muted">{m.chapter}</Badge></div>
                  <dl>
                    <dt>Method</dt><dd>{m.method}</dd>
                    <dt>Data</dt><dd>{m.data}</dd>
                    <dt>Validation</dt><dd>{m.validation}</dd>
                    <dt>Limits</dt><dd>{m.limits}</dd>
                  </dl>
                </div>
              ))}
            </div>
          </Card>
          <div className="grid g-main">
            <Card title="Guardrails" icon="shield" right={<Badge kind={d.llm ? "good" : "muted"} dot>{d.llm ? "Azure OpenAI GPT-4.1 on" : "LLM off — engine only"}</Badge>}>
              <ul className="brief-points" style={{ margin: 0 }}>
                {d.guardrails.map((g: string, i: number) => <li key={i}><span className="brief-ic t-good"><Icon name="shield" size={13} /></span><span>{g}</span></li>)}
              </ul>
            </Card>
            <Card title="Display currency" sub="For the German team — every ₹ figure converts" icon="settings">
              <div className="col" style={{ gap: 10 }}>
                <Seg value={currency.code} options={[{ v: "INR", l: "₹ INR" }, { v: "EUR", l: "€ EUR" }]} onChange={(v) => currency.set(v as "INR" | "EUR")} />
                <label className="fld">₹ per €
                  <div className="row" style={{ gap: 8 }}>
                    <input className="input mono" style={{ width: 110 }} value={rate} onChange={(e) => setRate(e.target.value)} />
                    <button className="btn btn-sm" onClick={() => currency.setRate(Number(rate) || 95)}>Apply</button>
                  </div>
                </label>
                <div className="muted" style={{ fontSize: 11.5 }}>Example: ₹10 L = {currency.code === "EUR" ? inr(1_000_000) : `€${num(1_000_000 / currency.rate / 1000, 1)} k`}</div>
              </div>
            </Card>
          </div>
          <Card title="Audit trail" sub="Every login, question, approval and agent action" icon="eye">
            <Table rows={d.audit} max={300} cols={[
              { k: "ts", l: "When", r: (r) => <span className="mono" style={{ fontSize: 12 }}>{new Date(r.ts).toLocaleString([], { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })}</span> },
              { k: "role_code", l: "Role", r: (r) => ROLE[r.role_code] ?? r.role_code }, { k: "action", l: "Action", r: (r) => <Badge kind="muted">{r.action}</Badge> },
              { k: "detail", l: "Detail", r: (r) => <span className="muted mono" style={{ fontSize: 11 }}>{typeof r.detail === "string" ? r.detail : JSON.stringify(r.detail).slice(0, 90)}</span> },
            ]} />
          </Card>
          {isAdmin && <><DetailDivider>Administration · users, settings, data refresh</DetailDivider><Admin {...props} /></>}
        </>
      )}
    </PageState>
  );
}
