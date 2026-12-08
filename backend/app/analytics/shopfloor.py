"""Shop Floor: the OEE page told as a business story.

  1 hidden factory   how many presses' worth of output the plant is not getting, in presses and ₹ a month
  2 waterfall        planned time → stops → logged slow-downs → hidden speed loss → scrap → good output
  3 floor map        every press sized by ₹ at stake, OEE per shift for the replay, unusual shifts pinned
  4 speed stories    the loss nobody logs: presses running below their own best rate on the same part
  5 own best         each press against the best it has already shown (best A × best P × best Q of its own shifts)
  6 shift story      AI: what happened in one shift, from that shift's loss entries (GPT-4.1, template otherwise)

₹ uses the same value per minute as the rest of KERNEL AI (SPM × part price × contribution margin), so every figure
here reconciles with the Morning Brief. Money is framed as value to win back.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from ..llm import polish
from ..store import store
from .common import losses, memo, oee_of, prod

LEVER = {
    "a": {"label": "Stoppages", "action": "Cut the stops: the Fix Library has what worked last time", "page": "breakdowns"},
    "p": {"label": "Speed", "action": "Run at its own best rate: check feed, SPM and coil changes", "page": "losses"},
    "q": {"label": "Scrap", "action": "Set up right first time: use its best setup recipe", "page": "scrap"},
}
SHIFT_NAME = {"S1": "morning shift", "S2": "afternoon shift", "S3": "night shift"}


def _r(v, n=4):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else round(float(v), n)


def _day(d) -> str:
    d = d if isinstance(d, dt.date) else dt.date.fromisoformat(str(d)[:10])
    return f"{d.day} {d.strftime('%b')}"


def _cause(label: str) -> str:
    """Loss names as operators wrote them, but never shouting: 'MACHINE MAINTENANCE ISSUE' → 'Machine maintenance issue'."""
    s = str(label or "").strip()
    return s.capitalize() if s.isupper() and len(s) > 4 else s


def _per_month(v: float, days: int) -> float:
    return v * 30.0 / max(1, days)


# ------------------------------------------------------------------------------------------- the story
@memo
def story() -> dict:
    p = prod()
    if not len(p):
        return {"empty": True}
    target = float(store.setting("oee_target", 0.75))
    days = int(p.prod_date.nunique())
    p = p.assign(ppt=(p.shift_min - p.planned_loss_min).clip(lower=0))
    plant = oee_of(p)

    # ---- every press: OEE, its own best, ₹ at stake and the lever that closes most of the gap
    le = losses()
    le = le[le.category != "Planned"]
    def top_by(frame: pd.DataFrame) -> dict:
        t = (frame.assign(desc=frame.loss_desc.fillna("Uncoded").map(_cause)).groupby(["machine_no", "desc"]).loss_value.sum()
             .reset_index().sort_values("loss_value", ascending=False).drop_duplicates("machine_no"))
        return dict(zip(t.machine_no, t.desc))
    mins = le[le.unit == "min"]
    top_loss = top_by(mins)                                              # biggest stop of any kind
    top_cat = {c: top_by(mins[mins.category == c]) for c in ("Availability", "Performance")}
    top_q = top_by(le[le.unit == "pcs"])
    presses = []
    for m, g in p.groupby("machine_no"):
        o = oee_of(g)
        if o["oee"] is None:
            continue
        shifts = [oee_of(x) for _, x in g.groupby(["prod_date", "shift_code"])]
        best = {k: float(np.percentile([s[k] for s in shifts if s[k] is not None], 90)) if len(shifts) >= 4 else o[k]
                for k in ("a", "p", "q")}
        own_best = min(1.0, best["a"] * best["p"] * best["q"])
        own_best = max(own_best, o["oee"])
        ppt_h = float(g.ppt.sum()) / 60
        cap_inr = float((g.ppt * g.value_per_min).sum())
        cur = {k: (o[k] or 0) for k in ("a", "p", "q")}
        gain = {k: max(0.0, best[k] - cur[k]) * np.prod([cur[j] for j in cur if j != k]) for k in cur}
        lever = max(gain, key=gain.get)
        what = {"a": top_cat["Availability"].get(m), "p": top_cat["Performance"].get(m), "q": top_q.get(m)}[lever]
        action = (f"Biggest: {what} · " if what else "") + {"a": "open the Fix Library", "p": "run at its own best rate",
                                                           "q": "use its best setup recipe"}[lever]
        mi = store.machine_index.loc[m] if m in store.machine_index.index else None
        presses.append({
            "machine_no": m, "short": store.mname(m), "cost_center": None if mi is None else mi["cost_center"],
            "type": None if mi is None else mi["machine_type"],
            "oee": _r(o["oee"]), "a": _r(o["a"]), "p": _r(o["p"]), "q": _r(o["q"]), "own_best": _r(own_best),
            "best": {k: _r(v) for k, v in best.items()}, "ppt_h": round(ppt_h, 1),
            "stake_inr": round(_per_month(cap_inr * (own_best - o["oee"]), days)),
            "to_target_inr": round(_per_month(cap_inr * max(0.0, target - o["oee"]), days)),
            "lever": lever, "lever_label": LEVER[lever]["label"], "lever_action": action, "lever_page": LEVER[lever]["page"],
            "lever_gain_pts": round(gain[lever] * 100, 1), "top_loss": top_loss.get(m),
        })
    presses.sort(key=lambda x: -x["stake_inr"])
    n = len(presses)
    mean_h = sum(x["ppt_h"] for x in presses) / max(1, n)

    def eq(fn) -> float:   # hours → "presses' worth" (one press = the average press's planned hours)
        return round(sum(x["ppt_h"] * fn(x) for x in presses) / mean_h, 1) if mean_h else 0.0

    # ---- plant waterfall: where the planned time goes (hours and ₹ a month)
    ideal_min = (p.actual_qty / p.spm.replace(0, np.nan)).fillna(0)
    run = p.run_min.astype(float)
    speed_total = (run - ideal_min).clip(lower=0)
    logged_perf = np.minimum(p.perf_loss_min.astype(float), speed_total)
    q_min = (p.scrap_qty / p.spm.replace(0, np.nan)).fillna(0)
    parts = [
        ("planned", "Planned production time", p.ppt),
        ("Availability", "Stoppages", (p.ppt - run).clip(lower=0)),
        ("Performance", "Running slow", speed_total),
        ("Quality", "Scrap", q_min),
    ]
    waterfall = [{"kind": k, "label": lab, "hours": round(float(s.sum()) / 60), "inr": round(_per_month(float((s * p.value_per_min).sum()), days))}
                 for k, lab, s in parts]
    unlogged = speed_total - logged_perf
    waterfall[2]["unlogged_hours"] = round(float(unlogged.sum()) / 60)   # part of "running slow" nobody ever logged
    good = waterfall[0]["hours"] - sum(w["hours"] for w in waterfall[1:])
    waterfall.append({"kind": "result", "label": "Good output", "hours": good,
                      "inr": waterfall[0]["inr"] - sum(w["inr"] for w in waterfall[1:])})

    # ---- the hidden factory, in "presses' worth" (one press = the average press's planned hours).
    # "Full potential" comes straight from the waterfall, so the two sections always agree.
    good_h, planned_h = waterfall[-1]["hours"], waterfall[0]["hours"]
    effective = round(good_h / mean_h, 1) if mean_h else 0.0
    hidden = {
        "presses": n, "oee": _r(plant["oee"]), "target": target, "press_hours": round(mean_h),
        "effective": effective,                                                        # good-output hours ÷ one press's hours
        "to_target": eq(lambda x: max(0.0, target - x["oee"])),
        "to_own_best": eq(lambda x: x["own_best"] - x["oee"]),
        "to_full": round(n - effective, 1),                                            # (planned − good hours) ÷ one press's hours
        "to_target_inr": sum(x["to_target_inr"] for x in presses),
        "to_own_best_inr": sum(x["stake_inr"] for x in presses),
        "to_full_inr": waterfall[0]["inr"] - waterfall[-1]["inr"],                     # = stoppages + running slow + scrap
        "planned_h": planned_h, "good_h": good_h,
    }

    # ---- cost centres: where the value at stake sits
    cc: dict[str, dict] = {}
    for x in presses:
        c = cc.setdefault(x["cost_center"] or "Other", {"cost_center": x["cost_center"] or "Other", "stake_inr": 0, "presses": 0})
        c["stake_inr"] += x["stake_inr"]
        c["presses"] += 1
    tot = sum(c["stake_inr"] for c in cc.values()) or 1
    for c in cc.values():
        c["share"] = round(c["stake_inr"] / tot, 3)
        g = p[p.machine_no.isin([x["machine_no"] for x in presses if (x["cost_center"] or "Other") == c["cost_center"]])]
        c["oee"] = _r(oee_of(g)["oee"])
    centres = sorted(cc.values(), key=lambda c: -c["stake_inr"])

    # ---- replay frames + unusual shifts (each press against its OWN normal)
    order = {"S1": 0, "S2": 1, "S3": 2}
    frames, per_m = [], {}
    for (d, s), g in sorted(p.groupby(["prod_date", "shift_code"]), key=lambda x: (x[0][0], order.get(x[0][1], 9))):
        mm = {}
        for m, x in g.groupby("machine_no"):
            v = oee_of(x)["oee"]
            if v is not None:
                mm[m] = round(v, 3)
                per_m.setdefault(m, []).append((d, s, v))
        frames.append({"date": d.isoformat(), "label": f"{_day(d)} · {s}", "shift": s, "oee": _r(oee_of(g)["oee"], 3), "m": mm})
    anomalies = []
    for m, xs in per_m.items():
        vals = np.array([v for _, _, v in xs])
        if len(vals) < 6:
            continue
        mu, sd = float(vals.mean()), max(float(vals.std()), 0.05)
        for d, s, v in xs:
            z = (v - mu) / sd
            if z <= -2 and mu - v >= 0.15:
                anomalies.append({"machine_no": m, "short": store.mname(m), "date": d.isoformat(), "shift": s,
                                  "label": f"{_day(d)} · {s}", "oee": round(v, 3), "normal": round(mu, 3), "z": round(z, 2)})
    anomalies.sort(key=lambda a: a["z"])

    # ---- the loss nobody logs: one story per press, with its shift-by-shift rate against its own best
    speed, seen = [], set()
    pr = p[(p.run_min >= 60) & (p.actual_qty > 0)]
    part_desc = store.t("parts").set_index("part_no")["part_desc"].to_dict()
    cands = []
    for (m, part), g in pr.groupby(["machine_no", "part_no"]):
        if len(g) < 4:
            continue
        g = g.sort_values(["prod_date", "shift_code"])
        rate = (g.actual_qty / g.run_min).astype(float)
        best = float(np.percentile(rate, 90))
        avg = float(g.actual_qty.sum() / g.run_min.sum())
        gap = 1 - avg / best if best else 0
        if gap < 0.04:
            continue
        lost = float((best * g.run_min - g.actual_qty).clip(lower=0).sum())
        cands.append({"machine_no": m, "short": store.mname(m), "part_no": str(part), "part_desc": part_desc.get(part),
                      "gap": round(gap, 3), "best_rate": round(best, 2), "avg_rate": round(avg, 2),
                      "pcs_month": round(_per_month(lost, days)), "inr_month": round(_per_month(lost * float(g.unit_price.mean() or 0), days)),
                      "series": [round(x, 2) for x in rate.tolist()], "best_shifts": int((rate >= best * 0.98).sum()), "shifts": int(len(g))})
    cands.sort(key=lambda x: -x["inr_month"])
    for c in cands:
        if c["machine_no"] in seen:
            continue
        seen.add(c["machine_no"])
        speed.append(c)
    speed_total_inr = sum(c["inr_month"] for c in cands)

    from .plant import oee_machines
    return {
        "days": days, "target": target, "hidden": hidden, "waterfall": waterfall, "centres": centres,
        "presses": presses, "frames": frames, "anomalies": anomalies[:24],
        "speed": {"stories": speed[:3], "more": max(0, len(speed) - 3), "total_inr": speed_total_inr},
        "furnaces": oee_machines()["batch"],
    }


# ------------------------------------------------------------------------------------------- AI: one shift's story
def shift_story(machine: str | None = None, date: str | None = None, shift: str | None = None) -> dict:
    p = prod()
    if not len(p):
        return {"text": "No production on record.", "mode": "engine"}
    if not date or not shift:   # default: the latest shift on record
        last = p.sort_values(["prod_date", "shift_code"]).iloc[-1]
        date, shift = last.prod_date.isoformat(), str(last.shift_code)
    d = dt.date.fromisoformat(date[:10])
    scope = p[p.machine_no == machine] if machine else p
    g = scope[(scope.prod_date == d) & (scope.shift_code == shift)]
    who = store.mname(machine) if machine else "The plant"
    when = f"{_day(d)}, {SHIFT_NAME.get(shift, shift)}"
    o = oee_of(g)
    if o["oee"] is None:
        return {"title": f"{who} · {when}", "text": f"{who} did not run in this shift.", "mode": "engine", "causes": []}

    # its own normal: the same press (or the plant) across all its shifts
    shifts = [oee_of(x)["oee"] for _, x in scope.groupby(["prod_date", "shift_code"])]
    shifts = [v for v in shifts if v is not None]
    normal = float(np.mean(shifts)) if shifts else None

    le = losses(machine=machine)
    le = le[(le.prod_date == d) & (le.shift_code == shift) & (le.category != "Planned")]
    mins = le[le.unit == "min"].assign(desc=le.loss_desc.fillna("Uncoded").astype(str).str.strip(),
                                       code=le.norm_code.fillna("UNCODED"))
    keys = ["code", "desc"] + ([] if machine else ["machine_no"])
    top = (mins.groupby(keys).agg(minutes=("loss_value", "sum"), times=("loss_value", "size")).reset_index()
           .sort_values("minutes", ascending=False).head(3))
    causes = [{"label": _cause(r.desc), "minutes": round(float(r.minutes)), "times": int(r.times),
               "machine": None if machine else store.mname(r.machine_no)} for r in top.itertuples()]
    scrap_pcs = int(le[le.unit == "pcs"].loss_value.sum())
    ideal = (g.actual_qty / g.spm.replace(0, np.nan)).fillna(0)
    hidden = float(((g.run_min - ideal).clip(lower=0) - g.perf_loss_min).clip(lower=0).sum())

    # has the biggest cause happened before on the same press?
    pattern = None
    if causes:
        all_le = losses(machine=machine)
        c0 = top.iloc[0]
        same = all_le[(all_le.norm_code.fillna("UNCODED") == c0.code)]
        if not machine:
            same = same[same.machine_no == c0.machine_no]
        other = same[~((same.prod_date == d) & (same.shift_code == shift))][["prod_date", "shift_code"]].drop_duplicates()
        if len(other):
            pattern = {"count": int(len(other)), "last": _day(other.prod_date.max())}

    # the facts, in plain sentences (this is also the text when GPT-4.1 is not configured)
    fb = [f"{who} ran at {o['oee']*100:.0f}% in the {SHIFT_NAME.get(shift, shift)} of {_day(d)}"
          + (f", against a usual {normal*100:.0f}%." if normal is not None else ".")]
    if causes:
        parts = [f"{c['label']} ({c['minutes']} min{' on ' + c['machine'] if c['machine'] else ''})" for c in causes[:2]]
        fb.append("Most of the time went to " + " and ".join(parts) + ".")
    elif o["oee"] >= (normal or 0):
        fb.append("Nothing significant was logged; it was a clean run.")
    else:
        fb.append("Little was logged, so the drop is mostly unlogged slow running.")
    if hidden >= 30:
        fb.append(f"Another {hidden:,.0f} minutes went to running below rated speed, which nobody logged.")
    if scrap_pcs:
        fb.append(f"{scrap_pcs:,} pieces were scrapped.")
    if pattern:
        fb.append(f"The same {causes[0]['label']} also hit {pattern['count']} other shift{'s' if pattern['count'] != 1 else ''}, "
                  f"most recently {pattern['last']}.")
    fallback = " ".join(fb)
    text, mode = polish("You are a production engineer explaining one shift to a plant manager. Rewrite the facts as two or three "
                        "short, plain sentences. Keep every number, name and date exactly as given and add nothing new. No bullet points.",
                        fallback, fallback, max_tokens=180)
    return {"title": f"{who} · {when}", "machine_no": machine, "date": d.isoformat(), "shift": shift,
            "oee": _r(o["oee"]), "normal": _r(normal), "causes": causes, "hidden_min": round(hidden), "scrap_pcs": scrap_pcs,
            "pattern": pattern, "text": text, "mode": mode}