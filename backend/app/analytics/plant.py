"""Command Center, Machine OEE and Loss Analysis."""
from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd

from ..store import records, store
from .common import CATS, losses, lost_value, machine_meta, oee_of, prod, r, status_of, window


# ---------------------------------------------------------------------------- command center
def command(frm=None, to=None, cc=None) -> dict:
    p = prod(frm, to, cc)
    le = losses(frm, to, cc)
    k = oee_of(p)
    a, b = window(frm, to)

    # daily trend
    trend = []
    for d, g in p.groupby("prod_date"):
        o = oee_of(g)
        trend.append({"date": d.isoformat(), "oee": r(o["oee"]), "a": r(o["a"]), "p": r(o["p"]), "q": r(o["q"])})

    # hidden-factory ledger (non-planned losses in ₹)
    le = le.assign(value_inr=lost_value(le))
    np_le = le[le.category != "Planned"]
    by_cat = (np_le.groupby("category").agg(value_inr=("value_inr", "sum"), amount=("loss_value", "sum"))
              .reindex(["Availability", "Performance", "Quality"]).fillna(0).reset_index())
    top = (np_le.assign(code=np_le.norm_code.fillna("UNCODED"), desc=np_le.loss_desc.fillna("Uncoded entry"))
           .groupby(["code", "desc", "category", "unit"]).agg(amount=("loss_value", "sum"), value_inr=("value_inr", "sum"),
                                                              events=("loss_value", "size"))
           .reset_index().sort_values("value_inr", ascending=False).head(8))

    # machines
    mrows = []
    for m, g in p.groupby("machine_no"):
        o = oee_of(g)
        meta = machine_meta(m)
        mrows.append({"machine_no": m, "short": meta["short"], "cost_center": meta.get("cost_center"),
                      "oee": r(o["oee"]), "status": status_of(o["oee"])})
    mrows.sort(key=lambda x: (x["oee"] is None, x["oee"] or 0))

    ccs = []
    for c, g in p.assign(cc=p.machine_no.map(lambda m: store.machine_index.loc[m, "cost_center"])).groupby("cc"):
        o = oee_of(g)
        lc = le[le.cost_center == c]
        ccs.append({"cost_center": c, "oee": r(o["oee"]), "machines": int(g.machine_no.nunique()),
                    "lost_hours": round(float(lc[(lc.unit == "min") & (lc.category != "Planned")].loss_value.sum()) / 60, 1),
                    "value_inr": round(float(lc[lc.category != "Planned"].value_inr.sum()))})

    shift = []
    for s, g in p.groupby("shift_code"):
        o = oee_of(g)
        shift.append({"shift": s, "oee": r(o["oee"]), "a": r(o["a"]), "p": r(o["p"]), "q": r(o["q"])})

    lost_min = float(np_le[np_le.unit == "min"].loss_value.sum())
    scrap_pcs = float(le[le.category == "Quality"].loss_value.sum())
    bd = store.t("breakdowns")
    open_bd = int(bd.status.fillna("").str.lower().isin(["open", "in-progress", "in-analysis", "in analysis"]).sum())

    from .tools import tool_life
    tl = tool_life()
    at_risk = [t for t in tl["machines"] if t["status"] in ("critical", "warning")]
    from .planning import inventory
    inv = inventory()
    order_now = [m for m in inv["materials"] if m["status"] in ("Order now", "Order soon")]

    brief = morning_brief(k, top, mrows, at_risk, order_now, trend, a, b)
    return {
        "window": {"from": a.isoformat(), "to": b.isoformat()},
        "kpis": {"oee": r(k["oee"]), "a": r(k["a"]), "p": r(k["p"]), "q": r(k["q"]), "ppm": r(k["ppm"], 0),
                 "lost_hours": round(lost_min / 60, 1), "lost_value_inr": round(float(np_le.value_inr.sum())),
                 "scrap_pcs": int(scrap_pcs),
                 "scrap_value_inr": round(float(le[le.category == "Quality"].value_inr.sum())),
                 "good_pcs": k["good"], "breakdowns_open": open_bd, "tools_at_risk": len(at_risk),
                 "materials_to_order": len(order_now), "oee_target": float(store.setting("oee_target", 0.75))},
        "trend": trend,
        "ledger": {"by_category": records(by_cat), "top": records(top), "total_inr": round(float(np_le.value_inr.sum()))},
        "machines": mrows,
        "cost_centers": ccs,
        "shifts": shift,
        "brief": brief,
    }


def morning_brief(k, top, mrows, at_risk, order_now, trend, a, b) -> dict:
    from ..llm import chat_json
    target = float(store.setting("oee_target", 0.75))
    last = trend[-1] if trend else None
    prev = [t["oee"] for t in trend[-8:-1] if t["oee"] is not None]
    avg7 = float(np.mean(prev)) if prev else None
    points: list[dict] = []
    if last and last["oee"] is not None:
        day = dt.date.fromisoformat(last["date"]).strftime("%d %b")
        o = last["oee"]
        cmp = ""
        if avg7:
            cmp = (f" — better than the past week's average of {avg7*100:.0f}%" if o >= avg7
                   else f" — worse than the past week's average of {avg7*100:.0f}%")
        points.append({"icon": "gauge", "tone": "good" if o >= target else "watch" if o >= target - 0.1 else "crit",
                       "text": f"On {day}, the plant made {o*100:.0f}% of what it could have made "
                               f"(goal: {target*100:.0f}%){cmp}."})
    if len(top):
        t0 = top.iloc[0]
        desc = str(t0["desc"]).strip().lower()
        points.append({"icon": "bolt", "tone": "crit",
                       "text": f"Biggest reason we lost money: {desc[:1].upper() + desc[1:]} — about "
                               f"₹{t0['value_inr']/1e5:.1f} lakh lost so far."})
    worst = [m for m in mrows if m["oee"] is not None][:2]
    if worst:
        names = " and ".join(f"{m['short']} ({m['oee']*100:.0f}%)" for m in worst)
        points.append({"icon": "alert", "tone": "watch",
                       "text": f"Machines making the least of their potential: {names} — these need attention first."})
    todo = []
    if at_risk:
        todo.append(f"{len(at_risk)} press tool{'s' if len(at_risk) != 1 else ''} may break soon")
    if order_now:
        todo.append(f"{len(order_now)} raw material{'s are' if len(order_now) != 1 else ' is'} running low")
    if todo:
        points.append({"icon": "check", "tone": "info", "text": "Today: " + " and ".join(todo) + " — see the actions alongside."})

    actions = []
    for t in at_risk[:2]:
        actions.append({"title": f"Sharpen the punch on {t['short']} (shift {str(t['suggested_shift']).lstrip('S')})",
                        "owner": "Maintenance", "page": "tools",
                        "detail": f"{t['prob_next_shift']*100:.0f}% chance it breaks next shift"})
    if worst:
        actions.append({"title": f"Find out why {worst[0]['short']} is underperforming", "owner": "Production", "page": "ask",
                        "detail": f"Making only {worst[0]['oee']*100:.0f}% of what it could — lowest in the plant"})
    for m in order_now[:1]:
        actions.append({"title": f"Order more {m['description']}", "owner": "Purchase", "page": "inventory",
                        "detail": (f"Order is {m['overdue_days']} days late — only {m['days_cover']:.0f} days of stock left"
                                   if m.get("overdue_days") else f"Order by {m['order_by_date']} — {m['days_cover']:.0f} days of stock left")})

    mode = "engine"
    if points:
        out = chat_json([
            {"role": "system", "content": "Rewrite each point so a non-technical person understands it instantly. "
             "Max 20 words each, no jargon or abbreviations (no OEE, SPM, PPM, MTBF). Keep every number, name and ₹ amount "
             "exactly as given. Percentages mean 'share of possible output' — never describe them as time worked or uptime. "
             "Do not add or remove points. Reply as JSON: {\"points\": [string, ...]}."},
            {"role": "user", "content": json.dumps([p["text"] for p in points], ensure_ascii=False)},
        ], temperature=0.2, max_tokens=400)
        rew = out.get("points") if isinstance(out, dict) else None
        if isinstance(rew, list) and len(rew) == len(points) and all(isinstance(x, str) and x.strip() for x in rew):
            for p, x in zip(points, rew):
                p["text"] = x.strip()
            mode = "gpt-4.1"
    return {"headline": f"Morning brief · data up to {b.strftime('%d %b %Y')}", "points": points,
            "summary": " ".join(p["text"] for p in points), "actions": actions[:4], "mode": mode}


# ---------------------------------------------------------------------------- machine OEE
def oee_machines(frm=None, to=None, cc=None, shift=None) -> dict:
    p = prod(frm, to, cc, shift=shift)
    out = []
    for m, g in p.groupby("machine_no"):
        o = oee_of(g)
        meta = machine_meta(m)
        out.append({**meta, "oee": r(o["oee"]), "a": r(o["a"]), "p": r(o["p"]), "q": r(o["q"]), "ppm": r(o["ppm"], 0),
                    "good": o["good"], "scrap": o["scrap"], "run_h": round(o["run_h"], 1),
                    "lost_h": round(o["lost_a_h"] + o["lost_p_h"], 1), "status": status_of(o["oee"]),
                    "sample_shifts": int((g.loss_source == "sample").sum()), "shifts": int(len(g))})
    out.sort(key=lambda x: (x["cost_center"] or "", x["short"]))
    # batch furnaces (availability only, from losses)
    le = losses(frm, to, cc)
    batch = []
    for m in store.t("machines").query("oee_mode == 'batch'").machine_no:
        g = le[le.machine_no == m]
        days = max(1, (window(frm, to)[1] - window(frm, to)[0]).days + 1)
        down = float(g[(g.category == "Availability") & (g.unit == "min")].loss_value.sum())
        planned = float(g[(g.category == "Planned")].loss_value.sum())
        avail = max(0.0, 1 - down / max(1.0, days * 1440 - planned))
        meta = machine_meta(m)
        batch.append({**meta, "availability": round(avail, 4), "down_h": round(down / 60, 1), "events": int(len(g))})
    return {"machines": out, "batch": batch, "plant": {k: r(v) for k, v in oee_of(p).items() if k in ("oee", "a", "p", "q")}}


def oee_machine(no: str, frm=None, to=None) -> dict:
    p = prod(frm, to, machine=no)
    le = losses(frm, to, machine=no)
    o = oee_of(p)
    shift_min = float(p.shift_min.sum())
    pl = float(p.planned_loss_min.sum()); av = float(p.avail_loss_min.sum()); pf = float(p.perf_loss_min.sum())
    spm = float(p.spm.mean()) if len(p) else 0
    q_min = float(p.scrap_qty.sum()) / spm if spm else 0
    speed_min = max(0.0, float(p.run_min.sum()) - pf - float(p.actual_qty.sum()) / spm) if spm else 0
    waterfall = [
        {"label": "Calendar time", "minutes": round(shift_min), "kind": "total"},
        {"label": "Planned stops", "minutes": -round(pl), "kind": "planned"},
        {"label": "Availability losses", "minutes": -round(av), "kind": "Availability"},
        {"label": "Performance losses", "minutes": -round(pf + speed_min), "kind": "Performance"},
        {"label": "Quality (scrap ÷ SPM)", "minutes": -round(q_min), "kind": "Quality"},
        {"label": "Fully productive time", "minutes": round(shift_min - pl - av - pf - speed_min - q_min), "kind": "result"},
    ]
    by_shift = []
    for s, g in p.groupby("shift_code"):
        x = oee_of(g)
        by_shift.append({"shift": s, "oee": r(x["oee"]), "a": r(x["a"]), "p": r(x["p"]), "q": r(x["q"])})
    heat = [{"date": rr.prod_date.isoformat(), "shift": rr.shift_code,
             "oee": r(oee_of(p[(p.prod_date == rr.prod_date) & (p.shift_code == rr.shift_code)])["oee"]),
             "part_no": rr.part_no, "source": rr.loss_source}
            for rr in p.sort_values(["prod_date", "shift_code"]).itertuples()]
    le = le.assign(value_inr=lost_value(le))
    top = (le[le.category != "Planned"].assign(code=le.norm_code.fillna("UNCODED"), desc=le.loss_desc.fillna("Uncoded"))
           .groupby(["code", "desc", "category", "unit"]).agg(amount=("loss_value", "sum"), events=("loss_value", "size"),
                                                              value_inr=("value_inr", "sum"))
           .reset_index().sort_values("value_inr", ascending=False).head(10))
    parts = (p.groupby("part_no").agg(actual=("actual_qty", "sum"), scrap=("scrap_qty", "sum"), shifts=("part_no", "size"),
                                      spm=("spm", "first")).reset_index())
    pd_ = store.t("parts").set_index("part_no")
    parts["part_desc"] = parts.part_no.map(pd_["part_desc"])
    return {"machine": machine_meta(no), "kpis": {k: (r(v) if isinstance(v, float) else v) for k, v in o.items()},
            "status": status_of(o["oee"]), "waterfall": waterfall, "by_shift": by_shift, "heat": heat,
            "top_losses": records(top), "parts": records(parts)}


# ---------------------------------------------------------------------------- loss analysis
def loss_analysis(frm=None, to=None, cc=None, machine=None, category=None, shift=None) -> dict:
    le = losses(frm, to, cc, machine, category, shift)
    le = le.assign(value_inr=lost_value(le), code=le.norm_code.fillna("UNCODED"), desc=le.loss_desc.fillna("Uncoded entry"))
    mins = le[le.unit == "min"]
    par = (mins.groupby(["code", "desc", "category"]).agg(minutes=("loss_value", "sum"), events=("loss_value", "size"),
                                                         value_inr=("value_inr", "sum"))
           .reset_index().sort_values("minutes", ascending=False))
    tot = float(par.minutes.sum()) or 1
    par["share"] = par.minutes / tot
    par["cum"] = par["share"].cumsum()
    trend = (mins.groupby(["prod_date", "category"]).loss_value.sum().unstack("category").reindex(columns=CATS[:2] + ["Planned"])
             .fillna(0).reset_index())
    trend["prod_date"] = trend["prod_date"].map(lambda d: d.isoformat())
    # heatmap: machines x top 10 codes (non-planned minutes)
    np_ = mins[mins.category != "Planned"]
    codes = np_.groupby("code").loss_value.sum().sort_values(ascending=False).head(10).index.tolist()
    mlist = np_.groupby("machine_no").loss_value.sum().sort_values(ascending=False).head(14).index.tolist()
    cells = (np_[np_.code.isin(codes) & np_.machine_no.isin(mlist)].groupby(["machine_no", "code"]).loss_value.sum())
    heat = {"codes": [{"code": c, "desc": str(np_[np_.code == c].desc.iloc[0])} for c in codes],
            "machines": [{"machine_no": m, "short": store.mname(m)} for m in mlist],
            "cells": [{"machine_no": m, "code": c, "minutes": float(v)} for (m, c), v in cells.items()]}
    sh = (mins.groupby(["shift_code", "category"]).loss_value.sum().unstack("category").fillna(0).reset_index())
    # spikes: day x code above mean + 2 sd
    daily = np_.groupby(["prod_date", "code", "desc"]).loss_value.sum().reset_index()
    spikes = []
    for c, g in daily.groupby("code"):
        if len(g) < 4:
            continue
        mu, sd = g.loss_value.mean(), g.loss_value.std(ddof=0)
        for rr in g[g.loss_value > mu + 2 * max(sd, 1)].itertuples():
            spikes.append({"date": rr.prod_date.isoformat(), "code": c, "desc": rr.desc, "minutes": float(rr.loss_value),
                           "typical": round(float(mu), 1), "x": round(float(rr.loss_value / mu), 1) if mu else None})
    spikes.sort(key=lambda s: -(s["x"] or 0))
    quality = (le[le.category == "Quality"].groupby(["code", "desc"]).loss_value.sum().reset_index()
               .rename(columns={"loss_value": "pieces"}))
    unc = le[le.norm_code.isna()]
    return {"pareto": records(par.head(25)), "trend": records(trend), "heatmap": heat,
            "by_shift": records(sh), "spikes": spikes[:8], "quality": records(quality),
            "summary": {"events": int(len(le)), "minutes": round(tot), "value_inr": round(float(le[le.category != 'Planned'].value_inr.sum())),
                        "uncoded": int(len(unc)), "uncoded_pct": round(len(unc) / max(1, len(le)) * 100, 1),
                        "codes_used": int(le.norm_code.nunique())}}
