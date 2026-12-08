"""Loss Analysis — the loss sheet told as a business story.

  1. Bridge      the logged loss sheet explains most of Shop Floor's "value to win back"
  2. Fix list    each cause ranked by what is RECOVERABLE: bring every machine down to the median rate of its own machine
                 type (per 1,000 planned minutes). The best machine of that type is the twin to copy.
  3. Matrix      machine × cause, ₹ per month
  4. Chains      cause A in one shift raises the chance of cause B in the next shift on the same machine (lift)
  5. Planned     planned stops, with the same code written two ways merged into one line
  6. Codes       every code, for the details view

All ₹ figures are per month: window value × 30 ÷ production days. Minutes are valued at the machine's contribution per
running minute; quality pieces at its average part price (common.lost_value)."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from ..llm import polish
from ..store import store
from .common import lost_value, memo

FIX_KIND = [  # (regex on code + description, kind, what to do, agent action) — first match wins
    (r"coil|strip|material", "material", "Prepare the next coil off-line while the press runs (external setup)", "transfer"),
    (r"changeover|change over|\bbin\b|setup|set up|setting|tool (un)?loading|adjust", "setup",
     "Shorten it: copy how the best machine of this type does the same change (SMED)", "transfer"),
    (r"punch|die|tool|eject", "tool", "Find the root cause of the tool failures, not just regrind", "pm"),
    (r"break ?down|electrical|hydraulic|mechanical|maintenance issue", "breakdown",
     "Open a root-cause work order and look up the Fix Library", "pm"),
    (r"operator|manpower|absent|leave", "people", "Cover the gap with a trained back-up operator", "transfer"),
    (r"slow|speed|cycle", "speed", "Run at the machine's own best proven speed", "transfer"),
    (r"quality|scrap|reject|rework|flatness|burr|dimension", "quality", "Use the best setup recipe and a first-off gate", "first_off"),
]


def _norm_desc(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "").strip())
    s = re.sub(r"\btrails\b", "trials", s, flags=re.I)
    return s[:1].upper() + s[1:].lower() if s.isupper() or s[:1].islower() else s


def _kind(code: str, desc: str) -> tuple[str, str, str]:
    t = f"{code} {desc}".lower()
    for rx, k, what, a in FIX_KIND:
        if re.search(rx, t):
            return k, what, a
    return "other", "Ask the crew what causes it and log it more precisely", "transfer"


@memo
def _base() -> dict:
    p = store.t("production_log")
    le = store.t("loss_events")
    ms = sorted(p.machine_no.unique())
    days = max(1, int(p.prod_date.nunique()))
    k = 30.0 / days
    le = le[le.machine_no.isin(ms)].copy()
    le["v"] = lost_value(le)
    le["code"] = le.norm_code.fillna("—")
    le["desc"] = le.loss_desc.fillna("Entry without a code").map(_norm_desc)
    le.loc[le.norm_code.isna(), "desc"] = "Entry without a code"
    ppt = (p.shift_min - p.planned_loss_min).groupby(p.machine_no).sum().astype(float)
    mtype = {m: str(store.machine_index.loc[m, "machine_type"]) if m in store.machine_index.index else "Other" for m in ms}
    return {"p": p, "le": le, "ms": ms, "days": days, "k": k, "ppt": ppt, "mtype": mtype}


def _label(code: str, desc: str) -> str:
    return desc if code == "—" else f"{desc}"


@memo
def story() -> dict:
    b = _base()
    le, k, ppt, mtype, days = b["le"], b["k"], b["ppt"], b["mtype"], b["days"]
    un = le[le.category != "Planned"]
    total_inr = float(un.v.sum()) * k
    total_h = float(un[un.unit == "min"].loss_value.sum()) / 60 * k

    # ---- 1 · bridge to Shop Floor
    try:
        from .shopfloor import story as sf
        h = sf()["hidden"]
        gap = float(h.get("to_full_inr") or 0)
    except Exception:  # noqa: BLE001
        gap = 0.0
    bridge = {"gap_inr": round(gap), "logged_inr": round(total_inr), "unlogged_inr": round(max(0.0, gap - total_inr)),
              "share": round(min(1.0, total_inr / gap), 3) if gap else None, "hours": round(total_h)}

    # ---- 2 · fix list: recoverable to the machine-type median
    by = un.groupby(["code", "desc", "category"])
    rows = []
    for (code, desc, cat), g in by:
        if code == "—":
            continue
        per_m = g.groupby("machine_no").agg(v=("v", "sum"), units=("loss_value", "sum"), n=("v", "size"))
        rec, twins = 0.0, []
        for t in set(mtype.values()):
            # compare like with like: machines of the same type that have this cause at all (≥ 3 entries)
            peers = [m for m in b["ms"] if mtype[m] == t and ppt.get(m, 0) > 0 and per_m.n.get(m, 0) >= 3]
            if len(peers) < 3:
                continue
            rate = {m: float(per_m.units[m]) / ppt[m] * 1000 for m in peers}     # minutes (or pcs) per 1,000 planned min
            unit_inr = {m: float(per_m.v[m]) / max(1e-9, float(per_m.units[m])) for m in peers}
            med = float(np.median(list(rate.values())))
            best = min(peers, key=lambda m: rate[m])
            for m in peers:
                gain = max(0.0, rate[m] - med) * ppt[m] / 1000 * unit_inr[m]
                if gain > 0:
                    rec += gain
                    twins.append({"machine_no": m, "short": store.mname(m), "peer": best, "peer_short": store.mname(best),
                                  "type": t, "gain_inr": round(gain * k), "rate": round(rate[m], 1),
                                  "peer_rate": round(rate[best], 1), "median": round(med, 1), "unit": str(g.unit.iloc[0])})
        top = per_m.sort_values("v", ascending=False).head(3)
        kind, what, action = _kind(code, desc)
        twins.sort(key=lambda x: -x["gain_inr"])
        rows.append({"code": code, "desc": _label(code, desc), "category": cat, "kind": kind, "what": what, "action": action,
                     "value_inr": round(float(g.v.sum()) * k), "recoverable_inr": round(rec * k),
                     "hours": round(float(g[g.unit == "min"].loss_value.sum()) / 60 * k, 1),
                     "pcs": round(float(g[g.unit == "pcs"].loss_value.sum()) * k),
                     "shifts": int(g.drop_duplicates(["machine_no", "prod_date", "shift_code"]).shape[0]),
                     "machines": int(per_m.shape[0]),
                     "top": [{"machine_no": m, "short": store.mname(m), "value_inr": round(float(r.v) * k)} for m, r in top.iterrows()],
                     "twin": twins[0] if twins else None, "twins": twins[:4]})
    rows.sort(key=lambda r: (-r["recoverable_inr"], -r["value_inr"]))
    fixes = [r for r in rows if r["recoverable_inr"] > 0][:10]
    rec_total = sum(r["recoverable_inr"] for r in rows)

    # ---- 3 · matrix: machine × top causes (by value)
    top_causes = sorted(rows, key=lambda r: -r["value_inr"])[:8]
    cols = [{"code": r["code"], "desc": r["desc"]} for r in top_causes]
    mat = []
    for m in b["ms"]:
        g = un[un.machine_no == m]
        cells = [round(float(g[(g.code == c["code"]) & (g.desc == c["desc"])].v.sum()) * k) for c in cols]
        mat.append({"machine_no": m, "short": store.mname(m), "type": mtype[m], "cells": cells,
                    "total": round(float(g.v.sum()) * k)})
    mat.sort(key=lambda x: -x["total"])

    # ---- 4 · chains: A this shift -> B next shift on the same machine
    order = {"S1": 0, "S2": 1, "S3": 2}
    ev = un[un.code != "—"].copy()
    ev["slot"] = ev.prod_date.map(lambda d: d.toordinal()) * 3 + ev.shift_code.map(order).fillna(0).astype(int)
    shifts = b["p"].assign(slot=b["p"].prod_date.map(lambda d: d.toordinal()) * 3 + b["p"].shift_code.map(order).fillna(0).astype(int))
    all_slots = set(zip(shifts.machine_no, shifts.slot))
    n_slots = max(1, len(all_slots))
    has = ev.groupby("code").apply(lambda g: set(zip(g.machine_no, g.slot)), include_groups=False).to_dict()
    names = ev.drop_duplicates("code").set_index("code").desc.to_dict()
    vals = ev.groupby("code").v.sum()
    cand = [c for c in vals.sort_values(ascending=False).index[:14]]
    chains = []
    for a in cand:
        A = has[a]
        nxt = {(m, s + 1) for m, s in A if (m, s + 1) in all_slots}
        if len(nxt) < 6:
            continue
        for c in cand:
            if c == a:
                continue
            Bset = has[c]
            pb = len(Bset) / n_slots
            hit = len(nxt & Bset)
            if hit < 4 or pb <= 0:
                continue
            lift = (hit / len(nxt)) / pb
            if lift >= 1.8:
                extra = (hit - pb * len(nxt)) * float(vals[c]) / max(1, len(Bset))
                chains.append({"from": a, "from_desc": names.get(a, a), "to": c, "to_desc": names.get(c, c),
                               "lift": round(lift, 1), "hits": hit, "after": len(nxt),
                               "chance": round(hit / len(nxt), 2), "normal": round(pb, 2),
                               "extra_inr": round(max(0.0, extra) * k),
                               "from_inr": round(float(vals[a]) * k)})
    chains.sort(key=lambda c: -c["extra_inr"])
    chains = chains[:6]

    # ---- 5 · planned stops, duplicate spellings merged
    pl = le[le.category == "Planned"].copy()
    pl["key"] = pl.desc.str.lower().str.replace(r"[^a-z]", "", regex=True)
    planned = []
    for key, g in pl.groupby("key"):
        spell = g.loss_desc.dropna().value_counts()
        nice = next((x for x in spell.index if not str(x).isupper()), spell.index[0] if len(spell) else key)
        planned.append({"desc": re.sub(r"\s+", " ", str(nice)).strip().replace("trails", "trials"), "codes": sorted(set(g.code)),
                        "spellings": int(g.loss_desc.nunique()), "hours": round(float(g.loss_value.sum()) / 60 * k, 1),
                        "value_inr": round(float(g.v.sum()) * k)})
    planned.sort(key=lambda x: -x["hours"])
    merged = sum(1 for x in planned if x["spellings"] > 1)

    # ---- 6 · every code
    codes = sorted(({"code": r["code"], "desc": r["desc"], "category": r["category"], "hours": r["hours"], "pcs": r["pcs"],
                     "value_inr": r["value_inr"], "recoverable_inr": r["recoverable_inr"], "machines": r["machines"],
                     "shifts": r["shifts"]} for r in rows), key=lambda x: -x["value_inr"])
    uncoded = un[un.code == "—"]
    cat_split = [{"category": c, "value_inr": round(float(g.v.sum()) * k),
                  "hours": round(float(g[g.unit == "min"].loss_value.sum()) / 60 * k),
                  "pcs": round(float(g[g.unit == "pcs"].loss_value.sum()) * k)}
                 for c, g in un.groupby("category")]
    cat_split.sort(key=lambda x: -x["value_inr"])

    lead = fixes[0] if fixes else None
    head = (f"₹{rec_total/1e7:.2f} Cr a month is within reach — just by bringing each machine to the typical level of its own type."
            + (f" Biggest prize: {lead['desc'][:1].lower() + lead['desc'][1:]}." if lead else ""))
    return {"days": days, "window": [store.window[0].isoformat(), store.window[1].isoformat()],
            "headline": head, "bridge": bridge, "total_inr": round(total_inr), "recoverable_inr": round(rec_total),
            "categories": cat_split, "fixes": fixes, "matrix": {"cols": cols, "rows": mat}, "chains": chains,
            "planned": {"rows": planned, "merged": merged, "hours": round(sum(x["hours"] for x in planned)),
                        "value_inr": round(sum(x["value_inr"] for x in planned))},
            "codes": codes, "uncoded": {"entries": int(len(uncoded)), "value_inr": round(float(uncoded.v.sum()) * k),
                                        "share": round(len(uncoded) / max(1, len(un)), 3)},
            "unusual_days": _unusual_days(),
            "method": {"recoverable": "For each cause and machine type: ₹ per 1,000 planned minutes on every machine. Machines above "
                                      "the type's median are brought down to the median; the sum is the recoverable value. "
                                      "Types with fewer than 3 machines are left out (no fair comparison).",
                       "month": f"Window value × 30 ÷ {days} production days.",
                       "chains": "Lift = chance of cause B in the next shift on the same machine after cause A, divided by B's "
                                 "normal chance per shift. Shown when lift ≥ 1.8 and seen at least 4 times."}}


def _unusual_days() -> list[dict]:
    from .common import oee_of
    p = store.t("production_log")
    d = {day: oee_of(g)["oee"] for day, g in p.groupby("prod_date")}
    s = pd.Series({k_: v for k_, v in d.items() if v is not None}).sort_index()
    if len(s) < 5:
        return []
    z = (s - s.mean()) / (s.std() or 1)
    out = [{"date": day.isoformat(), "oee": round(float(v), 4), "z": round(float(z[day]), 1),
            "kind": "low" if z[day] < 0 else "high"} for day, v in s.items() if abs(z[day]) >= 1.0]
    return sorted(out, key=lambda x: x["z"])[:6]


def fix_idea(code: str, machine: str | None = None) -> dict:
    """'What would fix this?' — facts from the fix list, the twin, the chains and the Fix Library; GPT words them."""
    s = story()
    row = next((r for r in s["fixes"] + s["codes"] if r["code"] == code), None)
    if not row:
        return {"text": "That cause isn't in the loss sheet.", "mode": "engine"}
    full = next((r for r in s["fixes"] if r["code"] == code), None) or {}
    twin = full.get("twin")
    if machine:
        twin = next((t for t in full.get("twins", []) if t["machine_no"] == machine), twin)
    chain = next((c for c in s["chains"] if c["from"] == code), None)
    lib = []
    _, what, _ = _kind(code, row["desc"])
    try:
        if _kind(code, row["desc"])[0] not in ("tool", "breakdown"):
            raise ValueError("Fix Library only covers breakdowns")
        from .diagnose import copilot
        cp = copilot(row["desc"], machine)
        lib = [m for m in cp.get("matches", []) if m.get("fix") and m.get("score", 0) >= 0.3][:2]
    except Exception:  # noqa: BLE001
        pass
    parts = [f"{row['desc']}: ₹{row['value_inr']/1e5:.1f} L a month, ₹{row.get('recoverable_inr', 0)/1e5:.1f} L of it recoverable."]
    if twin:
        u = "minutes" if twin.get("unit") == "min" else "pieces"
        parts.append(f"{twin['peer_short']} needs {twin['peer_rate']:.0f} {u} of it per 1,000 planned minutes; {twin['short']} needs "
                     f"{twin['rate']:.0f} (typical {twin['median']:.0f}). Getting {twin['short']} to typical is worth "
                     f"₹{twin['gain_inr']/1e5:.1f} L a month — learn from {twin['peer_short']}.")
    parts.append(f"Suggested approach: {what}.")
    if chain:
        parts.append(f"It also sets up {chain['to_desc'].lower()} in the next shift ({chain['chance']*100:.0f}% vs a normal "
                     f"{chain['normal']*100:.0f}%), so fixing it saves about ₹{chain['extra_inr']/1e5:.1f} L more.")
    if lib:
        parts.append("Past fixes for similar problems: " + "; ".join(f"{m['fix']} ({m['short']}, {m['date']})" for m in lib) + ".")
    fallback = " ".join(parts)
    text, mode = polish("You are a lean manufacturing coach. In 3 short sentences tell a plant team what would fix this loss and "
                        "who to learn from. Positive, practical tone. Never use the words 'lost' or 'loss'.", fallback, fallback)
    return {"text": text, "mode": mode, "twin": twin, "chain": chain, "library": lib}
