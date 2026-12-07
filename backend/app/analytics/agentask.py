"""Ask KERNEL → act. Turns an instruction typed in Ask ("raise a work order for MFA-1", "order the riskiest coil")
into a DRAFT agent action: the SAP-shaped document, the evidence behind it, its ₹ value and who may approve it.
Nothing is posted here — the user confirms in the UI, which calls /api/agents/execute (same rules as everywhere)."""
from __future__ import annotations

import datetime as dt
import re

from .. import actions as act
from ..store import store
from .common import story_press

ROLE = {"maintenance": "Maintenance", "supervisor": "Supervisor", "planning": "Planning", "quality": "Quality",
        "stores": "Stores", "plant_head": "Plant Head", "admin": "Admin"}

VERB = r"(raise|create|draft|make|open|book|schedule|plan|order|buy|purchase|request|put|add|place|set ?up|start|notify|alert|tell|inform|send|regrind|reorder|re-order|expedite|arrange|log)"
POLITE = r"^\s*(hey\s+)?(kernel[,:]?\s*)?(please\s+|pls\s+|can you\s+|could you\s+|would you\s+|i want to\s+|i'd like to\s+|let's\s+|go ahead and\s+)*"
INTENTS: list[tuple[str, re.Pattern]] = [
    ("first_off", re.compile(r"first[- ]?off|approval gate|quality gate|inspection lot|qa32", re.I)),
    ("sunday", re.compile(r"sunday|weekend shift|extra shift|overtime shift", re.I)),
    ("pr", re.compile(r"\bpr\b|requisition|me51n|\bcoil\b|material|steel|strip|reorder|re-order|expedite", re.I)),
    ("regrind", re.compile(r"regrind|re-grind|sharpen", re.I)),
    ("pm", re.compile(r"work order|maintenance order|\bwo\b|iw31|preventive|\bpm\b|alignment|inspection|check|repair|fix|punch|\bdie\b", re.I)),
]


def is_action(q: str) -> bool:
    s = re.sub(POLITE, "", q.strip().lower())
    return bool(re.match(VERB + r"\b", s)) and not re.match(r"^(what|which|why|how|when|where|who|is|are|do|does|did|show|list)\b", q.strip().lower())


def capabilities(user: dict) -> list[dict]:
    """What this role can ask KERNEL to do — used for the starter chips."""
    out = []
    ex = {"regrind": "Schedule a punch regrind on the riskiest press", "pm": "Raise a work order for MFA-1 punch-die alignment",
          "pr": "Order the coil most likely to run out", "first_off": "Put a first-off gate on MFA-1",
          "sunday": "Request a Sunday shift on MFA-2 next month"}
    for t, q in ex.items():
        out.append({"action_type": t, "label": act.ACTION_TYPES[t]["label"], "q": q, "sap": act.ACTION_TYPES[t]["sap"],
                    "can": act.can_approve(user, t)})
    return out


def _machine(q: str) -> str | None:
    from .ask import _machine_in
    return _machine_in(q)


def _pick_coil(q: str, mats: list[dict]) -> dict | None:
    code = re.search(r"\b(\d{8})\b", q)
    if code:
        return next((m for m in mats if m["material_code"] == code.group(1)), None)
    low = q.lower()
    best, score = None, 0
    for m in mats:
        toks = [t for t in re.split(r"[\s×x]+", m["description"].lower()) if len(t) >= 3 or re.match(r"\d", t)]
        s = sum(1 for t in toks if t in low)
        if s > score:
            best, score = m, s
    if best is not None and score >= 2:
        return best
    return mats[0] if mats else None   # sorted by risk: the riskiest coil


def propose(question: str, user: dict) -> dict | None:
    if not is_action(question):
        return None
    t = next((k for k, rx in INTENTS if rx.search(question)), None)
    if t is None:
        return None
    store.t("production_log")   # ensure the store is loaded
    plan_date = (store.window[1] + dt.timedelta(days=1)).isoformat()
    evidence: list[str] = []
    item: dict

    if t in ("regrind", "pm"):
        from .tools import tool_life
        tl = {x["machine_no"]: x for x in tool_life()["machines"]}
        m = _machine(question)
        if not m:
            m = next(iter(tl)) if t == "regrind" and tl else story_press()
        if not m:
            return _need("Which press? Try “Raise a work order for MFA-1”.")
        short = store.mname(m)
        x = tl.get(m)
        vpm = store.value_per_min.get(m, 30.0)
        if t == "regrind":
            if x:
                evidence += [f"{x['prob_24h']*100:.0f}% chance of a punch break in the next 24 h ({x['prob_next_shift']*100:.0f}% next shift)",
                             f"{x['strokes_since_last']:,} strokes since the last break; learned life ≈ {x['mean_life_strokes']:,}",
                             f"An unplanned break here averages {x['mean_break_min']:.0f} min ≈ ₹{x['mean_break_min']*vpm:,.0f} of contribution"]
                shift = x["suggested_shift"]
                value = round(x["prob_24h"] * x["mean_break_min"] * vpm - 30 * vpm * 0.35)
            else:
                shift, value = "next changeover", 0
            item = {"action_type": "regrind", "machine_no": m, "short": short, "shift": shift,
                    "action": "Planned punch regrind (30 min)", "reason": evidence[0] if evidence else "Requested from Ask KERNEL",
                    "value_inr": max(0, value), "priority": 1 if x and x["status"] == "critical" else 2}
        else:
            try:
                from .foresee import reliability
                r = next((y for y in reliability()["machines"] if y["machine_no"] == m), None)
            except Exception:  # noqa: BLE001
                r = None
            le = store.t("loss_events")
            t01 = le[(le.machine_no == m) & (le.norm_code == "A05.0")]
            days = max(1, le.prod_date.nunique())
            if len(t01):
                evidence.append(f"Punch break (T01) logged {len(t01)} times, {t01.loss_value.sum():,.0f} min between "
                                f"{len(t01)} times, {t01.loss_value.sum():,.0f} min recorded")
            if r:
                evidence.append(f"Reliability fit β = {r['beta']} → {r['phase']} failures" +
                                (" — a root-cause check beats more regrinds" if r["phase"] in ("early-life", "random") else ""))
            align = bool(re.search(r"align|root|guide|die", question, re.I)) or (r is not None and r["phase"] in ("early-life", "random"))
            action = "Root-cause check: punch-die alignment, guide clearance, strip" if align else "Preventive check: press & tool"
            value = round(float(t01.loss_value.sum()) / days * 26 * 0.4 * vpm - 120 * vpm * 0.35) if len(t01) else 0
            item = {"action_type": "pm", "machine_no": m, "short": short, "shift": "S3", "action": action,
                    "reason": "; ".join(evidence) or "Requested from Ask KERNEL", "value_inr": max(0, value), "priority": 1 if align else 2}

    elif t == "pr":
        from .foresee import coil_risk
        mats = coil_risk()["materials"]
        c = _pick_coil(question, mats)
        if not c:
            return _need("I couldn't find that coil in the material master.")
        qty = c["suggest_qty_kg"] or round(c["daily_kg"] * 30)
        evidence += [f"{c['arrival_prob']*100:.0f}% chance of running out before a new order could arrive (2,000 simulated futures)",
                     f"{c['on_hand_kg']/1000:,.1f} t on hand, using ≈ {c['daily_kg']:,.0f} kg/day",
                     f"Supplier {c['supplier']} ({c['origin']}): promised {c['lead_days']} d, P90 actual {c['lead_p90']} d"]
        if c.get("expedite"):
            evidence.append("Order-by date has already passed — expedite")
        item = {"action_type": "pr", "material_code": c["material_code"], "material_desc": c["description"], "qty_kg": qty,
                "need_by": c.get("risk_order_by") or plan_date, "supplier": c["supplier"], "price": c["price"],
                "short": c["description"], "action": f"PR {qty/1000:,.1f} t {c['description']}",
                "reason": evidence[0] + (" — expedite" if c.get("expedite") else ""), "value_inr": round(qty * c["price"])}

    elif t == "first_off":
        m = _machine(question) or story_press()
        p = store.t("production_log")
        pm = p[p.machine_no == m]
        part = pm.groupby("part_no").scrap_qty.sum().sort_values(ascending=False).index[0] if len(pm) else None
        scrap = float(pm.scrap_qty.sum()) if len(pm) else 0
        evidence += [f"{scrap:,.0f} scrap pieces on {store.mname(m)} in the window" + (f", most on part {part}" if part else ""),
                     "Gate holds series release until the first 5 pieces pass burr, flatness and critical dimensions"]
        item = {"action_type": "first_off", "machine_no": m, "short": store.mname(m), "part_no": part,
                "action": f"First-off approval gate on {store.mname(m)}", "reason": evidence[0],
                "target": round(scrap / max(1, pm.prod_date.nunique()) * 0.5) if len(pm) else None,
                "value_inr": round(scrap * 0.3 * store.avg_price.get(m, 10) * 0.5)}

    else:  # sunday
        m = _machine(question) or story_press()
        mo = (store.window[1].replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        evidence += [f"Adds ≈ 3 shifts of capacity on {store.mname(m)} in {mo:%B %Y}",
                     "Use when the capacity what-if shows the press above 100% load"]
        item = {"action_type": "sunday", "machine_no": m, "short": store.mname(m), "month": f"{mo:%Y-%m}", "sundays": 1,
                "action": f"Sunday shift on {store.mname(m)} ({mo:%b})", "reason": evidence[0],
                "value_inr": round(3 * 480 * store.value_per_min.get(m, 30) * 0.6)}

    meta = act.ACTION_TYPES[t]
    pol = act.policies().get(t, {})
    item["key"] = f"ask:{t}:{item.get('machine_no') or item.get('material_code')}:{dt.datetime.now():%H%M%S}"
    doc = act._payload(item, plan_date)
    approvers = ["Plant Head"] + [ROLE.get(r, r) for r in meta.get("approvers", [])]
    can = act.can_approve(user, t)
    who = item.get("short") or ""
    return {
        "route": "agent-action", "mode": "engine",
        "answer": f"I've drafted a {meta['label'].lower()} for {who}. " + ("Check it, then confirm to post it." if can else
                  "Your role can't post it — it is ready for an approver."),
        "proposal": {"action": item, "action_type": t, "label": meta["label"], "sap": meta["sap"], "owner": ROLE.get(meta["owner"], meta["owner"]),
                     "doc": doc, "evidence": evidence, "value_inr": item.get("value_inr", 0), "approvers": approvers,
                     "can_approve": can, "policy": pol.get("level", "approve"), "plan_date": plan_date,
                     "blocked": None if can else f"{user.get('role_name', 'Your role')} can't approve this. Approvers: {', '.join(approvers)}."},
        "followups": [],
    }


def next_action(out: dict, question: str = "") -> str | None:
    """After a plain answer, the one action that naturally follows it (shown as an 'Act' chip)."""
    route = out.get("route")
    rows = (out.get("table") or {}).get("rows") or []
    try:
        if route == "tool-life-model" and rows:
            return f"Schedule a punch regrind on {rows[0]['machine']}"
        if route == "inventory-model":
            return "Order the coil most likely to run out"
        if route == "why-engine":
            m = _machine(question)
            return f"Raise a work order for {store.mname(m)}" if m else None
    except Exception:  # noqa: BLE001
        return None
    return None


def _need(msg: str) -> dict:
    return {"route": "agent-action", "mode": "engine", "answer": msg, "followups": []}
