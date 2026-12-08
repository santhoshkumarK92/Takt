import { useState, type CSSProperties } from "react";
import type { PageProps } from "../App";
import { qs, useApi } from "../lib/api";
import { dshort, inr, num, pct } from "../lib/format";
import { AiChip, Card, Loading, Table } from "../components/ui";
import { Lines, Spark } from "../components/charts";
import { AgentAction, ChapterIntro } from "../components/story-ui";
import { HowCalc, MethodTag, Step } from "../components/method";
import { Icon } from "../components/Icon";
import Inventory from "./Inventory";
import { MaterialPlan } from "../components/PlanBoard";

/* Coil, told as one action list:
     1 What to order, and how fast    one list: risk, order-by, quantity, presses and customers that would stop,
                                      expedite vs wait in ₹ (the air-freight premium is editable), PR agent
     2 2,000 futures for this coil    Monte Carlo fan
     3 Can the supplier make it?      reliability + an AI expedite request
     4 Money in the store             phantom demand and cash locked, with the one material that drives it
     Details: material plan, coil ledger and open POs. */

const d = (i: number) => ({ ["--d" as any]: `${i * 60}ms` }) as CSSProperties;
const riskC = (p: number) => (p >= 0.5 ? "#E5566B" : p >= 0.2 ? "#F2A541" : "#22C3A6");

export default function Coil(props: PageProps) {
  const { go, user } = props;
  const { data: s, error, reload } = useApi<any>("/api/coil/story");
  const [sel, setSel] = useState<string | null>(null);
  const [air, setAir] = useState(85);
  const [more, setMore] = useState(false);
  if (error && !s) return <Card><p>Coil could not load. <button className="btn btn-sm" onClick={reload}>Try again</button></p></Card>;
  if (!s) return <><ChapterIntro kicker="Chapter 3 · Foresee" /><Loading rows={3} h={200} /></>;
  const all = [...s.actions, ...s.fine];
  const m = all.find((x: any) => x.material_code === sel) ?? s.actions[0] ?? s.fine[0];
  const canPr = ["plant_head", "admin", "stores", "planning"].includes(user.role);
  return (
    <>
      <ChapterIntro kicker="Chapter 3 · Foresee — the right coil, on time, without tying up cash" />

      <Card className="sf-hero" title={<Step n={1} tags={["simulation", "agent"]}>What to order, and how fast</Step>} right={<HowCalc card="coil" go={go} />}>
        <p className="ls-head">{s.headline}</p>
        <div className="cl-air">
          <span>Air-freight premium</span>
          <input className="input" type="number" min={0} step={5} value={air} onChange={(e) => setAir(Math.max(0, Number(e.target.value)))} />
          <span className="muted">₹ per kg — change it to your latest quote; the expedite-or-wait call updates.</span>
        </div>
        <div className="cl-list">
          {s.actions.map((r: any, i: number) => {
            const exp = r.bridge_kg * air;
            const better = r.short_days > 0 ? (exp < r.wait_inr ? "expedite" : "wait") : null;
            return (
              <div key={r.material_code} className={`cl-row ${m?.material_code === r.material_code ? "on" : ""}`} style={d(i)} onClick={() => setSel(r.material_code)}>
                <span className="cl-risk mono" style={{ color: riskC(r.arrival_risk) }}>{pct(r.arrival_risk, 0)}</span>
                <div className="cl-n">
                  <b>{r.description}</b>
                  <small>{r.supplier} · {num(r.days_cover, 0)} days of stock · likely out {dshort(r.stockout)}</small>
                  <small>Stops {r.presses.slice(0, 3).join(", ")}{r.presses.length > 3 ? ` +${r.presses.length - 3}` : ""} · for {r.customers.join(", ")}</small>
                </div>
                <div className="cl-o">
                  <span className={r.expedite ? "crit" : ""}>{r.expedite ? `Order-by passed (${dshort(r.order_by)})` : `Order by ${dshort(r.order_by)}`}</span>
                  <b className="mono">{num(r.qty_kg / 1000, 1)} t · {inr(r.value_inr)}</b>
                </div>
                <div className="cl-x">
                  {better ? (
                    <>
                      <span className={`cl-call ${better}`}>{better === "expedite" ? "Expedite" : "Wait"}</span>
                      <small>{r.short_days} days short · air {inr(exp)} vs waiting {inr(r.wait_inr)}</small>
                    </>
                  ) : <small className="muted">Arrives in time if ordered by the date</small>}
                </div>
                <div onClick={(e) => e.stopPropagation()}>
                  {canPr ? <AgentAction key={r.material_code} label="Draft PR (ME51N)" icon="box" action={{
                    action_type: "pr", key: `coil:pr:${r.material_code}`, material_code: r.material_code, material_desc: r.description, qty_kg: r.qty_kg,
                    need_by: r.order_by, supplier: r.supplier, price: r.price, short: r.description, action: `PR ${num(r.qty_kg / 1000, 1)} t ${r.description}`,
                    reason: `${pct(r.arrival_risk, 0)} chance of running out before a normal order arrives${better === "expedite" ? " — expedite" : ""}`, value_inr: r.value_inr }} />
                    : <span className="muted" style={{ fontSize: 11.5 }}>Stores raises PRs</span>}
                </div>
              </div>
            );
          })}
        </div>
      </Card>

      {m && (
        <Card title={<Step n={2} tags={["simulation"]}>{s.runs.toLocaleString("en-IN")} futures for {m.description}</Step>}
          sub="Stock over the next 120 days. Shaded = where 8 in 10 simulated futures land. Each future has its own demand and its own supplier delay."
          right={<select className="select" style={{ width: 260 }} value={m.material_code} onChange={(e) => setSel(e.target.value)}>
            {all.map((x: any) => <option key={x.material_code} value={x.material_code}>{x.description}</option>)}
          </select>}>
          <Lines data={(m.fan ?? []).map((f: any) => ({ date: f.date, p10: Math.max(0, f.p10), p50: Math.max(0, f.p50), p90: Math.max(0, f.p90) }))} yMin={0} x="date" xfmt={dshort}
            height={240} band={{ lo: "p10", hi: "p90", color: riskC(m.arrival_risk) }} series={[{ key: "p50", label: "Likely stock", color: "#3080C3" }]} fmt={(v) => `${Math.round(v / 1000)} t`} />
          <p className="sf-hero-how">{m.text}</p>
        </Card>
      )}

      <Card title={<Step n={3} tags={["analytics", "ai"]}>Can the supplier make it?</Step>} sub="Promised vs actual lead time over the last 24 deliveries.">
        <Suppliers rows={s.suppliers} m={m} />
      </Card>

      <Card title={<Step n={4} tags={["analytics"]}>Money in the store</Step>} right={<HowCalc card="cash" go={go} />}>
        <div className="cl-money">
          {s.phantom && (
            <div>
              <div className="ls-k">Steel we don't need to buy</div>
              <b className="mono">{num(s.phantom.kg / 1000, 0)} t · {inr(s.phantom.inr)}</b>
              <p>The plan would buy this for schedule volume that customers' track record says won't be called off. Correcting schedules by the Truth Index removes it.</p>
            </div>
          )}
          <div>
            <div className="ls-k">Stock beyond need</div>
            <b className="mono">{inr(s.cash_locked_inr)}</b>
            <p>of {inr(s.stock_value_inr)} in stock is more than safety stock + lead time + 30 days.</p>
          </div>
          {s.top_excess && (
            <div className="cl-top">
              <div className="ls-k">One material drives it</div>
              <b>{s.top_excess.description}</b>
              <p><b className="mono">{inr(s.top_excess.excess_inr)}</b> — {pct(s.top_excess.excess_inr / Math.max(1, s.cash_locked_inr), 0)} of the cash locked. Stop calling it off, or use it on another part before buying anything new.</p>
            </div>
          )}
        </div>
      </Card>

      <div className="ls-details">
        <button className="btn btn-sm" onClick={() => setMore(!more)}><Icon name={more ? "x" : "layers"} size={13} /> {more ? "Hide the details" : "Material plan, coil ledger and open POs"}</button>
        <span className="muted" style={{ fontSize: 12 }}>Stock as of {dshort(s.as_of)}</span>
      </div>
      {more && <><MaterialPlan canPr={canPr} /><Inventory {...props} /></>}
    </>
  );
}

function Suppliers({ rows, m }: { rows: any[]; m: any }) {
  const [note, setNote] = useState<string | null>(null);
  return (
    <div className="cl-sup">
      <Table rows={rows} max={300} cols={[
        { k: "name", l: "Supplier", r: (r: any) => <b>{r.name}</b> }, { k: "country", l: "Country" },
        { k: "promised_days", l: "Promised", num: true, r: (r: any) => `${r.promised_days} d` },
        { k: "actual_p90", l: "Really (8 in 10 within)", num: true, r: (r: any) => <span className={r.actual_p90 > r.promised_days + 3 ? "watch" : ""}>{num(r.actual_p90, 0)} d</span> },
        { k: "otif_pct", l: "On time, in full", num: true, r: (r: any) => `${num(r.otif_pct, 0)}%` },
        { k: "history", l: "Last 24 lead times", r: (r: any) => <Spark values={r.history} w={140} h={26} color="#8B7CF6" /> },
      ]} />
      {m?.expedite && (
        <div className="cl-exp">
          {note !== m.material_code
            ? <button className="btn btn-sm" onClick={() => setNote(m.material_code)}><Icon name="mail" size={13} /> Draft an expedite request to {m.supplier} <MethodTag m="ai" /></button>
            : <ExpediteNote code={m.material_code} />}
        </div>
      )}
    </div>
  );
}

function ExpediteNote({ code }: { code: string }) {
  const { data: n } = useApi<any>(`/api/coil/expedite-note${qs({ material: code })}`);
  const [copied, setCopied] = useState(false);
  if (!n) return <Loading h={120} />;
  return (
    <div className="dm-note">
      <div className="row between"><b style={{ fontSize: 12.5 }}>{n.subject}</b><AiChip mode={n.mode} /></div>
      <pre>{n.text}</pre>
      <button className="btn btn-sm" onClick={() => { navigator.clipboard?.writeText(`${n.subject}\n\n${n.text}`); setCopied(true); }}><Icon name="copy" size={12} /> {copied ? "Copied" : "Copy"}</button>
    </div>
  );
}
