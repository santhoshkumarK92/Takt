"""Causal 'Why' Engine — explains an OEE drop and runs counterfactuals.

Method: compare a target day against the baseline (all other days in the window) for the same scope.
Every loss code's change in minutes is converted into OEE points:
    Availability codes:  Δmin / planned-production-time × P × Q
    Performance codes:   Δmin / planned-production-time × A × Q   (approximation)
    Quality codes:       Δpcs / SPM  / planned-production-time × A × P
The counterfactual 'what if driver X stayed at baseline' adds those points back.
Co-occurring events (breakdowns, punch breaks, changeovers, part switches) are listed as evidence.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

from ..llm import polish
from ..store import store
from .common import losses, oee_of, prod


def why(machine: str | None = None, date: str | None = None) -> dict:
    p = prod(machine=machine)
    if not len(p):
        return {"error": "No production data for this scope."}
    daily = {d: oee_of(g) for d, g in p.groupby("prod_date")}
    days = sorted(d for d in daily if daily[d]["oee"] is not None)
    if date:
        target = dt.date.fromisoformat(date[:10])
    else:
        target = min(days, key=lambda d: daily[d]["oee"])
    tgt = daily.get(target)
    if tgt is None or tgt["oee"] is None:
        return {"error": f"No OEE for {target}."}
    base_days = [d for d in days if d != target]
    bp = p[p.prod_date.isin(base_days)]
    base = oee_of(bp)
    nb = max(1, len(base_days))
    le = losses(machine=machine)
    le = le.assign(code=le.norm_code.fillna("UNCODED"), desc=le.loss_desc.fillna("Uncoded entry"))
    lt = le[le.prod_date == target]
    lb = le[le.prod_date.isin(base_days)]
    tp = p[p.prod_date == target]
    ppt = float((tp.shift_min - tp.planned_loss_min).sum()) or 1.0
    spm = float(tp.spm.mean()) if len(tp) else 30.0
    a, pf, q = tgt["a"] or 1, tgt["p"] or 1, tgt["q"] or 1
    # scale baseline to the same machine-shift footprint as the target day
    scale = len(tp) / max(1, len(bp)) if len(bp) else 1.0
    drivers = []
    for (code, desc, cat, unit), g in le[le.category != "Planned"].groupby(["code", "desc", "category", "unit"]):
        t_val = float(lt[(lt.code == code) & (lt.desc == desc)].loss_value.sum())
        b_val = float(lb[(lb.code == code) & (lb.desc == desc)].loss_value.sum()) * scale
        delta = t_val - b_val
        if abs(delta) < 1:
            continue
        minutes = delta / spm if unit == "pcs" else delta
        factor = pf * q if cat == "Availability" else a * q if cat == "Performance" else a * pf
        pts = minutes / ppt * factor * 100
        drivers.append({"code": code, "desc": desc, "category": cat, "unit": unit, "target": round(t_val, 1),
                        "baseline": round(b_val, 1), "delta": round(delta, 1), "oee_pts": round(pts, 2)})
    drivers.sort(key=lambda d: -d["oee_pts"])
    worse = [d for d in drivers if d["oee_pts"] > 0][:6]
    better = sorted([d for d in drivers if d["oee_pts"] < 0], key=lambda d: d["oee_pts"])[:3]
    gap = (base["oee"] - tgt["oee"]) * 100 if base["oee"] else 0
    explained = sum(d["oee_pts"] for d in worse)
    cf = []
    run_oee = tgt["oee"] * 100
    for d in worse[:3]:
        run_oee += d["oee_pts"]
        cf.append({"fix": f"{d['desc']} at baseline", "oee": round(min(run_oee, 99), 1)})
    # evidence
    bd = store.t("breakdowns")
    ev = []
    if machine:
        near = bd[(bd.machine_no == machine) & (bd.start_ts.dt.date >= target - dt.timedelta(days=1)) &
                  (bd.start_ts.dt.date <= target + dt.timedelta(days=1))]
        for r_ in near.itertuples():
            ev.append(f"Breakdown {r_.issue_id}: {r_.problem or 'n/a'} ({r_.duration_min} min)")
    t01 = lt[lt.code == "A05.0"]
    if len(t01):
        ev.append(f"{len(t01)} punch-break (T01) entries, {t01.loss_value.sum():.0f} min")
    chg = lt[lt.code.isin(["A06.1", "A06.5"])]
    if len(chg):
        ev.append(f"{len(chg)} tool/part changeover entries, {chg.loss_value.sum():.0f} min")
    parts_run = tp.part_no.nunique()
    if parts_run > 1:
        ev.append(f"{parts_run} different parts ran that day (more setups)")
    q03 = lt[lt.code == "Q03"].loss_value.sum()
    if q03:
        ev.append(f"Setting scrap {q03:.0f} pcs")
    scope = store.mname(machine) if machine else "Plant"
    trend = [{"date": d.isoformat(), "oee": round(daily[d]["oee"], 4)} for d in days]
    facts = (f"Scope: {scope}. Day: {target:%d %b %Y}. OEE {tgt['oee']*100:.1f}% vs baseline {base['oee']*100:.1f}% "
             f"(gap {gap:.1f} pts). Top drivers: " +
             "; ".join(f"{d['desc']} ({d['code']}, {d['category']}) +{d['delta']:.0f} {d['unit']} vs normal = {d['oee_pts']:.1f} pts" for d in worse[:4]) +
             (". Evidence: " + "; ".join(ev) if ev else "") +
             (f". If the top drivers stayed at baseline OEE would be ~{cf[-1]['oee']:.1f}%." if cf else ""))
    def _nice(x: str) -> str:
        x = str(x).strip()
        return x.lower() if x.isupper() else x[:1].lower() + x[1:]
    if worse:
        top2 = " and ".join(f"{_nice(d['desc'])} (+{d['delta']:.0f} {d['unit']})" for d in worse[:2])
        fallback = (f"On {target:%d %b}, {scope.lower() if scope == 'Plant' else scope} ran at {tgt['oee']*100:.1f}% against a normal "
                    f"{base['oee']*100:.1f}%. Most of the {gap:.1f}-point gap came from {top2}."
                    + (f" With the top {len(cf)} back to normal, the day would have closed near {cf[-1]['oee']:.1f}%." if cf else ""))
        if scope == "Plant":
            fallback = fallback.replace("plant ran", "the plant ran", 1)
    else:
        fallback = (f"On {target:%d %b}, {scope} ran at {tgt['oee']*100:.1f}% — better than its normal {base['oee']*100:.1f}%.")
    narrative, mode = polish("You are a lean manufacturing analyst explaining an OEE drop to a plant head in 3-4 sentences.",
                             facts, fallback)
    return {"scope": scope, "machine_no": machine, "target": {"date": target.isoformat(), "oee": round(tgt["oee"], 4),
            "a": round(a, 4), "p": round(pf, 4), "q": round(q, 4)},
            "baseline": {"days": nb, "oee": round(base["oee"] or 0, 4), "a": round(base["a"] or 0, 4),
                         "p": round(base["p"] or 0, 4), "q": round(base["q"] or 0, 4)},
            "gap_pts": round(gap, 2), "explained_pts": round(explained, 2), "drivers": worse, "offsets": better,
            "counterfactual": cf, "evidence": ev, "trend": trend, "narrative": narrative, "mode": mode,
            "method": "Day vs baseline decomposition of loss minutes into OEE points, with counterfactual add-back."}
