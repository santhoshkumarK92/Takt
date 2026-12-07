import { useState } from "react";
import type { PageProps } from "../App";
import { useApi } from "../lib/api";
import { dshort, inr, num, pct } from "../lib/format";
import { Badge, Card, Kpi, PageState, StatusBadge, Table } from "../components/ui";
import { Lines } from "../components/charts";
import { Icon } from "../components/Icon";

export default function Inventory(_: PageProps) {
  const { data: d, loading, error, reload } = useApi<any>("/api/inventory");
  const [sel, setSel] = useState<string | null>(null);
  const m = d?.materials?.find((x: any) => x.material_code === sel) ?? d?.materials?.[0];
  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && (
        <>
          <div className="row between"><span className="muted">Consumption from customer schedules × BOM</span></div>
          <div className="grid g-5 stagger">
            <Kpi label="Order now" icon="alert" value={d.kpis.order_now} color="var(--crit)" delta="Order-by date already passed" />
            <Kpi label="Order soon" icon="clock" value={d.kpis.order_soon} color="var(--watch)" delta="Within 14 days" />
            <Kpi label="Excess" icon="box" value={d.kpis.excess} color="var(--violet)" delta="> 110 days of cover" />
            <Kpi label="Stock value" icon="bolt" value={inr(d.kpis.stock_value_inr)} />
            <Kpi label="From Germany" icon="factory" value={pct(d.kpis.germany_share, 0)} delta="Share of stock value" />
          </div>
          <div className="grid g-main">
            <Card title="Coils & bars" sub="Click a material to see its projection" icon="coil">
              <Table rows={d.materials} max={520} onRow={(r) => setSel(r.material_code)} selected={(r) => r.material_code === m?.material_code} cols={[
                { k: "material_code", l: "SAP code", r: (r) => <b className="mono">{r.material_code}</b> },
                { k: "description", l: "Material", r: (r) => <>{r.description}<div className="muted" style={{ fontSize: 11 }}>{r.origin} · {r.lead_days} d lead</div></> },
                { k: "on_hand_kg", l: "On hand", num: true, r: (r) => `${num(r.on_hand_kg)} kg` },
                { k: "days_cover", l: "Cover", r: (r) => (
                  <div className="row" style={{ gap: 8, minWidth: 120 }}>
                    <div className="bar-inline grow"><i style={{ width: `${Math.min(100, ((r.days_cover ?? 0) / 150) * 100)}%`, background: r.days_cover < r.lead_days ? "#E5566B" : r.days_cover < r.lead_days + 30 ? "#F2A541" : "#22C3A6" }} /></div>
                    <span className="mono" style={{ fontSize: 11.5 }}>{num(r.days_cover)} d</span>
                  </div>) },
                { k: "order_by_date", l: "Order by", r: (r) => r.overdue_days ? <span className="crit">{num(r.overdue_days)} d overdue</span> : dshort(r.order_by_date) },
                { k: "status", l: "Status", r: (r) => <StatusBadge s={r.status} /> },
              ]} />
            </Card>
            {m && (
              <Card title={m.description} sub={`${m.material_code} · ${m.supplier} (OTIF ${m.supplier_otif}%)`} icon="box">
                <div className="grid g-3" style={{ gap: 10, marginBottom: 12 }}>
                  <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>Daily use</div><b className="mono">{num(m.daily_kg)} kg</b></div>
                  <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>Stock-out</div><b className="mono">{dshort(m.stockout_date)}</b></div>
                  <div className="card" style={{ padding: 10 }}><div className="muted" style={{ fontSize: 11 }}>Coils</div><b className="mono">{m.coils}</b></div>
                </div>
                <Lines data={m.projection} x="date" xfmt={dshort} height={220} fmt={(v) => `${Math.round(v / 1000)}t`}
                  series={[{ key: "kg", label: "Projected stock (kg)", color: "#4B9BE0" }]} target={{ value: m.safety_stock_kg, label: "safety stock" }} />
                <div className="card" style={{ padding: 12, marginTop: 12, borderLeft: `3px solid ${m.status === "Order now" ? "#E5566B" : m.status === "Order soon" ? "#F2A541" : "#22C3A6"}` }}>
                  <div className="row" style={{ gap: 8 }}><Icon name="spark" size={15} /><b>{m.action}</b></div>
                  <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
                    Lead time {m.lead_days} days + {10} days safety. Open POs: {num(m.open_po_kg)} kg{m.next_eta ? `, next ETA ${dshort(m.next_eta)}` : ""}.
                  </div>
                </div>
                <div className="muted" style={{ fontSize: 11.5, marginTop: 10 }}>Used by parts: {m.parts.map((p: string) => <Badge key={p} kind="muted">{p}</Badge>)}</div>
              </Card>
            )}
          </div>
          <Card title="Open purchase orders">
            <Table rows={d.purchase_orders} cols={[
              { k: "po_no", l: "PO", r: (r) => <b className="mono">{r.po_no}</b> }, { k: "material_code", l: "Material" },
              { k: "qty_kg", l: "Qty kg", num: true, r: (r) => num(r.qty_kg) }, { k: "order_date", l: "Ordered", r: (r) => dshort(r.order_date) },
              { k: "eta_date", l: "ETA", r: (r) => dshort(r.eta_date) }, { k: "status", l: "Status", r: (r) => <Badge kind={r.status === "In transit" ? "info" : "muted"}>{r.status}</Badge> },
            ]} />
          </Card>
        </>
      )}
    </PageState>
  );
}
