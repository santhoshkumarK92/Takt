"""Chapter 3 · Foresee — the four forward-looking pages told as decisions.

  Tool Life   one board, next 24 hours: Regrind now / Fix the cause / Leave it — from the per-press failure pattern (β)
  Demand      one pipeline per customer: model forecast → what the customer's schedule says → what their track record
              says they will really call off (Truth Index). A buyer note drafted by AI.
  Coil        one action list: risk, order-by, quantity, presses and customers that would stop, expedite-vs-wait ₹;
              phantom demand and cash locked, with its single biggest contributor called out
Capacity uses planning.capacity / foresee.optimise directly (plus planning.delivery_risk)."""
from __future__ import annotations

import datetime as dt

from ..llm import polish
from ..store import store
from .common import memo

MARGIN = 0.30          # contribution margin used everywhere in KERNEL AI (store.value_per_min uses the same)


# ============================================================================ Tool Life
@memo
def tools_board() -> dict:
    from .foresee import REGRIND_MIN, reliability
    from .tools import tool_life
    tl = {x["machine_no"]: x for x in tool_life()["machines"]}
    rel = {x["machine_no"]: x for x in reliability()["machines"]}
    alert = float(store.setting("tool_risk_alert", 0.35))
    rows = []
    for m, t in tl.items():
        r = rel.get(m, {})
        beta = t.get("beta")
        p24 = float(t.get("prob_24h") or 0)
        vpm = store.value_per_min.get(m, 30.0)
        brk = float(r.get("cost_break_inr") or (float(t.get("mean_break_min") or 60) * vpm))
        rg = float(r.get("cost_regrind_inr") or (REGRIND_MIN * vpm * 0.35 + 2500))
        wear = beta is not None and beta > 1.15 and t.get("beta_source") == "fitted"
        early = beta is not None and beta <= 1.15 and t.get("beta_source") == "fitted" and t["failures"] >= 4
        if wear and p24 >= alert:
            cmp = (f"A planned regrind costs ₹{rg:,.0f}; a break ₹{brk:,.0f}." if rg < brk else
                   "A planned regrind stops the press at a time you choose instead of mid-run, with the next part's setup ready.")
            decision, why = "regrind", (f"Wears out (β {beta:.2f}) and is {t['life_used_pct']*100:.0f}% through its usual life: "
                                        f"{p24*100:.0f}% chance of a break in 24 h. {cmp}")
        elif early:
            decision, why = "cause", (f"Breaks come early or at random (β {beta:.2f}), not from wear — a fresh punch is as likely to break "
                                      f"as an old one. Regrinding more often won't help; check alignment, guide clearance and strip.")
        elif p24 >= alert:
            decision, why = "regrind", (f"{p24*100:.0f}% chance of a break in 24 h ({t['strokes_since_last']:,} strokes since the last one). "
                                        f"Regrind at the next changeover.")
        else:
            decision, why = "leave", (f"{p24*100:.0f}% chance of a break in 24 h — fine for now. "
                                      + (f"About {t['eta_hours']:.0f} running hours of usual life left." if t.get("eta_hours") else ""))
        rows.append({"machine_no": m, "short": t["short"], "decision": decision, "why": why, "p24": round(p24, 3),
                     "life_used": t.get("life_used_pct"), "beta": beta, "beta_source": t.get("beta_source"),
                     "pattern": None if beta is None else "wears out" if beta > 1.15 else "random" if beta >= 0.85 else "early",
                     "failures": t["failures"], "since": t["strokes_since_last"], "mean_life": t["mean_life_strokes"],
                     "eta_hours": t.get("eta_hours"), "shift": t.get("suggested_shift"), "break_inr": round(brk), "regrind_inr": round(rg),
                     "risk_inr": round(p24 * brk), "optimum": r.get("optimum"), "saving_month_inr": round(float(r.get("saving_month_inr") or 0)),
                     "curve": t.get("curve", [])[:41:2]})
    order = {"regrind": 0, "cause": 1, "leave": 2}
    rows.sort(key=lambda x: (order[x["decision"]], -x["risk_inr"]))
    n = {k: sum(1 for x in rows if x["decision"] == k) for k in order}
    risk = sum(x["risk_inr"] for x in rows if x["decision"] != "leave")
    head = (f"Next 24 hours: {n['regrind']} press{'es' if n['regrind'] != 1 else ''} to regrind, "
            f"{n['cause']} where the cause needs fixing (more regrinds won't help), {n['leave']} fine as they are.")
    return {"headline": head, "counts": n, "risk_inr": round(risk), "rows": rows, "alert": alert,
            "method": "Strokes are counted per shift (rate × run time). Breaks are T01 punch-break episodes. Each press gets its own "
                      "failure pattern β (Weibull, fitted when it has 4+ gaps between breaks, else the plant default). The chance of "
                      "a break in the next 24 h is conditional on the strokes it has already survived."}


# ============================================================================ Demand
@memo
def demand_story() -> dict:
    from .foresee import tournament, truth_index
    tr = {c["code"]: c for c in truth_index()["customers"]}
    sh = store.t("sales_history")
    cust = store.t("customers")
    rows = []
    for c in cust.itertuples():
        t = tournament(customer=c.code)
        if not t.get("ok"):
            continue
        hist = t["history"]
        last3 = sum(h["actual"] for h in hist[-3:])
        fc = sum(f["p50"] for f in t["fan"])
        ti = tr.get(c.code, {})
        says = ti.get("says")
        expects = ti.get("expects")
        rows.append({"code": c.code, "name": c.name, "country": c.country, "last3": last3, "forecast": fc,
                     "lo": sum(f["p10"] for f in t["fan"]), "hi": sum(f["p90"] for f in t["fan"]),
                     "says": says, "expects": expects, "truth": ti.get("truth_index"), "grade": ti.get("grade"),
                     "bias": ti.get("bias_8w"), "model": t["winner"]["model"], "wape": t["winner"]["wape"],
                     "change": round((fc - last3) / last3, 3) if last3 else None,
                     "spark": [h["actual"] for h in hist[-12:]], "fan": t["fan"], "corrected": ti.get("corrected", []),
                     "text": ti.get("text")})
    rows.sort(key=lambda r: -(r["says"] or r["forecast"]))
    says = sum(r["says"] or 0 for r in rows)
    exp = sum(r["expects"] or 0 for r in rows)
    fc = sum(r["forecast"] for r in rows)
    worst = min((r for r in rows if r["truth"] is not None), key=lambda r: r["truth"], default=None)
    head = (f"Next 3 months: customers' schedules ask for {says/1e6:.1f} M pieces; on their own track record about "
            f"{exp/1e6:.1f} M will really be called off."
            + (f" Order history points higher, to {fc/1e6:.1f} M — customers haven't released their furthest month in full yet."
               if fc > says * 1.1 else "")
            if says else f"Next 3 months: about {fc/1e6:.1f} M pieces.")
    tot = tournament()
    return {"headline": head, "says": says, "expects": exp, "forecast": fc, "gap": says - exp, "customers": rows,
            "worst": worst["name"] if worst else None, "total": {"history": tot.get("history", [])[-18:], "fan": tot.get("fan", []),
                                                                 "model": tot.get("winner", {}).get("model"), "wape": tot.get("winner", {}).get("wape"),
                                                                 "text": tot.get("change", {}).get("text"), "mode": tot.get("change", {}).get("mode")},
            "method": {"forecast": "Five models compete on each customer's own history (rolling back-test, 3 months ahead); the one with "
                                   "the lowest error forecasts. Pieces, not tonnes.",
                       "truth": "Truth Index = 1 − Σ|schedule − call-off| ÷ Σ call-off at 8 weeks. Expected call-off = schedule ÷ "
                                "(1 + the customer's learned bias)."}}


def buyer_note(code: str) -> dict:
    s = demand_story()
    r = next((x for x in s["customers"] if x["code"] == code), None)
    if not r:
        return {"text": "Unknown customer.", "mode": "engine"}
    months = ", ".join(f"{dt.date.fromisoformat(x['month']):%b}: {x['customer_says']:,} on schedule, about {x['kernel_expects']:,} "
                       f"expected" for x in r["corrected"])
    direction = "above" if (r["bias"] or 0) > 0 else "below"
    fallback = (f"Dear {r['name']} purchasing team,\n\nThank you for the rolling schedules. Looking at the last 12 months, your 8-week "
                f"schedules have run about {abs(r['bias'] or 0):.0f}% {direction} the quantities finally called off. For the next three "
                f"months ({months}), could you confirm firm quantities, especially for the furthest month? It lets us reserve steel and "
                f"press time accurately for you.\n\nKind regards,\nPlanning, KERN LIEBERS India")
    facts = (f"Customer {r['name']}. 8-week schedule bias {r['bias']}%, Truth Index {r['truth']}%. Next months: {months}. "
             "Write a short, warm, professional email to their buyer asking to confirm firm quantities. Sign as 'Planning, KERN LIEBERS India'.")
    text, mode = polish("You write supplier-to-customer emails for an automotive supplier. Polite, factual, under 120 words. "
                        "Use only the numbers given.", facts, fallback, max_tokens=350)
    return {"text": text, "mode": mode, "subject": f"Schedule confirmation · next 3 months · {r['name']}"}


# ============================================================================ Coil
@memo
def coil_story() -> dict:
    from .foresee import coil_risk
    cr = coil_risk()
    parts = store.t("parts").set_index("part_no")
    mp = store.t("machine_parts")
    pm = store.t("part_materials")
    cust = store.t("customers").set_index("code").name.to_dict()
    as_of = dt.date.fromisoformat(cr["as_of"])
    try:
        from .planboard import mrp
        mr = mrp(True)
    except Exception:  # noqa: BLE001
        mr = None
    act, ok = [], []
    for m in cr["materials"]:
        ps = [p for p in m.get("parts", [])]
        presses = sorted({store.mname(x) for x in mp[mp.part_no.isin(ps)].machine_no})
        custs = sorted({cust.get(parts.customer_code.get(p), parts.customer_code.get(p)) for p in ps if p in parts.index} - {None})
        kg_pc = pm[pm.part_no.isin(ps)].gross_kg_per_pc.mean() if len(pm) else None
        known = [p for p in ps if p in parts.index]
        price = float(parts.loc[known].unit_price_inr.astype(float).mean()) if known else 20.0
        price = price if price == price else 20.0
        per_day = (m["daily_kg"] / kg_pc * price * MARGIN) if kg_pc and kg_pc > 0 else 0.0
        so = dt.date.fromisoformat(m["p50_stockout"]) if m.get("p50_stockout") else None
        arrive = as_of + dt.timedelta(days=int(round(m["lead_p90"])))
        short_days = max(0, (arrive - so).days) if so else 0
        row = {"material_code": m["material_code"], "description": m["description"], "supplier": m["supplier"], "origin": m["origin"],
               "status": m["status"], "risk": m["stockout_prob"], "arrival_risk": m["arrival_prob"], "expedite": m["expedite"],
               "order_by": m.get("risk_order_by"), "stockout": m.get("p50_stockout"), "earliest": m.get("p5_stockout"),
               "qty_kg": m.get("suggest_qty_kg") or 0, "price": m["price"], "value_inr": round((m.get("suggest_qty_kg") or 0) * m["price"]),
               "on_hand_kg": m["on_hand_kg"], "daily_kg": m["daily_kg"], "days_cover": round(m["on_hand_kg"] / m["daily_kg"], 1) if m["daily_kg"] else None,
               "lead_days": m["lead_days"], "lead_p90": m["lead_p90"], "short_days": short_days, "bridge_kg": round(short_days * m["daily_kg"]),
               "per_day_inr": round(per_day), "wait_inr": round(short_days * per_day), "presses": presses, "customers": custs,
               "fan": m.get("fan", []), "excess_inr": m.get("excess_inr", 0), "text": m.get("text")}
        (act if m["status"] in ("Order now", "Order soon") else ok).append(row)
    act.sort(key=lambda r: (not r["expedite"], r["order_by"] or "9999"))
    excess = sorted([r for r in ok if r["excess_inr"] > 0], key=lambda r: -r["excess_inr"])
    cash = float(cr["cash_locked_inr"])
    top = excess[0] if excess else None
    phantom = {"kg": mr["kpis"]["correction_kg"], "inr": mr["kpis"]["correction_inr"]} if mr else None
    late = sum(1 for r in act if r["expedite"])
    head = (f"{len(act)} coil{'s' if len(act) != 1 else ''} need an order now — {late} of them are already past their order-by date. "
            + (f"Separately, ₹{cash/1e7:.1f} Cr sits in stock beyond need; one material, {top['description']}, is "
               f"{top['excess_inr']/max(1, cash)*100:.0f}% of it." if top else ""))
    sup = cr.get("suppliers", [])
    return {"headline": head, "as_of": cr["as_of"], "actions": act, "fine": ok, "excess": excess[:5], "cash_locked_inr": round(cash),
            "stock_value_inr": cr["stock_value_inr"], "top_excess": top, "phantom": phantom, "suppliers": sup, "runs": cr["runs"],
            "method": {"risk": cr["method"], "expedite": "Days short = (today + the supplier's P90 lead time) − the likely stock-out date. "
                                                         "Waiting costs days short × the contribution of the parts it feeds; expediting costs "
                                                         "the air-freight premium × the kg needed to bridge those days.",
                       "phantom": "Steel the plan would buy for schedule volume the customer's track record says won't be called off."}}


def expedite_note(code: str) -> dict:
    s = coil_story()
    r = next((x for x in s["actions"] if x["material_code"] == code), None)
    if not r:
        return {"text": "That coil doesn't need an order.", "mode": "engine"}
    sup = next((x for x in s["suppliers"] if x["name"] == r["supplier"]), {})
    fallback = (f"Dear {r['supplier']} team,\n\nWe need {r['bridge_kg'] or r['qty_kg']:,.0f} kg of {r['description']} "
                f"(material {r['material_code']}) earlier than the standard {r['lead_days']}-day lead time — our stock is likely to run "
                f"out around {r['stockout']}. Could you confirm the earliest possible dispatch, and whether a part-shipment by air is "
                f"possible? The full order is {r['qty_kg']:,.0f} kg.\n\nKind regards,\nStores, KERN LIEBERS India")
    facts = (f"Supplier {r['supplier']} ({r['origin']}), promised lead {r['lead_days']} days, P90 actual {sup.get('actual_p90', r['lead_p90'])} days, "
             f"OTIF {sup.get('otif_pct', '?')}%. Material {r['description']} ({r['material_code']}). Likely stock-out {r['stockout']}. "
             f"Bridge quantity {r['bridge_kg']:,} kg; full order {r['qty_kg']:,.0f} kg. Write a short, firm but polite expedite request. "
             "Sign as 'Stores, KERN LIEBERS India'.")
    text, mode = polish("You write purchasing emails for an automotive supplier. Under 120 words. Use only the numbers given.",
                        facts, fallback, max_tokens=350)
    return {"text": text, "mode": mode, "subject": f"Expedite request · {r['description']} · {r['material_code']}"}
