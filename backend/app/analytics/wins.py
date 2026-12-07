"""Chapter 1 · Pulse — what is going WELL. Every win is computed from the real shop-floor data (1–17 Oct),
so the morning starts with the good news as well as the problems."""
from __future__ import annotations

import pandas as pd

from ..store import store
from .common import losses, lost_value, memo, oee_of, prod


def _fmt_inr(v: float) -> str:
    v = abs(v)
    return f"₹{v/1e7:.2f} Cr" if v >= 1e7 else f"₹{v/1e5:.1f} L" if v >= 1e5 else f"₹{v/1e3:.1f}K"


@memo
def wins() -> dict:
    p = prod()
    if not len(p):
        return {"items": [], "momentum": None}
    target = float(store.setting("oee_target", 0.75))
    days = sorted(p.prod_date.unique())
    half = len(days) // 2
    first, second = days[:half], days[half:]
    items: list[dict] = []

    # 1 · yesterday / best shift
    last = days[-1]
    o_last = oee_of(p[p.prod_date == last])["oee"]
    shifts = [(d, s, oee_of(g)["oee"] or 0) for (d, s), g in p.groupby(["prod_date", "shift_code"])]
    best = max(shifts, key=lambda x: x[2])
    if best[0] >= days[-2]:
        items.append({"icon": "bolt", "kind": "record", "title": "Best shift of the month",
                      "value": f"{best[2]*100:.0f}%", "text": f"{best[1]} on {best[0]:%d %b} ran at {best[2]*100:.0f}% OEE — "
                      f"the best of all {len(shifts)} shifts.", "page": "oee"})
    if o_last is not None and o_last >= target:
        items.append({"icon": "check", "kind": "target", "title": "Yesterday beat the target",
                      "value": f"{o_last*100:.0f}%", "text": f"Plant OEE on {last:%d %b} was {o_last*100:.0f}%, above the "
                      f"{target*100:.0f}% target.", "page": "oee"})

    # 2 · world-class machines
    per = []
    for m, g in p.groupby("machine_no"):
        o = oee_of(g)["oee"]
        a = oee_of(g[g.prod_date.isin(first)])["oee"]
        b = oee_of(g[g.prod_date.isin(second)])["oee"]
        per.append({"m": m, "short": store.mname(m), "oee": o or 0, "h1": a or 0, "h2": b or 0})
    per_df = pd.DataFrame(per)
    wc = per_df[per_df.oee >= 0.85].sort_values("oee", ascending=False)
    if len(wc):
        names = ", ".join(f"{r.short} {r.oee*100:.0f}%" for r in wc.head(3).itertuples())
        items.append({"icon": "target", "kind": "benchmark", "title": f"{len(wc)} machines at world-class OEE",
                      "value": f"{len(wc)} / {len(per_df)}", "text": f"Above 85% for the whole period: {names}. "
                      "Their way of working is the benchmark for the rest.", "page": "oee"})

    # 3 · most improved
    imp = per_df.assign(d=per_df.h2 - per_df.h1).sort_values("d", ascending=False)
    imp = imp[imp.d >= 0.05].head(3)
    if len(imp):
        top = imp.iloc[0]
        more = "; ".join(f"{r.short} +{r.d*100:.0f} pts" for r in imp.iloc[1:].itertuples())
        items.append({"icon": "trend", "kind": "improved", "title": f"{top.short} is recovering",
                      "value": f"+{top.d*100:.0f} pts", "text": f"OEE up from {top.h1*100:.0f}% to {top.h2*100:.0f}% "
                      f"(first vs second half of the period){'. Also improving: ' + more if more else ''}.",
                      "machine_no": top.m, "page": "losses"})

    # 4 · losses that are shrinking
    le = losses()
    le = le[le.category != "Planned"].assign(v=lambda x: lost_value(x))
    a = le[le.prod_date.isin(first)].groupby(["norm_code", "loss_desc"]).v.sum() / max(1, len(first))
    b = le[le.prod_date.isin(second)].groupby(["norm_code", "loss_desc"]).v.sum() / max(1, len(second))
    idx = a.index.union(b.index)
    delta = (b.reindex(idx, fill_value=0) - a.reindex(idx, fill_value=0)).sort_values()
    if len(delta) and delta.iloc[0] < 0:
        (code, desc), dv = delta.index[0], float(delta.iloc[0])
        base = float(a.get((code, desc), 0)) or 1
        items.append({"icon": "loss", "kind": "falling", "title": "A big loss is shrinking",
                      "value": f"−{abs(dv)/base*100:.0f}%", "text": f"{str(desc).strip()} ({code}) now costs {_fmt_inr(dv)} a day "
                      f"less than in the first week.", "page": "losses"})
    tot_a = float(le[le.prod_date.isin(first)].v.sum()) / max(1, len(first))
    tot_b = float(le[le.prod_date.isin(second)].v.sum()) / max(1, len(second))

    # 5 · quality
    good_rate = 1 - float(p.scrap_qty.sum()) / max(1.0, float(p.actual_qty.sum()))
    last7 = p[p.prod_date.isin(days[-7:])]
    zero = [m for m, g in last7.groupby("machine_no") if g.scrap_qty.sum() == 0 and g.actual_qty.sum() > 0]
    items.append({"icon": "shield", "kind": "quality", "title": "Quality is holding",
                  "value": f"{good_rate*100:.1f}%", "text": f"{good_rate*100:.1f}% of {p.actual_qty.sum()/1e5:.1f} L pieces were good. "
                  f"{len(zero)} machines made zero scrap in the last 7 days.", "page": "scrap"})

    # 6 · coil that is safe (mock SAP)
    try:
        from .foresee import coil_risk
        mats = coil_risk()["materials"]
        safe = [m for m in mats if m["arrival_prob"] < 0.2]
        if safe:
            items.append({"icon": "coil", "kind": "supply", "title": "Most coil is safe", "value": f"{len(safe)} / {len(mats)}",
                          "text": f"{len(safe)} of {len(mats)} coils have under 20% chance of running out before a new order "
                          "could arrive.", "page": "inventory", "mock": True})
    except Exception:  # noqa: BLE001
        pass

    # momentum = plant OEE second half vs first half (only reported as a win when it is actually up)
    h1 = oee_of(p[p.prod_date.isin(first)])["oee"] or 0
    h2 = oee_of(p[p.prod_date.isin(second)])["oee"] or 0
    momentum = {"oee_h1": round(h1, 4), "oee_h2": round(h2, 4), "pts": round((h2 - h1) * 100, 1),
                "from": f"{first[0]:%d %b}–{first[-1]:%d %b}", "to": f"{second[0]:%d %b}–{second[-1]:%d %b}",
                "up": h2 > h1, "loss_per_day_before": round(tot_a), "loss_per_day_now": round(tot_b)}
    order = {"record": 0, "improved": 1, "falling": 2, "target": 3, "benchmark": 4, "quality": 5, "supply": 6}
    items.sort(key=lambda x: order.get(x["kind"], 9))
    return {"items": items, "momentum": momentum, "target": target}
