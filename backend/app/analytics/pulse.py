"""Chapter 1 · Pulse — the hidden-factory hero number, the loss Sankey, 'what is unusual today',
Plant Replay frames and hidden speed loss."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..store import store
from .common import lost_value, losses, machine_meta, memo, oee_of, prod, r, status_of, story_press

CAT_COLORS = {"Availability": "#E5566B", "Performance": "#F2A541", "Quality": "#8B7CF6"}


@memo
def thread() -> dict:
    """The demo's shop-floor thread: the press with the most shifts carrying a real T01 punch break."""
    m = story_press()
    if not m:
        return {}
    le = store.t("loss_events")
    p = store.t("production_log")
    t01 = le[(le.machine_no == m) & (le.norm_code == "A05.0")]
    shifts_total = int(p[p.machine_no == m][["prod_date", "shift_code"]].drop_duplicates().shape[0])
    shifts_hit = int(t01[["prod_date", "shift_code"]].drop_duplicates().shape[0])
    related = le[(le.machine_no == m) & le.norm_code.isin(["A05.0", "Q03"])]
    return {"machine_no": m, "short": store.mname(m), "entries": int(len(t01)), "shifts_hit": shifts_hit,
            "shifts_total": shifts_total, "minutes": round(float(t01.loss_value.sum())),
            "value_inr": round(float(lost_value(related).sum())),
            "line": f"{store.mname(m)} logged a punch break in {shifts_hit} of its {shifts_total} shifts "
                    f"({len(t01)} T01 entries, {t01.loss_value.sum():,.0f} min)."}


@memo
def sankey() -> dict:
    """₹ flow: capacity value -> good output | availability | performance | quality -> top loss codes."""
    p = prod()
    le = losses()
    le = le.assign(value_inr=lost_value(le))
    np_le = le[le.category != "Planned"]
    cap = float(((p.shift_min - p.planned_loss_min) * p.value_per_min).sum())
    lost_total = float(np_le.value_inr.sum())
    cap = max(cap, lost_total * 1.05)
    nodes = [{"id": "cap", "label": "Capacity value", "col": 0, "color": "#3080C3"},
             {"id": "good", "label": "Good output", "col": 1, "color": "#22C3A6"}]
    links = [{"s": "cap", "t": "good", "v": round(cap - lost_total)}]
    for cat in ["Availability", "Performance", "Quality"]:
        g = np_le[np_le.category == cat]
        v = float(g.value_inr.sum())
        if v <= 0:
            continue
        nodes.append({"id": cat, "label": f"{cat} loss", "col": 1, "color": CAT_COLORS[cat]})
        links.append({"s": "cap", "t": cat, "v": round(v)})
        top = (g.assign(desc=g.loss_desc.fillna("Uncoded")).groupby(["norm_code", "desc"]).value_inr.sum()
               .sort_values(ascending=False))
        shown = 0.0
        for (code, desc), val in top.head(3 if cat != "Quality" else 2).items():
            nid = f"{cat}:{code}"
            nodes.append({"id": nid, "label": str(desc)[:34], "code": str(code), "col": 2, "color": CAT_COLORS[cat]})
            links.append({"s": cat, "t": nid, "v": round(float(val))})
            shown += float(val)
        if v - shown > v * 0.02:
            nid = f"{cat}:other"
            nodes.append({"id": nid, "label": f"Other {cat.lower()}", "col": 2, "color": CAT_COLORS[cat], "muted": True})
            links.append({"s": cat, "t": nid, "v": round(v - shown)})
    return {"nodes": nodes, "links": links, "capacity_inr": round(cap), "lost_inr": round(lost_total),
            "lost_share": round(lost_total / cap, 4) if cap else None}


@memo
def unusual(day: str | None = None) -> list[dict]:
    """What is abnormal on the latest day versus each machine's OWN normal (z-score), not just the worst machines."""
    p = prod()
    days = sorted(p.prod_date.unique())
    if len(days) < 4:
        return []
    last = days[-1]
    out = []
    for m, g in p.groupby("machine_no"):
        daily = {d: oee_of(x)["oee"] for d, x in g.groupby("prod_date")}
        hist = [v for d, v in daily.items() if d != last and v is not None]
        today = daily.get(last)
        if today is None or len(hist) < 4:
            continue
        mu, sd = float(np.mean(hist)), float(np.std(hist)) or 0.03
        z = (today - mu) / max(sd, 0.03)
        if abs(z) >= 1.2:
            out.append({"kind": "machine", "machine_no": m, "short": store.mname(m), "z": round(z, 2),
                        "today": round(today, 4), "normal": round(mu, 4), "tone": "crit" if z < 0 else "good",
                        "text": f"{store.mname(m)} ran at {today*100:.0f}% vs its own normal of {mu*100:.0f}% "
                                f"({'down' if z < 0 else 'up'} {abs(z):.1f}σ)."})
    le = losses()
    le = le[le.category != "Planned"]
    base_days = [d for d in days if d != last]
    for (code, desc), g in le.groupby([le.norm_code.fillna("UNCODED"), le.loss_desc.fillna("Uncoded")]):
        per_day = g.groupby("prod_date").loss_value.sum().reindex(days, fill_value=0.0)
        hist = per_day[base_days]
        mu, sd = float(hist.mean()), float(hist.std() or 0)
        t = float(per_day[last])
        if mu < 5 or t < 20:
            continue
        z = (t - mu) / max(sd, mu * 0.25, 5)
        if z >= 1.5:
            unit = str(g.unit.iloc[0])
            out.append({"kind": "code", "code": str(code), "z": round(-z, 2), "tone": "watch", "today": round(t), "normal": round(mu), "unit": unit,
                        "text": f"{str(desc).strip()} ({code}) spiked to {t:,.0f} {unit} vs a normal {mu:,.0f} {unit}/day."})
    out.sort(key=lambda x: x["z"])
    return out[:5]


@memo
def replay() -> dict:
    """Shift-by-shift OEE per machine for the Plant Replay time-lapse, plus cost-center and shift summaries."""
    p = prod()
    order = {"S1": 0, "S2": 1, "S3": 2}
    frames = []
    for (d, s), g in sorted(p.groupby(["prod_date", "shift_code"]), key=lambda x: (x[0][0], order.get(x[0][1], 9))):
        o = oee_of(g)
        frames.append({"date": d.isoformat(), "shift": s, "oee": r(o["oee"]),
                       "m": {m: r(oee_of(x)["oee"], 3) for m, x in g.groupby("machine_no")}})
    le = losses().assign(value_inr=lambda x: lost_value(x))
    ccs = []
    for c, g in p.assign(cc=p.machine_no.map(lambda m: store.machine_index.loc[m, "cost_center"])).groupby("cc"):
        o = oee_of(g)
        lc = le[(le.cost_center == c) & (le.category != "Planned")]
        ccs.append({"cost_center": c, "oee": r(o["oee"]), "machines": int(g.machine_no.nunique()),
                    "lost_hours": round(float(lc[lc.unit == "min"].loss_value.sum()) / 60, 1), "value_inr": round(float(lc.value_inr.sum()))})
    shifts = []
    for s, g in p.groupby("shift_code"):
        o = oee_of(g)
        shifts.append({"shift": s, "oee": r(o["oee"]), "a": r(o["a"]), "p": r(o["p"]), "q": r(o["q"])})
    return {"frames": frames, "cost_centers": ccs, "shifts": shifts}


@memo
def speed_loss() -> dict:
    """Hidden speed loss: each press vs ITS OWN best demonstrated rate on the same part (pcs per run-minute)."""
    p = prod()
    p = p[(p.run_min >= 60) & (p.actual_qty > 0)]
    rows = []
    for (m, part), g in p.groupby(["machine_no", "part_no"]):
        if len(g) < 4:
            continue
        rate = g.actual_qty / g.run_min
        best = float(np.percentile(rate, 90))
        avg = float((g.actual_qty.sum()) / g.run_min.sum())
        gap = 1 - avg / best if best else 0
        if gap < 0.04:
            continue
        lost = float((best * g.run_min - g.actual_qty).clip(lower=0).sum())
        price = float(g.unit_price.mean() or 0)
        rows.append({"machine_no": m, "short": store.mname(m), "part_no": part, "shifts": int(len(g)),
                     "best_rate": round(best * 1, 2), "avg_rate": round(avg, 2), "gap": round(gap, 4),
                     "lost_pcs": int(lost), "value_inr": round(lost * price),
                     "text": f"{store.mname(m)} runs {part} {gap*100:.0f}% slower than its own best shifts."})
    rows.sort(key=lambda x: -x["value_inr"])
    return {"rows": rows[:12], "total_inr": round(sum(x["value_inr"] for x in rows)),
            "method": "Best demonstrated rate = 90th percentile of the press's own shifts on that part (pieces per run-minute). "
                      "Piece counts are derived from loss minutes × SPM."}


def brief_extras(user: dict | None = None) -> dict:
    """Morning Brief additions: thread, Sankey, unusual, decisions waiting for this role."""
    from .. import actions
    from .council import council
    dec = []
    try:
        c = council()
        done = actions.executed_keys(c["plan_date"])
        for it in c["plan"]:
            if it["key"] in done or it.get("decision"):
                continue
            if user and not actions.can_approve(user, it.get("action_type", "watch")):
                continue
            dec.append({k: it.get(k) for k in ("key", "action", "short", "shift", "owner", "value_inr", "action_type", "reason")})
    except Exception:  # noqa: BLE001
        dec = []
    return {"thread": thread(), "sankey": sankey(), "unusual": unusual(), "decisions": dec[:3]}
