import { useState } from "react";
import type { PageProps } from "../App";
import { qs, useApi } from "../lib/api";
import { dshort, num } from "../lib/format";
import { Badge, Card } from "../components/ui";
import { AgentAction, ChapterIntro, CountUp, DetailDivider, STORY_PRESS } from "../components/story-ui";
import { Icon } from "../components/Icon";
import Scrap from "./Scrap";

export default function Quality(props: PageProps) {
  const meta = useApi<any>("/api/meta");
  const [machine, setMachine] = useState(props.params.machine ?? STORY_PRESS);
  const { data: r, loading } = useApi<any>(`/api/quality/recipe${qs({ machine })}`);
  const { data: co2 } = useApi<any>("/api/quality/co2");
  const canGate = ["plant_head", "quality", "supervisor"].includes(props.user.role);
  return (
    <>
      <ChapterIntro kicker="Chapter 2 · Diagnose — right first time, every setup" />
      <div className="grid g-main">
        <Card title="Setup recipe" sub="The consensus of the best setups for this press and part" icon="target" corners
          right={<select className="select" style={{ width: 200 }} value={machine} onChange={(e) => setMachine(e.target.value)}>
            {(meta.data?.machines ?? []).map((m: any) => <option key={m.machine_no} value={m.machine_no}>{m.short}</option>)}
          </select>}>
          <div data-story="recipe">
            {loading && !r && <div className="skeleton" style={{ height: 300 }} />}
            {r && !r.ok && <div className="empty">{r.message}</div>}
            {r?.ok && (
              <div className="col" style={{ gap: 12 }}>
                <div className="recipe-head">
                  <div><div className="hero-k">{r.machine} · part {r.part_no}</div>
                    <div className="row" style={{ gap: 14, alignItems: "baseline" }}>
                      <span className="why-big good">{num(r.expected_scrap)}</span><span className="muted">pcs expected setting scrap</span>
                      <span className="muted">vs</span><span className="why-big crit" style={{ fontSize: 26 }}>{r.last_scrap}</span><span className="muted">last setup</span>
                    </div>
                  </div>
                </div>
                <div className="recipe">
                  <div className="recipe-r recipe-h"><span>Parameter</span><span>Best recipe</span><span>Range in best setups</span><span>Last setup</span></div>
                  {r.params.map((p: any) => (
                    <div key={p.param} className={`recipe-r ${p.off ? "off" : ""}`}>
                      <span>{p.param.replace(/_/g, " ")}</span>
                      <b className="mono">{String(p.recommended)}</b>
                      <span className="mono muted">{p.range ? `${p.range[0]} – ${p.range[1]}` : "—"}</span>
                      <span className="mono">{p.last === null || p.last === undefined ? "—" : String(p.last)} {p.off && <Badge kind="crit">correct</Badge>}</span>
                    </div>
                  ))}
                </div>
                <div style={{ fontSize: 13, lineHeight: 1.5 }}><Icon name="spark" size={13} /> {r.advice}</div>
                <div className="muted" style={{ fontSize: 11.5 }}>Based on: {r.setups.map((s: any) => `${dshort(s.date)} ${s.shift} (${s.scrap} pcs)`).join(" · ")}</div>
              </div>
            )}
          </div>
        </Card>
        <div className="col" style={{ gap: 18 }}>
          <Card title="First-off gate" sub="Agent attaches the recipe and a 5-point checklist to the next setup" icon="shield">
            <div className="col" style={{ gap: 10 }}>
              <div style={{ fontSize: 13, lineHeight: 1.5 }}>Before series release, the first 5 pieces are checked against the recipe. Runs automatically under ₹50,000 (Trust Center policy).</div>
              {r?.ok && (canGate
                ? <AgentAction label="Create first-off gate (QA32)" icon="shield" action={{ action_type: "first_off", machine_no: machine, short: r.machine, part_no: r.part_no, target: Math.round(r.expected_scrap),
                    action: `First-off gate with best recipe for ${r.part_no}`, reason: `Expected ${num(r.expected_scrap)} pcs setting scrap vs ${r.last_scrap} last time`, value_inr: 0 }} />
                : <div className="muted" style={{ fontSize: 12 }}><Icon name="lock" size={12} /> Quality or a supervisor creates gates.</div>)}
            </div>
          </Card>
          <Card title="Scrap → CO₂" sub="For the sustainability report" icon="scrap">
            {co2 ? (
              <div className="col" style={{ gap: 6 }}>
                <div className="row" style={{ gap: 18, alignItems: "baseline" }}>
                  <div><div className="why-big"><CountUp value={co2.co2_kg / 1000} fmt={(v) => v.toFixed(2)} /> <span style={{ fontSize: 16 }}>t CO₂</span></div><div className="muted" style={{ fontSize: 12 }}>embedded in scrapped steel</div></div>
                  <div><div className="mono" style={{ fontSize: 20, fontWeight: 700 }}>{num(co2.steel_kg / 1000, 2)} t</div><div className="muted" style={{ fontSize: 12 }}>steel scrapped</div></div>
                </div>
                <div className="muted" style={{ fontSize: 11.5 }}>{co2.basis}</div>
              </div>
            ) : <div className="skeleton" style={{ height: 90 }} />}
          </Card>
        </div>
      </div>
      <DetailDivider>Scrap ledger · by machine, part and reason</DetailDivider>
      <Scrap {...props} />
    </>
  );
}
