"""Scrap & Quality — told as a business story.

  1 Consistency   quality is already high; the prize is making every setup as good as the best ones
  2 Where         press + part groups (≥ 3 setups): best, typical, worst, and what matching the best third is worth
  3 Drivers       which setup settings matter: scrap vs how far each setting was from that group's best recipe
  4 Recipe        one tool per press + part: the best recipe, and the last setup flagged only where it left the best range
  5 Pre-flight    ML: before a setup starts, predict its setting scrap from the planned settings (pooled regression,
                  cross-validated), and say which setting to bring back
  6 Act           first-off gate and recipe-revision agents; CO₂ as a supporting number
Scrap pieces are valued at the machine's average part price; per month = window × 30 ÷ days."""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from ..llm import polish
from ..store import store
from .common import memo

NUM = ["stroke_rate_spm", "guide_gap_mm", "v_ring_force_kN", "feed_pitch_mm", "counter_pressure_kN"]
CAT = ["strip_lubrication", "first_off_check"]
LABEL = {"stroke_rate_spm": "Stroke rate", "guide_gap_mm": "Guide gap", "v_ring_force_kN": "V-ring force",
         "feed_pitch_mm": "Feed pitch", "counter_pressure_kN": "Counter pressure", "strip_lubrication": "Strip lubrication",
         "first_off_check": "First-off check"}
UNIT = {"stroke_rate_spm": "spm", "guide_gap_mm": "mm", "v_ring_force_kN": "kN", "feed_pitch_mm": "mm", "counter_pressure_kN": "kN"}
NAMES_FOR = {"quality", "supervisor", "admin"}      # setter names are coaching material, not a league table for everyone
TOL = 0.05                                          # a setting more than 5 % away from the best recipe counts as "off"


def _P(x):
    return x if isinstance(x, dict) else json.loads(x or "{}")


@memo
def _setups() -> pd.DataFrame:
    s = store.t("setup_records").copy()
    s["p"] = s.params.map(_P)
    for k in NUM + CAT:
        s[k] = s.p.map(lambda d, k=k: d.get(k))
    s["grp"] = s.machine_no + "|" + s.part_no
    n = s.groupby("grp").grp.transform("size")
    s = s[n >= 3].copy()
    rec = {}
    for g, x in s.groupby("grp"):
        best = x.nsmallest(3, "setting_scrap_pcs")
        r = {k: float(best[k].median()) for k in NUM}
        r.update({k: best[k].mode().iloc[0] for k in CAT})
        r["_lo"] = {k: float(best[k].min()) for k in NUM}
        r["_hi"] = {k: float(best[k].max()) for k in NUM}
        r["_best3"] = float(best.setting_scrap_pcs.mean())
        r["_median"] = float(x.setting_scrap_pcs.median())
        rec[g] = r
    for k in NUM:
        s[f"d_{k}"] = [abs(v - rec[g][k]) / abs(rec[g][k]) if rec[g][k] else 0.0 for v, g in zip(s[k], s.grp)]
    for k in CAT:
        s[f"d_{k}"] = [float(v != rec[g][k]) for v, g in zip(s[k], s.grp)]
    s["rel"] = [v / max(1.0, rec[g]["_median"]) for v, g in zip(s.setting_scrap_pcs, s.grp)]
    s.attrs["rec"] = rec
    return s


@memo
def _model() -> dict:
    """Pooled regression: log(scrap ÷ group median) on how far each setting was from that group's best recipe."""
    s = _setups()
    feats = [f"d_{k}" for k in NUM + CAT]
    X = s[feats].to_numpy(float)
    y = np.log(np.clip(s.rel.to_numpy(float), 0.05, None))
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd

    def fit(Z_, y_, lam=2.0):
        A = np.c_[np.ones(len(Z_)), Z_]
        reg = lam * np.eye(A.shape[1])
        reg[0, 0] = 0
        return np.linalg.solve(A.T @ A + reg, A.T @ y_)

    rng = np.random.default_rng(7)
    idx = rng.permutation(len(s))
    folds = np.array_split(idx, 5)
    err, base = [], []
    med = s.grp.map(lambda g: s.attrs["rec"][g]["_median"]).to_numpy(float)
    for f in folds:
        tr = np.setdiff1d(idx, f)
        w = fit(Z[tr], y[tr])
        pred = med[f] * np.exp(np.c_[np.ones(len(f)), Z[f]] @ w)
        err += list(np.abs(pred - s.setting_scrap_pcs.to_numpy(float)[f]))
        base += list(np.abs(med[f] - s.setting_scrap_pcs.to_numpy(float)[f]))
    w = fit(Z, y)
    # a few 300+ piece setups dominate a plain average, so the honest yardstick is the typical (median) miss
    return {"w": w, "mu": mu, "sd": sd, "feats": feats, "mae": float(np.median(err)), "mae_base": float(np.median(base)), "n": int(len(s))}


@memo
def story(role: str = "plant_head") -> dict:
    s = _setups()
    rec = s.attrs["rec"]
    p = store.t("production_log")
    le = store.t("loss_events")
    days = max(1, int(p.prod_date.nunique()))
    k = 30.0 / days
    sdays = max(1, (s.prod_date.max() - s.prod_date.min()).days + 1)
    ks = 30.0 / sdays
    q = le[le.category == "Quality"]
    price = q.machine_no.map(store.avg_price).fillna(20)
    scrap_pcs = float(q.loss_value.sum())
    actual = float(p.actual_qty.sum()) or 1
    setting = float(q[q.norm_code == "Q03"].loss_value.sum())
    pm = store.t("part_materials").groupby("part_no").gross_kg_per_pc.sum()
    avg_kg = float(pm.mean()) if len(pm) else 0.05
    from .diagnose import scrap_co2
    co2 = scrap_co2(scrap_pcs * avg_kg * k)

    # ---- 2 · groups
    groups = []
    for g, x in s.groupby("grp"):
        r = rec[g]
        m, part = g.split("|")
        over = (x.setting_scrap_pcs - r["_best3"]).clip(lower=0)
        pr = store.avg_price.get(m, 10.0)
        groups.append({"key": g, "machine_no": m, "short": store.mname(m), "part_no": part, "setups": int(len(x)),
                       "best": int(x.setting_scrap_pcs.min()), "best3": round(r["_best3"]), "median": round(r["_median"]),
                       "worst": int(x.setting_scrap_pcs.max()), "pcs_month": round(float(over.sum()) * ks),
                       "value_inr": round(float(over.sum()) * ks * pr),
                       "dots": [int(v) for v in x.sort_values("prod_date").setting_scrap_pcs]})
    groups.sort(key=lambda x: -x["pcs_month"])
    win_pcs = sum(g_["pcs_month"] for g_ in groups)
    win_inr = sum(g_["value_inr"] for g_ in groups)

    # ---- 3 · drivers
    drivers = []
    for kk in NUM:
        dcol = s[f"d_{kk}"]
        off = dcol > TOL
        corr = float(np.corrcoef(dcol, s.rel)[0, 1]) if dcol.std() > 0 else 0.0
        a, b = float(s[off].rel.mean()) if off.any() else None, float(s[~off].rel.mean()) if (~off).any() else None
        drivers.append({"param": kk, "label": LABEL[kk], "corr": round(corr, 2), "off_share": round(float(off.mean()), 2),
                        "scrap_off": round(a, 2) if a is not None else None, "scrap_on": round(b, 2) if b is not None else None,
                        "times": round(a / b, 1) if a and b else None})
    drivers.sort(key=lambda x: -x["corr"])
    cats = []
    for kk in CAT:
        rows = []
        for v, x in s.groupby(kk):
            rows.append({"value": str(v), "setups": int(len(x)), "rel": round(float(x.rel.mean()), 2)})
        rows.sort(key=lambda r: r["rel"])
        cats.append({"param": kk, "label": LABEL[kk], "rows": rows})

    # ---- setters (coaching; names only for the roles that coach)
    setters = []
    if role in NAMES_FOR:
        for o, x in s.groupby("operator"):
            if len(x) >= 5:
                setters.append({"name": o, "setups": int(len(x)), "rel": round(float(x.rel.median()), 2)})
        setters.sort(key=lambda r: r["rel"])

    model = _model()
    lead = groups[0] if groups else None
    good_rate = 1 - scrap_pcs / actual
    head = (f"Quality is already strong: {good_rate*100:.1f}% of pieces are good. The prize is consistency — the same press "
            f"and part can need anywhere from {lead['best']} to {lead['worst']} pieces to set up. "
            if lead else f"Quality is already strong: {good_rate*100:.1f}% of pieces are good. ") + \
           "The settings that make the difference are known — they are below."
    return {"headline": head,
            "kpis": {"good_rate": round(good_rate, 4), "scrap_pcs": round(scrap_pcs * k), "scrap_inr": round(float((q.loss_value * price).sum()) * k),
                     "setting_share": round(setting / max(1, scrap_pcs), 3), "setups": int(len(store.t('setup_records'))),
                     "grouped": int(len(s)), "groups": len(groups), "win_pcs": round(win_pcs), "win_inr": round(win_inr),
                     "co2_kg": co2["co2_kg"], "steel_kg": co2["steel_kg"], "ppm": round(scrap_pcs / actual * 1e6)},
            "groups": groups, "drivers": drivers, "categories": cats, "setters": setters, "names_visible": role in NAMES_FOR,
            "model": {"mae": round(model["mae"], 1), "mae_base": round(model["mae_base"], 1), "n": model["n"],
                      "better": round(1 - model["mae"] / model["mae_base"], 2) if model["mae_base"] else None},
            "co2": co2,
            "method": {"win": "For every press + part with 3 or more setups: pieces above the average of its 3 best setups. "
                              f"A month = {sdays} days of setups × 30 ÷ {sdays}.",
                       "drivers": "Each setting's distance from that group's best recipe (median of its 3 best setups), against "
                                  "setting scrap relative to the group's normal. 'Off' = more than 5 % away.",
                       "preflight": "Ridge regression on all grouped setups (pooled), checked with 5-fold cross-validation. Accuracy = the typical "
                                    "(median) miss in pieces, against simply guessing that press + part's normal."}}


def recipe(machine: str, part: str, role: str = "plant_head") -> dict:
    s = _setups()
    g = f"{machine}|{part}"
    x = s[s.grp == g].sort_values("prod_date")
    if not len(x):
        return {"ok": False, "message": "Not enough past setups for this press and part (need 3)."}
    r = s.attrs["rec"][g]
    last = x.iloc[-1]
    names = role in NAMES_FOR
    params = []
    for kk in NUM:
        lv = float(last[kk])
        lo, hi = r["_lo"][kk], r["_hi"][kk]
        pad = abs(r[kk]) * 0.01
        params.append({"param": kk, "label": LABEL[kk], "unit": UNIT[kk], "best": round(r[kk], 2), "lo": round(lo, 2), "hi": round(hi, 2),
                       "last": round(lv, 2), "off": not (lo - pad <= lv <= hi + pad)})
    for kk in CAT:
        params.append({"param": kk, "label": LABEL[kk], "unit": "", "best": r[kk], "lo": None, "hi": None, "last": last[kk],
                       "off": str(last[kk]) != str(r[kk])})
    best_ids = set(x.nsmallest(3, "setting_scrap_pcs").id)
    return {"ok": True, "machine_no": machine, "short": store.mname(machine), "part_no": part, "best3": round(r["_best3"]),
            "median": round(r["_median"]), "last_scrap": int(last.setting_scrap_pcs), "last_date": last.prod_date.isoformat(),
            "params": params, "off": [p_["label"] for p_ in params if p_["off"]],
            "setups": [{"date": t.prod_date.isoformat(), "shift": t.shift_code, "scrap": int(t.setting_scrap_pcs), "best": t.id in best_ids,
                        "setter": t.operator if names else None} for t in x.itertuples()],
            "names_visible": names}


def preflight(machine: str, part: str, params: dict) -> dict:
    """Predict setting scrap for planned settings, before the setup starts."""
    s = _setups()
    g = f"{machine}|{part}"
    if g not in s.attrs["rec"]:
        return {"ok": False, "message": "This press and part has fewer than 3 past setups."}
    r = s.attrs["rec"][g]
    m = _model()
    dev = []
    for kk in NUM:
        v = float(params.get(kk, r[kk]))
        dev.append(abs(v - r[kk]) / abs(r[kk]) if r[kk] else 0.0)
    for kk in CAT:
        dev.append(float(str(params.get(kk, r[kk])) != str(r[kk])))
    z = (np.array(dev) - m["mu"]) / m["sd"]
    contrib = m["w"][1:] * z
    zero = (np.zeros(len(dev)) - m["mu"]) / m["sd"]
    base = float(m["w"][0] + m["w"][1:] @ zero)
    pred = r["_median"] * math.exp(float(m["w"][0] + contrib.sum()))
    best = r["_median"] * math.exp(base)
    fixes = []
    for i, kk in enumerate(NUM + CAT):
        if dev[i] > (TOL if kk in NUM else 0) and m["w"][1 + i] > 0:
            gain = r["_median"] * (math.exp(float(m["w"][0] + contrib.sum())) - math.exp(float(m["w"][0] + contrib.sum() - m["w"][1 + i] * (z[i] - zero[i]))))
            fixes.append({"param": kk, "label": LABEL[kk], "now": params.get(kk), "to": round(r[kk], 2) if kk in NUM else r[kk],
                          "saves_pcs": round(max(0.0, gain))})
    fixes.sort(key=lambda f: -f["saves_pcs"])
    verdict = "go" if pred <= r["_median"] * 1.1 else "check" if pred <= r["_median"] * 1.8 else "stop"
    facts = (f"Planned setup on {store.mname(machine)}, part {part}: predicted setting scrap {pred:.0f} pcs; this press and part "
             f"normally needs {r['_median']:.0f}, its best setups {r['_best3']:.0f}. "
             + ("Bring back: " + "; ".join(f"{f['label']} to {f['to']} (≈{f['saves_pcs']} pcs less)" for f in fixes[:3]) + "."
                if fixes else "All settings are inside the best recipe."))
    text, mode = polish("You are a fine-blanking setup coach. In 2 short sentences tell the setter what to expect and what to "
                        "change before starting. Friendly, practical.", facts, facts)
    return {"ok": True, "predicted": round(pred), "normal": round(r["_median"]), "best": round(min(best, r["_best3"])),
            "mae": round(m["mae"], 1), "verdict": verdict, "fixes": fixes, "text": text, "mode": mode}
