"""In-memory analytical cache.

The plant data set is small (tens of thousands of rows), so KERNEL AI loads every table once from Neon
into pandas and serves analytics from memory: fast, and identical results everywhere.
The cache refreshes after CACHE_TTL_SECONDS or immediately after any write (voice log, approvals...).
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time
from decimal import Decimal
from typing import Callable

import numpy as np
import pandas as pd

from .config import settings

TABLES = [
    "roles", "app_users", "settings", "shifts", "machines", "loss_codes", "customers", "parts", "machine_parts",
    "loss_events", "breakdowns", "production_log", "setup_records", "tools", "sales_history",
    "customer_schedules", "suppliers", "materials", "part_materials", "material_stock", "purchase_orders",
    "council_decisions",
]

DATE_COLS = {
    "loss_events": ["prod_date"], "production_log": ["prod_date"], "setup_records": ["prod_date"],
    "sales_history": ["month"], "customer_schedules": ["month"], "material_stock": ["as_of"],
    "purchase_orders": ["order_date", "eta_date"], "tools": ["last_regrind_date"], "council_decisions": ["plan_date"],
}
TS_COLS = {"loss_events": ["loss_ts"], "breakdowns": ["start_ts", "end_ts"]}


def _db_loader() -> dict[str, pd.DataFrame]:
    from .db import query_df
    out = {}
    for t in TABLES:
        out[t] = query_df(f"SELECT * FROM {settings.schema}.{t}")
    return out


def _coerce(df: pd.DataFrame) -> pd.DataFrame:
    for c in df.columns:
        if df[c].dtype == object and len(df) and df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = pd.to_numeric(df[c].map(lambda v: float(v) if isinstance(v, Decimal) else v), errors="coerce")
    return df


def short_name(name: str) -> str:
    """'Fine Blanking Press, 250 Ton, Mfa-1' -> 'FB 250T MFA-1'"""
    n = str(name or "").strip()
    low = n.lower()
    ton = re.search(r"(\d{2,4})\s*-?\s*(ton|t\b)", n, re.I)
    t = f"{ton.group(1)}T" if ton else ""
    tail = re.split(r"[,]", n)[-1].strip()
    tail = re.sub(r"\[.*?\]", "", tail).strip()
    tail = re.sub(r"^\d{2,4}\s*-?\s*(ton|t)\s*-?", "", tail, flags=re.I).strip(" -")
    if "fine" in low and "blank" in low or "fineblank" in low:
        if "mfa 250t-3" in low:
            return "FB 250T MFA-3"
        tail = tail.upper() if re.match(r"^(mfa|gkp)", tail, re.I) else tail.title()
        return f"FB {t} {tail}".replace("  ", " ").strip()
    if "blanking" in low:
        return f"Blanking {t} {tail}".strip()
    if "double disc" in low:
        rest = re.sub(r"\[.*?\]", "", n.split("Grinding", 1)[-1])
        rest = re.sub(r"[,\s]+", " ", rest).replace(" -", "-").strip()
        rest = re.sub(r"\bAc", "AC", rest).replace("Micr", "Micro").replace("Microo", "Micro")
        return f"DDG {rest}"[:28]
    if low.startswith("cnc") or low.startswith("vmc"):
        return n.replace(",", "").replace("  ", " ")
    return n[:28]


class Store:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, pd.DataFrame] | None = None
        self._loaded_at = 0.0
        self.loader: Callable[[], dict[str, pd.DataFrame]] = _db_loader
        self.version = 0

    # ------------------------------------------------------------------ loading
    def invalidate(self) -> None:
        with self._lock:
            self._data = None

    def data(self) -> dict[str, pd.DataFrame]:
        with self._lock:
            if self._data is None or time.time() - self._loaded_at > settings.cache_ttl:
                raw = self.loader()
                self._data = self._prepare(raw)
                self._loaded_at = time.time()
                self.version += 1
            return self._data

    def t(self, name: str) -> pd.DataFrame:
        return self.data()[name]

    def _prepare(self, raw: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
        d = {k: _coerce(v.copy()) for k, v in raw.items()}
        for t in TABLES:
            d.setdefault(t, pd.DataFrame())
        if "name" in d["suppliers"].columns:
            d["suppliers"]["name"] = d["suppliers"]["name"].astype(str).str.replace(r"\s*\(sample\)", "", regex=True)
        for t, cols in DATE_COLS.items():
            for c in cols:
                if c in d[t].columns:
                    d[t][c] = pd.to_datetime(d[t][c], errors="coerce").dt.date
        for t, cols in TS_COLS.items():
            for c in cols:
                if c in d[t].columns:
                    d[t][c] = pd.to_datetime(d[t][c], errors="coerce")
        m = d["machines"]
        m["short"] = m["machine_name"].map(short_name)
        d["machines"] = m
        # numeric hygiene
        for c in ["loss_value"]:
            d["loss_events"][c] = pd.to_numeric(d["loss_events"][c], errors="coerce").fillna(0.0)
        p = d["production_log"]
        for c in ["planned_loss_min", "avail_loss_min", "perf_loss_min", "run_min", "spm", "ideal_qty", "actual_qty",
                  "scrap_qty", "good_qty", "shift_min"]:
            if c in p.columns:
                p[c] = pd.to_numeric(p[c], errors="coerce").fillna(0.0)
        # value per lost minute per machine (₹) = avg(spm x part price) on that machine
        parts = d["parts"].set_index("part_no")
        self.cfg = {r["key"]: r["value"] for _, r in d["settings"].iterrows()} if len(d["settings"]) else {}
        margin = float(self.cfg.get("contribution_margin", 0.3) or 0.3)
        if len(p):
            price = p["part_no"].map(parts["unit_price_inr"]).fillna(0).astype(float) * margin
            p["value_per_min"] = p["spm"] * price
            p["unit_price"] = price
        vpm = {}
        if len(p):
            # weighted rate per machine = contribution value of pieces made / run minutes (controller's method);
            # falls back to mean(spm x price) where a machine has no run minutes or output logged
            g = p.assign(_val=p["actual_qty"] * p["unit_price"]).groupby("machine_no").agg(val=("_val", "sum"), rm=("run_min", "sum"))
            fb = p.groupby("machine_no")["value_per_min"].mean()
            w = (g.val / g.rm).where((g.rm > 0) & (g.val > 0))
            vpm = w.fillna(fb).to_dict()
            p["value_per_min"] = p["machine_no"].map(vpm).fillna(p["value_per_min"])
        d["production_log"] = p
        rate = dict(zip(m["machine_no"], pd.to_numeric(m["hour_rate_inr"], errors="coerce").fillna(1500) / 60.0 * margin))
        self.value_per_min = {k: float(vpm.get(k, rate.get(k, 25.0))) for k in m["machine_no"]}
        self.avg_price = (p.groupby("machine_no")["unit_price"].mean().to_dict() if len(p) else {})
        self.machine_index = m.set_index("machine_no")
        s = {r["key"]: r["value"] for _, r in d["settings"].iterrows()} if len(d["settings"]) else {}
        self.cfg = s
        le = d["loss_events"]
        self.window = (min(le["prod_date"]), max(le["prod_date"])) if len(le) else (dt.date(2026, 10, 1), dt.date(2026, 10, 17))
        if len(p):   # analytics window = days that have production (loss data 1-17 Oct 2026)
            self.window = (min(p["prod_date"]), max(p["prod_date"]))
        return d

    # ------------------------------------------------------------------ helpers
    def setting(self, key: str, default: float | str) -> float | str:
        v = self.cfg.get(key)
        if v is None:
            return default
        try:
            return type(default)(v) if not isinstance(default, str) else v
        except Exception:
            return default

    def mname(self, machine_no: str) -> str:
        try:
            return str(self.machine_index.loc[machine_no, "short"])
        except Exception:
            return str(machine_no)

    def mfull(self, machine_no: str) -> str:
        try:
            return str(self.machine_index.loc[machine_no, "machine_name"])
        except Exception:
            return str(machine_no)

    def role_label(self, value, role_code: str | None = None) -> str | None:
        """Role name for a 'by' field, so people's names are never shown (older rows stored full names)."""
        try:
            roles = self.t("roles")
            if role_code is not None and isinstance(role_code, str):
                hit = roles[roles["code"] == role_code]
                if len(hit):
                    return str(hit.iloc[0]["name"])
            if value is None or (isinstance(value, float) and value != value):
                return None
            if str(value) in set(roles["name"]):
                return str(value)
            users = self.t("app_users").merge(roles[["code", "name"]], left_on="role_code", right_on="code")
            hit = users[users["full_name"] == value]
            return str(hit.iloc[0]["name"]) if len(hit) else "—"
        except Exception:
            return "—"


store = Store()


def jsonable(v):
    """Convert numpy / pandas scalars for JSON."""
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        f = float(v)
        return None if np.isnan(f) or np.isinf(f) else round(f, 4)
    if isinstance(v, float):
        return None if np.isnan(v) or np.isinf(v) else round(v, 4)
    if isinstance(v, (pd.Timestamp, dt.datetime)):
        return None if pd.isna(v) else v.isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if v is pd.NaT:
        return None
    return v


def records(df: pd.DataFrame) -> list[dict]:
    if df is None or not len(df):
        return []
    return [{k: jsonable(v) for k, v in r.items()} for r in df.to_dict("records")]


def clean(obj):
    """Recursively make any analytics payload JSON-safe (numpy, NaN, dates)."""
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [clean(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [clean(v) for v in obj.tolist()]
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return jsonable(obj)
