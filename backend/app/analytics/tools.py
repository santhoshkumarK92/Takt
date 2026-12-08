"""Tool Life Ledger — predicts punch breakage without vibration sensors.

Model
-----
* Strokes per shift come from the production log (actual pieces ≈ strokes).
* Failure events are the REAL loss records 'A05.0 T01 Punch broken / Chip-off' (and T02 die break),
  de-duplicated to one event per machine-shift.
* Life between failures is fitted with a Weibull distribution (shape β from settings, scale η from the
  observed mean strokes between failures). With wear-out (β>1) the risk rises with strokes since the
  last failure. P(break in next Δ strokes | survived s) = 1 - exp(-((s+Δ)/η)^β + (s/η)^β).
"""
from __future__ import annotations

import math

import numpy as np

import pandas as pd

from ..store import records, store
from .common import machine_meta, memo

FAIL_CODES = {"A05.0"}
DIE_CODES = {"A05.1"}
SHIFT_ORDER = {"S1": 0, "S2": 1, "S3": 2}


def _cond_prob(s: float, delta: float, eta: float, beta: float) -> float:
    if eta <= 0:
        return 0.0
    return 1 - math.exp(-(((s + delta) / eta) ** beta) + ((s / eta) ** beta))


@memo
def tool_life() -> dict:
    p = store.t("production_log")
    le = store.t("loss_events")
    beta = float(store.setting("weibull_beta", 2.2))
    alert = float(store.setting("tool_risk_alert", 0.35))
    fails = le[le.norm_code.isin(FAIL_CODES) | (le.norm_code.isin(DIE_CODES) & le.loss_desc.fillna("").str.contains("Die break"))]
    fails = fails.drop_duplicates(["machine_no", "prod_date", "shift_code"])
    tools = store.t("tools")
    out = []
    presses = store.t("machines")
    presses = presses[presses.oee_mode.eq("full") & presses.machine_type.isin(["Fine Blanking Press", "Blanking Press"])]
    for m in presses.machine_no:
        g = p[p.machine_no == m].copy()
        if not len(g):
            continue
        g["k"] = g.prod_date.map(lambda d: d.toordinal()) * 3 + g.shift_code.map(SHIFT_ORDER)
        g = g.sort_values("k")
        f = fails[fails.machine_no == m].copy()
        f["k"] = f.prod_date.map(lambda d: d.toordinal()) * 3 + f.shift_code.map(SHIFT_ORDER)
        raw = sorted(f.k.tolist())
        fk = []                      # merge entries in consecutive shifts into one breakage episode
        for x in raw:
            if fk and x - fk[-1] <= 1:
                fk[-1] = x
            else:
                fk.append(x)
        total = float(g.actual_qty.sum())
        n = len(fk)
        # strokes between consecutive failures
        gaps = []
        for i in range(1, n):
            gaps.append(float(g[(g.k > fk[i - 1]) & (g.k <= fk[i])].actual_qty.sum()))
        # one failure pattern per press, used everywhere (Tool Life, Morning Brief, Agent Council): fitted when the press has
        # enough breaks, the plant default (Settings · weibull_beta) when it doesn't
        b_m, beta_src = beta, "default"
        if len([x for x in gaps if x > 0]) >= 4:
            try:
                from .foresee import _weibull_mle
                b_fit, _ = _weibull_mle(np.array([x for x in gaps if x > 0]))
                if 0.3 <= b_fit <= 6:
                    b_m, beta_src = float(b_fit), "fitted"
            except Exception:  # noqa: BLE001
                pass
        prior = float(tools[tools.machine_no == m].nominal_life_strokes.mean() or 150000) if len(tools) else 150000.0
        learned = n >= 3
        mean_life = (sum(gaps) / len(gaps)) if len(gaps) >= 2 else (total / n if n else prior)
        # shrink towards prior when few events (Bayesian-style blend)
        w = min(1.0, n / 8)
        mean_life = w * mean_life + (1 - w) * prior
        eta = mean_life / math.gamma(1 + 1 / b_m)
        # strokes since the last break; with no break in the window, assume the punch was fresh at a regrind
        since = float(g[g.k > fk[-1]].actual_qty.sum()) if n else float(total % prior)
        run_h = float(g.run_min.sum()) / 60 or 1
        rate_h = total / run_h * (float(g.run_min.sum()) / float(g.shift_min.sum()) if g.shift_min.sum() else 0.7)
        p24 = min(0.97, _cond_prob(since, rate_h * 24, eta, b_m))
        pshift = min(0.95, _cond_prob(since, rate_h * 8, eta, b_m))
        remaining = max(0.0, mean_life - since)
        eta_h = remaining / rate_h if rate_h else None
        status = "critical" if pshift >= alert * 1.6 else "warning" if pshift >= alert else "ok"
        fail_min = float(le[(le.machine_no == m) & le.norm_code.isin(FAIL_CODES)].loss_value.sum())
        # lowest-load shift by planned production of the last 3 days (S3 has the shortest shift)
        last3 = g[g.prod_date >= g.prod_date.max() - pd.Timedelta(days=3)] if len(g) else g
        load = last3.groupby("shift_code").actual_qty.mean().to_dict()
        suggested = min(load, key=load.get) if load else "S3"
        meta = machine_meta(m)
        out.append({
            **meta, "strokes_window": int(total), "failures": n, "failure_entries": len(raw), "learned": learned,
            "mean_life_strokes": int(mean_life), "eta": int(eta), "beta": round(b_m, 2), "beta_source": beta_src,
            "gaps": [round(x) for x in gaps],
            "strokes_since_last": int(since), "remaining_strokes": int(remaining),
            "life_used_pct": round(min(1.5, since / mean_life), 4) if mean_life else None,
            "rate_per_hour": round(rate_h), "eta_hours": round(eta_h, 1) if eta_h is not None else None,
            "prob_24h": round(p24, 4), "prob_next_shift": round(pshift, 4), "status": status,
            "suggested_shift": suggested, "failure_minutes": fail_min,
            "mean_break_min": round(fail_min / n, 1) if n else 60.0,
            "curve": [{"strokes": int(x), "reliability": round(math.exp(-((x / eta) ** b_m)), 4)}
                      for x in [eta * i / 20 for i in range(0, 41)]],
        })
    out.sort(key=lambda x: -x["prob_24h"])
    # tool sets (sample regrind intervals): replay strokes; a regrind resets the counter when the interval is reached
    trows = []
    for t in tools.itertuples():
        gp = p[(p.machine_no == t.machine_no) & (p.part_no == t.part_no)].sort_values(["prod_date", "shift_code"])
        used = float(t.strokes_at_window_start or 0)
        nominal = float(t.nominal_life_strokes or 1)
        last = t.last_regrind_date
        regrinds = 0
        for rr in gp.itertuples():
            used += float(rr.actual_qty)
            if used >= nominal:
                used -= nominal
                regrinds += 1
                last = rr.prod_date
        rate = float(gp.actual_qty.sum()) / max(1, gp.prod_date.nunique()) if len(gp) else 0
        pct = used / nominal
        trows.append({"tool_id": t.tool_id, "machine_no": t.machine_no, "short": store.mname(t.machine_no),
                      "part_no": t.part_no, "tool_type": t.tool_type, "nominal": int(nominal),
                      "used": int(used), "pct": round(pct, 4), "regrinds_in_window": regrinds,
                      "days_to_regrind": round((nominal - used) / rate, 1) if rate else None,
                      "status": "plan regrind" if pct >= 0.85 else "watch" if pct >= 0.65 else "ok",
                      "last_regrind": last.isoformat() if last else None})
    trows.sort(key=lambda x: -x["pct"])
    ev = fails.groupby(["prod_date"]).size().reset_index(name="events")
    ev["prod_date"] = ev.prod_date.map(lambda d: d.isoformat())
    return {"machines": out, "tools": trows, "events": records(ev),
            "model": {"type": "Weibull wear-out", "beta": beta, "alert_threshold": alert,
                      "failure_codes": ["A05.0 T01 Punch broken / Chip-off", "A05.1 T02 Die break"]}}
