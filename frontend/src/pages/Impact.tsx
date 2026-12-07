import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { dshort, inr } from "../lib/format";
import { Badge, Card, PageState, Table } from "../components/ui";
import { ChapterIntro, CountUp } from "../components/story-ui";
import { Icon } from "../components/Icon";

const CH_C: Record<string, string> = { Pulse: "#3080C3", Diagnose: "#8B7CF6", Foresee: "#E0962F", Act: "#1BA39C", Prove: "#22A06B" };

export default function Impact({ go }: PageProps) {
  const { data: d, loading, error, reload } = useApi<any>("/api/impact");
  const maxV = Math.max(...(d?.found ?? []).map((f: any) => f.value_inr), 1);
  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && (
        <>
          <ChapterIntro kicker="Chapter 5 · Prove — what we've won" />
          <section className="hero card" data-story="impact">
            <span className="corner tl" /><span className="corner br" />
            <div className="hero-main">
              <div className="hero-k">Found from your own data</div>
              <div className="hero-v"><CountUp value={d.found_total_inr} fmt={inr} /></div>
              <div className="hero-s">{d.closing}</div>
            </div>
            <div className="impact-funnel">
              <div className="if"><span>Found</span><b className="mono">{inr(d.found_total_inr)}</b><i style={{ width: "100%" }} /></div>
              <div className="if"><span>Actioned by agents</span><b className="mono">{inr(d.actioned_inr)}</b><i style={{ width: `${Math.max(2, (d.actioned_inr / d.found_total_inr) * 100)}%`, background: "#1BA39C" }} /></div>
              <div className="if"><span>Verified</span><b className="mono">{inr(d.verified_inr)}</b><i style={{ width: `${Math.max(1, (d.verified_inr / d.found_total_inr) * 100)}%`, background: "#22A06B" }} /></div>
              {d.cash_inr ? <div className="muted" style={{ fontSize: 11.5 }}>Plus {inr(d.cash_inr)} of working capital in stock under review</div> : null}
            </div>
          </section>
          <div className="grid g-main">
            <Card title="What KERNEL found" sub="By chapter of the story — each with its basis" icon="target">
              <div className="col" style={{ gap: 10 }}>
                {d.found.filter((f: any) => f.value_inr > 0).map((f: any, i: number) => (
                  <div key={i} className="found">
                    <span className="found-ch" style={{ background: CH_C[f.chapter] ?? "#7A8BA6" }}>{f.chapter}</span>
                    <div className="grow">
                      <div className="row between"><b style={{ fontSize: 13 }}>{f.item}</b><span className="mono" style={{ fontWeight: 700 }}>{inr(f.value_inr)}</span></div>
                      <div className="found-bar"><i style={{ width: `${(f.value_inr / maxV) * 100}%`, background: CH_C[f.chapter] ?? "#7A8BA6" }} /></div>
                      <div className="muted" style={{ fontSize: 11 }}>{f.basis}</div>
                    </div>
                  </div>
                ))}
              </div>
            </Card>
            <Card title="The thread we followed" icon="bolt">
              {d.thread && (
                <div className="col" style={{ gap: 10 }}>
                  <div className="thread-line" style={{ margin: 0 }}><span className="thread-dot" /><span>{d.thread.line}</span></div>
                  <div className="muted" style={{ fontSize: 12.5, lineHeight: 1.55 }}>
                    Pulse found it → Diagnose showed it is an early-life failure, not wear → Foresee showed more regrinds won't help → the Council
                    turned it into a root-cause work order → this ledger will verify it against the baseline of <b>{d.thread.shifts_hit}/{d.thread.shifts_total}</b> shifts with a break.
                  </div>
                  <button className="btn btn-sm" style={{ alignSelf: "flex-start" }} onClick={() => go("council")}>Open the council <Icon name="arrow" size={12} /></button>
                </div>
              )}
            </Card>
          </div>
          <Card title="Actions and how each will be verified" sub="Baseline captured at execution; verified automatically on the date shown" icon="check">
            <Table rows={d.actions} max={360} empty="No agent actions yet — approve items in the Agent Council." cols={[
              { k: "doc_no", l: "Document", r: (r) => <b className="mono">{r.doc_no}</b> }, { k: "title", l: "Action" },
              { k: "machine", l: "Where" },
              { k: "by", l: "Approved", r: (r) => <span className="muted" style={{ fontSize: 12 }}>{r.mode === "auto" ? "auto (policy)" : r.by}</span> },
              { k: "metric", l: "Metric", r: (r) => <span style={{ fontSize: 12 }}>{r.metric}</span> },
              { k: "baseline", l: "Baseline", r: (r) => <span className="mono" style={{ fontSize: 12 }}>{r.baseline}</span> },
              { k: "verify_on", l: "Verify on", r: (r) => dshort(r.verify_on) },
              { k: "predicted_inr", l: "Predicted", num: true, r: (r) => inr(r.predicted_inr) },
              { k: "status", l: "Status", r: (r) => <Badge kind={r.status === "Verified" ? "good" : "watch"} dot>{r.status}</Badge> },
            ]} />
          </Card>
          {/* <Card title="Proof plan · 90 days" sub="What a pilot at Tumkur would look like" icon="calendar">
            <div className="grid g-3">
              {d.proof_plan.map((p: any, i: number) => (
                <div key={i} className="proof">
                  <div className="proof-d">{p.days}</div>
                  <div style={{ fontWeight: 700, fontSize: 15 }}>{p.title}</div>
                  <div style={{ fontSize: 13, lineHeight: 1.55 }} className="muted">{p.text}</div>
                </div>
              ))}
            </div>
          </Card> */}
        </>
      )}
    </PageState>
  );
}
