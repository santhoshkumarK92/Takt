"""Planning board.
1. schedule(): a finite-capacity, shift-by-shift press schedule for the next 7 days (3 shifts a day, 24 h operation),
   sequenced to cut changeovers (parts that share a coil run back-to-back), with the Council's maintenance blocked in.
2. mrp(): material requirements — customer schedules (optionally corrected by the Truth Index) × kg per piece
   → gross kg per coil per month → net of stock, open POs and safety stock → planned orders with release dates."""
from __future__ import annotations

import datetime as dt
import math

import pandas as pd

from ..store import store
from .common import losses, memo, oee_of, prod, story_press

SHIFTS = [("S1", 0, 480), ("S2", 480, 990), ("S3", 990, 1440)]   # minutes from 06:00 (S1 06:00, S2 14:00, S3 22:30)
DAYS = 7
HORIZON = DAYS * 1440
PALETTE = ["#3080C3", "#8B7CF6", "#1BA39C", "#E0962F", "#D6455C", "#5BC0EB", "#7A8BA6", "#22A06B"]


def _changeover_min() -> dict[str, float]:
    le = losses()
    c = le[le.loss_desc.fillna("").str.contains("Tool/Part changeover", case=False)]
    return c.groupby("machine_no").loss_value.mean().to_dict()


def _place(cursor: float, dur: float, blocked: list[tuple[float, float]]) -> tuple[list[tuple[float, float]], float]:
    """Consume `dur` minutes of machine time from `cursor`, skipping blocked windows. Returns segments and new cursor."""
    segs, left, t = [], dur, cursor
    while left > 1e-6 and t < HORIZON:
        nxt = next(((a, b) for a, b in sorted(blocked) if b > t), None)
        if nxt and nxt[0] <= t:
            t = nxt[1]
            continue
        end = min(t + left, nxt[0] if nxt else HORIZON, HORIZON)
        segs.append((t, end))
        left -= end - t
        t = end
    return segs, t


@memo
def schedule(mode: str = "kernel") -> dict:
    from .planning import forecast
    p = prod()
    start = store.window[1] + dt.timedelta(days=1)
    mp = store.t("machine_parts")
    prim = mp[(mp.is_primary == True) & mp.machine_no.isin(p.machine_no.unique()) & (mp.spm > 0)]  # noqa: E712
    parts = store.t("parts").set_index("part_no")
    cust = store.t("customers").set_index("code")
    bom = store.t("part_materials").set_index("part_no")
    co = _changeover_min()
    oee = {m: (oee_of(g)["oee"] or 0.6) for m, g in p.groupby("machine_no")}
    custs = sorted({str(parts.customer_code.get(x) or "—") for x in prim.part_no})
    ccol = {c: PALETTE[i % len(PALETTE)] for i, c in enumerate(custs)}

    # maintenance already planned for these presses (punch regrinds at risk + the story press root-cause check)
    maint: dict[str, list[dict]] = {}
    try:
        from .tools import tool_life
        for t in tool_life()["machines"]:
            if t["status"] == "critical":
                s = dict((x[0], x[1]) for x in SHIFTS).get(t["suggested_shift"], 0)
                maint.setdefault(t["machine_no"], []).append({"start": s, "end": s + 90, "label": "Punch regrind (90 min)"})
    except Exception:  # noqa: BLE001
        pass
    sp = story_press()
    if sp:
        maint.setdefault(sp, []).append({"start": 990, "end": 990 + 120, "label": "Root-cause check: punch-die alignment (120 min)"})

    rows, orders = [], []
    total_co = {"kernel": 0, "naive": 0}
    for m, g in prim.groupby("machine_no"):
        eff = max(0.3, min(0.95, oee.get(m, 0.6)))
        co_min = float(co.get(m, 30.0))
        tasks = []
        for r in g.itertuples():
            f = forecast(part=r.part_no)["forecast"]
            first = f[0] if f else None
            if not first:
                continue
            mo = dt.date.fromisoformat(first["month"])
            dim = (mo.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - mo
            qty = float(first["value"]) * DAYS / dim.days
            c = str(parts.customer_code.get(r.part_no) or "—")
            mat = str(bom.material_code.get(r.part_no)) if r.part_no in bom.index else "—"
            tasks.append({"part_no": r.part_no, "desc": str(parts.part_desc.get(r.part_no) or ""), "customer": c,
                          "customer_name": str(cust.name.get(c, c)), "material": mat, "qty": qty, "spm": float(r.spm)})
        if not tasks:
            continue
        # KERNEL AI: one weekly campaign per part, parts sharing a coil back-to-back, biggest first within a coil.
        # Naive (for comparison): a daily batch of every part, every day, in part-number order.
        kern = sorted(tasks, key=lambda t: (t["material"], -t["qty"]))
        naive_co = DAYS * len(tasks) - 1
        kern_co = len(tasks) - 1
        total_co["kernel"] += kern_co
        total_co["naive"] += naive_co
        seq = kern if mode == "kernel" else [dict(t, qty=t["qty"] / DAYS) for _ in range(DAYS) for t in sorted(tasks, key=lambda t: t["part_no"])]
        blocked = [(b["start"], b["end"]) for b in maint.get(m, [])]
        blocks = [{"type": "maint", "start": b["start"], "end": b["end"], "label": b["label"]} for b in maint.get(m, [])]
        cursor, prev_mat, short = 0.0, None, []
        for i, t in enumerate(seq):
            if i > 0:
                setup = co_min * (0.5 if t["material"] == prev_mat and t["material"] != "—" else 1.0)
                segs, cursor = _place(cursor, setup, blocked)
                for a, b in segs:
                    blocks.append({"type": "setup", "start": a, "end": b, "label": f"Changeover {setup:.0f} min"})
            need = t["qty"] / (t["spm"] * eff)
            segs, cursor = _place(cursor, need, blocked)
            done_min = sum(b - a for a, b in segs)
            made = done_min * t["spm"] * eff
            for a, b in segs:
                blocks.append({"type": "run", "start": a, "end": b, "part_no": t["part_no"], "customer": t["customer"],
                               "customer_name": t["customer_name"], "color": ccol.get(t["customer"], "#7A8BA6"),
                               "label": f"{t['part_no']} · {t['desc']}", "qty": round((b - a) * t["spm"] * eff)})
            if segs:
                orders.append({"machine_no": m, "short": store.mname(m), "part_no": t["part_no"], "desc": t["desc"],
                               "customer": t["customer_name"], "qty": round(t["qty"]), "start": segs[0][0], "end": segs[-1][1],
                               "made": round(made), "status": "short" if made < t["qty"] - 1 else "on time"})
            if made < t["qty"] - 1:
                short.append({"part_no": t["part_no"], "qty": round(t["qty"] - made), "customer": t["customer_name"]})
            prev_mat = t["material"]
        busy = sum(b["end"] - b["start"] for b in blocks)
        rows.append({"machine_no": m, "short": store.mname(m), "oee_used": round(eff, 3), "changeover_min": round(co_min),
                     "load": round(busy / HORIZON, 3), "blocks": blocks, "short": short, "short_name": store.mname(m)})
    rows.sort(key=lambda r: -r["load"])
    for r in rows:   # restore display name (key collision above)
        r["short"] = r.pop("short_name")
    for r in rows:
        r["shortfalls"] = [o for o in orders if o["machine_no"] == r["machine_no"] and o["status"] == "short"]
    lanes = [{"day": (start + dt.timedelta(days=d)).isoformat(), "label": f"{start + dt.timedelta(days=d):%a %d %b}"} for d in range(DAYS)]
    saved = total_co["naive"] - total_co["kernel"]
    avg_co = sum(r["changeover_min"] for r in rows) / max(1, len(rows))
    return {"mode": mode, "start": start.isoformat(), "days": lanes, "shifts": [{"code": s, "start": a, "end": b} for s, a, b in SHIFTS],
            "horizon_min": HORIZON, "machines": rows, "orders": sorted(orders, key=lambda o: (o["short"], o["start"])),
            "customers": [{"code": c, "name": str(cust.name.get(c, c)), "color": ccol[c]} for c in custs],
            "kpis": {"machines": len(rows), "orders": len(orders), "late": sum(1 for o in orders if o["status"] == "short"),
                     "changeovers_kernel": total_co["kernel"], "changeovers_naive": total_co["naive"],
                     "changeovers_saved": saved, "hours_saved": round(saved * avg_co / 60),
                     "maintenance_blocks": sum(len(v) for v in maint.values())},
            "method": "Finite-capacity heuristic: weekly demand per part = next month's forecast × 7 / days in month; run time = qty ÷ "
                      "(strokes/min × the press's own OEE). Parts that share a coil run back-to-back (half the changeover). "
                      "Changeover minutes are each press's average 'Tool/Part changeover' loss. Maintenance from the "
                      "tool-life model and the Council is blocked in first.",
            "is_sample": True}


@memo
def mrp(corrected: bool = True) -> dict:
    cs = store.t("customer_schedules").copy()
    bom = store.t("part_materials")
    mats = store.t("materials").set_index("material_code")
    stock = store.t("material_stock").set_index("material_code")
    pos = store.t("purchase_orders")
    parts = store.t("parts").set_index("part_no")
    cust = store.t("customers").set_index("code")
    bias = {}
    if corrected:
        try:
            from .foresee import truth_index
            bias = {c["code"]: float(c["bias_8w"] or 0) for c in truth_index()["customers"]}
        except Exception:  # noqa: BLE001
            bias = {}
    cs["qty_used"] = cs.apply(lambda r: r.qty / (1 + bias.get(r.customer_code, 0) / 100), axis=1)
    no_bom = sorted(set(cs.part_no) - set(bom.part_no))
    x = cs.merge(bom[["part_no", "material_code", "gross_kg_per_pc"]], on="part_no")
    x["kg"] = x.qty_used * x.gross_kg_per_pc
    x["kg_raw"] = x.qty * x.gross_kg_per_pc
    months = sorted(cs.month.astype(str).unique())
    as_of = pd.to_datetime(stock.as_of).min().date() if len(stock) else dt.date.today()
    out = []
    for code, mrow in mats.iterrows():
        g = x[x.material_code == code]
        oh = float(stock.on_hand_kg.get(code, 0))
        coil_kg = oh / float(stock.coils.get(code, 1) or 1) if code in stock.index and stock.coils.get(code) else 1800.0
        safety = float(mrow.safety_stock_kg or 0)
        lead = int(mrow.lead_time_days or 30)
        price = float(mrow.price_inr_per_kg or 0)
        p_open = pos[(pos.material_code == code) & pos.status.isin(["Open", "In transit"])]
        lines, planned = [], []
        start_oh = oh
        for mo in months:
            md = dt.date.fromisoformat(mo[:10])
            nxt = (md.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
            gross = float(g[g.month.astype(str) == mo].kg.sum())
            rec = float(p_open[(pd.to_datetime(p_open.eta_date).dt.date >= (md if mo != months[0] else dt.date(1900, 1, 1)))
                               & (pd.to_datetime(p_open.eta_date).dt.date < nxt)].qty_kg.sum())
            proj = oh + rec - gross
            net = max(0.0, safety - proj)
            order = math.ceil(net / coil_kg) * coil_kg if net > 0 else 0.0
            release = md - dt.timedelta(days=lead)
            if order:
                planned.append({"month": mo[:10], "qty_kg": round(order), "coils": round(order / coil_kg), "release": release.isoformat(),
                                "need_by": md.isoformat(), "late": release < as_of, "value_inr": round(order * price)})
            oh = proj + order
            lines.append({"month": mo[:10], "gross_kg": round(gross), "receipts_kg": round(rec), "projected_kg": round(proj),
                          "net_kg": round(net), "planned_kg": round(order), "end_kg": round(oh)})
        peg = (g.assign(cust=g.customer_code.map(lambda c: cust.name.get(c, c)))
                .groupby(["part_no", "cust"]).kg.sum().sort_values(ascending=False).head(4))
        out.append({"material_code": code, "description": mrow.description, "supplier": mrow.supplier_code, "lead_days": lead,
                    "safety_kg": round(safety), "on_hand_kg": round(start_oh), "coil_kg": round(coil_kg), "price": price,
                    "lines": lines, "planned": planned, "gross_total_kg": round(float(g.kg.sum())),
                    "gross_raw_kg": round(float(g.kg_raw.sum())),
                    "pegging": [{"part_no": p_, "desc": str(parts.part_desc.get(p_) or ""), "customer": c_, "kg": round(v)} for (p_, c_), v in peg.items()],
                    "status": "late" if any(pl["late"] for pl in planned) else "order" if planned else "covered"})
    order_ = {"late": 0, "order": 1, "covered": 2}
    out.sort(key=lambda r: (order_[r["status"]], -r["gross_total_kg"]))
    return {"as_of": as_of.isoformat(), "months": [m[:10] for m in months], "corrected": corrected, "materials": out,
            "kpis": {"materials": len(out), "to_order": sum(1 for r in out if r["planned"]),
                     "late": sum(1 for r in out if r["status"] == "late"),
                     "planned_kg": sum(pl["qty_kg"] for r in out for pl in r["planned"]),
                     "planned_value_inr": sum(pl["value_inr"] for r in out for pl in r["planned"]),
                     "correction_kg": round(sum(r["gross_raw_kg"] - r["gross_total_kg"] for r in out)),
                     "correction_inr": round(sum((r["gross_raw_kg"] - r["gross_total_kg"]) * r["price"] for r in out)),
                     "parts_without_bom": len(no_bom)},
            "method": "Gross kg = customer schedule qty" + (" ÷ (1 + the customer's learned over-call bias, Truth Index)" if corrected else "") +
                      " × gross kg per piece (BOM). Projected stock = on hand + open POs due that month − gross kg. "
                      "If it drops below safety stock, KERNEL AI plans an order rounded up to whole coils, released one lead time "
                      "before the month it is needed.",
            "is_sample": True}
