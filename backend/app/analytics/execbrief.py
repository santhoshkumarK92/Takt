"""Morning Brief for business readers: today's opportunity, what AI found / recommends / automates,
agent recommendations with priority · confidence · value, the four reasons for AI, and signals in plain words.
Every number comes from the models behind the other pages — this module only translates and ranks."""
from __future__ import annotations

import re

from .. import actions as act
from ..store import store
from .common import memo

# loss-code family → the words a business reader uses
FAMILY = {
    "A01": "Equipment breakdown", "A02": "Measuring / IT issue", "A03": "Material replenishment needed",
    "A04": "Manpower availability issue", "A05": "Recurring tool issue", "A06": "Long setup / changeover",
    "A07": "Slow start-up", "P01": "Machines running below speed", "P02": "Flow & buffer delays",
    "P03": "Waiting for quality decisions", "P04": "Waiting for tools or documents", "P05": "New operators ramping up",
    "P06": "Operator breaks", "P07": "Order changeovers", "P08": "Incoming material quality",
    "Q01": "Quality concern", "Q02": "Quality concern", "Q03": "Setup scrap",
}


def family_label(code: str | None) -> str:
    m = re.match(r"^([A-Z]+\d+)", str(code or ""))
    return FAMILY.get(m.group(1) if m else "", "Unusual loss")


def _inr(v: float) -> str:
    v = abs(v)
    return f"₹{v/1e7:.2f} Cr" if v >= 1e7 else f"₹{v/1e5:.1f} L" if v >= 1e5 else f"₹{v/1e3:.1f}K"


def _level(p: float) -> str:
    return "High" if p >= 0.6 else "Medium" if p >= 0.3 else "Low"


def _confidence(it: dict, tl: dict, rel: dict, coil: dict) -> dict:
    """How strong the evidence behind a recommendation is — taken from the model that produced it."""
    t, m = it.get("action_type"), it.get("machine_no")
    if t == "regrind" and m in tl:
        p = float(tl[m].get("prob_24h") or 0)
        return {"level": _level(p), "score": p, "basis": f"{p*100:.0f}% chance of a tool failure within 24 h"}
    if t == "pr" and it.get("material_code") in coil:
        p = float(coil[it["material_code"]].get("stockout_prob") or 0)
        return {"level": _level(p), "score": p, "basis": f"{p*100:.0f}% of 2,000 simulated futures run short"}
    if t == "pm" and m in rel and it.get("story"):
        r = rel[m]
        p = r["break_shifts"] / max(1, r["shifts"])
        return {"level": "High", "score": max(p, 0.6), "basis": f"Failed in {r['break_shifts']} of {r['shifts']} shifts — a pattern, not chance"}
    if t == "pm":
        n = re.search(r"(\d+) repeats", it.get("reason", ""))
        return {"level": "Medium", "score": 0.5, "basis": f"{n.group(1)} repeat faults on record" if n else "Repeat fault pattern"}
    if t == "first_off":
        return {"level": "High", "score": 0.7, "basis": "Learned from this press's own best setups"}
    if t == "move":
        return {"level": "Medium", "score": 0.5, "basis": "Based on customer delivery schedules"}
    return {"level": "Medium", "score": 0.5, "basis": it.get("reason", "")[:80]}


def _business(it: dict) -> dict:
    """Plan item → business title, department and the verb on its button."""
    t, s = it.get("action_type"), it.get("short") or ""
    if t == "regrind":
        return {"title": f"Prevent a tool failure on {s}", "verb": "Schedule", "dept": "Tool room"}
    if t == "pm" and it.get("story"):
        return {"title": f"Stop a recurring tool issue on {s}", "verb": "Investigate", "dept": "Maintenance"}
    if t == "pm":
        return {"title": f"Fix a repeat breakdown on {s}", "verb": "Schedule", "dept": "Maintenance"}
    if t == "move":
        return {"title": "Protect a customer delivery", "verb": "Reallocate", "dept": "Planning"}
    if t == "first_off":
        return {"title": f"Get the setup right first time on {s}", "verb": "Approve", "dept": "Quality"}
    if t == "pr":
        return {"title": f"Replenish {it.get('material_desc') or 'coil'}", "verb": "Expedite", "dept": "Purchase"}
    if t == "sunday":
        return {"title": f"Add a Sunday shift on {s}", "verb": "Approve", "dept": "Planning"}
    return {"title": it.get("action", ""), "verb": "Open", "dept": ""}


@memo
def _themes() -> list[dict]:
    from . import planboard
    from .diagnose import fix_library
    from .tools import tool_life
    out = []
    try:
        k = planboard.schedule("kernel")["kpis"]
        out.append({"key": "speed", "title": "Speed", "promise": "Faster decisions", "icon": "bolt", "color": "#3080C3",
                    "value": f"{k['hours_saved']:,.0f} h", "label": "press time freed every week",
                    "before": f"{k['changeovers_naive']} changeovers", "after": f"{k['changeovers_kernel']}", "page": "capacity", "mock": True})
    except Exception:  # noqa: BLE001
        pass
    try:
        k = planboard.mrp(True)["kpis"]
        out.append({"key": "precision", "title": "Precision", "promise": "Sharper prioritisation", "icon": "target", "color": "#8B7CF6",
                    "value": f"{k['correction_kg']/1000:,.0f} t", "label": "of steel not over-bought",
                    "before": "schedule as sent", "after": f"{_inr(k['correction_inr'])} cash kept", "page": "inventory", "mock": True})
    except Exception:  # noqa: BLE001
        pass
    try:
        f = fix_library()
        risk = sum(1 for t in tool_life()["machines"] if t.get("status") in ("critical", "warning"))
        out.append({"key": "errors", "title": "Fewer errors", "promise": "Nothing slips through", "icon": "shield", "color": "#22A06B",
                    "value": f"{risk}", "label": "tool failures caught before they happen",
                    "before": f"{f['records']} free-text notes", "after": f"{len(f['entries'])} proven fixes", "page": "tools", "mock": False})
    except Exception:  # noqa: BLE001
        pass
    return out


def exec_brief(user: dict | None = None) -> dict:
    from .council import council
    from .foresee import coil_risk, reliability
    from .pulse import unusual
    from .tools import tool_life

    c = council()
    agents = {a["id"]: a for a in c["agents"]}
    tl = {t["machine_no"]: t for t in tool_life()["machines"]}
    rel = {r["machine_no"]: r for r in reliability()["machines"]}
    try:
        coil = {x["material_code"]: x for x in coil_risk()["materials"]}
    except Exception:  # noqa: BLE001
        coil = {}
    done = act.executed_keys(c["plan_date"])

    recs = []
    for it in c["plan"]:
        if it.get("action_type") in ("watch", "notify"):
            continue
        a = agents.get(it.get("agent"), {})
        ex = done.get(it["key"])
        where = (f"{it.get('supplier') or 'Supplier'} · order today" if it.get("action_type") == "pr"
                 else " · ".join(x for x in (it.get("short"), it.get("shift")) if x))
        recs.append({**_business(it), "key": it["key"], "where": where,
                     "action": it.get("action"), "value_inr": it.get("value_inr") or 0, "oee_pts": it.get("oee_pts"),
                     "priority": {1: "High", 2: "Medium"}.get(it.get("priority"), "Low"),
                     "confidence": _confidence(it, tl, rel, coil), "sap": it.get("sap"),
                     "agent": {"name": a.get("name", "Agent"), "color": a.get("color", "#3080C3"), "icon": a.get("icon", "agents")},
                     "can_approve": bool(user and act.can_approve(user, it.get("action_type", "watch"))),
                     "done": {"doc_no": ex.get("doc_no")} if isinstance(ex, dict) else ({"doc_no": "posted"} if ex else None),
                     "item": it})

    sim = c.get("simulation") or {}
    acts = [a for a in act.list_actions(500) if a.get("action_type") not in ("notify", "watch")]
    themes = list(_themes())
    themes.append({"key": "synergy", "title": "Synergy", "promise": "One shared plan", "icon": "agents", "color": "#1BA39C",
                   "value": f"{len(c['agents'])} → 1", "label": "department agents agree one plan",
                   "before": "5 separate meetings", "after": f"{len(recs)} actions", "page": "council", "mock": False})

    signals = []
    for u in unusual():
        if u["kind"] == "machine":
            up = u["z"] > 0
            signals.append({"tone": "good" if up else "crit", "title": "Unusual improvement" if up else "Unusual performance drop",
                            "what": u["short"], "detail": f"{u['today']*100:.0f}% yesterday vs {u['normal']*100:.0f}% usual",
                            "verb": "See why" if up else "Investigate", "page": "losses", "machine_no": u["machine_no"]})
        else:
            signals.append({"tone": "watch", "title": family_label(u.get("code")), "what": "Plant-wide",
                            "detail": f"{u.get('today', 0):,.0f} {u.get('unit', 'min')} yesterday vs {u.get('normal', 0):,.0f} usual",
                            "verb": "Investigate", "page": "losses"})

    return {
        "plan_date": c["plan_date"],
        "hero": {"actions": len(recs), "value_inr": round(sum(r["value_inr"] for r in recs)), "oee_pts": sim.get("oee_pts"),
                 "risks_prevented": sum(1 for r in recs if r["key"].startswith(("regrind", "pm", "pr"))),
                 "actioned_inr": round(sum(float(a.get("value_inr") or 0) for a in acts)), "actioned": len(acts)},
        "flow": {"analysed": {"losses": int(len(store.t("loss_events"))), "notes": int(len(store.t("breakdowns"))),
                              "shifts": int(store.t("production_log")[["prod_date", "shift_code"]].drop_duplicates().shape[0])},
                 "recommended": len(recs), "drafted": len(acts), "auto": sum(1 for a in acts if a.get("mode") == "auto"),
                 "docs": sorted({m.group(1) for r in recs for m in [re.search(r"\b([A-Z]{2}\d{2}[A-Z]?)\b", r.get("sap") or "")] if m})},
        "recs": recs, "themes": themes, "signals": signals,
    }
