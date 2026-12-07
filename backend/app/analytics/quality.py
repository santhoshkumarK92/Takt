"""Breakdown Intelligence and Scrap & Quality (Setting-Scrap Coach + Setup Memory)."""
from __future__ import annotations

import datetime as dt
import re

import numpy as np
import pandas as pd

from ..store import records, store
from .common import losses, machine_meta, oee_of, prod

REPEAT_FIX = {
    "Hydraulic & leaks": "Seal-kit replacement on a fixed stroke interval + weekly leak walk; stock O-rings & seals",
    "Electrical & drives": "Thermal scan of drive cabinet, check cooling fans; stock drive fuses / relays",
    "Spindle & axis": "Vibration check on spindle bearings each PM; keep a spare bearing set",
    "Mechanical & gearbox": "Oil analysis on gearbox; add gearbox temperature to the PM sheet",
    "Heating & furnace": "Burner / thermocouple calibration each month",
    "Coolant & lubrication": "Filter change interval to PM sheet; coolant concentration check per shift",
    "Pneumatic & air": "Air-line drain and FRL check each shift",
    "Tooling": "Link to Tool Life Ledger — regrind before predicted failure",
    "Other": "Root-cause review with maintenance lead",
}


# ---------------------------------------------------------------------------- breakdowns
def breakdowns(cc: str | None = None) -> dict:
    b = store.t("breakdowns").copy()
    if cc:
        b = b[b.cost_center == cc]
    b = b[b.start_ts.notna()]
    b["hours"] = b.duration_min.clip(lower=0) / 60
    outlier = b.duration_min > 7 * 1440
    b_ok = b[~outlier]
    span_days = max(1.0, (b.start_ts.max() - b.start_ts.min()).total_seconds() / 86400) if len(b) else 1
    as_of = b.start_ts.max() if len(b) else pd.Timestamp("2026-12-03")
    rows = []
    for m, g in b.groupby("machine_no"):
        g = g.sort_values("start_ts")
        ok = g[g.duration_min <= 7 * 1440]
        n = len(g)
        mttr = float(ok.hours.mean()) if len(ok) else None
        mtbf = (span_days * 24 - float(ok.hours.sum())) / n if n else None
        last = g.start_ts.max()
        recency = max(0.0, 1 - (as_of - last).days / 120)
        recent = int((g.start_ts >= as_of - pd.Timedelta(days=60)).sum())
        fam = g.fault_family.value_counts()
        risk = min(1.0, 0.45 * recency + 0.35 * min(1, recent / 4) + 0.2 * min(1, n / 8))
        nxt = (last + pd.Timedelta(hours=mtbf)) if mtbf else None
        rows.append({"machine_no": m, "short": store.mname(m) if m in store.machine_index.index else str(g.machine_name.iloc[0])[:28],
                     "name": str(g.machine_name.iloc[0]), "cost_center": g.cost_center.iloc[0], "count": n,
                     "major": int(g.is_major.sum()), "hours": round(float(ok.hours.sum()), 1),
                     "mttr_h": round(mttr, 1) if mttr is not None else None,
                     "mtbf_h": round(mtbf, 0) if mtbf is not None else None, "last": last.isoformat(),
                     "top_family": fam.index[0] if len(fam) else None, "risk": round(risk, 3),
                     "next_expected": nxt.date().isoformat() if nxt is not None else None})
    rows.sort(key=lambda x: -x["risk"])
    fam = (b_ok.groupby("fault_family").agg(count=("issue_id", "size"), hours=("hours", "sum")).reset_index()
           .sort_values("count", ascending=False))
    repeats = []
    for (m, f), g in b.groupby(["machine_no", "fault_family"]):
        if len(g) >= 2 and f != "Other":
            ex = [str(x) for x in g.sort_values("start_ts", ascending=False).problem.dropna().head(3)]
            repeats.append({"machine_no": m, "short": rows and next((r_["short"] for r_ in rows if r_["machine_no"] == m), m),
                            "family": f, "count": int(len(g)), "hours": round(float(g[g.duration_min <= 7 * 1440].hours.sum()), 1),
                            "examples": ex, "suggestion": REPEAT_FIX.get(f, REPEAT_FIX["Other"])})
    repeats.sort(key=lambda x: (-x["count"], -x["hours"]))
    monthly = (b_ok.assign(month=b_ok.start_ts.dt.to_period("M").astype(str)).groupby("month")
               .agg(count=("issue_id", "size"), hours=("hours", "sum"), major=("is_major", "sum")).reset_index())
    lst = b.sort_values("start_ts", ascending=False).head(80)
    lst = lst.assign(short=lst.machine_no.map(lambda m: store.mname(m)), start=lst.start_ts.map(lambda t: t.isoformat()),
                     outlier=lst.duration_min > 7 * 1440)
    total_h = float(b_ok.hours.sum())
    return {
        "kpis": {"count": int(len(b)), "major": int(b.is_major.sum()), "hours": round(total_h, 1),
                 "mttr_h": round(float(b_ok.hours.mean()), 1) if len(b_ok) else None,
                 "machines": int(b.machine_no.nunique()),
                 "open": int(b.status.fillna("").str.lower().str.contains("open|progress|analysis").sum()),
                 "outliers": int(outlier.sum()),
                 "from": b.start_ts.min().date().isoformat() if len(b) else None,
                 "to": b.start_ts.max().date().isoformat() if len(b) else None},
        "machines": rows[:40], "families": records(fam), "repeats": repeats[:12], "monthly": records(monthly),
        "list": records(lst[["issue_id", "machine_no", "short", "cost_center", "breakdown_type", "is_major", "start",
                             "duration_min", "shift_code", "problem", "potential_cause", "corrective_action",
                             "preventive_action", "status", "fault_family", "outlier"]]),
    }


def machine_breakdowns(machine_no: str) -> dict:
    """Full breakdown history for one machine — works for every machine in the log, OEE-tracked or not."""
    b = store.t("breakdowns")
    g = b[(b.machine_no == machine_no) & b.start_ts.notna()].sort_values("start_ts", ascending=False)
    ok = g[g.duration_min <= 7 * 1440]
    fam = g[g.fault_family != "Other"].fault_family.value_counts()
    if not len(fam):
        fam = g.fault_family.value_counts()
    all_b = b[b.start_ts.notna()]
    span_days = max(1.0, (all_b.start_ts.max() - all_b.start_ts.min()).total_seconds() / 86400) if len(all_b) else 1
    n = len(g)
    mtbf = (span_days * 24 - float(ok.duration_min.sum()) / 60) / n if n else None
    meta = store.t("machines").set_index("machine_no")
    oee_mode = str(meta.oee_mode.get(machine_no)) if machine_no in meta.index else None
    g = g.assign(start=g.start_ts.map(lambda t: t.isoformat()), outlier=g.duration_min > 7 * 1440)
    return {
        "machine_no": machine_no,
        "name": str(g.machine_name.iloc[0]) if n else machine_no,
        "cost_center": g.cost_center.iloc[0] if n else None,
        "oee_mode": oee_mode,
        "count": int(n), "major": int(g.is_major.sum()),
        "hours": round(float(ok.duration_min.sum()) / 60, 1),
        "mttr_h": round(float(ok.duration_min.mean()) / 60, 1) if len(ok) else None,
        "mtbf_h": round(mtbf) if mtbf is not None else None,
        "families": [{"family": k, "count": int(v)} for k, v in g.fault_family.value_counts().items()],
        "suggestion": REPEAT_FIX.get(fam.index[0], REPEAT_FIX["Other"]) if len(fam) and fam.iloc[0] >= 2 else None,
        "list": records(g[["issue_id", "start", "shift_code", "problem", "potential_cause", "corrective_action",
                           "preventive_action", "duration_min", "is_major", "status", "fault_family", "outlier"]]),
    }


# ---------------------------------------------------------------------------- scrap
def scrap(frm=None, to=None, cc=None) -> dict:
    le = losses(frm, to, cc)
    q = le[le.category == "Quality"].copy()
    q["code"] = q.norm_code.fillna("Q")
    p = prod(frm, to, cc)
    parts = store.t("parts").set_index("part_no")
    pm = store.t("part_materials").groupby("part_no").gross_kg_per_pc.sum()
    q["price"] = q.machine_no.map(store.avg_price).fillna(20)
    q["value_inr"] = q.loss_value * q.price
    typ = {"Q01": "Process scrap", "Q02": "Inspected scrap", "Q03": "Setting scrap", "Q": "Uncoded quality"}
    by_type = [{"code": c, "type": typ.get(c, c), "pieces": int(g.loss_value.sum()), "events": int(len(g)),
                "value_inr": round(float(g.value_inr.sum()))} for c, g in q.groupby("code")]
    by_type.sort(key=lambda x: -x["pieces"])
    actual = p.groupby("machine_no").actual_qty.sum()
    by_m = []
    for m, g in q.groupby("machine_no"):
        tot = float(g.loss_value.sum())
        by_m.append({"machine_no": m, "short": store.mname(m), "cost_center": g.cost_center.iloc[0],
                     "setting": int(g[g.code == "Q03"].loss_value.sum()), "process": int(g[g.code == "Q01"].loss_value.sum()),
                     "inspected": int(g[g.code == "Q02"].loss_value.sum()), "total": int(tot),
                     "ppm": round(tot / float(actual.get(m, 0)) * 1e6) if actual.get(m, 0) else None,
                     "value_inr": round(float(g.value_inr.sum()))})
    by_m.sort(key=lambda x: -x["total"])
    total = float(q.loss_value.sum()) or 1
    for x in by_m:
        x["share"] = round(x["total"] / total, 4)
    by_shift = [{"shift": s, "pieces": int(g.loss_value.sum()), "setting": int(g[g.code == 'Q03'].loss_value.sum())}
                for s, g in q.groupby("shift_code")]
    daily = (q.groupby(["prod_date", "code"]).loss_value.sum().unstack("code").fillna(0).reset_index())
    daily["prod_date"] = daily.prod_date.map(lambda d: d.isoformat())
    # steel lost (sample BOM weights) — scrap pieces on each machine's parts
    steel = 0.0
    if len(p):
        ps = p.groupby("part_no").scrap_qty.sum()
        steel = float(sum(ps.get(k, 0) * pm.get(k, parts.net_weight_kg.get(k, 0) or 0) for k in ps.index))
    coach = setting_coach()
    k = oee_of(p)
    return {"kpis": {"pieces": int(q.loss_value.sum()), "setting": int(q[q.code == "Q03"].loss_value.sum()),
                     "process": int(q[q.code == "Q01"].loss_value.sum()), "inspected": int(q[q.code == "Q02"].loss_value.sum()),
                     "value_inr": round(float(q.value_inr.sum())), "ppm": round(k["ppm"]) if k["ppm"] else None,
                     "steel_kg": round(steel, 1), "setups": int(len(store.t('setup_records'))),
                     "over_target": int(sum(1 for c in coach['rows'] if c['last_over']))},
            "by_type": by_type, "by_machine": by_m, "by_shift": by_shift, "daily": records(daily), "coach": coach}


def setting_coach() -> dict:
    s = store.t("setup_records")
    default_target = float(store.setting("setting_scrap_target_pcs", 15))
    rows = []
    for (m, pno), g in s.groupby(["machine_no", "part_no"]):
        g = g.sort_values("prod_date")
        vals = g.setting_scrap_pcs.astype(float)
        # learned target = 40th percentile of this part-on-machine (what good crews achieve), floor at 5 pcs
        target = max(5.0, float(np.percentile(vals, 40))) if len(vals) >= 3 else default_target
        last = float(vals.iloc[-1])
        rows.append({"machine_no": m, "short": store.mname(m), "part_no": pno,
                     "part_desc": str(store.t("parts").set_index("part_no").part_desc.get(pno, "")),
                     "setups": int(len(g)), "avg": round(float(vals.mean()), 1), "best": int(vals.min()),
                     "target": round(target), "last": int(last), "last_over": bool(last > target * 1.25),
                     "saving_potential_pcs": int(max(0.0, float((vals - target).clip(lower=0).sum())))})
    rows.sort(key=lambda x: -x["saving_potential_pcs"])
    return {"rows": rows, "total_potential_pcs": int(sum(r_["saving_potential_pcs"] for r_ in rows))}


def setup_memory(machine: str, part: str | None = None) -> dict:
    s = store.t("setup_records")
    g = s[s.machine_no == machine]
    if part:
        g = g[g.part_no == part]
    if not len(g):
        return {"best": None, "history": [], "advice": "No setups recorded yet for this combination."}
    g = g.sort_values("prod_date", ascending=False)
    best = g.sort_values(["setting_scrap_pcs", "prod_date"]).iloc[0]
    worst = g.sort_values("setting_scrap_pcs", ascending=False).iloc[0]
    import json
    bp = best.params if isinstance(best.params, dict) else json.loads(best.params or "{}")
    wp = worst.params if isinstance(worst.params, dict) else json.loads(worst.params or "{}")
    diffs = []
    for k_, v in bp.items():
        w = wp.get(k_)
        if isinstance(v, (int, float)) and isinstance(w, (int, float)) and v != 0 and abs(w - v) / abs(v) > 0.03:
            diffs.append({"param": k_, "best": v, "worst": w})
    hist = [{"date": rr.prod_date.isoformat(), "shift": rr.shift_code, "operator": rr.operator,
             "scrap": int(rr.setting_scrap_pcs), "setup_min": rr.setup_min,
             "params": rr.params if isinstance(rr.params, dict) else json.loads(rr.params or "{}")}
            for rr in g.head(12).itertuples()]
    advice = (f"Start from the {best.prod_date.strftime('%d %b')} {best.shift_code} setup by {best.operator} "
              f"({int(best.setting_scrap_pcs)} pcs). Biggest differences vs the worst setup: "
              + (", ".join(f"{d['param'].replace('_', ' ')} {d['best']} (not {d['worst']})" for d in diffs[:3]) or "none significant")
              + ".")
    return {"machine": machine_meta(machine), "part_no": part, "best": {"date": best.prod_date.isoformat(),
            "shift": best.shift_code, "operator": best.operator, "scrap": int(best.setting_scrap_pcs), "params": bp},
            "diffs": diffs, "history": hist, "advice": advice}
