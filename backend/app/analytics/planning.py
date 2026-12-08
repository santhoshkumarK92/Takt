"""Demand Forecast (linear regression + seasonality), Capacity What-If, Coil Inventory."""
from __future__ import annotations

import calendar
import datetime as dt
import re

import numpy as np
import pandas as pd

from ..store import records, store
from .common import machine_meta, memo, oee_of, prod

TODAY = dt.date(2026, 12, 3)
H = 3  # forecast horizon (months)


# ---------------------------------------------------------------------------- forecast
def _fit(y: np.ndarray, months: list[dt.date]):
    """Seasonal-adjusted OLS: y_t = (a + b t) * S_month. Returns params + fitted."""
    n = len(y)
    t = np.arange(n, dtype=float)
    b, a = np.polyfit(t, y, 1)
    trend = a + b * t
    ratio = np.where(trend > 0, y / trend, 1.0)
    s = {}
    for mth in range(1, 13):
        idx = [i for i, m in enumerate(months) if m.month == mth]
        s[mth] = float(np.mean(ratio[idx])) if idx else 1.0
    norm = np.mean(list(s.values()))
    s = {k: v / norm for k, v in s.items()}
    ds = y / np.array([s[m.month] for m in months])
    b, a = np.polyfit(t, ds, 1)
    fitted = (a + b * t) * np.array([s[m.month] for m in months])
    resid = y - fitted
    ss_res = float((resid ** 2).sum()); ss_tot = float(((y - y.mean()) ** 2).sum()) or 1
    return {"a": float(a), "b": float(b), "s": s, "fitted": fitted, "sigma": float(resid.std(ddof=2)) if n > 3 else 0,
            "r2": 1 - ss_res / ss_tot}


def _next_months(last: dt.date, k: int) -> list[dt.date]:
    out, y, m = [], last.year, last.month
    for _ in range(k):
        m += 1
        if m > 12:
            m, y = 1, y + 1
        out.append(dt.date(y, m, 1))
    return out


@memo
def forecast(customer: str | None = None, part: str | None = None) -> dict:
    s = store.t("sales_history")
    cust = store.t("customers").set_index("code")
    g = s
    if customer:
        g = g[g.customer_code == customer]
    if part:
        g = g[g.part_no == part]
    ser = g.groupby("month").qty.sum().sort_index()
    months = list(ser.index)
    y = ser.values.astype(float)
    if len(y) < 6:
        return {"series": [], "forecast": [], "model": None}
    fit = _fit(y, months)
    fut = _next_months(months[-1], H)
    n = len(y)
    fc = []
    for i, m in enumerate(fut):
        v = (fit["a"] + fit["b"] * (n + i)) * fit["s"][m.month]
        band = 1.64 * fit["sigma"] * np.sqrt(1 + (i + 1) / n)
        fc.append({"month": m.isoformat(), "value": round(max(0, v)), "lo": round(max(0, v - band)), "hi": round(v + band)})
    # backtest: train on n-3, predict last 3
    bt = _fit(y[:-3], months[:-3])
    preds = [(bt["a"] + bt["b"] * (n - 3 + i)) * bt["s"][months[n - 3 + i].month] for i in range(3)]
    mape = float(np.mean(np.abs((y[-3:] - preds) / np.maximum(1, y[-3:])))) * 100
    # schedules (customer releases) for comparison
    sc = store.t("customer_schedules")
    if customer:
        sc = sc[sc.customer_code == customer]
    if part:
        sc = sc[sc.part_no == part]
    sched = sc.groupby(["month", "firmness"]).qty.sum().reset_index()
    sched["month"] = sched.month.map(lambda d: d.isoformat())
    series = [{"month": m.isoformat(), "actual": int(v), "fitted": round(float(f))} for m, v, f in zip(months, y, fit["fitted"])]
    last12 = float(y[-12:].sum()); prev12 = float(y[-24:-12].sum()) if n >= 24 else None
    label = (cust.loc[customer, "name"] if customer in cust.index else customer) if customer else "All customers"
    if part:
        label += f" · {part}"
    return {"label": label, "series": series, "forecast": fc,
            "model": {"type": "Linear regression on de-seasonalised demand (OLS) × monthly seasonal index",
                      "slope_per_month": round(fit["b"]), "intercept": round(fit["a"]), "r2": round(fit["r2"], 3),
                      "backtest_mape_pct": round(mape, 1), "seasonal": {calendar.month_abbr[k]: round(v, 3) for k, v in fit["s"].items()},
                      "growth_yoy_pct": round((last12 / prev12 - 1) * 100, 1) if prev12 else None},
            "schedules": records(sched), "next3_total": int(sum(f["value"] for f in fc))}


def forecast_overview() -> dict:
    s = store.t("sales_history")
    cust = store.t("customers")
    rows = []
    for c in cust.itertuples():
        f = forecast(customer=c.code)
        if not f["series"]:
            continue
        last3 = sum(x["actual"] for x in f["series"][-3:])
        rows.append({"code": c.code, "name": c.name, "country": c.country, "segment": c.segment,
                     "last12": sum(x["actual"] for x in f["series"][-12:]), "next3": f["next3_total"],
                     "last3": last3, "change_pct": round((f["next3_total"] / last3 - 1) * 100, 1) if last3 else None,
                     "growth_yoy_pct": f["model"]["growth_yoy_pct"], "mape": f["model"]["backtest_mape_pct"],
                     "spark": [x["actual"] for x in f["series"][-12:]] + [x["value"] for x in f["forecast"]]})
    rows.sort(key=lambda r_: -r_["last12"])
    parts = store.t("parts")
    act = parts[parts.is_active == True]  # noqa: E712
    plist = [{"part_no": p.part_no, "part_desc": p.part_desc, "customer_code": p.customer_code} for p in act.itertuples()]
    return {"customers": rows, "total": forecast(), "parts": plist, "is_sample": True}


def forecast_prompt(prompt: str) -> dict:
    """'What will BMW order in the next 3 months?' -> customer/part forecast + narrative."""
    text = prompt.lower()
    cust = store.t("customers")
    hit = None
    for c in cust.itertuples():
        if c.name.lower().split()[0] in text or c.code.lower() in text:
            hit = c.code
            break
    part = None
    m = re.search(r"\b(\d{8})\b", prompt)
    if m and m.group(1) in set(store.t("parts").part_no):
        part = m.group(1)
    f = forecast(customer=hit, part=part)
    if not f["series"]:
        return {"answer": "I couldn't find sales history for that request.", "forecast": f}
    months = ", ".join(f"{dt.date.fromisoformat(x['month']).strftime('%b %Y')}: {x['value']:,} pcs" for x in f["forecast"])
    ans = (f"Forecast for {f['label']} — {months}. Total {f['next3_total']:,} pcs over the next 3 months. "
           f"Model: seasonal linear regression (R² {f['model']['r2']}, back-test error {f['model']['backtest_mape_pct']}%). "
           f"Year-on-year growth {f['model']['growth_yoy_pct']}%. Based on sample sales history.")
    return {"answer": ans, "forecast": f}


# ---------------------------------------------------------------------------- capacity
def _family(machine_no: str) -> str:
    """Same-process family: a fine-blanked part can only move to another press, not to a grinder."""
    try:
        t = str(store.machine_index.loc[machine_no, "machine_type"])
    except Exception:
        return "?"
    return "press" if "Blanking" in t or t == "Press" else "machining" if t in ("CNC Lathe", "VMC") else t
def _machine_baseline() -> dict:
    p = prod()
    out = {}
    for m, g in p.groupby("machine_no"):
        o = oee_of(g)
        days = g.prod_date.nunique() or 1
        planned_per_day = float(g.planned_loss_min.sum()) / days
        out[m] = {"oee": o["oee"] or 0.6, "planned_per_day": min(600.0, planned_per_day)}
    return out


def capacity(uplift_customer: str | None = None, uplift_pct: float = 0.0, oee_gain_pts: float = 0.0,
             sunday_working: int = 0, uplift_month: int | None = None) -> dict:
    base = _machine_baseline()
    mp = store.t("machine_parts")
    prim = mp[mp.is_primary == True]  # noqa: E712
    fut = _next_months(dt.date(2026, 11, 1), H)
    parts = store.t("parts").set_index("part_no")
    demand = []
    for pr in prim.itertuples():
        f = forecast(part=pr.part_no)
        cust = parts.customer_code.get(pr.part_no)
        for x in f["forecast"]:
            hit = (uplift_customer and cust == uplift_customer) or uplift_customer == "ALL"
            if uplift_month and dt.date.fromisoformat(x["month"]).month != int(uplift_month):
                hit = False
            q = x["value"] * (1 + uplift_pct / 100 if hit else 1)
            demand.append({"part_no": pr.part_no, "machine_no": pr.machine_no, "month": x["month"], "qty": q,
                           "spm": float(pr.spm), "customer": cust})
    dm = pd.DataFrame(demand)
    rows, sugg = [], []
    for m, g in dm.groupby("machine_no"):
        b = base.get(m, {"oee": 0.6, "planned_per_day": 90})
        oee = min(0.95, b["oee"] + oee_gain_pts / 100)
        per_month = []
        for mo in fut:
            gm = g[g.month == mo.isoformat()]
            need_h = float((gm.qty / (gm.spm * 60 * max(0.05, oee))).sum())
            days = calendar.monthrange(mo.year, mo.month)[1] - (4 - min(4, sunday_working))  # Sundays off by default
            avail_h = days * (1440 - b["planned_per_day"]) / 60
            per_month.append({"month": mo.isoformat(), "need_h": round(need_h, 1), "avail_h": round(avail_h, 1),
                              "load": round(need_h / avail_h, 4) if avail_h else None})
        peak = max(per_month, key=lambda x: x["load"] or 0)
        meta = machine_meta(m)
        rows.append({**meta, "oee_used": round(oee, 4), "months": per_month, "peak_load": peak["load"],
                     "status": "overload" if peak["load"] > 1 else "tight" if peak["load"] > 0.9 else "ok"})
    rows.sort(key=lambda x: -(x["peak_load"] or 0))
    # suggestions for overloaded machines: move a part to an alternate machine with spare capacity
    loads = {r_["machine_no"]: r_ for r_ in rows}
    for r_ in rows:
        if (r_["peak_load"] or 0) <= 0.95:
            continue
        peak = max(r_["months"], key=lambda x: x["load"] or 0)
        over_h = peak["need_h"] - 0.9 * peak["avail_h"]
        cand_parts = dm[(dm.machine_no == r_["machine_no"]) & (dm.month == peak["month"])].sort_values("qty", ascending=False)
        done = False
        for cp in cand_parts.itertuples():
            alts = mp[(mp.part_no == cp.part_no) & (mp.machine_no != r_["machine_no"]) & (mp.spm > 0) &
                      (mp.machine_no.map(_family) == _family(r_["machine_no"]))]
            for alt in alts.itertuples():
                al = loads.get(alt.machine_no)
                spare = (0.9 - (al["peak_load"] or 0)) if al else 0.5
                if spare > 0.1:
                    a_oee = base.get(alt.machine_no, {"oee": 0.6})["oee"]
                    move_h = min(over_h, spare * peak["avail_h"])
                    qty = move_h * float(alt.spm) * 60 * a_oee
                    sugg.append({"type": "move", "machine_no": r_["machine_no"], "short": r_["short"],
                                 "to_machine": alt.machine_no, "to_short": store.mname(alt.machine_no),
                                 "part_no": cp.part_no, "qty": int(round(qty, -2)), "month": peak["month"],
                                 "text": f"Move ~{int(round(qty, -2)):,} pcs of {cp.part_no} from {r_['short']} to "
                                         f"{store.mname(alt.machine_no)} in {dt.date.fromisoformat(peak['month']).strftime('%b')} "
                                         f"(it runs this part at {alt.spm:g} SPM and has spare capacity)."})
                    done = True
                    break
            if done:
                break
        gain_needed = (peak["load"] - 0.9) / peak["load"] * 100 if peak["load"] else 0
        sugg.append({"type": "oee", "machine_no": r_["machine_no"], "short": r_["short"],
                     "text": f"Or lift OEE on {r_['short']} by ~{gain_needed * r_['oee_used']:.1f} pts "
                             f"(target the top loss codes on the Loss Analysis page)."})
        if not sunday_working:
            sugg.append({"type": "sunday", "machine_no": r_["machine_no"], "short": r_["short"],
                         "text": f"Or plan Sunday working on {r_['short']} in {dt.date.fromisoformat(peak['month']).strftime('%b')}."})
    cust = store.t("customers")
    # delivery risk: hours a machine can't cover in a month, shared over the customers whose parts it runs that month
    names = cust.set_index("code").name.to_dict()
    risk: dict[tuple, float] = {}
    for r_ in rows:
        for mo in r_["months"]:
            if mo["avail_h"] and mo["need_h"] > mo["avail_h"]:
                short = (mo["need_h"] - mo["avail_h"]) / mo["need_h"]
                gm = dm[(dm.machine_no == r_["machine_no"]) & (dm.month == mo["month"])]
                for c_, q_ in gm.groupby("customer").qty.sum().items():
                    risk[(c_, mo["month"])] = risk.get((c_, mo["month"]), 0.0) + float(q_) * short
    at_risk = [{"code": c_, "name": names.get(c_, c_), "month": mo_, "pcs": int(round(v, -2))} for (c_, mo_), v in risk.items() if v >= 50]
    at_risk.sort(key=lambda x: -x["pcs"])
    return {"months": [m.isoformat() for m in fut], "machines": rows, "suggestions": sugg[:10], "delivery_risk": at_risk,
            "scenario": {"uplift_customer": uplift_customer, "uplift_pct": uplift_pct, "oee_gain_pts": oee_gain_pts,
                         "sunday_working": sunday_working, "uplift_month": uplift_month},
            "customers": records(cust[["code", "name"]]), "is_sample": True}


# ---------------------------------------------------------------------------- inventory
@memo
def inventory() -> dict:
    mat = store.t("materials")
    st = store.t("material_stock").set_index("material_code")
    po = store.t("purchase_orders")
    bom = store.t("part_materials")
    sc = store.t("customer_schedules")
    sup = store.t("suppliers").set_index("code")
    safety = int(float(store.setting("safety_days", 10)))
    use = sc.merge(bom, on="part_no")
    use["kg"] = use.qty * use.gross_kg_per_pc
    rows = []
    for m in mat.itertuples():
        u = use[use.material_code == m.material_code]
        monthly = u.groupby("month").kg.sum()
        days_h = sum(calendar.monthrange(d.year, d.month)[1] for d in monthly.index) or 90
        daily = float(monthly.sum()) / days_h if len(monthly) else 0.0
        on_hand = float(st.on_hand_kg.get(m.material_code, 0))
        pos = po[(po.material_code == m.material_code) & (po.status != "Received")].sort_values("eta_date")
        # walk forward day by day: consumption, PO receipts
        stock, d, stockout = on_hand, TODAY, None
        receipts = {r_.eta_date: float(r_.qty_kg) for r_ in pos.itertuples()}
        for i in range(0, 240):
            d = TODAY + dt.timedelta(days=i)
            stock += receipts.get(d, 0.0)
            stock -= daily
            if stock < 0 and stockout is None:
                stockout = d
                break
        cover = on_hand / daily if daily else None
        lead = int(m.lead_time_days)
        order_by = (stockout - dt.timedelta(days=lead + safety)) if stockout else None
        if order_by and order_by <= TODAY:
            status = "Order now"
        elif order_by and order_by <= TODAY + dt.timedelta(days=14):
            status = "Order soon"
        elif cover and cover > 110:
            status = "Excess"
        else:
            status = "OK"
        proj = []
        s2 = on_hand
        for i in range(0, 120, 4):
            day = TODAY + dt.timedelta(days=i)
            s2 = on_hand - daily * i + sum(q for e, q in receipts.items() if e <= day)
            proj.append({"date": day.isoformat(), "kg": round(max(s2, -daily * 10))})
        rows.append({"material_code": m.material_code, "description": m.description, "grade": m.grade, "form": m.form,
                     "origin": m.origin_country, "supplier": sup.name.get(m.supplier_code, m.supplier_code),
                     "supplier_otif": float(sup.otif_pct.get(m.supplier_code, 0) or 0), "lead_days": lead,
                     "on_hand_kg": round(on_hand), "coils": int(st.coils.get(m.material_code, 0) or 0),
                     "daily_kg": round(daily, 1), "days_cover": round(cover, 1) if cover else None,
                     "stockout_date": stockout.isoformat() if stockout else None,
                     "order_by_date": order_by.isoformat() if order_by else None,
                     "open_po_kg": round(float(pos.qty_kg.sum())), "next_eta": pos.eta_date.min().isoformat() if len(pos) else None,
                     "status": status, "value_inr": round(on_hand * float(m.price_inr_per_kg)),
                     "overdue_days": (TODAY - order_by).days if order_by and order_by < TODAY else 0,
                     "action": ("Expedite: release PO today and air-freight a bridge quantity" if order_by and order_by < TODAY
                                else "Release PO before the order-by date" if status == "Order soon"
                                else "Defer next PO / transfer surplus" if status == "Excess" else "No action"),
                     "safety_stock_kg": float(m.safety_stock_kg or 0), "projection": proj,
                     "parts": sorted(set(bom[bom.material_code == m.material_code].part_no))})
    order = {"Order now": 0, "Order soon": 1, "OK": 2, "Excess": 3}
    rows.sort(key=lambda x: (order[x["status"]], x["days_cover"] or 999))
    k = {"materials": len(rows), "order_now": sum(r_["status"] == "Order now" for r_ in rows),
         "order_soon": sum(r_["status"] == "Order soon" for r_ in rows), "excess": sum(r_["status"] == "Excess" for r_ in rows),
         "stock_value_inr": sum(r_["value_inr"] for r_ in rows),
         "germany_share": round(sum(r_["value_inr"] for r_ in rows if r_["origin"] == "Germany") / max(1, sum(r_["value_inr"] for r_ in rows)), 3)}
    return {"as_of": TODAY.isoformat(), "kpis": k, "materials": rows, "purchase_orders": records(po), "is_sample": True}
