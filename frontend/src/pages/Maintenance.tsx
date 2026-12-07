import { useMemo, useState } from "react";
import type { PageProps } from "../App";
import { post, useApi } from "../lib/api";
import { dshort, num, pct } from "../lib/format";
import { AiChip, Badge, Card, Seg } from "../components/ui";
import { AgentAction, ChapterIntro, DetailDivider, STORY_PRESS } from "../components/story-ui";
import { Icon } from "../components/Icon";
import Breakdowns from "./Breakdowns";

const ASKS = ["hydraulic oil leaking from bed", "punch broken, burr on part", "feeder not feeding coil", "spindle overheating alarm", "die not closing fully"];

export default function Maintenance(props: PageProps) {
  const { data: f } = useApi<any>("/api/diagnose/fixes");
  const meta = useApi<any>("/api/meta");
  const [fam, setFam] = useState("All");
  const fams = useMemo(() => ["All", ...Array.from(new Set<string>((f?.entries ?? []).map((e: any) => e.family)))], [f]);
  const entries = (f?.entries ?? []).filter((e: any) => fam === "All" || e.family === fam);
  const canWo = ["plant_head", "maintenance", "supervisor"].includes(props.user.role);
  return (
    <>
      <ChapterIntro kicker="Chapter 2 · Diagnose — the fix that worked last time" />
      <div className="grid g-main">
        <Card title="Fix Library" sub={f ? `${f.covered} of ${f.records} notes grouped into ${f.entries.length} repeat faults · fault → cause → fix → time to fix` : "Reading the notes…"} icon="wrench" corners
          right={f ? <AiChip mode={f.mode} /> : null}>
          <div data-story="fixlib">
            <div className="pill-list" style={{ marginBottom: 10 }}>
              {fams.slice(0, 8).map((x) => <span key={x} className={`pill ${fam === x ? "on" : ""}`} onClick={() => setFam(x)}>{x}</span>)}
            </div>
            {!f && <div className="skeleton" style={{ height: 320 }} />}
            <div className="fix-grid">
              {entries.slice(0, 9).map((e: any) => (
                <div key={e.id} className="fix">
                  <div className="row between"><Badge kind="muted">{e.family}</Badge><span className="mono muted" style={{ fontSize: 11 }}>{e.id}</span></div>
                  <div className="fix-s">{e.symptom}</div>
                  <div className="fix-l"><span>Cause</span>{e.cause}</div>
                  <div className="fix-l good-l"><span>Fix</span>{e.fix} <em className="muted">({pct(e.fix_share, 0)} of cases)</em></div>
                  <div className="row between" style={{ fontSize: 11.5, marginTop: 4 }}>
                    <span className="muted">{e.occurrences}× · {e.machines.slice(0, 2).join(", ")}{e.machines.length > 2 ? "…" : ""}</span>
                    <b className="mono">{num(e.avg_hours, 1)} h avg</b>
                  </div>
                </div>
              ))}
            </div>
            {f && <div className="muted" style={{ fontSize: 11.5, marginTop: 8 }}>{f.method}</div>}
          </div>
        </Card>
        <div className="col" style={{ gap: 18 }}>
          <Copilot machines={meta.data?.machines ?? []} />
          <Card title="Act on the story press" sub="Breaks on MFA-1 come early (β &lt; 1) — the fix is a root-cause check, not more regrinds" icon="agents">
            <div className="col" style={{ gap: 10 }}>
              <div style={{ fontSize: 13, lineHeight: 1.5 }}>Create a <b>PM03 preventive order</b>: punch-die alignment, guide clearance, strip material and setup check on <b>FB 250T MFA-1</b>, next S3.</div>
              {canWo
                ? <AgentAction label="Create work order (IW31)" icon="wrench" action={{ action_type: "pm", machine_no: STORY_PRESS, short: "FB 250T MFA-1", shift: "S3", priority: 1,
                    action: "Root-cause check: punch-die alignment, guide clearance, strip material, setup", reason: "T01 break in 24/51 shifts; Weibull β 0.73 < 1 = early-life failures", value_inr: 439673 }} />
                : <div className="muted" style={{ fontSize: 12 }}><Icon name="lock" size={12} /> Maintenance or a supervisor approves work orders.</div>}
            </div>
          </Card>
        </div>
      </div>
      <DetailDivider>Breakdown log · live status and MTTR</DetailDivider>
      <Breakdowns {...props} />
    </>
  );
}

function Copilot({ machines }: { machines: any[] }) {
  const [q, setQ] = useState("");
  const [m, setM] = useState("");
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState<any>(null);
  const ask = async (text: string) => {
    if (!text.trim()) return;
    setQ(text); setBusy(true);
    try { setR(await post("/api/diagnose/copilot", { question: text, machine: m || null })); } catch (e: any) { setR({ answer: e.message, matches: [] }); }
    setBusy(false);
  };
  return (
    <Card title="Technician copilot" sub="Describe the symptom — it answers from your own breakdown history" icon="chat" right={r ? <AiChip mode={r.mode} /> : null}>
      <div className="row" style={{ gap: 8 }}>
        <input className="input" value={q} placeholder="e.g. hydraulic pressure drops on 650T" onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask(q)} />
        <select className="select" style={{ width: 130 }} value={m} onChange={(e) => setM(e.target.value)}>
          <option value="">Any press</option>
          {machines.map((x: any) => <option key={x.machine_no} value={x.machine_no}>{x.short}</option>)}
        </select>
        <button className="btn btn-primary" onClick={() => ask(q)} disabled={busy}><Icon name="send" size={14} /></button>
      </div>
      <div className="pill-list" style={{ marginTop: 8 }}>{ASKS.map((a) => <span key={a} className="pill" onClick={() => ask(a)}>{a}</span>)}</div>
      {busy && <div className="skeleton" style={{ height: 90, marginTop: 10 }} />}
      {r && !busy && (
        <div className="col" style={{ gap: 8, marginTop: 12 }}>
          <div className="copilot-a">{r.answer}</div>
          {r.top_fix && <div className="row" style={{ gap: 8, fontSize: 12 }}><Badge kind="good">Try first: {r.top_fix}</Badge><span className="muted">avg {num(r.avg_hours, 1)} h to restore</span></div>}
          {r.matches?.slice(0, 4).map((x: any) => (
            <div key={x.issue_id} className="match">
              <div className="row between" style={{ fontSize: 11.5 }}><b>{x.short}</b><span className="muted">{dshort(x.date)} · {num(x.hours, 1)} h · match {Math.round(x.score * 100)}%</span></div>
              <div style={{ fontSize: 12.5 }}>{x.problem}</div>
              <div className="muted" style={{ fontSize: 12 }}>→ {x.fix}</div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
