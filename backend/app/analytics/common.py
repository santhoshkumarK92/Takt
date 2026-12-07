from __future__ import annotations

import datetime as dt

import pandas as pd

from ..store import store

CATS = ["Availability", "Performance", "Quality", "Planned"]


def parse_date(s: str | None, default: dt.date) -> dt.date:
    if not s:
        return default
    try:
        return dt.date.fromisoformat(s[:10])
    except Exception:
        return default


def window(frm: str | None = None, to: str | None = None) -> tuple[dt.date, dt.date]:
    a, b = store.window
    return parse_date(frm, a), parse_date(to, b)


def prod(frm=None, to=None, cc: str | None = None, machine: str | None = None, shift: str | None = None) -> pd.DataFrame:
    p = store.t("production_log")
    if not len(p):
        return p
    a, b = window(frm, to)
    p = p[(p.prod_date >= a) & (p.prod_date <= b)]
    if cc:
        p = p[p.machine_no.map(lambda m: store.machine_index.loc[m, "cost_center"] if m in store.machine_index.index else None) == cc]
    if machine:
        p = p[p.machine_no == machine]
    if shift:
        p = p[p.shift_code == shift]
    return p


def losses(frm=None, to=None, cc: str | None = None, machine: str | None = None, category: str | None = None,
           shift: str | None = None) -> pd.DataFrame:
    le = store.t("loss_events")
    a, b = window(frm, to)
    le = le[(le.prod_date >= a) & (le.prod_date <= b)]
    if cc:
        le = le[le.cost_center == cc]
    if machine:
        le = le[le.machine_no == machine]
    if category:
        le = le[le.category == category]
    if shift:
        le = le[le.shift_code == shift]
    return le


def oee_of(p: pd.DataFrame) -> dict:
    """Time-weighted OEE: A = run / planned production time, P = actual / (run x SPM), Q = good / actual."""
    if p is None or not len(p):
        return {"oee": None, "a": None, "p": None, "q": None, "good": 0, "scrap": 0, "actual": 0, "ppm": None,
                "run_h": 0, "planned_h": 0, "lost_a_h": 0, "lost_p_h": 0}
    ppt = float((p.shift_min - p.planned_loss_min).sum())
    run = float(p.run_min.sum())
    ideal = float((p.run_min * p.spm).sum())
    actual = float(p.actual_qty.sum())
    good = float(p.good_qty.sum())
    scrap = float(p.scrap_qty.sum())
    a = run / ppt if ppt > 0 else None
    pf = min(1.0, actual / ideal) if ideal > 0 else None
    q = good / actual if actual > 0 else None
    oee = a * pf * q if None not in (a, pf, q) else None
    return {"oee": oee, "a": a, "p": pf, "q": q, "good": int(good), "scrap": int(scrap), "actual": int(actual),
            "ppm": (scrap / actual * 1e6) if actual > 0 else None, "run_h": run / 60, "planned_h": ppt / 60,
            "lost_a_h": float(p.avail_loss_min.sum()) / 60, "lost_p_h": float(p.perf_loss_min.sum()) / 60}


def lost_value(le: pd.DataFrame) -> pd.Series:
    """₹ value of each loss row: minutes x value-per-minute of that machine; quality pieces x part price."""
    vpm = le.machine_no.map(store.value_per_min).fillna(25.0)
    price = le.machine_no.map(store.avg_price).fillna(vpm / 30.0)
    return (le.loss_value * vpm).where(le.unit == "min", le.loss_value * price)


def status_of(oee: float | None) -> str:
    target = float(store.setting("oee_target", 0.75))
    if oee is None:
        return "idle"
    if oee >= target:
        return "good"
    if oee >= target - 0.15:
        return "watch"
    return "critical"


def machine_meta(no: str) -> dict:
    mi = store.machine_index
    if no not in mi.index:
        return {"machine_no": no, "name": no, "short": no}
    r = mi.loc[no]
    return {"machine_no": no, "name": r["machine_name"], "short": r["short"], "cost_center": r["cost_center"],
            "type": r["machine_type"], "oee_mode": r["oee_mode"], "tonnage": None if pd.isna(r["tonnage"]) else int(r["tonnage"]),
            "spm_is_sample": bool(r["spm_is_sample"]), "hour_rate_inr": float(r["hour_rate_inr"] or 0)}


def r(v, n=4):
    return None if v is None else round(float(v), n)


def memo(fn):
    """Cache an analytics function per data version (the store bumps its version on every reload).
    Single-flight: concurrent callers for the same key wait for one computation instead of each recomputing."""
    import functools
    import threading
    cache: dict = {}
    locks: dict = {}
    guard = threading.Lock()

    @functools.wraps(fn)
    def wrapper(*args, **kw):
        store.data()
        key = (store.version, args, tuple(sorted(kw.items())))
        if key in cache:
            return cache[key]
        with guard:
            lock = locks.setdefault(key, threading.RLock())
        with lock:
            if key not in cache:
                val = fn(*args, **kw)
                with guard:
                    if len(cache) > 64:
                        cache.clear()
                        locks.clear()
                    cache[key] = val
            return cache[key]

    def cache_clear():
        with guard:
            cache.clear()
            locks.clear()
    wrapper.cache_clear = cache_clear  # type: ignore[attr-defined]
    return wrapper


def story_press() -> str | None:
    """The press that carries the demo's shop-floor thread: most shifts with a real T01 punch break."""
    le = store.t("loss_events")
    f = le[le.norm_code == "A05.0"].drop_duplicates(["machine_no", "prod_date", "shift_code"])
    if not len(f):
        return None
    return str(f.groupby("machine_no").size().sort_values(ascending=False).index[0])
