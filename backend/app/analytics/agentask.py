"""Ask KERNEL AI → act. Turns an instruction typed in Ask ("raise a work order for MFA-1", "order the riskiest coil",
"give me the loss analysis in Excel") into a DRAFT agent action: the SAP-shaped document, the evidence behind it, its ₹
value and who may approve it. Documents (PDF / Excel) are actions too: they are built at once and logged.

Nothing that touches SAP is posted here — the user confirms in the UI, which calls /api/agents/execute (same rules as
everywhere). The prompt library (/api/ask/library) is written from the live data, so every example names a real press,
coil or customer."""
from __future__ import annotations

import datetime as dt
import re

from .. import actions as act
from ..store import store
from .common import story_press

ROLE = {"maintenance": "Maintenance", "supervisor": "Supervisor", "planning": "Planning", "quality": "Quality",
        "stores": "Stores", "plant_head": "Plant Head", "admin": "Admin"}

VERB = (r"(raise|create|draft|make|open|book|schedule|plan|order|buy|purchase|request|put|add|place|set ?up|start|notify|alert|"
        r"tell|inform|send|message|regrind|reorder|re-order|expedite|arrange|log|move|re-?sequence|re-?route|shift|reserve|copy|"
        r"transfer|watch|monitor|keep|let|revise|update|generate|export|give|prepare|build|download|produce|write|get|email|e-mail|share)")
POLITE = (r"^\s*(hey\s+)?(kernel[,:]?\s*)?(please\s+|pls\s+|can you\s+|could you\s+|would you\s+|i want to\s+|i'd like to\s+|"
          r"i need you to\s+|let's\s+|go ahead and\s+|kindly\s+)*")
DOC_RX = re.compile(r"\b(pdf|excel|xlsx|spreadsheet|workbook|csv|report|export|download|document|hand ?over note|one-pager)\b", re.I)
INTENTS: list[tuple[str, re.Pattern]] = [
    ("watch", re.compile(r"alert me|notify me|let me know|tell me when|keep an eye|\bwatch\b|\bmonitor\b|warn me", re.I)),
    ("notify", re.compile(r"\b(send|message|notify|inform|tell|email|e-mail|share)\b.*\b(maintenance|quality|planning|stores|supervisor|team|teams|plant head)\b", re.I)),
    ("spares", re.compile(r"\bspares?\b|reserve|reservation|mb21", re.I)),
    ("transfer", re.compile(r"copy|learn from|\btwin\b|best practice|kaizen|transfer", re.I)),
    ("move", re.compile(r"\bmove\b|re-?sequence|re-?route|co02|shift (the )?(load|order|part)|sister press|overload", re.I)),
    ("recipe", re.compile(r"recipe|\bsop\b", re.I)),
    ("first_off", re.compile(r"first[- ]?off|approval gate|quality gate|inspection lot|qa32", re.I)),
    ("sunday", re.compile(r"sunday|weekend shift|extra shift|overtime shift", re.I)),
    ("pr", re.compile(r"\bpr\b|requisition|me51n|\bcoil\b|material|steel|strip|reorder|re-order|expedite", re.I)),
    ("regrind", re.compile(r"regrind|re-grind|sharpen", re.I)),
    ("pm", re.compile(r"work order|maintenance order|\bwo\b|iw31|preventive|\bpm\b|alignment|inspection|check|repair|fix|punch|\bdie\b|root.?cause", re.I)),
]
ACT_ICON = {"regrind": "tool", "pm": "wrench", "pr": "box", "first_off": "shield", "sunday": "calendar", "move": "arrow", "watch": "eye",
            "notify": "send", "spares": "box", "transfer": "copy", "recipe": "edit", "report": "layers"}


def _strip(q: str) -> str:
    return re.sub(POLITE, "", q.strip().lower())


def is_action(q: str) -> bool:
    s = _strip(q)
    return bool(re.match(VERB + r"\b", s)) and not re.match(r"^(what|which|why|how|when|where|who|is|are|do|does|did|show|list)\b", q.strip().lower())


def is_document(q: str) -> bool:
    s = _strip(q)
    if not DOC_RX.search(s):
        return False
    return bool(re.match(VERB + r"\b", s) or re.match(r"^(i need|i want|can i (get|have)|could i (get|have)|may i have)\b", s)
                or re.search(r"\b(as|in|to) (a )?(pdf|excel|xlsx|spreadsheet|csv)\b", s))


def _machine(q: str) -> str | None:
    from .ask import _machine_in
    return _machine_in(q)


# ============================================================================ the prompt library (written from live data)
def library(user: dict) -> dict:
    """Ask / Act / Documents / For my role — every example names a real press, coil, customer or day."""
    role = user.get("role", "")
    pages = set(user.get("pages") or [])
    names = _names()
    ask = [
        {"q": f"Why was plant OEE low on {names['worst_day']}?", "tag": "Root cause", "icon": "spark"},
        {"q": f"Why was {names['story']} OEE low on {names['story_day']}?", "tag": "Root cause", "icon": "spark"},
        {"q": "Where are we losing the most money in October?", "tag": "Money", "icon": "bolt"},
        {"q": "Which punch is most likely to break in the next 24 hours?", "tag": "Predictive", "icon": "tool"},
        {"q": "Compare OEE of shifts S1, S2 and S3", "tag": "Shifts", "icon": "gauge"},
        {"q": "Top 5 breakdown causes by hours", "tag": "Breakdowns", "icon": "wrench"},
        {"q": "Which machines are under breakdown right now?", "tag": "Breakdowns", "icon": "wrench"},
        {"q": f"What will {names['customer']} order in the next 3 months?", "tag": "Forecast", "icon": "trend"},
        {"q": f"Can we deliver if {names['customer']} orders 20% more?", "tag": "What-if", "icon": "target"},
        {"q": "Which coil must I order today?", "tag": "Coil", "icon": "coil"},
        {"q": "Which part has the highest setting scrap?", "tag": "Quality", "icon": "scrap"},
        {"q": "Which supplier is most often late?", "tag": "Suppliers", "icon": "factory"},
    ]
    acts = [
        ("regrind", f"Schedule a punch regrind on {names['regrind']}"),
        ("pm", f"Raise a root-cause work order for {names['cause']}"),
        ("pr", "Order the coil most likely to run out"),
        ("first_off", f"Put a first-off gate on {names['scrap_press']}"),
        ("move", "Move the overload to a sister press"),
        ("sunday", f"Request a Sunday shift on {names['overload']} next month"),
        ("watch", f"Alert me when {names['story']} OEE drops below 60%"),
        ("spares", f"Reserve spares for {names['next_fail']}"),
        ("transfer", f"Start a copy-the-twin task for {names['twin_press']}"),
        ("recipe", f"Revise the setup recipe on {names['scrap_press']}"),
        ("notify", f"Send maintenance a note: {names['next_fail']} is likely to fail this week"),
    ]
    act_rows = [{"action_type": t, "q": q, "label": act.ACTION_TYPES[t]["label"], "sap": act.ACTION_TYPES[t]["sap"],
                 "icon": ACT_ICON.get(t, "agents"), "can": act.can_approve(user, t)} for t, q in acts]
    from .reports import KINDS
    docs_q = [("plant", "Make a PDF plant report for this month"), ("losses", "Export the loss analysis to Excel"),
              ("breakdowns", "Give me the breakdown log as an Excel file"), ("coil", "Create the coil order plan in Excel"),
              ("handover", "Write the last shift's handover as a PDF"), ("tools", "Export the tool decisions for the next 24 hours to Excel"),
              ("demand", "Make the demand plan as an Excel file"), ("quality", "Export the setup scrap analysis to Excel")]
    docs = [{"q": q, "kind": k, "format": KINDS[k]["fmt"] if "PDF" not in q else "pdf", "icon": "layers",
             "can": KINDS[k]["page"] in pages or role in ("plant_head", "admin")} for k, q in docs_q]
    docs = [x for x in docs if x["can"]]
    mine = {
        "maintenance": [0, 3, 5, 6], "quality": [10, 2, 0], "planning": [7, 8, 4], "stores": [9, 11, 7],
        "supervisor": [4, 1, 3, 5], "plant_head": [2, 0, 8, 9], "admin": [2, 0, 4],
    }.get(role, [0, 2, 3])
    role_acts = {"maintenance": ["regrind", "pm", "spares", "notify"], "quality": ["first_off", "recipe", "watch"],
                 "planning": ["move", "sunday", "pr"], "stores": ["pr", "spares"], "supervisor": ["transfer", "watch", "first_off"],
                 "plant_head": ["pm", "move", "pr", "transfer"], "admin": ["watch", "notify"]}.get(role, [])
    role_docs = {"maintenance": ["breakdowns", "tools"], "quality": ["quality"], "planning": ["demand", "coil"], "stores": ["coil"],
                 "supervisor": ["handover", "losses"], "plant_head": ["plant", "losses"], "admin": ["plant"]}.get(role, [])
    my = ([{**ask[i], "kind": "ask"} for i in mine if i < len(ask)] +
          [{**a, "kind": "act"} for a in act_rows if a["action_type"] in role_acts] +
          [{**d_, "kind": "doc"} for d_ in docs if d_["kind"] in role_docs])
    return {"role": ROLE.get(role, role), "ask": ask, "act": act_rows, "docs": docs, "mine": my,
            "chips": [ask[0]["q"], act_rows[0]["q"], docs[0]["q"] if docs else ask[3]["q"]]}


def _names() -> dict:
    """Real names for the examples. Each lookup is guarded: a missing model never breaks the library."""
    from .common import oee_of
    p = store.t("production_log")
    out = {"story": store.mname(story_press() or ""), "worst_day": "", "story_day": "", "customer": "BMW Group", "regrind": "the riskiest press",
           "cause": store.mname(story_press() or ""), "scrap_press": store.mname(story_press() or ""), "overload": "the busiest press",
           "next_fail": "the riskiest press", "twin_press": "the press with the biggest gap"}
    try:
        day = {d: oee_of(g)["oee"] or 1 for d, g in p.groupby("prod_date")}
        out["worst_day"] = f"{min(day, key=day.get):%d %b}".lstrip("0")
        sp = story_press()
        if sp:
            g = p[p.machine_no == sp]
            dd = {d: oee_of(x)["oee"] or 1 for d, x in g.groupby("prod_date")}
            out["story_day"] = f"{min(dd, key=dd.get):%d %b}".lstrip("0")
    except Exception:  # noqa: BLE001
        pass
    try:
        from .foresight import tools_board
        b = tools_board()["rows"]
        out["regrind"] = next((r["short"] for r in b if r["decision"] == "regrind"), out["regrind"])
        out["cause"] = next((r["short"] for r in b if r["decision"] == "cause"), out["cause"])
    except Exception:  # noqa: BLE001
        pass
    try:
        from .qstory import story
        g = story("plant_head")["groups"]
        out["scrap_press"] = g[0]["short"] if g else out["scrap_press"]
    except Exception:  # noqa: BLE001
        pass
    try:
        from .maint import story as ms
        n = ms()["next"]
        out["next_fail"] = n[0]["short"] if n else out["next_fail"]
    except Exception:  # noqa: BLE001
        pass
    try:
        from .lossstory import story as ls
        f = ls()["fixes"]
        out["twin_press"] = f[0]["twin"]["short"] if f and f[0].get("twin") else out["twin_press"]
    except Exception:  # noqa: BLE001
        pass
    try:
        from .planning import capacity
        c = capacity()
        out["overload"] = c["machines"][0]["short"] if c["machines"] else out["overload"]
    except Exception:  # noqa: BLE001
        pass
    try:
        s = store.t("sales_history")
        top = s.groupby("customer_code").qty.sum().sort_values(ascending=False).index[0]
        out["customer"] = str(store.t("customers").set_index("code").name.get(top, out["customer"]))
    except Exception:  # noqa: BLE001
        pass
    return out


def capabilities(user: dict) -> list[dict]:
    """What this role can ask KERNEL AI to do — kept for older clients; the library supersedes it."""
    return [{k: a[k] for k in ("action_type", "label", "q", "sap", "can")} for a in library(user)["act"]]


# ============================================================================ documents
def document(question: str, user: dict) -> dict:
    from ..auth import ROLE_PAGES
    from .reports import KINDS, build, fmt_of, kind_of
    kind = kind_of(question)
    fmt = fmt_of(question, kind)
    page = KINDS[kind]["page"]
    role = user.get("role", "")
    if role not in ("plant_head", "admin") and page not in ROLE_PAGES.get(role, []):
        return {"route": "agent-action", "mode": "engine", "followups": [],
                "answer": f"{KINDS[kind]['title']} comes from a page your role doesn't see, so I can't put it in a document for you. "
                          f"A plant head can."}
    doc = build(kind, fmt)
    plan_date = (store.window[1] + dt.timedelta(days=1)).isoformat()
    item = {"action_type": "report", "key": f"doc:{doc['id']}", "short": doc["title"], "format": fmt.upper(), "report": kind,
            "title": doc["title"], "action": f"{doc['title']} · {fmt.upper()}", "reason": question[:200], "value_inr": 0}
    rec = act.execute(item, plan_date, user, mode="auto")
    parts = ", ".join(doc["sections"][:5])
    return {"route": "document", "mode": "engine", "followups": [],
            "answer": f"Your {doc['title']} {'PDF' if fmt == 'pdf' else 'Excel file'} is ready. Inside: {parts}.",
            "document": {**doc, "doc_no": rec.get("doc_no")}}


# ============================================================================ actions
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
    if is_document(question):
        return document(question, user)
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
        from .foresee import REGRIND_MIN
        from .tools import tool_life
        tl = {x["machine_no"]: x for x in tool_life()["machines"]}
        m = _machine(question)
        if not m:
            if t == "regrind" and tl:
                try:
                    from .foresight import tools_board
                    m = next((r["machine_no"] for r in tools_board()["rows"] if r["decision"] == "regrind"), next(iter(tl)))
                except Exception:  # noqa: BLE001
                    m = next(iter(tl))
            else:
                m = story_press()
        if not m:
            return _need("Which press? Try “Raise a work order for MFA-1”.")
        short = store.mname(m)
        x = tl.get(m)
        vpm = store.value_per_min.get(m, 30.0)
        if t == "regrind":
            if x:
                evidence += [f"{x['prob_24h']*100:.0f}% chance of a punch break in the next 24 h ({x['prob_next_shift']*100:.0f}% next shift)",
                             f"{x['strokes_since_last']:,} strokes since the last break; a punch usually lasts ≈ {x['mean_life_strokes']:,} here",
                             f"An unplanned break here averages {x['mean_break_min']:.0f} min ≈ ₹{x['mean_break_min']*vpm:,.0f} of contribution"]
                shift = x["suggested_shift"]
                value = round(x["prob_24h"] * x["mean_break_min"] * vpm - REGRIND_MIN * vpm * 0.35)
            else:
                shift, value = "next changeover", 0
            item = {"action_type": "regrind", "machine_no": m, "short": short, "shift": shift,
                    "action": f"Planned punch regrind ({REGRIND_MIN} min)", "reason": evidence[0] if evidence else "Requested from Ask KERNEL AI",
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
                evidence.append(f"Punch break (T01) logged {len(t01)} times, {t01.loss_value.sum():,.0f} min in the window")
            if r and r.get("beta"):
                evidence.append(f"Failure pattern β = {r['beta']} → {r['phase']} breaks" +
                                (" — a root-cause check beats more regrinds" if r["phase"] in ("early-life", "random") else ""))
            align = bool(re.search(r"align|root|guide|die", question, re.I)) or (r is not None and r.get("phase") in ("early-life", "random"))
            action = "Root-cause check: punch-die alignment, guide clearance, strip" if align else "Preventive check: press & tool"
            value = round(float(t01.loss_value.sum()) / days * 26 * 0.4 * vpm - 120 * vpm * 0.35) if len(t01) else 0
            item = {"action_type": "pm", "machine_no": m, "short": short, "shift": "S3", "action": action,
                    "reason": "; ".join(evidence) or "Requested from Ask KERNEL AI", "value_inr": max(0, value), "priority": 1 if align else 2}

    elif t == "pr":
        from .foresee import coil_risk
        mats = coil_risk()["materials"]
        c = _pick_coil(question, mats)
        if not c:
            return _need("I couldn't find that coil in the material master.")
        qty = c["suggest_qty_kg"] or round(c["daily_kg"] * 30)
        evidence += [f"{c['arrival_prob']*100:.0f}% chance of running out before a new order could arrive (2,000 simulated futures)",
                     f"{c['on_hand_kg']/1000:,.1f} t on hand, using ≈ {c['daily_kg']:,.0f} kg/day",
                     f"Supplier {c['supplier']} ({c['origin']}): promised {c['lead_days']} d, 8 in 10 arrive within {c['lead_p90']} d"]
        if c.get("expedite"):
            evidence.append("Order-by date has already passed — expedite")
        item = {"action_type": "pr", "material_code": c["material_code"], "material_desc": c["description"], "qty_kg": qty,
                "need_by": c.get("risk_order_by") or plan_date, "supplier": c["supplier"], "price": c["price"],
                "short": c["description"], "action": f"PR {qty/1000:,.1f} t {c['description']}",
                "reason": evidence[0] + (" — expedite" if c.get("expedite") else ""), "value_inr": round(qty * c["price"])}

    elif t == "first_off":
        m = _machine(question) or _scrap_press() or story_press()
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

    elif t == "sunday":
        m = _machine(question) or _overloaded() or story_press()
        mo = (store.window[1].replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        evidence += [f"Adds ≈ 3 shifts of capacity on {store.mname(m)} in {mo:%B %Y}",
                     "Use when the capacity what-if shows the press above 100% load"]
        item = {"action_type": "sunday", "machine_no": m, "short": store.mname(m), "month": f"{mo:%Y-%m}", "sundays": 1,
                "action": f"Sunday shift on {store.mname(m)} ({mo:%b})", "reason": evidence[0],
                "value_inr": round(3 * 480 * store.value_per_min.get(m, 30) * 0.6)}

    elif t == "move":
        from .planning import capacity
        cap = capacity()
        mv = [s for s in cap["suggestions"] if s["type"] == "move"]
        m = _machine(question)
        if m:
            mv = [s for s in mv if s["machine_no"] == m] or mv
        if not mv:
            return _need("No press is over its capacity in the next three months, so there is nothing to move. "
                         "Try a what-if on the Capacity page first.")
        s = mv[0]
        over = next((r for r in cap["machines"] if r["machine_no"] == s["machine_no"]), {})
        evidence += [f"{s['short']} peaks at {(over.get('peak_load') or 0)*100:.0f}% load", s["text"]]
        item = {"action_type": "move", "machine_no": s["to_machine"], "from_machine": s["machine_no"], "short": s["to_short"],
                "part_no": s["part_no"], "qty": s["qty"], "shift": "S1", "customer": None,
                "action": f"Move {s['qty']:,} pcs of {s['part_no']} to {s['to_short']}", "reason": s["text"], "value_inr": 0}

    elif t == "watch":
        m = _machine(question) or story_press()
        low = question.lower()
        num_ = re.search(r"(\d+(?:\.\d+)?)\s*%", question)
        metric = ("Punch break risk (24 h)" if re.search(r"punch|tool|break", low) else
                  "Coil stock-out risk" if re.search(r"coil|stock|steel", low) else
                  "Setting scrap per setup" if re.search(r"scrap|setup", low) else "OEE (shift)")
        cond = (f"{'below' if re.search(r'below|under|drops|falls|less', low) else 'above'} {num_.group(1)}%" if num_ else
                "below 60%" if metric.startswith("OEE") else "above 35%")
        evidence += [f"Checks {metric} for {store.mname(m)} at the end of every shift",
                     f"Sends you a Teams message when it is {cond}"]
        item = {"action_type": "watch", "machine_no": m, "short": store.mname(m), "metric": metric, "condition": cond,
                "notify": ROLE.get(user.get("role"), "you"), "action": f"Alert: {store.mname(m)} {metric} {cond}",
                "reason": evidence[0], "value_inr": 0}

    elif t == "notify":
        low = question.lower()
        to = next((r for r in ("maintenance", "quality", "planning", "stores", "supervisor", "plant head") if r in low), "team")
        body = re.split(r":|\bthat\b", question, maxsplit=1)
        msg = body[1].strip() if len(body) > 1 and body[1].strip() else question
        m = _machine(question)
        evidence += [f"Message to {to.title()} via Microsoft Teams (simulated in the POC)", f"“{msg[:160]}”"]
        item = {"action_type": "notify", "machine_no": m, "short": to.title(), "to": to.title(), "message": msg,
                "action": f"Message to {to.title()}: {msg[:60]}", "reason": msg, "value_inr": 0}

    elif t == "spares":
        from .maint import story as ms
        s = ms()
        m = _machine(question)
        row = next((x for x in s["next"] if x["machine_no"] == m), None) if m else None
        row = row or next((x for x in s["next"] if x["spares"]), None)
        if not row or not row["spares"]:
            return _need("I couldn't find typical spares for that machine's faults in the breakdown history.")
        items = [{"part": p["part"], "qty": 1, "unit_inr": p["unit_inr"]} for p in row["spares"][:3]]
        evidence += [f"{row['p7']*100:.0f}% chance of a {row['family'].lower()} breakdown on {row['short']} in the next 7 days",
                     "Parts most often used for this fault: " + ", ".join(f"{p['part']} ({p['times']}×)" for p in row["spares"][:3])]
        item = {"action_type": "spares", "machine_no": row["machine_no"], "short": row["short"], "items": items,
                "cost_center": store.machine_index.loc[row["machine_no"], "cost_center"] if row["machine_no"] in store.machine_index.index else None,
                "action": f"Spares for {row['family'].lower()}: " + ", ".join(p["part"] for p in items), "reason": evidence[0],
                "value_inr": sum(p["unit_inr"] for p in items)}

    elif t == "transfer":
        from .lossstory import story as ls
        fixes = ls()["fixes"]
        m = _machine(question)
        pick = None
        for f in fixes:
            for tw in f.get("twins", []):
                if (m and tw["machine_no"] == m) or (not m and tw is f.get("twin")):
                    pick = (f, tw)
                    break
            if pick:
                break
        if not pick:
            return _need("I couldn't find a better-performing sister machine for that one.")
        f, tw = pick
        u = "min" if tw.get("unit") == "min" else "pcs"
        evidence += [f"{f['desc']}: {tw['short']} needs {tw['rate']:.0f} {u} per 1,000 planned min; {tw['peer_short']} needs {tw['peer_rate']:.0f}",
                     f"Getting {tw['short']} to the typical level is worth ₹{tw['gain_inr']/1e5:.1f} L a month"]
        item = {"action_type": "transfer", "machine_no": tw["machine_no"], "short": tw["short"], "to_short": tw["short"],
                "peer": tw["peer"], "peer_short": tw["peer_short"], "loss": f["desc"],
                "action": f"Copy {tw['peer_short']}'s way: {f['desc']}"[:60], "reason": evidence[0], "value_inr": tw["gain_inr"]}

    else:  # recipe
        from .qstory import recipe, story
        g = story("quality")["groups"]
        m = _machine(question)
        grp = next((x for x in g if x["machine_no"] == m), None) if m else (g[0] if g else None)
        if not grp:
            return _need("That press has fewer than 3 recorded setups for any part, so there is no best recipe yet.")
        r = recipe(grp["machine_no"], grp["part_no"], "quality")
        evidence += [f"Best three setups of {grp['short']} · part {grp['part_no']} average {r['best3']} pcs setting scrap vs a normal {r['median']}",
                     "Last setup left the best range on: " + (", ".join(r["off"]) or "nothing")]
        item = {"action_type": "recipe", "machine_no": grp["machine_no"], "short": grp["short"], "part_no": grp["part_no"],
                "values": {p["param"]: p["best"] for p in r["params"]}, "evidence": evidence[0],
                "action": f"Recipe revision · {grp['short']} · {grp['part_no']}", "reason": evidence[0], "value_inr": grp["value_inr"]}

    meta = act.ACTION_TYPES[t]
    pol = act.policies().get(t, {})
    item["key"] = f"ask:{t}:{item.get('machine_no') or item.get('material_code') or item.get('short')}:{dt.datetime.now():%H%M%S}"
    doc = act._payload(item, plan_date)
    approvers = ["Plant Head"] + [ROLE.get(r, r) for r in meta.get("approvers", [])]
    can = act.can_approve(user, t)
    who = item.get("short") or ""
    return {
        "route": "agent-action", "mode": "engine",
        "answer": f"I've drafted {'an' if meta['label'][:1].lower() in 'aeiou' else 'a'} {meta['label'] if meta['label'].startswith('Sunday') else meta['label'][:1].lower() + meta['label'][1:]} for {who}. " + ("Check it, then confirm to post it." if can else
                  "Your role can't post it — it is ready for an approver."),
        "proposal": {"action": item, "action_type": t, "label": meta["label"], "sap": meta["sap"], "owner": ROLE.get(meta["owner"], meta["owner"]),
                     "doc": doc, "evidence": evidence, "value_inr": item.get("value_inr", 0), "approvers": approvers,
                     "can_approve": can, "policy": pol.get("level", "approve"), "plan_date": plan_date,
                     "blocked": None if can else f"{user.get('role_name', 'Your role')} can't approve this. Approvers: {', '.join(approvers)}."},
        "followups": [],
    }


def _scrap_press() -> str | None:
    try:
        from .qstory import story
        g = story("plant_head")["groups"]
        return g[0]["machine_no"] if g else None
    except Exception:  # noqa: BLE001
        return None


def _overloaded() -> str | None:
    try:
        from .planning import capacity
        c = capacity()
        return c["machines"][0]["machine_no"] if c["machines"] else None
    except Exception:  # noqa: BLE001
        return None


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
            return f"Raise a work order for {store.mname(m)}" if m else "Export the loss analysis to Excel"
        if route == "capacity-model":
            return "Move the overload to a sister press"
        if route == "forecast-model":
            return "Make the demand plan as an Excel file"
    except Exception:  # noqa: BLE001
        return None
    return None


def _need(msg: str) -> dict:
    return {"route": "agent-action", "mode": "engine", "answer": msg, "followups": []}
