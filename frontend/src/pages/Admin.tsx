import { useState } from "react";
import type { PageProps } from "../App";
import { post, put, useApi } from "../lib/api";
import { num } from "../lib/format";
import { Badge, Card, Kpi, PageState, Table } from "../components/ui";
import { PAGES } from "../components/Shell";
import { Icon } from "../components/Icon";

type Tab = "users" | "settings" | "data" | "audit";

export default function Admin(_: PageProps) {
  const { data: d, loading, error, reload } = useApi<any>("/api/admin/overview");
  const [tab, setTab] = useState<Tab>("users");
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);

  const saveSetting = async (key: string) => {
    try { await put(`/api/admin/settings/${key}`, { value: edits[key] }); setMsg(`Saved ${key}`); reload(); } catch (e: any) { setMsg(e.message); }
  };
  const updateUser = async (id: number, body: any) => {
    try { await put(`/api/admin/users/${id}`, body); setMsg("User updated"); reload(); } catch (e: any) { setMsg(e.message); }
  };
  const refresh = async () => { await post("/api/admin/refresh", {}); setMsg("Cache refreshed from Neon"); reload(); };

  return (
    <PageState loading={loading && !d} error={error} retry={reload}>
      {d && (
        <>
          <div className="grid g-4 stagger">
            <Kpi label="Users" icon="user" value={d.users.length} />
            <Kpi label="Roles" icon="lock" value={d.roles.length} />
            <Kpi label="Loss events" icon="database" value={num(d.health.loss_events)} delta={`${d.health.voice_logs} by voice`} />
            <Kpi label="AI" icon="spark" value={d.llm ? "Connected" : "Engine"} delta={d.llm ? "AI narration enabled" : "Add AI keys in backend/.env"} color={d.llm ? "var(--good)" : "var(--watch)"} />
          </div>
          <div className="row between wrap">
            <div className="tabs" style={{ flex: "1 1 320px" }}>
              {([["users", "Users & roles"], ["settings", "Assumptions"], ["data", "Data health"], ["audit", "Audit trail"]] as [Tab, string][]).map(([k, l]) => (
                <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>
              ))}
            </div>
            {msg && <Badge kind="good">{msg}</Badge>}
          </div>

          {tab === "users" && (
            <div className="col" style={{ gap: 18 }}>
              <Card title="Demo users" sub={`${d.users.length} accounts · change role or disable access`} icon="user">
                <div className="user-grid">
                  {d.users.map((u: any) => {
                    const role = d.roles.find((x: any) => x.code === u.role_code);
                    const label = u.full_name || u.email;
                    const initials = String(label).split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((s: string) => s[0]).join("").toUpperCase();
                    return (
                      <div key={u.id} className={`user-tile ${u.is_active ? "" : "off"}`}>
                        <div className="row" style={{ gap: 10, minWidth: 0 }}>
                          <span className="user-av" style={{ background: role?.accent ?? "var(--brand)" }}>{initials}</span>
                          <div style={{ minWidth: 0 }}>
                            <div className="user-name">{label}</div>
                            <div className="user-mail" title={u.email}>{u.email}</div>
                          </div>
                        </div>
                        <div className="row" style={{ gap: 8 }}>
                          <select className="select grow" style={{ minWidth: 0 }} value={u.role_code} onChange={(e) => updateUser(u.id, { role_code: e.target.value })}>
                            {d.roles.map((x: any) => <option key={x.code} value={x.code}>{x.name}</option>)}
                          </select>
                          <button className={`btn btn-sm ${u.is_active ? "btn-good" : ""}`} onClick={() => updateUser(u.id, { is_active: !u.is_active })}>{u.is_active ? "Active" : "Disabled"}</button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </Card>
              <Card title="Permission matrix" sub="Pages each role can open · ✓ approve = can approve Agent Council actions" icon="lock">
                <div className="tbl-wrap">
                  <table className="tbl">
                    <thead><tr><th>Page</th>{d.roles.map((r: any) => <th key={r.code} style={{ color: r.accent, textAlign: "center" }}>{r.name}</th>)}</tr></thead>
                    <tbody>
                      {PAGES.map((p) => (
                        <tr key={p.key}><td style={{ whiteSpace: "nowrap" }}><Icon name={p.icon} size={13} /> {p.label}</td>
                          {d.roles.map((r: any) => <td key={r.code} style={{ textAlign: "center" }}>{r.pages.includes(p.key) ? <span className="good">●</span> : <span className="muted">·</span>}</td>)}
                        </tr>
                      ))}
                      <tr><td><b>Approve council</b></td>{d.roles.map((r: any) => <td key={r.code} style={{ textAlign: "center" }}>{r.can_approve ? <span className="good">✓</span> : <span className="muted">·</span>}</td>)}</tr>
                    </tbody>
                  </table>
                </div>
              </Card>
            </div>
          )}

          {tab === "settings" && (
            <Card title="Model assumptions" sub="Used by valuation, tool-life risk and inventory — changes apply immediately" icon="settings">
              <Table rows={d.settings} cols={[
                { k: "label", l: "Setting", r: (r) => <><b>{r.label}</b><div className="muted" style={{ fontSize: 11 }}>{r.description}</div></> },
                { k: "value", l: "Value", r: (r) => (
                  <div className="row"><input className="input" style={{ width: 200 }} value={edits[r.key] ?? r.value} onChange={(e) => setEdits({ ...edits, [r.key]: e.target.value })} />
                    {edits[r.key] !== undefined && edits[r.key] !== r.value && <button className="btn btn-sm btn-primary" onClick={() => saveSetting(r.key)}>Save</button>}</div>) },
                { k: "unit", l: "Unit" },
              ]} />
            </Card>
          )}

          {tab === "data" && (
            <div className="grid g-main">
              <Card title="Tables in Neon" sub="Data tables and their row counts" icon="database"
                right={<button className="btn btn-sm" onClick={refresh}><Icon name="refresh" size={13} /> Refresh cache</button>}>
                <Table rows={d.tables} cols={[
                  { k: "table", l: "Table", r: (r) => <b className="mono">{r.table}</b> },
                  { k: "rows", l: "Rows", num: true, r: (r) => num(r.rows) },
                ]} />
              </Card>
              <Card title="Data health" icon="shield">
                <div className="col" style={{ gap: 10, fontSize: 13 }}>
                  <div className="row between"><span className="muted">Uncoded loss entries</span><b className="watch">{d.health.uncoded}</b></div>
                  <div className="row between"><span className="muted">Quality unit</span><b>{d.health.quality_unit}</b></div>
                  <div className="row between"><span className="muted">Breakdown duration outliers</span><b className="watch">{d.health.breakdown_outliers}</b></div>
                </div>
              </Card>
            </div>
          )}

          {tab === "audit" && (
            <Card title="Audit trail" sub="Logins, questions, voice logs, approvals and setting changes" icon="eye">
              <Table rows={d.audit} max={560} empty="No activity yet" cols={[
                { k: "ts", l: "Time", r: (r) => <span className="mono" style={{ fontSize: 12 }}>{String(r.ts).replace("T", " ").slice(0, 19)}</span> },
                { k: "user_email", l: "User" }, { k: "role_code", l: "Role" },
                { k: "action", l: "Action", r: (r) => <Badge kind="info">{r.action}</Badge> },
                { k: "detail", l: "Detail", r: (r) => <span className="muted mono" style={{ fontSize: 11 }}>{JSON.stringify(r.detail).slice(0, 120)}</span> },
              ]} />
            </Card>
          )}
        </>
      )}
    </PageState>
  );
}
