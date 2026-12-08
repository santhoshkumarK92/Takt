"""Agent actions: what the agents actually DO after a human approves (or automatically, within guardrails).

Every executed action produces a document shaped like the SAP transaction it would post in production
(IW31 maintenance order, ME51N purchase requisition, production re-sequence, first-off checklist, roster request).
In this POC the documents are written to KERNEL AI's own tables (kernel.agent_actions); the SAP posting is simulated
and clearly labelled as such.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading

from .config import settings
from .store import store

log = logging.getLogger("kernel.actions")
S = settings.schema

# action type -> who may approve it (besides Admin and Plant Head), SAP analogue, owner
ACTION_TYPES: dict[str, dict] = {
    "regrind": {"label": "Planned punch regrind", "approvers": ["maintenance", "supervisor"], "sap": "IW31 · PM02 maintenance order",
                "owner": "maintenance", "prefix": "WO"},
    "pm": {"label": "Bundled preventive check", "approvers": ["maintenance", "supervisor"], "sap": "IW31 · PM03 preventive order",
           "owner": "maintenance", "prefix": "WO"},
    "move": {"label": "Re-route batch to alternate press", "approvers": ["planning", "supervisor"], "sap": "CO02 · production order re-sequence",
             "owner": "planning", "prefix": "RS"},
    "sunday": {"label": "Sunday shift request", "approvers": ["planning"], "sap": "Shift roster request (HR)",
               "owner": "planning", "prefix": "SR"},
    "first_off": {"label": "First-off approval gate", "approvers": ["quality", "supervisor"], "sap": "QM inspection lot (QA32)",
                  "owner": "quality", "prefix": "FO"},
    "pr": {"label": "Coil purchase requisition", "approvers": ["stores", "planning"], "sap": "ME51N · purchase requisition",
           "owner": "stores", "prefix": "PR"},
    "watch": {"label": "Watch & alert", "approvers": ["maintenance", "supervisor", "quality", "planning", "stores"], "sap": "KERNEL AI alert rule",
              "owner": "maintenance", "prefix": "WT"},
    "transfer": {"label": "Best-practice transfer", "approvers": ["supervisor", "maintenance"], "sap": "Improvement task (Kaizen)",
                 "owner": "supervisor", "prefix": "KZ"},
    "spares": {"label": "Spares reservation", "approvers": ["maintenance", "stores"], "sap": "MB21 · reservation",
               "owner": "stores", "prefix": "RV"},
    "recipe": {"label": "Setup recipe revision", "approvers": ["quality"], "sap": "Recipe / SOP revision (QM)",
               "owner": "quality", "prefix": "RC"},
    "report": {"label": "Report / export", "approvers": ["supervisor", "maintenance", "quality", "planning", "stores", "admin"],
               "sap": "PDF / Excel document", "owner": "plant_head", "prefix": "DOC"},
    "notify": {"label": "Owner notification", "approvers": [], "sap": "Teams / e-mail", "owner": "plant_head", "prefix": "NT"},
}
DEFAULT_POLICY = {"regrind": ("approve", 0), "pm": ("approve", 0), "move": ("approve", 0), "sunday": ("approve", 0),
                  "first_off": ("auto", 50000), "pr": ("approve", 0), "watch": ("auto", 0), "notify": ("auto", 0),
                  "transfer": ("approve", 0), "spares": ("auto", 25000), "recipe": ("approve", 0), "report": ("auto", 0)}
LEVELS = ["suggest", "approve", "auto"]
ALL_APPROVERS = {"plant_head"}   # admin configures the system; it does not approve operational actions

_mem_actions: list[dict] = []
_mem_policy: dict[str, tuple[str, float]] = {}
_lock = threading.Lock()
_ready = False


def _db_ok() -> bool:
    return bool(settings.database_url)


def ensure_tables() -> None:
    """Create KERNEL AI's own action tables if missing (additive; nothing existing is touched)."""
    global _ready
    if _ready or not _db_ok():
        return
    try:
        from .db import execute
        execute(f"""CREATE TABLE IF NOT EXISTS {S}.agent_actions (
            id BIGSERIAL PRIMARY KEY, created_at TIMESTAMPTZ DEFAULT now(), plan_date DATE, action_key TEXT,
            action_type TEXT, doc_no TEXT, title TEXT, machine_no TEXT, owner_role TEXT, status TEXT,
            value_inr NUMERIC, payload JSONB, decided_by TEXT, role_code TEXT, mode TEXT)""")
        execute(f"""CREATE TABLE IF NOT EXISTS {S}.agent_policies (
            action_type TEXT PRIMARY KEY, level TEXT NOT NULL, limit_inr NUMERIC DEFAULT 0, updated_at TIMESTAMPTZ DEFAULT now())""")
        _ready = True
    except Exception as e:  # noqa: BLE001
        log.warning("agent tables unavailable, using memory: %s", e)


# ------------------------------------------------------------------ policies
def policies() -> dict[str, dict]:
    ensure_tables()
    pol = {k: {"level": v[0], "limit_inr": v[1]} for k, v in DEFAULT_POLICY.items()}
    try:
        if _ready:
            from .db import query_df
            for r in query_df(f"SELECT action_type, level, limit_inr FROM {S}.agent_policies").itertuples():
                pol[r.action_type] = {"level": r.level, "limit_inr": float(r.limit_inr or 0)}
    except Exception:  # noqa: BLE001
        pass
    for k, v in _mem_policy.items():
        pol[k] = {"level": v[0], "limit_inr": v[1]}
    return {k: {**v, **{kk: vv for kk, vv in ACTION_TYPES[k].items() if kk in ("label", "sap", "approvers")}}
            for k, v in pol.items() if k in ACTION_TYPES}


def set_policy(action_type: str, level: str, limit_inr: float = 0) -> None:
    if action_type not in ACTION_TYPES or level not in LEVELS:
        raise ValueError("unknown action type or level")
    ensure_tables()
    if _ready:
        from .db import execute
        execute(f"INSERT INTO {S}.agent_policies (action_type, level, limit_inr) VALUES (%s,%s,%s) "
                f"ON CONFLICT (action_type) DO UPDATE SET level = EXCLUDED.level, limit_inr = EXCLUDED.limit_inr, updated_at = now()",
                (action_type, level, limit_inr))
    else:
        _mem_policy[action_type] = (level, limit_inr)


def can_approve(user: dict, action_type: str) -> bool:
    role = user.get("role")
    return role in ALL_APPROVERS or role in ACTION_TYPES.get(action_type, {}).get("approvers", [])


# ------------------------------------------------------------------ list / write
def list_actions(limit: int = 200) -> list[dict]:
    ensure_tables()
    rows: list[dict] = []
    if _ready:
        try:
            from .db import query_df
            df = query_df(f"SELECT * FROM {S}.agent_actions ORDER BY created_at DESC LIMIT %s", (limit,))
            for r in df.to_dict("records"):
                p = r.get("payload")
                r["payload"] = p if isinstance(p, dict) else json.loads(p or "{}")
                r["created_at"] = r["created_at"].isoformat() if r.get("created_at") is not None else None
                r["plan_date"] = r["plan_date"].isoformat() if r.get("plan_date") is not None else None
                r["value_inr"] = float(r["value_inr"] or 0)
                rows.append(r)
        except Exception as e:  # noqa: BLE001
            log.warning("list actions failed: %s", e)
    rows += sorted(_mem_actions, key=lambda x: x["created_at"], reverse=True)
    return rows[:limit]


def executed_keys(plan_date: str) -> dict[str, dict]:
    out = {}
    for a in list_actions(500):
        if a.get("plan_date") == plan_date and a.get("action_type") != "notify":
            out.setdefault(a["action_key"], a)
    return out


def _next_doc(prefix: str) -> str:
    n = 40000 + len(list_actions(5000)) + 1
    return f"{prefix}-{n}"


def _insert(rec: dict) -> dict:
    if _ready:
        try:
            from .db import fetch_one
            row = fetch_one(
                f"INSERT INTO {S}.agent_actions (plan_date, action_key, action_type, doc_no, title, machine_no, owner_role, status, "
                f"value_inr, payload, decided_by, role_code, mode) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, created_at",
                (rec["plan_date"], rec["action_key"], rec["action_type"], rec["doc_no"], rec["title"], rec.get("machine_no"),
                 rec["owner_role"], rec["status"], rec["value_inr"], json.dumps(rec["payload"], default=str), rec["decided_by"],
                 rec["role_code"], rec["mode"]))
            rec["id"], rec["created_at"] = row[0], row[1].isoformat()
            return rec
        except Exception as e:  # noqa: BLE001
            log.warning("insert action failed, keeping in memory: %s", e)
    rec["id"] = len(_mem_actions) + 1
    rec["created_at"] = dt.datetime.now().isoformat()
    _mem_actions.append(rec)
    return rec


def _payload(item: dict, plan_date: str) -> dict:
    """The SAP-shaped document for a council plan item."""
    t = item.get("action_type", "watch")
    m = item.get("machine_no")
    d = dt.date.fromisoformat(plan_date)
    if t in ("regrind", "pm"):
        return {"sap_tcode": "IW31", "order_type": "PM02" if t == "regrind" else "PM03", "equipment": m,
                "functional_location": f"IN-TMK-{store.machine_index.loc[m, 'cost_center'] if m in store.machine_index.index else 'PRS'}",
                "short_text": item["action"][:40], "planner_group": "MNT", "main_work_center": "TOOLROOM" if t == "regrind" else "MECH",
                "priority": "1-Very high" if item.get("priority") == 1 else "2-High",
                "operations": [{"op": "0010", "text": item["action"], "duration_min": 90 if t == "regrind" else 45,
                                "work_center": "TOOLROOM" if t == "regrind" else "MECH"}],
                "basic_start": f"{d.isoformat()} {item.get('shift', '')}", "reason": item.get("reason")}
    if t == "move":
        return {"sap_tcode": "CO02", "change": "re-sequence", "from_machine": item.get("from_machine"),
                "to_machine": m, "part_no": item.get("part_no"), "qty_pcs": item.get("qty"), "shift": item.get("shift"),
                "customer": item.get("customer"), "reason": item.get("reason")}
    if t == "pr":
        return {"sap_tcode": "ME51N", "doc_type": "NB", "material": item.get("material_code"), "short_text": item.get("material_desc"),
                "quantity": item.get("qty_kg"), "unit": "KG", "plant": "IN01 (Tumkur)", "storage_location": "COIL",
                "delivery_date": item.get("need_by"), "purchasing_group": "P10", "fixed_vendor": item.get("supplier"),
                "valuation_price_inr": item.get("price"), "reason": item.get("reason")}
    if t == "first_off":
        return {"sap_tcode": "QA32 (inspection lot)", "machine": m, "part_no": item.get("part_no"), "gate": "First-off approval",
                "checklist": ["Setup per Setup Memory best recipe (attached)", "Burr height & flatness on first 5 pieces",
                              "Critical dimensions on CMM / Guardus", "Shear-zone % on fine-blanked edge",
                              "Quality sign-off before series release"],
                "target_setting_scrap_pcs": item.get("target"), "reason": item.get("reason")}
    if t == "transfer":
        return {"type": "Best-practice transfer", "to_machine": m, "from_machine": item.get("peer"), "loss": item.get("loss"),
                "steps": [f"30-minute visit: {item.get('to_short', 'this crew')} crew watches {item.get('peer_short', 'the best peer')} run the same step",
                          "Write down what they do differently (sequence, tools ready, who does what)",
                          f"Trial it on {item.get('to_short', 'this press')} for two weeks; KERNEL AI compares the loss rate before and after"],
                "due": (d + dt.timedelta(days=14)).isoformat(), "reason": item.get("reason")}
    if t == "spares":
        return {"sap_tcode": "MB21", "movement_type": "201", "plant": "IN01 (Tumkur)", "items": item.get("items", []),
                "cost_center": item.get("cost_center"), "requirement_date": d.isoformat(), "reason": item.get("reason")}
    if t == "recipe":
        return {"type": "Setup recipe revision", "machine": m, "part_no": item.get("part_no"), "new_values": item.get("values", {}),
                "evidence": item.get("evidence"), "approver": "Quality Head", "reason": item.get("reason")}
    if t == "watch":
        return {"type": "Alert rule", "machine": m, "metric": item.get("metric", "OEE"), "condition": item.get("condition"),
                "notify": item.get("notify", "owner"), "reason": item.get("reason")}
    if t == "notify":
        return {"type": "Message", "channel": "Microsoft Teams / e-mail", "to": item.get("to", "owner"),
                "subject": item.get("action"), "body": item.get("message") or item.get("reason")}
    if t == "report":
        return {"type": "Document", "format": item.get("format"), "report": item.get("report"), "title": item.get("title"),
                "reason": item.get("reason")}
    if t == "sunday":
        return {"type": "Shift roster request", "machine": m, "month": item.get("month"), "sundays": item.get("sundays", 1),
                "crew": "1 setter + 2 operators per shift", "reason": item.get("reason")}
    return {"type": "watch", "machine": m, "reason": item.get("reason")}


def execute(item: dict, plan_date: str, user: dict | None, mode: str = "approved") -> dict:
    """Run one plan item: write its document, and notify its owner."""
    ensure_tables()
    with _lock:
        existing = executed_keys(plan_date).get(item["key"])
        if existing:
            return existing
        t = item.get("action_type", "watch")
        meta = ACTION_TYPES.get(t, ACTION_TYPES["watch"])
        doc = _next_doc(meta["prefix"])
        payload = _payload(item, plan_date)
        payload["sap_posting"] = "simulated in POC — posts to SAP via BAPI/OData once connected"
        rec = _insert({"plan_date": plan_date, "action_key": item["key"], "action_type": t, "doc_no": doc,
                       "title": item["action"], "machine_no": item.get("machine_no"), "owner_role": meta["owner"],
                       "status": "executed", "value_inr": float(item.get("value_inr") or 0), "payload": payload,
                       "decided_by": (user or {}).get("role_name", "Agent (auto)"), "role_code": (user or {}).get("role", "agent"),
                       "mode": mode})
        _insert({"plan_date": plan_date, "action_key": item["key"], "action_type": "notify", "doc_no": _next_doc("NT"),
                 "title": f"Notified {meta['owner'].replace('_', ' ').title()}: {doc} · {item['action']}",
                 "machine_no": item.get("machine_no"), "owner_role": meta["owner"], "status": "sent", "value_inr": 0,
                 "payload": {"channel": "Teams (simulated)", "to_role": meta["owner"], "doc_no": doc,
                             "message": f"{doc}: {item['action']} on {item.get('short', '')} — {item.get('reason', '')}"},
                 "decided_by": "Coordinator agent", "role_code": "agent", "mode": "auto"})
        return rec


def reset_demo(plan_date: str) -> int:
    """Clear agent actions (KERNEL AI's own table) and the council decisions for one plan date, so the demo can be re-run."""
    ensure_tables()
    n = len(_mem_actions)
    _mem_actions.clear()
    if _ready:
        from .db import execute
        execute(f"DELETE FROM {S}.agent_actions WHERE plan_date = %s", (plan_date,))
        execute(f"DELETE FROM {S}.council_decisions WHERE plan_date = %s", (plan_date,))
    return n
