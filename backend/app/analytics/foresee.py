"""Chapter 3 · Foresee — reliability diagnosis + optimal regrind interval, the forecast model tournament,
Customer Truth Index, the capacity optimiser (linear programme) and Monte Carlo coil risk."""
from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import math
import re

import numpy as np

from ..llm import chat_json, polish
from ..store import store
from .common import memo
from .tools import SHIFT_ORDER, tool_life

REGRIND_MIN = 90


def _inr(v: float) -> str:
    """Same money format as the app: ₹ 6.5 K · ₹ 4.2 L · ₹ 1.9 Cr."""
    a = abs(v)
    return f"₹{v/1e7:.2f} Cr" if a >= 1e7 else f"₹{v/1e5:.1f} L" if a >= 1e5 else f"₹{v/1e3:.1f} K" if a >= 1e3 else f"₹{v:,.0f}"


def _rng(key: str) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.md5(key.encode()).hexdigest()[:8], 16))


# ============================================================================ tool reliability
def _weibull_mle(x: np.ndarray) -> tuple[float, float]:
    """Weibull MLE with location fixed at 0. Solves the shape equation directly (fast), falling back to SciPy's fit."""
    x = np.asarray(x, dtype=float)
    try:
        from scipy.optimize import brentq
        lx = np.log(x)
        top = lx.max()
        ml = lx.mean()

        def f(b: float) -> float:
            w = np.exp(b * (lx - top))
            return float((w * lx).sum() / w.sum() - 1.0 / b - ml)

        b = brentq(f, 0.05, 60.0, xtol=1e-9)
        scale = float(x.max() * np.mean(np.exp(b * (lx - top))) ** (1.0 / b))
        return float(b), scale
    except Exception:  # noqa: BLE001
        from scipy.stats import weibull_min
        c, _, scale = weibull_min.fit(x, floc=0)
        return float(c), float(scale)


@memo
def reliability() -> dict:
    """Per press: Weibull fit on strokes between real T01 break shifts -> bathtub phase + optimal regrind interval."""
    tl = tool_life()
    p = store.t("production_log")
    le = store.t("loss_events")
    fails = le[le.norm_code == "A05.0"].drop_duplicates(["machine_no", "prod_date", "shift_code"])
    out = []
    for t in tl["machines"]:
        m = t["machine_no"]
        g = p[p.machine_no == m].copy()
        if not len(g):
            continue
        g["k"] = g.prod_date.map(lambda d: d.toordinal()) * 3 + g.shift_code.map(SHIFT_ORDER)
        g = g.sort_values("k")
        # the same break episodes and strokes-between-breaks as the tool-life model, so both show one β per press
        gaps = np.array([x for x in (t.get("gaps") or []) if x > 0], dtype=float)
        fk = list(range(int(t.get("failures") or 0)))
        vpm = store.value_per_min.get(m, 30.0)
        price = store.avg_price.get(m, 20.0)
        q03 = le[(le.machine_no == m) & (le.norm_code == "Q03")].loss_value
        cf = float(t.get("mean_break_min") or 60) * vpm + float(q03.mean() if len(q03) else 10) * price * 2   # unplanned break
        cp = REGRIND_MIN * vpm * 0.35 + 2500                                                           # planned regrind
        row = {"machine_no": m, "short": t["short"], "break_shifts": len(fk), "shifts": int(g.k.nunique()),
               "n_gaps": int(len(gaps)), "cost_break_inr": round(cf), "cost_regrind_inr": round(cp),
               "rate_per_hour": t.get("rate_per_hour"), "prob_next_shift": t.get("prob_next_shift"), "status": t.get("status")}
        if len(gaps) < 4:
            row.update({"phase": "insufficient", "beta": None,
                        "headline": f"Only {len(fk)} break shifts so far — not enough to fit a reliability model yet."})
            out.append(row)
            continue
        beta, eta = _weibull_mle(gaps)
        rng = _rng(m)
        boots = []
        for _ in range(160):
            s = rng.choice(gaps, size=len(gaps), replace=True)
            if len(set(s)) < 3:
                continue
            try:
                boots.append(_weibull_mle(s))
            except Exception:  # noqa: BLE001
                pass
        bb = np.array([b[0] for b in boots]) if boots else np.array([beta])
        lo, hi = float(np.percentile(bb, 10)), float(np.percentile(bb, 90))
        mean_life = eta * math.gamma(1 + 1 / beta)
        phase = "early-life" if hi < 1.0 else "wear-out" if lo > 1.15 else "random" if beta <= 1.15 else "wear-out (uncertain)"

        def rate(Tv, b, e):
            xs = np.linspace(0, Tv, 200)
            R = np.exp(-(xs / e) ** b)
            integ = float(np.trapezoid(R, xs))
            RT = math.exp(-(Tv / e) ** b)
            return (cp * RT + cf * (1 - RT)) / integ * 1000

        T = np.linspace(mean_life * 0.1, mean_life * 2.2, 60)
        curve = [{"strokes": int(x), "cost": round(rate(x, beta, eta), 1)} for x in T]
        rtf = cf / mean_life * 1000                       # run-to-failure cost per 1000 strokes
        best = min(curve, key=lambda c: c["cost"])
        has_opt = beta > 1.15 and best["cost"] < rtf * 0.97 and best["strokes"] < T[-1] * 0.95
        tstar = []
        for b_, e_ in boots[:80]:
            if b_ > 1.05:
                Ts = np.linspace(e_ * 0.1, e_ * 2.2, 40)
                cs = [rate(x, b_, e_) for x in Ts]
                tstar.append(float(Ts[int(np.argmin(cs))]))
        strokes_month = float(t.get("rate_per_hour") or 0) * 24 * 26
        save_month = (rtf - best["cost"]) / 1000 * strokes_month if has_opt else 0.0
        if phase == "early-life":
            head = (f"Breaks come EARLY, not from wear (β = {beta:.2f}). Regrinding more often won't help — "
                    f"check punch-die alignment, guide clearance, strip material and the setup itself.")
        elif not has_opt and phase.startswith("wear-out"):
            head = (f"Wear-out pattern (β = {beta:.2f}), but here a planned regrind (₹{cp:,.0f}) costs nearly as much as a break "
                    f"(₹{cf:,.0f}), so the best policy is to regrind at the next planned changeover after ~{mean_life/1000:,.0f}k strokes.")
        elif not has_opt:
            head = (f"Breaks look random (β = {beta:.2f}): the punch doesn't wear out predictably, so a fixed regrind interval "
                    f"saves little. Attack the cause of the breaks instead — alignment, setup, material.")
        else:
            head = (f"Classic wear-out (β = {beta:.2f}). Regrind every ~{best['strokes']/1000:,.0f}k strokes instead of running to "
                    f"failure: ≈ ₹{save_month/1e5:.1f} L a month cheaper.")
        row.update({"phase": phase, "beta": round(beta, 2), "beta_lo": round(lo, 2), "beta_hi": round(hi, 2), "eta": round(eta),
                    "mean_life": round(mean_life), "headline": head, "curve": curve, "run_to_failure": round(rtf, 1),
                    "optimum": {"strokes": best["strokes"], "cost": best["cost"]} if has_opt else None,
                    "optimum_band": [round(float(np.percentile(tstar, 10))), round(float(np.percentile(tstar, 90)))]
                    if has_opt and len(tstar) > 5 else None,
                    "saving_month_inr": round(save_month)})
        out.append(row)
    out.sort(key=lambda x: -(x["break_shifts"]))
    return {"machines": out,
            "method": "Weibull MLE on strokes between T01 break shifts; 160-sample bootstrap for the β band. "
                      "Age-replacement policy (Barlow & Proschan): cost per 1,000 strokes = [Cp·R(T) + Cf·(1−R(T))] / ∫R(t)dt. "
                      "Cf = average break minutes × ₹/min + setting scrap; Cp = 90-min regrind in the lowest-load shift."}


# ============================================================================ demand: model tournament
def _seasonal_reg(y, months, h):
    from .planning import _fit
    f = _fit(np.asarray(y, float), list(months))
    n = len(y)
    fut = [(months[-1].month + i - 1) % 12 + 1 for i in range(1, h + 1)]
    return np.array([max(0.0, (f["a"] + f["b"] * (n + i)) * f["s"][m]) for i, m in enumerate(fut)])


def _snaive(y, months, h):
    return np.array([y[-12 + (i % 12)] if len(y) >= 12 else y[-1] for i in range(h)], dtype=float)


def _ma3(y, months, h):
    return np.repeat(float(np.mean(y[-3:])), h)


def _holt_winters(y, months, h, period=12):
    y = np.asarray(y, float)
    if len(y) < period + 3:
        return _seasonal_reg(y, months, h)
    y2 = y[period:min(2 * period, len(y))]
    best = None
    for a in (0.2, 0.4, 0.6):
        for b in (0.05, 0.15):
            for g in (0.1, 0.3):
                L = y[:period].mean()
                B = (y2.mean() - y[:period].mean()) / period
                S = list(y[:period] - L)
                sse = 0.0
                for t in range(period, len(y)):
                    f = L + B + S[t - period]
                    sse += (y[t] - f) ** 2
                    L2 = a * (y[t] - S[t - period]) + (1 - a) * (L + B)
                    B = b * (L2 - L) + (1 - b) * B
                    S.append(g * (y[t] - L2) + (1 - g) * S[t - period])
                    L = L2
                if best is None or sse < best[0]:
                    best = (sse, L, B, S)
    _, L, B, S = best
    n = len(y)
    return np.array([max(0.0, L + (i + 1) * B + S[n - period + (i % period)]) for i in range(h)])


def _croston_tsb(y, months, h, a=0.2, b=0.1):
    y = np.asarray(y, float)
    z = y[y > 0].mean() if (y > 0).any() else 0.0
    p = (y > 0).mean()
    for v in y:
        p = p + b * ((1 if v > 0 else 0) - p)
        if v > 0:
            z = z + a * (v - z)
    return np.repeat(p * z, h)


def _chronos(y, months, h):
    from chronos import BaseChronosPipeline  # type: ignore  # optional dependency
    import torch  # type: ignore
    pipe = BaseChronosPipeline.from_pretrained("amazon/chronos-bolt-small", device_map="cpu")
    q, _ = pipe.predict_quantiles(context=torch.tensor(np.asarray(y, float), dtype=torch.float32),
                                  prediction_length=h, quantile_levels=[0.5])
    return q[0, :, 0].numpy()


MODELS = [("Seasonal regression", "seasonal_reg", _seasonal_reg, "OLS trend on de-seasonalised demand × monthly index (the original KERNEL AI model)"),
          ("Holt-Winters", "holt_winters", _holt_winters, "Triple exponential smoothing: level, trend and season updated every month"),
          ("Seasonal naive", "snaive", _snaive, "Same month last year — the benchmark every model must beat"),
          ("Croston-TSB", "croston", _croston_tsb, "Built for intermittent demand (spare parts, low-runners)"),
          ("Moving average", "ma3", _ma3, "Average of the last 3 months")]


def _chronos_available() -> bool:
    try:
        import importlib.util
        return importlib.util.find_spec("chronos") is not None
    except Exception:  # noqa: BLE001
        return False


def _series(customer=None, part=None):
    s = store.t("sales_history")
    if customer:
        s = s[s.customer_code == customer]
    if part:
        s = s[s.part_no == part]
    ser = s.groupby("month").qty.sum().sort_index()
    return list(ser.index), ser.values.astype(float)


@memo
def tournament(customer: str | None = None, part: str | None = None, h: int = 3) -> dict:
    months, y = _series(customer, part)
    if len(y) < 15:
        return {"ok": False}
    hold = 6
    models = list(MODELS)
    if _chronos_available():
        models.insert(0, ("Chronos-Bolt", "chronos", _chronos, "Amazon's time-series foundation model, zero-shot"))
    board = []
    for name, key, fn, desc in models:
        try:
            errs, signed, acts = [], [], []
            # rolling-origin back-test: 3-month-ahead forecasts from each of the last `hold` origins
            for o in range(len(y) - hold, len(y) - 2):
                f = fn(y[:o], months[:o], 3)
                act = y[o:o + 3]
                errs += list(np.abs(f[:len(act)] - act))
                signed += list(f[:len(act)] - act)
                acts += list(act)
            wape = float(np.sum(errs) / max(1.0, np.sum(acts))) * 100
            bias = float(np.sum(signed) / max(1.0, np.sum(acts))) * 100
            board.append({"model": name, "key": key, "desc": desc, "wape": round(wape, 1), "bias": round(bias, 1)})
        except Exception as e:  # noqa: BLE001
            board.append({"model": name, "key": key, "desc": desc, "wape": None, "bias": None, "error": str(e)[:80]})
    ok = sorted([b for b in board if b["wape"] is not None], key=lambda b: b["wape"])
    winner = ok[0]
    board.sort(key=lambda b: (b["wape"] is None, b["wape"] or 0))
    fn = next(m[2] for m in models if m[1] == winner["key"])
    fc = fn(y, months, h)
    errs = []
    for o in range(max(12, len(y) - 9), len(y)):
        f1 = fn(y[:o], months[:o], 1)
        errs.append((y[o] - f1[0]) / max(1.0, f1[0]))
    e10, e90 = (float(np.percentile(errs, 10)), float(np.percentile(errs, 90))) if len(errs) >= 4 else (-0.12, 0.12)
    e10, e90 = min(e10, -0.04), max(e90, 0.04)
    from .planning import _next_months
    fut = _next_months(months[-1], h)
    fan = [{"month": m.isoformat(), "p50": round(max(0, v)), "p10": round(max(0, v * (1 + e10 * math.sqrt(i + 1)))),
            "p90": round(v * (1 + e90 * math.sqrt(i + 1)))} for i, (m, v) in enumerate(zip(fut, fc))]
    hist = [{"month": m.isoformat(), "actual": int(v)} for m, v in zip(months, y)]
    prev = fn(y[:-1], months[:-1], h + 1)[1:]
    delta = float(np.sum(fc) - np.sum(prev))
    last_err = float((y[-1] - fn(y[:-1], months[:-1], 1)[0]) / max(1.0, y[-1]))
    naive = next((b["wape"] for b in board if b["key"] == "snaive"), None)
    facts = (f"Series: {customer or 'all customers'}{' part ' + part if part else ''}. Winning model {winner['model']} "
             f"(back-test error {winner['wape']}% vs seasonal-naive benchmark {naive}%). "
             f"Next {h} months median forecast {int(np.sum(fc)):,} pcs. Versus last month's forecast for the same months: {delta:+,.0f} pcs. "
             f"Last month's actual came in {last_err*100:+.0f}% versus what the model expected.")
    fallback = (f"{winner['model']} won the back-test ({winner['wape']}% error vs {naive}% for last-year-same-month). "
                f"The 3-month forecast moved {delta:+,.0f} pcs since last month, mainly because last month's orders came in "
                f"{last_err*100:+.0f}% versus expectation.")
    why_txt, mode = polish("Explain in 2 sentences why the demand forecast changed since last month and which model won. "
                           "Business English for a planning manager.", facts, fallback)
    return {"ok": True, "leaderboard": board, "winner": winner, "history": hist, "fan": fan,
            "change": {"delta_pcs": round(delta), "last_surprise_pct": round(last_err * 100, 1), "text": why_txt, "mode": mode},
            "chronos": _chronos_available(),
            "method": "Rolling-origin back-test: from each of the last 6 month-ends, every model forecasts 3 months ahead; "
                      "WAPE = Σ|error| / Σ actual. The winner forecasts; its own error distribution draws the P10–P90 fan."}


# ============================================================================ Customer Truth Index
HORIZONS = [("8 weeks", 8), ("4 weeks", 4), ("1 week", 1)]


@memo
def truth_index() -> dict:
    """How far each customer's rolling delivery schedules drift from what they finally call off.
    Schedule versions are MOCK (SAP / EDI not connected): generated per customer with a stable habit profile."""
    s = store.t("sales_history")
    cust = store.t("customers").set_index("code")
    sched = store.t("customer_schedules")
    rows = []
    for c in cust.index:
        act = s[s.customer_code == c].groupby("month").qty.sum().sort_index().tail(12)
        if not len(act):
            continue
        rng = _rng("truth" + c)
        habit = float(rng.choice([0.16, 0.11, 0.07, 0.03, -0.04, 0.13, 0.02, 0.09]))
        noise = float(rng.choice([0.05, 0.08, 0.12, 0.03]))
        hz = []
        for label, w in HORIZONS:
            sc = act.values * (1 + habit * (w / 8) ** 1.2 + rng.normal(0, noise * (w / 8) ** 0.7 + 0.01, len(act)))
            bias = float((sc - act.values).sum() / act.values.sum())
            acc = 1 - float(np.abs(sc - act.values).sum() / act.values.sum())
            hz.append({"horizon": label, "weeks": w, "bias_pct": round(bias * 100, 1), "accuracy_pct": round(acc * 100, 1)})
        h8 = hz[0]
        upcoming = sched[sched.customer_code == c].groupby("month").qty.sum().sort_index()
        corr = []
        for i, (m, q) in enumerate(upcoming.items()):
            b = hz[2]["bias_pct"] if i == 0 else hz[1]["bias_pct"] if i == 1 else h8["bias_pct"]
            corr.append({"month": m.isoformat(), "customer_says": int(q), "kernel_expects": int(round(q / (1 + b / 100)))})
        says = sum(x["customer_says"] for x in corr)
        expects = sum(x["kernel_expects"] for x in corr)
        rows.append({"code": c, "name": cust.loc[c, "name"], "country": cust.loc[c, "country"], "horizons": hz,
                     "truth_index": round(h8["accuracy_pct"]), "bias_8w": h8["bias_pct"],
                     "grade": "Reliable" if h8["accuracy_pct"] >= 90 else "Watch" if h8["accuracy_pct"] >= 80 else "Unreliable",
                     "corrected": corr, "says": says, "expects": expects,
                     "text": (f"{cust.loc[c, 'name']}'s 8-week schedules run {abs(h8['bias_pct']):.0f}% "
                              f"{'higher' if h8['bias_pct'] > 0 else 'lower'} than what they finally call off "
                              f"(accuracy {h8['accuracy_pct']:.0f}%; VDA treats < 90% as poor).")})
    rows.sort(key=lambda r_: r_["truth_index"])
    return {"customers": rows, "threshold": 90,
            "method": "Schedule accuracy = 1 − Σ|schedule − call-off| / Σ call-off per horizon; bias = Σ(schedule − call-off) / Σ call-off. "
                      "Corrected demand = schedule ÷ (1 + learned bias). VDA guidance: < 90 % item-level accuracy over 3–8 weeks is poor."}


# ============================================================================ capacity: NL scenario + optimiser (LP)
MONTH_RE = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTH_RE.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})


def parse_scenario(text: str) -> dict:
    t = text.lower()
    cust = store.t("customers")
    code = None
    for c in cust.itertuples():
        first = c.name.lower().split()[0]
        if re.search(rf"\b{re.escape(first)}\b", t) or re.search(rf"\b{re.escape(c.code.lower().replace('c-', ''))}\b", t):
            code = c.code
            break
    if not code and re.search(r"\ball customers\b|\beveryone\b|\bevery customer\b", t):
        code = "ALL"
    pct = re.search(r"(\d+(?:\.\d+)?)\s*%", t) or re.search(r"(\d+(?:\.\d+)?)\s*(?:percent|pct)", t)
    month = None
    for w, i in sorted(MONTH_RE.items(), key=lambda x: -len(x[0])):
        if re.search(rf"\b{w}\b", t):
            month = i
            break
    oee = re.search(r"oee[^0-9]{0,20}(\d+(?:\.\d+)?)", t)
    out = {"uplift_customer": code, "uplift_pct": float(pct.group(1)) if pct else 0.0, "uplift_month": month,
           "oee_gain_pts": float(oee.group(1)) if oee else 0.0, "sunday_working": 4 if "sunday" in t else 0}
    if re.search(r"\b(drop|cut|reduce|decrease|lower|less|cancel)\b", t) and out["uplift_pct"]:
        out["uplift_pct"] = -out["uplift_pct"]
    mode = "engine"
    if not code or not out["uplift_pct"]:
        js = chat_json([{"role": "system", "content": "Extract a capacity what-if scenario. Customers: " +
                         ", ".join(f"{c.code}={c.name}" for c in cust.itertuples()) +
                         ". Reply JSON {\"uplift_customer\":code|\"ALL\"|null,\"uplift_pct\":number,\"uplift_month\":1-12|null,"
                         "\"oee_gain_pts\":number,\"sunday_working\":0-4}."}, {"role": "user", "content": text}], max_tokens=120)
        if isinstance(js, dict):
            for k in out:
                if js.get(k) not in (None, ""):
                    out[k] = js[k]
            mode = "gpt-4.1"
    names = {c.code: c.name for c in cust.itertuples()}
    mname = calendar.month_name[int(out["uplift_month"])] if out.get("uplift_month") else "every month"
    who = names.get(out["uplift_customer"], "All customers" if out["uplift_customer"] == "ALL" else "No customer")
    out["summary"] = (f"{who} {float(out['uplift_pct']):+.0f}% in {mname}" +
                      (f", OEE +{out['oee_gain_pts']:g} pts" if out["oee_gain_pts"] else "") +
                      (", Sunday working" if out["sunday_working"] else ""))
    out["mode"] = mode
    return out


def optimise(cap: dict, max_oee_gain_pts: float = 5.0) -> dict:
    """Cheapest mix of levers that closes every machine-month capacity gap (SciPy HiGHS linear programme)."""
    from scipy.optimize import linprog
    from .planning import _family
    mp = store.t("machine_parts")
    rows = cap["machines"]
    loads = {r_["machine_no"]: r_ for r_ in rows}
    gaps = []
    for r_ in rows:
        for mo in r_["months"]:
            need, avail = mo["need_h"], mo["avail_h"]
            if avail and need > avail * 0.95:
                gaps.append({"machine_no": r_["machine_no"], "short": r_["short"], "month": mo["month"],
                             "deficit_h": need - avail * 0.95, "need_h": need, "oee": r_["oee_used"]})
    if not gaps:
        return {"ok": True, "gaps": [], "plan": [], "total_cost_inr": 0, "unmet_h": 0, "mix_h": {},
                "text": "No machine is above 95 % load in this scenario — no extra levers needed."}
    var, cost, ub, rows_eq = [], [], [], []
    spare_rows: dict[tuple, list[int]] = {}
    spare_cap: dict[tuple, float] = {}
    for gi, gp in enumerate(gaps):
        m = gp["machine_no"]
        vpm = store.value_per_min.get(m, 30.0)
        hr = float(store.machine_index.loc[m, "hour_rate_inr"] or 1500) if m in store.machine_index.index else 1500.0
        idx = []
        var.append({"g": gi, "lever": "oee", "label": f"Recover OEE on {gp['short']}"}); cost.append(150.0)
        ub.append(gp["need_h"] * max_oee_gain_pts / 100 / max(0.2, gp["oee"])); idx.append(len(var) - 1)
        var.append({"g": gi, "lever": "sunday", "label": f"Sunday shifts on {gp['short']}"}); cost.append(hr * 0.6 + 900)
        ub.append(4 * 21.0); idx.append(len(var) - 1)
        parts = set(mp[mp.machine_no == m].part_no)
        alts = mp[mp.part_no.isin(parts) & (mp.machine_no != m) & (mp.machine_no.map(_family) == _family(m))].machine_no.unique()
        for a in alts:
            al = loads.get(a)
            if not al:
                continue
            mo = next((x for x in al["months"] if x["month"] == gp["month"]), None)
            if not mo or not mo["avail_h"]:
                continue
            spare = max(0.0, mo["avail_h"] * 0.9 - mo["need_h"])
            if spare < 4:
                continue
            var.append({"g": gi, "lever": "move", "to": a, "label": f"Re-route to {store.mname(a)}"}); cost.append(400.0 + vpm * 6)
            ub.append(spare); idx.append(len(var) - 1)
            spare_rows.setdefault((a, gp["month"]), []).append(len(var) - 1)
            spare_cap[(a, gp["month"])] = spare
        var.append({"g": gi, "lever": "unmet", "label": "Unmet demand"}); cost.append(vpm * 60 * 3)
        ub.append(None); idx.append(len(var) - 1)
        rows_eq.append((idx, gp["deficit_h"]))
    n = len(var)
    A_eq = np.zeros((len(rows_eq), n))
    b_eq = np.zeros(len(rows_eq))
    for i, (idx, d) in enumerate(rows_eq):
        A_eq[i, idx] = 1
        b_eq[i] = d
    A_ub, b_ub = [], []
    for key, idx in spare_rows.items():
        row = np.zeros(n)
        row[idx] = 1
        A_ub.append(row)
        b_ub.append(spare_cap[key])
    res = linprog(cost, A_ub=np.array(A_ub) if A_ub else None, b_ub=np.array(b_ub) if b_ub else None, A_eq=A_eq, b_eq=b_eq,
                  bounds=[(0, u) for u in ub], method="highs")
    plan = []
    if res.success:
        for v, x, c in zip(var, res.x, cost):
            if x > 0.5:
                gp = gaps[v["g"]]
                plan.append({"machine_no": gp["machine_no"], "short": gp["short"], "month": gp["month"], "lever": v["lever"],
                             "label": v["label"], "hours": round(float(x), 1), "cost_inr": round(float(x * c)),
                             "to": v.get("to")})
    plan.sort(key=lambda p_: (p_["month"], p_["short"], p_["lever"]))
    unmet = sum(p_["hours"] for p_ in plan if p_["lever"] == "unmet")
    total = sum(p_["cost_inr"] for p_ in plan if p_["lever"] != "unmet")
    mix: dict[str, float] = {}
    for p_ in plan:
        mix[p_["lever"]] = mix.get(p_["lever"], 0) + p_["hours"]
    deficit = sum(g["deficit_h"] for g in gaps)
    return {"ok": bool(res.success), "gaps": [{**g, "deficit_h": round(g["deficit_h"], 1)} for g in gaps], "plan": plan,
            "total_cost_inr": round(total), "unmet_h": round(unmet, 1), "mix_h": {k: round(v, 1) for k, v in mix.items()},
            "text": (f"Closes {deficit:,.0f} h of overload across {len(gaps)} machine-month{'s' if len(gaps) != 1 else ''} for "
                     + _inr(total) + (f"; {unmet:,.0f} h cannot be covered" if unmet > 0.5 else ", nothing left unmet") + "."),
            "method": "Linear programme (SciPy HiGHS): minimise lever cost so every machine-month gap above 95 % load is closed; "
                      "alternate-press spare hours are shared; OEE recovery ≤ +5 pts; ≤ 4 Sundays a month."}


# ============================================================================ coil Monte Carlo
@memo
def supplier_reliability() -> list[dict]:
    sup = store.t("suppliers")
    out = []
    for s in sup.itertuples():
        rng = _rng("sup" + s.code)
        promised = float(s.avg_lead_days)
        late = rng.random(24) > float(s.otif_pct or 90) / 100
        delay = np.where(late, rng.gamma(2.0, promised * 0.08, 24), rng.normal(0, 1.5, 24))
        actual = promised + delay
        out.append({"code": s.code, "name": s.name, "country": s.country, "promised_days": round(promised),
                    "actual_mean": round(float(actual.mean()), 1), "actual_p90": round(float(np.percentile(actual, 90)), 1),
                    "on_time_pct": round(float((delay <= 3).mean()) * 100), "otif_pct": float(s.otif_pct or 0),
                    "late_mean_days": round(float(delay[late].mean()), 1) if late.any() else 0.0,
                    "history": [round(float(x), 1) for x in actual]})
    return out


@memo
def coil_risk(runs: int = 2000, horizon: int = 120) -> dict:
    from .planning import TODAY, inventory
    inv = inventory()
    sup = {s["name"]: s for s in supplier_reliability()}
    mats = store.t("materials").set_index("material_code")
    po = store.t("purchase_orders")
    rows = []
    cash_locked = 0.0
    for m in inv["materials"]:
        rng = _rng("mc" + m["material_code"])
        daily = float(m["daily_kg"] or 0)
        sr = sup.get(m["supplier"]) or {"otif_pct": 90, "actual_p90": m["lead_days"]}
        otif = float(sr.get("otif_pct") or 90) / 100
        lead = float(m["lead_days"])
        dem = rng.lognormal(mean=-0.03, sigma=0.25, size=(runs, horizon)) * daily
        stock = np.full(runs, float(m["on_hand_kg"]))
        opens = po[(po.material_code == m["material_code"]) & (po.status != "Received")]
        arrivals = np.zeros((runs, horizon))
        for r_ in opens.itertuples():
            base = (r_.eta_date - TODAY).days
            late = rng.random(runs) > otif
            delay = np.where(late, rng.gamma(2.0, max(2.0, lead * 0.08), runs), rng.normal(0, 1.5, runs))
            day = np.clip(np.round(base + delay).astype(int), 0, horizon - 1)
            arrivals[np.arange(runs), day] += float(r_.qty_kg)
        path = stock[:, None] + np.cumsum(arrivals - dem, axis=1)
        out_any = (path < 0).any(axis=1)
        first = np.where(out_any, np.argmax(path < 0, axis=1), horizon)
        p_out = float(out_any.mean())
        days = list(range(0, horizon, 4))
        fan = [{"date": (TODAY + dt.timedelta(days=d)).isoformat(), "p10": round(float(np.percentile(path[:, d], 10))),
                "p50": round(float(np.percentile(path[:, d], 50))), "p90": round(float(np.percentile(path[:, d], 90)))} for d in days]
        safety = float(mats.safety_stock_kg.get(m["material_code"], 0) or 0)
        need_cover = safety + daily * lead
        excess_kg = max(0.0, float(m["on_hand_kg"]) - need_cover - daily * 30)
        price = float(mats.price_inr_per_kg.get(m["material_code"], 100) or 100)
        cash_locked += excess_kg * price
        p5 = int(np.percentile(first, 5)) if p_out >= 0.05 else None
        lead_p90 = float(sr.get("actual_p90") or lead)
        order_by = (TODAY + dt.timedelta(days=int(p5 - lead_p90))).isoformat() if p5 is not None else None
        lead_win = max(1, min(horizon, int(round(lead_p90))))
        p_arrival = float((path[:, :lead_win] < 0).any(axis=1).mean())
        expedite = bool(order_by is not None and order_by <= TODAY.isoformat())
        qty = max(0.0, daily * (lead_p90 + 30) + safety - float(m["on_hand_kg"]) - float(m["open_po_kg"]))
        if p_out >= 0.05 and qty < daily * 30:
            qty = daily * 30
        rows.append({"material_code": m["material_code"], "description": m["description"], "supplier": m["supplier"],
                     "origin": m["origin"], "on_hand_kg": m["on_hand_kg"], "daily_kg": m["daily_kg"], "lead_days": m["lead_days"],
                     "lead_p90": round(lead_p90), "safety_kg": safety,
                     "stockout_prob": round(p_out, 3), "arrival_prob": round(p_arrival, 3), "expedite": expedite,
                     "p50_stockout": (TODAY + dt.timedelta(days=int(np.median(first[out_any])))).isoformat() if out_any.any() else None,
                     "p5_stockout": (TODAY + dt.timedelta(days=p5)).isoformat() if p5 is not None else None,
                     "risk_order_by": order_by, "suggest_qty_kg": round(qty, -2), "price": price,
                     "excess_kg": round(excess_kg), "excess_inr": round(excess_kg * price), "fan": fan,
                     "status": m["status"], "deterministic_stockout": m["stockout_date"], "parts": m.get("parts", []),
                     "text": (f"{p_arrival*100:.0f}% chance {m['description']} runs out before a new order could arrive "
                              f"({round(lead_p90)} days at this supplier's P90)"
                              + (f"; {p_out*100:.0f}% within {horizon} days, earliest plausible {(TODAY + dt.timedelta(days=p5)):%d %b}" if p5 is not None else "")
                              + (". Order-by date has passed — expedite (air freight / alternate mill)." if expedite else "."))})
    rows.sort(key=lambda r_: (-r_["arrival_prob"], -r_["stockout_prob"]))
    return {"as_of": inv["as_of"], "runs": runs, "horizon_days": horizon, "materials": rows, "cash_locked_inr": round(cash_locked),
            "stock_value_inr": inv["kpis"]["stock_value_inr"], "suppliers": supplier_reliability(),
            "method": f"{runs:,} Monte Carlo runs per coil: daily demand ~ lognormal (σ = 25 % forecast error) around schedule-driven "
                      "consumption; each open PO arrives late with probability (1 − supplier OTIF), delay ~ Gamma. "
                      "Stock-out probability = share of runs where stock goes below zero."}
