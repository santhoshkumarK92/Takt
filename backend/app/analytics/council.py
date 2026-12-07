"""Plant Agent Council — three specialist agents negotiate one plan for the next production day.

* Maintenance Agent  — Tool Life Ledger risk + repeat breakdown faults
* Quality Agent      — Setting-Scrap Coach (setups over target) + scrap hotspots
* Planning Agent     — customer schedules, machine load, alternate machines from the real part map
* Coordinator        — resolves conflicts (e.g. stopping a press that carries a BMW part) and
                       values every action in ₹ (expected loss avoided − planned cost).
The plan is deterministic and auditable; GPT-4.1 (optional) only writes the summary.
"""
from __future__ import annotations

import datetime as dt

from ..llm import polish
from ..store import store
from .common import memo, oee_of, prod, story_press
from .planning import _family, capacity
from .quality import breakdowns, setting_coach
from .tools import tool_life

AGENTS = [
    {"id": "maintenance", "name": "Maintenance Agent", "color": "#F2A541", "icon": "wrench",
     "goal": "Prevent unplanned stops — punch breaks and repeat faults"},
    {"id": "quality", "name": "Quality Agent", "color": "#E5566B", "icon": "shield",
     "goal": "Cut setting scrap and protect PPM"},
    {"id": "planning", "name": "Planning Agent", "color": "#8B7CF6", "icon": "calendar",
     "goal": "Hit customer schedules with the least disruption"},
    {"id": "supply", "name": "Supply Agent", "color": "#1BA39C", "icon": "box",
     "goal": "Keep coil flowing — no line stop for material"},
    {"id": "coordinator", "name": "Coordinator", "color": "#3080C3", "icon": "spark",
     "goal": "Merge proposals, resolve conflicts, value the plan, execute"},
]
REGRIND_MIN = 90


@memo
def council(plan_date: str | None = None) -> dict:
    a, b = store.window
    pdate = dt.date.fromisoformat(plan_date) if plan_date else b + dt.timedelta(days=1)
    tl = tool_life()
    coach = setting_coach()
    bd = breakdowns()
    cap = capacity()
    le = store.t("loss_events")
    parts = store.t("parts").set_index("part_no")
    cust = store.t("customers").set_index("code")
    mp = store.t("machine_parts")
    p = prod()
    last_part = p.sort_values(["prod_date", "shift_code"]).groupby("machine_no").part_no.last().to_dict()
    oee_m = {m: (oee_of(g)["oee"] or 0.6) for m, g in p.groupby("machine_no")}
    load = {r_["machine_no"]: r_["peak_load"] for r_ in cap["machines"]}
    transcript, plan = [], []

    def say(agent, text, kind="say"):
        transcript.append({"agent": agent, "text": text, "kind": kind, "step": len(transcript)})

    say("coordinator", f"Council open for {pdate:%a %d %b %Y}. Inputs: shop-floor data, Tool Life Ledger, "
                       f"Setting-Scrap Coach, customer schedules. Each agent, table your top risks.")

    # ---- maintenance proposals
    risky = [t for t in tl["machines"] if t["status"] in ("critical", "warning")][:3]
    if not risky:
        risky = tl["machines"][:2]
    # tool room does one regrind per shift: highest risk gets its lowest-load shift, others follow
    shift_cycle = ["S1", "S2", "S3"]
    taken: set[str] = set()
    for t in risky:
        pref = t["suggested_shift"]
        order_ = [pref] + [x for x in shift_cycle if x != pref]
        t["suggested_shift"] = next((x for x in order_ if x not in taken), pref)
        taken.add(t["suggested_shift"])
    stops = []
    for t in risky:
        m = t["machine_no"]
        ev_min = float(t.get("mean_break_min") or 60)
        q03 = float(le[(le.machine_no == m) & (le.norm_code == "Q03")].loss_value.mean() or 10)
        vpm = store.value_per_min.get(m, 30)
        price = store.avg_price.get(m, 20)
        expected_loss = t["prob_24h"] * (ev_min * vpm + q03 * price * 2)
        planned_cost = REGRIND_MIN * vpm * 0.35   # regrind in lowest-load shift, ~35% of output at risk
        value = expected_loss - planned_cost
        risk_txt = f"{t['prob_next_shift']*100:.0f}% break risk next shift ({t['prob_24h']*100:.0f}% within 24h)"
        if value > 0:
            stops.append(t)
            say("maintenance", f"{t['short']}: punch has run {t['strokes_since_last']:,} strokes since its last break; learned life ≈ "
                               f"{t['mean_life_strokes']:,}. {risk_txt}. A break here has cost {ev_min:.0f} min on average — "
                               f"I want a {REGRIND_MIN}-min regrind in {t['suggested_shift']}.")
            plan.append({"key": f"regrind:{m}", "action_type": "regrind", "agent": "maintenance", "machine_no": m, "short": t["short"],
                         "avoid_min": round(t["prob_24h"] * ev_min, 1),
                         "shift": t["suggested_shift"], "owner": "Tool room + Maintenance",
                         "action": f"Planned punch regrind ({REGRIND_MIN} min)",
                         "reason": f"{risk_txt}; an unplanned break averages {ev_min:.0f} min + setting scrap",
                         "value_inr": round(value), "priority": 1 if t["status"] == "critical" else 2})
        else:
            say("maintenance", f"{t['short']}: {risk_txt}, but breaks here are short ({ev_min:.0f} min avg). A planned stop costs "
                               f"more than it saves — I'll monitor and regrind at the next planned changeover.")
            plan.append({"key": f"watch:{m}", "action_type": "watch", "agent": "maintenance", "machine_no": m, "short": t["short"],
                         "shift": "next changeover", "owner": "Maintenance", "action": "Monitor punch; regrind at next changeover",
                         "reason": f"{risk_txt}; planned stop not worth it today", "value_inr": 0, "priority": 3})
    try:
        from .foresee import reliability
        rel = {x["machine_no"]: x for x in reliability()["machines"]}
    except Exception:  # noqa: BLE001
        rel = {}
    sp = story_press()
    sr = rel.get(sp) if sp else None
    if sr and sr.get("phase") in ("early-life", "random") and sp not in {t["machine_no"] for t in stops}:
        t01 = le[(le.machine_no == sp) & (le.norm_code == "A05.0")]
        days = max(1, le.prod_date.nunique())
        per_day = float(t01.loss_value.sum()) / days
        vpm_s = store.value_per_min.get(sp, 30)
        val = per_day * 26 * 0.4 * vpm_s - 120 * vpm_s * 0.35
        say("maintenance", f"{store.mname(sp)} is different: a punch break was logged in {sr['break_shifts']} of {sr['shifts']} shifts. "
                           f"The reliability fit gives β = {sr['beta']} — breaks come EARLY, not from wear. More regrinds won't fix it. "
                           f"I want a 2-hour punch-die alignment and guide-clearance check instead.")
        plan.append({"key": f"pm:align:{sp}", "action_type": "pm", "agent": "maintenance", "machine_no": sp, "short": store.mname(sp),
                     "shift": "S3", "owner": "Maintenance + Tool room", "action": "Root-cause check: punch-die alignment, guide clearance, strip",
                     "reason": f"T01 break in {sr['break_shifts']}/{sr['shifts']} shifts; Weibull β {sr['beta']} < 1 = early-life failures "
                               f"(value ≈ 40% fewer breaks over a month)",
                     "value_inr": round(val), "priority": 1, "avoid_min": round(per_day * 0.4, 1), "story": True})
        stops.append({"machine_no": sp, "short": store.mname(sp), "suggested_shift": "S3"})
    rep = [r_ for r_ in bd["repeats"] if r_["machine_no"] in {t["machine_no"] for t in stops}][:1] or bd["repeats"][:1]
    for r_ in rep:
        say("maintenance", f"Also: {r_['short']} has {r_['count']} repeat '{r_['family']}' breakdowns. "
                           f"Bundle a check while the tool is out: {r_['suggestion'].split(';')[0]}.")
        plan.append({"key": f"pm:{r_['machine_no']}", "action_type": "pm", "agent": "maintenance", "machine_no": r_["machine_no"],
                     "short": r_["short"], "shift": "with regrind", "owner": "Maintenance",
                     "action": f"Bundled PM: {r_['family'].lower()} check",
                     "reason": f"{r_['count']} repeats, {r_['hours']:.0f} h since Jul. {r_['suggestion']} (value ≈ 30% of monthly repeat downtime)",
                     "value_inr": round(r_["hours"] / 5 * 0.3 * 60 * store.value_per_min.get(r_["machine_no"], 30)), "priority": 3})

    # ---- planning objections and moves
    alt_used: set[str] = set()
    tracked = set(store.t("machines").query("oee_mode == 'full'").machine_no)
    for t in stops:
        m = t["machine_no"]
        part = last_part.get(m)
        if not part:
            continue
        cc = parts.customer_code.get(part)
        cname = cust.name.get(cc, "a customer") if cc else "a customer"
        cur_spm = float(mp[(mp.machine_no == m) & (mp.part_no == part)].spm.max() or 25)
        alts = mp[(mp.part_no == part) & (mp.machine_no != m) & (mp.spm >= 0.5 * cur_spm) & mp.machine_no.isin(tracked) &
                  (mp.machine_no.map(_family) == _family(m))].sort_values("spm", ascending=False)
        alt = None
        for x in alts.itertuples():
            if ((load.get(x.machine_no) or 0) < 0.9 and x.machine_no not in {r2["machine_no"] for r2 in stops}
                    and x.machine_no not in alt_used):
                alt = x
                alt_used.add(x.machine_no)
                break
        lost = REGRIND_MIN * cur_spm * oee_m.get(m, 0.6)
        if alt is not None:
            say("planning", f"Objection on {t['short']}: it carries {part} for {cname}. A {REGRIND_MIN}-min stop costs "
                            f"~{lost:,.0f} pcs. {store.mname(alt.machine_no)} runs {part} at {alt.spm:g} SPM and has headroom — "
                            f"I can move the batch there.", "objection")
            plan.append({"key": f"move:{m}:{part}", "action_type": "move", "from_machine": m, "part_no": part,
                         "qty": round(lost), "customer": cname, "agent": "planning", "machine_no": alt.machine_no,
                         "short": store.mname(alt.machine_no), "shift": t["suggested_shift"], "owner": "PPC",
                         "action": f"Run {part} ({cname}) on {store.mname(alt.machine_no)} during regrind",
                         "reason": f"Protects ~{lost:,.0f} pcs of {cname} schedule", "value_inr": round(lost * parts.unit_price_inr.get(part, 20) * 0.15),
                         "priority": 1})
        else:
            say("planning", f"{t['short']} carries {part} for {cname} and no alternate machine has headroom. "
                            f"Please {'run the check' if t['machine_no'] == sp else 'regrind'} in {t['suggested_shift']} only — lowest load.", "objection")
    tight = [r_ for r_ in cap["machines"] if (r_["peak_load"] or 0) > 0.95 or (r_["machine_no"] == sp and (r_["peak_load"] or 0) > 0.85)][:2]
    for r_ in tight:
        say("planning", f"Heads-up: {r_['short']} is loaded to {r_['peak_load']*100:.0f}% in the peak month. "
                        f"Every lost hour there is hard to recover.")

    # ---- quality
    over = [c for c in coach["rows"] if c["last_over"] and c["best"] < c["last"] and c["setups"] >= 3]
    over = (sorted(over, key=lambda c: (c["machine_no"] != sp, -c["saving_potential_pcs"]))[:2]) or coach["rows"][:1]
    for c in over:
        say("quality", f"{c['short']} / {c['part_no']}: last setup scrapped {c['last']} pcs vs learned target {c['target']}. "
                       f"After any regrind or move, require first-off approval using Setup Memory (best setup: {c['best']} pcs).")
        plan.append({"key": f"setup:{c['machine_no']}:{c['part_no']}", "action_type": "first_off", "part_no": c["part_no"],
                     "target": c["target"], "avoid_min": round(max(0, c["last"] - c["target"]) / 25, 1),
                     "agent": "quality", "machine_no": c["machine_no"],
                     "short": c["short"], "shift": "next setup", "owner": "Quality + Setter",
                     "action": f"First-off gate with Setup Memory for {c['part_no']}",
                     "reason": f"Setting scrap {c['last']} vs target {c['target']} pcs",
                     "value_inr": round(max(0, c["last"] - c["target"]) * store.avg_price.get(c["machine_no"], 20) * 3), "priority": 2})

    # ---- supply
    try:
        from .foresee import coil_risk
        risk = [x for x in coil_risk()["materials"] if x["stockout_prob"] >= 0.3][:2]
    except Exception:  # noqa: BLE001
        risk = []
    for x in risk:
        need_by = x["risk_order_by"] if x["risk_order_by"] and x["risk_order_by"] > pdate.isoformat() else pdate.isoformat()
        say("supply", f"{x['description']}: {x['stockout_prob']*100:.0f}% of 2,000 simulated futures run out of coil "
                      f"(supplier P90 lead time {x['lead_p90']} days). I've drafted a purchase requisition for "
                      f"{x['suggest_qty_kg']:,.0f} kg — Stores to approve.")
        plan.append({"key": f"pr:{x['material_code']}", "action_type": "pr", "agent": "supply", "machine_no": None,
                     "short": x["description"], "shift": "today", "owner": "Stores / Purchase",
                     "action": f"Purchase requisition: {x['suggest_qty_kg']:,.0f} kg {x['description']}",
                     "reason": f"{x['stockout_prob']*100:.0f}% stock-out risk; {x['supplier']}", "material_code": x["material_code"],
                     "material_desc": x["description"], "qty_kg": x["suggest_qty_kg"], "need_by": need_by,
                     "supplier": x["supplier"], "price": x["price"],
                     "value_inr": round(x["stockout_prob"] * 5 * float(x["daily_kg"] or 0) * x["price"] * 0.6), "priority": 2})

    # ---- coordinator resolution
    moved = {x["key"].split(":")[1] for x in plan if x["key"].startswith("move:")}
    say("coordinator", "Resolution: " + "; ".join(
        f"regrind {x['short']} in {x['shift']}" + (" with its batch moved" if x["machine_no"] in moved else "")
        for x in plan if x["key"].startswith("regrind:")) + (". " + ", ".join(x["short"] for x in plan if x["key"].startswith("watch:")) +
        " on watch" if any(x["key"].startswith("watch:") for x in plan) else "") + ". Quality gates added after each setup. "
        "Plan valued below — approve or reject each action.", "resolution")
    if sp and any(x["key"] == f"pm:align:{sp}" for x in plan):
        moved_sp = any(x.get("from_machine") == sp for x in plan)
        say("coordinator", f"Conflict on {store.mname(sp)}: it is our biggest punch-break problem AND one of the most loaded presses. "
                           f"Decision: no extra regrinds (the data says they won't help); one 2-hour root-cause check in S3"
                           + (", with its batch moved to the alternate press" if moved_sp else ", lowest-load shift") +
                           ", and a first-off gate on the next setup.", "resolution")
    plan.sort(key=lambda x: (x["priority"], -x["value_inr"]))
    total = sum(max(0, x["value_inr"]) for x in plan)
    dec = store.t("council_decisions")
    decided = {}
    if len(dec):
        d2 = dec[dec.plan_date == pdate].sort_values("created_at")
        decided = {r_.action_key: {"decision": r_.decision, "by": store.role_label(r_.decided_by, getattr(r_, "role_code", None))} for r_ in d2.itertuples()}
    from .. import actions as act
    pol = act.policies()
    roles = store.t("roles").set_index("code").name.to_dict()
    for x in plan:
        x["decision"] = decided.get(x["key"])
        t = x.get("action_type", "watch")
        meta = act.ACTION_TYPES.get(t, {})
        x["approvers"] = ["Plant Head"] + [roles.get(r_, r_) for r_ in meta.get("approvers", [])]
        x["sap"] = meta.get("sap")
        x["autonomy"] = pol.get(t, {}).get("level", "approve")
    # ---- simulate the plan: expected OEE tomorrow with and without it
    p7 = p[p.prod_date >= b - dt.timedelta(days=6)]
    base_oee = oee_of(p7)["oee"] or 0.6
    ppt_day = float((p7.shift_min - p7.planned_loss_min).sum()) / max(1, p7.prod_date.nunique())
    for x in plan:
        x["oee_pts"] = round(float(x.get("avoid_min") or 0) / max(1.0, ppt_day) * base_oee * 100 * 3, 2)
    sim = {"baseline_oee": round(base_oee, 4), "with_plan_oee": round(min(0.95, base_oee + sum(x["oee_pts"] for x in plan) / 100), 4),
           "oee_pts": round(sum(x["oee_pts"] for x in plan), 2), "value_inr": round(sum(max(0, x["value_inr"]) for x in plan))}
    summary, mode = polish("Summarise this shift plan for a production supervisor in 2 sentences.",
                           "; ".join(f"{x['action']} on {x['short']} ({x['shift']}), value ₹{x['value_inr']:,}" for x in plan),
                           f"{len(plan)} actions, total expected value ₹{total:,.0f}.")
    return {"plan_date": pdate.isoformat(), "agents": AGENTS, "transcript": transcript, "plan": plan,
            "value_total_inr": round(total), "summary": summary, "mode": mode, "simulation": sim, "story_press": sp}


def council_live(plan_date: str | None = None) -> dict:
    """Council plan + execution state; auto-executes actions whose autonomy policy is 'auto' (within the ₹ limit)."""
    import copy
    from .. import actions as act
    c = copy.deepcopy(council(plan_date))
    pol = act.policies()
    done = act.executed_keys(c["plan_date"])
    for x in c["plan"]:
        t = x.get("action_type", "watch")
        p_ = pol.get(t, {})
        if x["key"] not in done and not x.get("decision") and p_.get("level") == "auto" and \
                (not p_.get("limit_inr") or abs(x.get("value_inr") or 0) <= float(p_["limit_inr"])):
            done[x["key"]] = act.execute(x, c["plan_date"], None, mode="auto")
        e = done.get(x["key"])
        x["executed"] = ({"doc_no": e["doc_no"], "mode": e.get("mode"), "by": e.get("decided_by"), "at": e.get("created_at"),
                          "payload": e.get("payload")} if e else None)
        if e and not x.get("decision"):
            x["decision"] = {"decision": "approved" if e.get("mode") != "rejected" else "rejected", "by": e.get("decided_by")}
    c["timeline"] = [a for a in act.list_actions(60) if a.get("plan_date") == c["plan_date"]]
    return c


def handover(date: str | None = None, shift: str = "S1") -> dict:
    a, b = store.window
    d = dt.date.fromisoformat(date) if date else b
    p = prod(frm=d.isoformat(), to=d.isoformat(), shift=shift)
    le = store.t("loss_events")
    ls = le[(le.prod_date == d) & (le.shift_code == shift)]
    k = oee_of(p)
    machines = []
    for m, g in p.groupby("machine_no"):
        o = oee_of(g)
        lm = ls[(ls.machine_no == m) & (ls.category != "Planned") & (ls.unit == "min")]
        top = lm.groupby(lm.loss_desc.fillna("Uncoded")).loss_value.sum().sort_values(ascending=False)
        machines.append({"machine_no": m, "short": store.mname(m), "oee": round(o["oee"] or 0, 4), "part_no": g.part_no.iloc[0],
                         "good": o["good"], "scrap": o["scrap"],
                         "top_loss": f"{top.index[0]} ({top.iloc[0]:.0f} min)" if len(top) else "—"})
    machines.sort(key=lambda x: x["oee"])
    issues = []
    t01 = ls[ls.norm_code == "A05.0"]
    for m, g in t01.groupby("machine_no"):
        issues.append(f"Punch break on {store.mname(m)} ({g.loss_value.sum():.0f} min)")
    nm = ls[ls.norm_code.isin(["A03.0"])]
    for m, g in nm.groupby("machine_no"):
        issues.append(f"No material on {store.mname(m)} ({g.loss_value.sum():.0f} min)")
    unc = ls[ls.norm_code.isna()]
    if len(unc):
        issues.append(f"{len(unc)} loss entries without a code — please complete")
    risks = [f"{t['short']}: {t['prob_next_shift']*100:.0f}% punch-break risk next shift"
             for t in tool_life()["machines"] if t["prob_next_shift"] >= 0.15][:3]
    nxt = {"S1": "S2", "S2": "S3", "S3": "S1"}[shift]
    facts = (f"{d:%d %b} {shift}: OEE {k['oee']*100 if k['oee'] else 0:.1f}%, good {k['good']:,} pcs, scrap {k['scrap']:,}. "
             f"Lowest: " + ", ".join(f"{x['short']} {x['oee']*100:.0f}% ({x['top_loss']})" for x in machines[:3]) +
             ". Issues: " + ("; ".join(issues) or "none") + ". Watch next shift: " + ("; ".join(risks) or "nothing critical"))
    text, mode = polish(f"Write a crisp shift handover note from {shift} to {nxt} supervisor (4 bullet-like sentences).", facts, facts)
    return {"date": d.isoformat(), "shift": shift, "next_shift": nxt,
            "kpis": {"oee": round(k["oee"] or 0, 4), "a": round(k["a"] or 0, 4), "p": round(k["p"] or 0, 4),
                     "q": round(k["q"] or 0, 4), "good": k["good"], "scrap": k["scrap"]},
            "machines": machines, "issues": issues, "risks": risks, "note": text, "mode": mode}
