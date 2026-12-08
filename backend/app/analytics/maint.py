"""Breakdowns — maintenance told as a business story.

  1 Cost          breakdown hours on the production machines, valued at their contribution per minute, ₹ a month;
                  MTTR / MTBF by month (the running month is flagged as partial)
  2 Repeat        the same fault family on the same machine, again and again
  3 Fix Library   past fixes grouped by symptom (TF-IDF), non-fixes removed, each with how long that kind of fix held
  4 Who next      pooled Weibull per fault family on the days between failures → chance of a failure in the next 7 days
                  for every machine, × its repair time × ₹ per minute = ₹ at risk; "past its usual gap" when overdue
  5 Act           the work order (with the fix that held longest), the spares to reserve, and records to close out
All ₹ are a month: breakdown value over the log's span × 30 ÷ span days."""
from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np
import pandas as pd

from ..store import store
from .common import memo

CAP_MIN = 7 * 1440                    # a record longer than a week is a logging error: capped
FIX_TYPE = [                          # how a fix was done, from the technician's corrective-action text
    ("Replaced", r"replac|new |changed|fitted|install"),
    ("Repaired", r"repair|rectif|weld|re-?wir|fix|correct|realign|align|tighten|rewound|recondition"),
    ("Cleaned / lubricated", r"clean|lubric|greas|oil |flush|top.?up|refill"),
    ("Reset / adjusted", r"reset|restart|adjust|set|tun|calibrat|power on|reboot"),
]
NOT_A_FIX = r"in analysis|under analysis|in.analysis|pending|in progress|under progress|need to|to be |sent to|awaiting|waiting|^machine is running|no problem found|dummy|not attended|^\W*$|^-+$|^na$|^nil$|^ok\.?$|^none$"
SPARES = ["seal", "o ring", "o-ring", "bearing", "hose", "sensor", "contactor", "relay", "motor", "belt", "valve", "solenoid",
          "filter", "pump", "cylinder", "switch", "coupling", "bush", "gearbox", "drive", "card", "fuse", "encoder", "cable", "spring"]
UNIT_PRICE = {"seal": 850, "o ring": 120, "o-ring": 120, "bearing": 2400, "hose": 1600, "sensor": 3800, "contactor": 2900,
              "relay": 650, "motor": 42000, "belt": 1800, "valve": 9500, "solenoid": 4200, "filter": 1300, "pump": 38000,
              "cylinder": 26000, "switch": 1400, "coupling": 3100, "bush": 700, "gearbox": 65000, "drive": 85000, "card": 14000,
              "fuse": 180, "encoder": 18000, "cable": 900, "spring": 250}


def _fix_type(t: str) -> str:
    low = f" {str(t or '').lower()} "
    for name, rx in FIX_TYPE:
        if re.search(rx, low):
            return name
    return "Other"


def _vpm(m: str) -> float:
    v = store.value_per_min.get(m)
    if v:
        return float(v)
    try:
        return float(store.machine_index.loc[m, "hour_rate_inr"] or 1500) / 60
    except Exception:  # noqa: BLE001
        return 25.0


def _short(m: str, name: str) -> str:
    return store.mname(m) if m in store.machine_index.index else str(name)[:26]


def _weibull(x: np.ndarray) -> tuple[float, float]:
    from .foresee import _weibull_mle
    return _weibull_mle(x)


@memo
def story() -> dict:
    b = store.t("breakdowns")
    b = b[b.start_ts.notna()].copy().sort_values("start_ts")
    b["min"] = b.duration_min.clip(lower=0, upper=CAP_MIN)
    b["fam"] = b.fault_family.fillna("Other")
    b["short"] = [_short(m, n) for m, n in zip(b.machine_no, b.machine_name)]
    b["inr"] = [mins * _vpm(m) for mins, m in zip(b["min"], b.machine_no)]
    presses = set(store.t("production_log").machine_no)
    b["press"] = b.machine_no.isin(presses)
    first, last = b.start_ts.min(), b.start_ts.max()
    span = max(1.0, (last - first).total_seconds() / 86400)
    k = 30.0 / span
    as_of = last

    # ---- 1 · cost and the monthly trend
    pr = b[b.press]
    cost = {"press_inr": round(float(pr.inr.sum()) * k), "press_hours": round(float(pr["min"].sum()) / 60 * k, 1),
            "press_count": round(len(pr) * k, 1), "all_hours": round(float(b["min"].sum()) / 60 * k, 1),
            "all_count": round(len(b) * k, 1), "machines": int(b.machine_no.nunique()), "press_machines": int(pr.machine_no.nunique()),
            "share_hours": round(float(pr["min"].sum()) / max(1.0, float(b["min"].sum())), 3),
            "major_share": round(float(b.is_major.mean()), 3) if len(b) else 0,
            "capped": int((b.duration_min > CAP_MIN).sum()), "span_days": round(span), "from": first.date().isoformat(),
            "to": last.date().isoformat()}
    trend = []
    n_mach = max(1, b.machine_no.nunique())
    for per, g in b.groupby(b.start_ts.dt.to_period("M")):
        days_in = per.days_in_month
        start = per.start_time
        seen = min(days_in, (last - start).days + 1) if per == last.to_period("M") else days_in
        if per == first.to_period("M"):
            seen = min(seen, days_in - first.day + 1)
        mttr = float(g["min"].mean()) / 60
        mtbf = (seen * 24 * n_mach - float(g["min"].sum()) / 60) / max(1, len(g))     # hours between failures, per machine
        trend.append({"month": start.date().isoformat(), "count": int(len(g)), "hours": round(float(g["min"].sum()) / 60, 1),
                      "mttr_h": round(mttr, 1), "mtbf_h": round(mtbf), "partial": seen < days_in * 0.8, "days": int(seen),
                      "press_inr": round(float(g[g.press].inr.sum()))})

    # ---- fix durability: after a fix, did the same fault come back on the same machine, and when?
    b["ftype"] = b.corrective_action.map(_fix_type)
    b["nofix"] = b.corrective_action.isna() | b.corrective_action.fillna("").str.strip().str.lower().str.contains(NOT_A_FIX, regex=True)
    back, held = [], []
    for (_, _), g in b.groupby(["machine_no", "fam"]):
        g = g.sort_values("start_ts")
        ts = list(g.start_ts)
        for i, r in enumerate(g.itertuples()):
            nxt = ts[i + 1] if i + 1 < len(ts) else None
            gap = (nxt - (r.end_ts if pd.notna(r.end_ts) else r.start_ts)).total_seconds() / 86400 if nxt is not None else None
            back.append((r.Index, max(0.0, gap) if gap is not None else None))
    gapmap = dict(back)
    b["back_days"] = b.index.map(gapmap)
    observe = (as_of - b.start_ts).dt.days
    dur = []
    for ft, g in b[~b.nofix].groupby("ftype"):
        came = g.back_days.notna() & (g.back_days <= 30)
        eligible = g[(observe.loc[g.index] >= 30) | came]
        rate = float((eligible.back_days.notna() & (eligible.back_days <= 30)).mean()) if len(eligible) else None
        gaps = g.back_days.dropna()
        dur.append({"type": ft, "fixes": int(len(g)), "back_30d": round(rate, 2) if rate is not None else None,
                    "median_days": round(float(gaps.median()), 1) if len(gaps) else None,
                    "never_back": int(g.back_days.isna().sum())})
    dur.sort(key=lambda x: (x["back_30d"] if x["back_30d"] is not None else 1))
    dmap = {x["type"]: x for x in dur}

    # ---- 2 · repeat offenders
    repeats = []
    for (m, f), g in b.groupby(["machine_no", "fam"]):
        if len(g) >= 3 and f != "Other":
            fx = g[~g.nofix].corrective_action.map(lambda s: re.sub(r"\s+", " ", str(s)).strip().rstrip("."))
            repeats.append({"machine_no": m, "short": g.short.iloc[0], "family": f, "count": int(len(g)),
                            "hours": round(float(g["min"].sum()) / 60, 1), "value_inr": round(float(g.inr.sum()) * k),
                            "last": g.start_ts.max().date().isoformat(),
                            "gaps_days": [round(x) for x in g.back_days.dropna().tolist()][-5:],
                            "fixes": Counter(fx).most_common(2), "press": bool(g.press.iloc[0]),
                            "examples": [str(x) for x in g.problem.dropna().tail(3)]})
    repeats.sort(key=lambda x: (-x["value_inr"], -x["count"]))

    # ---- 3 · Fix Library (cleaned): real fixes only, with how long that kind of fix holds
    try:
        from .diagnose import fix_library
        lib = fix_library()
    except Exception:  # noqa: BLE001
        lib = {"entries": [], "mode": "engine", "records": len(b)}
    entries = []
    for e in lib.get("entries", []):
        if re.search(NOT_A_FIX, str(e.get("fix", "")).lower()) or e.get("fix") in ("—", "Under analysis"):
            continue
        ft = _fix_type(e["fix"])
        entries.append({**e, "fix_type": ft, "durability": dmap.get(ft)})
    dropped = len(lib.get("entries", [])) - len(entries)

    # ---- 4 · who fails next: pooled Weibull per family on days between failures
    fams = {}
    for f, g in b.groupby("fam"):
        gaps = g.back_days.dropna()
        gaps = gaps[gaps > 0.05].values
        if len(gaps) >= 6:
            try:
                beta, eta = _weibull(np.asarray(gaps, dtype=float))
                if 0.2 < beta < 8 and eta > 0:
                    fams[f] = (float(beta), float(eta), int(len(gaps)))
            except Exception:  # noqa: BLE001
                pass
    nextup = []
    for (m, f), g in b.groupby(["machine_no", "fam"]):
        if f not in fams or len(g) < 2:
            continue
        beta, eta, n = fams[f]
        lastt = g.start_ts.max()
        s = max(0.0, (as_of - lastt).total_seconds() / 86400)
        p7 = 1 - math.exp(-(((s + 7) / eta) ** beta) + ((s / eta) ** beta))
        mttr_min = float(g["min"].median())
        risk_inr = p7 * mttr_min * _vpm(m)
        typical = eta * math.gamma(1 + 1 / beta)
        nextup.append({"machine_no": m, "short": g.short.iloc[0], "family": f, "p7": round(p7, 3), "days_since": round(s, 1),
                       "typical_gap_days": round(typical, 1), "overdue": bool(beta > 1.15 and s > typical), "beta": round(beta, 2), "mttr_h": round(mttr_min / 60, 1),
                       "risk_inr": round(risk_inr), "count": int(len(g)), "press": bool(g.press.iloc[0]),
                       "last_fix": next((str(x) for x in g[~g.nofix].corrective_action.iloc[::-1]), None)})
    nextup.sort(key=lambda x: -x["risk_inr"])
    model = [{"family": f, "beta": round(v[0], 2), "eta_days": round(v[1], 1), "gaps": v[2],
              "pattern": "wears out — plan it" if v[0] > 1.15 else "random — keep spares ready" if v[0] >= 0.85 else "early failures — check the last repair"}
             for f, v in sorted(fams.items(), key=lambda kv: -kv[1][2])]

    # ---- 5 · act: spares by family (keywords in the fixes), records to close out
    spares = {}
    for f, g in b[~b.nofix].groupby("fam"):
        c = Counter()
        for t in g.corrective_action.dropna().str.lower():
            for w in SPARES:
                if re.search(rf"\b{re.escape(w)}s?\b", t):
                    c["o ring" if w == "o-ring" else w] += 1
        spares[f] = [{"part": w, "times": n, "unit_inr": UNIT_PRICE.get(w, 1000)} for w, n in c.most_common(4)]
    best_fix = {}
    for (m, f), g in b[~b.nofix].groupby(["machine_no", "fam"]):
        g = g.assign(hold=g.back_days.fillna((as_of - g.start_ts).dt.days))
        g = g[g.corrective_action.fillna("").str.len() >= 12] if (g.corrective_action.fillna("").str.len() >= 12).any() else g
        r = g.sort_values("hold", ascending=False).iloc[0]
        best_fix[f"{m}|{f}"] = {"fix": str(r.corrective_action).strip(), "held_days": round(float(r.hold)), "date": r.start_ts.date().isoformat()}
    for x in nextup:
        x["best_fix"] = best_fix.get(f"{x['machine_no']}|{x['family']}")
        x["spares"] = spares.get(x["family"], [])
    for x in repeats:
        x["best_fix"] = best_fix.get(f"{x['machine_no']}|{x['family']}")
        x["spares"] = spares.get(x["family"], [])
    open_ = b[b.nofix | b.status.isin(["Open", "In-Progress"])]
    closeout = [{"issue_id": r.issue_id, "short": r.short, "date": r.start_ts.date().isoformat(), "problem": str(r.problem or "—"),
                 "status": str(r.status), "hours": round(r.min / 60, 1),
                 "why": "no fix written" if pd.isna(r.corrective_action) else "fix not confirmed" if r.nofix else "still open"}
                for r in open_.sort_values("start_ts", ascending=False).itertuples()]

    top = repeats[0] if repeats else None
    head = (f"Breakdowns on the production machines cost about ₹{cost['press_inr']/1e5:.1f} L a month "
            f"({cost['press_hours']:.0f} hours)." + (f" The biggest repeat: {top['short']}, {top['family'].lower()}, "
                                                     f"{top['count']} times." if top else ""))
    return {"headline": head, "cost": cost, "trend": trend, "repeats": repeats[:8], "durability": dur,
            "library": {"entries": entries, "dropped": dropped, "mode": lib.get("mode", "engine"), "records": lib.get("records"),
                        "covered": lib.get("covered")},
            "next": nextup[:10], "model": model, "closeout": closeout,
            "method": {"cost": "Breakdown minutes (capped at 7 days) × the machine's contribution per minute; a month = log value × 30 ÷ "
                               f"{round(span)} days of log.",
                       "durability": "After each real fix, the next breakdown of the same fault family on the same machine. "
                                     "'Back within 30 days' counts only fixes we could watch for 30 days.",
                       "next": "Weibull fitted per fault family on the days between failures (all machines pooled). Chance of a "
                               "failure in the next 7 days given the days already survived; ₹ at risk = chance × usual repair time × ₹/min."}}
