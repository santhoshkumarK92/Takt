"""
KERNEL seed generator
=====================
Reads the REAL Kern Liebers extracts in ./raw and produces SQL seed files:

  02_seed_master.sql      roles, users, settings, shifts, machines, loss codes, customers, parts, machine-part map
  03_seed_shopfloor.sql   REAL loss events (1-17 Oct 2026) + REAL breakdowns (Jul-Dec 2026)
  04_seed_sample.sql      SAMPLE production log, setups, tools, sales, schedules, materials, stock, POs

Rules followed
--------------
* Real data is never altered except for cleaning (date fix, code normalisation, shift derivation).
* Loss dates: the export mixes text 'MM/DD/YYYY' rows with Excel-parsed rows where day & month
  were swapped. Both resolve to 1-17 Oct 2026 (DD/MM/YYYY confirmed by Kern Liebers).
* Quality losses are stored in PIECES (confirmed by Kern Liebers); all others in minutes.
* Every generated row carries is_sample = TRUE.

Usage:  python generate_seed.py            (writes the SQL files into ../)
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
OUT = HERE.parent
RNG = np.random.default_rng(20261203)

SHIFTS = [
    # code, name, start, end, minutes, slots, production
    ("S1", "Shift 1", "06:00", "14:00", 480, "8 x 60 min", True),
    ("S2", "Shift 2", "14:00", "22:30", 510, "8 x 60 min + 22:00-22:30 (30 min)", True),
    ("S3", "Shift 3", "22:30", "06:00", 450, "22:30-23:00 (30 min) + 7 x 60 min", True),
    ("G1", "General 1", "07:00", "15:00", 480, "8 x 60 min", False),
    ("G2", "General 2", "08:30", "17:00", 510, "08:30-09:00 (30 min) + 8 x 60 min", False),
    ("G4", "General 4", "10:00", "18:00", 480, "8 x 60 min", False),
]
SHIFT_MIN = {s[0]: s[4] for s in SHIFTS}

ROLES = [
    # code, name, persona, home, pages, can_approve, accent, order
    ("admin", "Administrator", "IT / Digital team — users, settings, data health, audit",
     "admin", ["command", "oee", "losses", "breakdowns", "tools", "scrap", "forecast", "capacity",
               "inventory", "council", "ask", "voice", "admin"], True, "#A0C5E3", 1),
    ("plant_head", "Plant Head", "Losses in rupees, plant OEE, top actions for today",
     "command", ["command", "oee", "losses", "breakdowns", "tools", "scrap", "forecast", "capacity",
                 "inventory", "council", "ask"], True, "#3080C3", 2),
    ("supervisor", "Production Supervisor", "Shift OEE, losses, handover, Agent Council approvals",
     "oee", ["command", "oee", "losses", "breakdowns", "tools", "scrap", "council", "ask", "voice"], True, "#22C3A6", 3),
    ("maintenance", "Maintenance Head", "Breakdowns, MTBF / MTTR, punch & tool life",
     "breakdowns", ["command", "oee", "losses", "breakdowns", "tools", "council", "ask", "voice"], False, "#F2A541", 4),
    ("quality", "Quality Head", "Scrap, PPM, setting-scrap coach, setup memory",
     "scrap", ["command", "oee", "losses", "scrap", "council", "ask"], False, "#E5566B", 5),
    ("planning", "Planning (PPC)", "Demand forecast, capacity what-if, bottlenecks",
     "forecast", ["command", "oee", "forecast", "capacity", "inventory", "council", "ask"], False, "#8B7CF6", 6),
    ("stores", "Stores / Purchase", "Coil stock, days of cover, order-by dates",
     "inventory", ["command", "forecast", "inventory", "ask"], False, "#5BC0EB", 7),
]
USERS = [
    ("admin@kernel.demo", "Arun Prakash", "admin"),
    ("planthead@kernel.demo", "Ramesh Iyer", "plant_head"),
    ("supervisor@kernel.demo", "Kavitha Gowda", "supervisor"),
    ("maintenance@kernel.demo", "Suresh Naik", "maintenance"),
    ("quality@kernel.demo", "Deepa Hegde", "quality"),
    ("planning@kernel.demo", "Vikram Rao", "planning"),
    ("stores@kernel.demo", "Manjunath K", "stores"),
]
SETTINGS = [
    ("currency", "INR", "Currency", None, "Display currency"),
    ("value_basis", "part_price", "Lost-output valuation", None, "Lost minutes x SPM x part price x margin"),
    ("contribution_margin", "0.30", "Contribution margin on lost output", "ratio", "Share of part price counted as lost contribution"),
    ("oee_target", "0.75", "OEE target", "ratio", "Plant OEE target used for colouring and gaps"),
    ("setting_scrap_target_pcs", "15", "Setting-scrap target per setup", "pcs", "Default target before AI learns per part"),
    ("weibull_beta", "2.2", "Punch wear-out shape (beta)", None, "Weibull shape for punch life; >1 means wear-out"),
    ("tool_risk_alert", "0.25", "Tool risk alert threshold", "prob", "Probability of punch break in the NEXT SHIFT that raises a warning (critical at 1.6x)"),
    ("germany_lead_days", "70", "Lead time — Germany (sea)", "days", "Sample assumption for steel from Germany"),
    ("india_lead_days", "14", "Lead time — domestic", "days", "Sample assumption for domestic steel"),
    ("safety_days", "10", "Safety buffer", "days", "Extra days added before stock-out when computing order-by"),
    ("data_window", "2026-10-01..2026-10-17", "Shop-floor data window", None, "Loss data shared by Kern Liebers"),
]
CUSTOMERS = [
    ("C-BMW", "BMW Group", "Germany", "Automotive OEM"),
    ("C-ALV", "Autoliv", "Sweden", "Occupant safety"),
    ("C-ZFL", "ZF Lifetec", "Germany", "Occupant safety"),
    ("C-BSH", "Bosch", "Germany", "Tier-1 systems"),
    ("C-BRS", "Brose", "Germany", "Seat & door systems"),
    ("C-SCH", "Schaeffler", "Germany", "Powertrain & chassis"),
    ("C-MAH", "Mahindra", "India", "Automotive OEM"),
    ("C-TAT", "Tata AutoComp", "India", "Tier-1 systems"),
]
SUPPLIERS = [
    ("S-DE1", "Steel Mill DE-1 (sample)", "Germany", 92.5, 70),
    ("S-DE2", "Strip Steel DE-2 (sample)", "Germany", 88.0, 77),
    ("S-DE3", "Precision Strip DE-3 (sample)", "Germany", 95.0, 63),
    ("S-IN1", "Domestic Mill IN-1 (sample)", "India", 84.0, 14),
]
MATERIALS = [
    # code, desc, grade, t, w, form, origin, supplier, lead, price/kg, safety kg
    ("30010421", "C75S strip coil 3.0 x 62 mm", "C75S", 3.0, 62, "Strip coil", "Germany", "S-DE1", 70, 142, 6000),
    ("30010422", "C75S strip coil 4.0 x 80 mm", "C75S", 4.0, 80, "Strip coil", "Germany", "S-DE1", 70, 138, 7000),
    ("30010455", "16MnCr5 strip coil 5.0 x 95 mm", "16MnCr5", 5.0, 95, "Strip coil", "Germany", "S-DE2", 77, 128, 8000),
    ("30010456", "16MnCr5 strip coil 6.0 x 110 mm", "16MnCr5", 6.0, 110, "Strip coil", "Germany", "S-DE2", 77, 126, 8000),
    ("30010470", "42CrMo4 strip coil 4.5 x 72 mm", "42CrMo4", 4.5, 72, "Strip coil", "Germany", "S-DE3", 63, 155, 5000),
    ("30010488", "C60S strip coil 2.5 x 48 mm", "C60S", 2.5, 48, "Strip coil", "Germany", "S-DE3", 63, 135, 4000),
    ("30010490", "S355MC strip coil 6.0 x 120 mm", "S355MC", 6.0, 120, "Strip coil", "India", "S-IN1", 14, 82, 6000),
    ("30010495", "DC04 strip coil 3.5 x 90 mm", "DC04", 3.5, 90, "Strip coil", "India", "S-IN1", 14, 78, 4000),
    ("30020110", "C45 round bar 60 mm", "C45", None, 60, "Bar", "India", "S-IN1", 14, 74, 5000),
    ("30020115", "42CrMo4 round bar 80 mm", "42CrMo4", None, 80, "Bar", "Germany", "S-DE3", 63, 118, 4000),
]
OPERATORS = ["Ravi K", "Lokesh M", "Anil Kumar", "Prakash B", "Shivu R", "Mahesh G", "Naveen S", "Girish P",
             "Santosh H", "Harish D", "Manoj T", "Kiran V"]

FAULT_FAMILIES = [
    ("Hydraulic & leaks", r"hydraul|oil|leak|o-?ring|seal|pressure|pump"),
    ("Electrical & drives", r"drive|motor|electr|power|fuse|relay|encoder|servo|plc|hmi|sensor|cable|contactor"),
    ("Spindle & axis", r"spindle|axis|bearing|ball ?screw|turret|chuck"),
    ("Mechanical & gearbox", r"gear|belt|chain|mechan|clutch|shaft|coupling|bolt"),
    ("Heating & furnace", r"heat|furnace|burner|temperat|thermo|quench|fan"),
    ("Coolant & lubrication", r"coolant|lubric|grease|filter"),
    ("Pneumatic & air", r"pneumat|air|valve|cylinder"),
    ("Tooling", r"tool|punch|die|wheel|dress"),
]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def norm_code(c):
    if c is None or (isinstance(c, float) and math.isnan(c)):
        return None
    return re.sub(r"\s+", "", str(c)).upper()


def fix_loss_date(v) -> dt.datetime:
    """Resolve the mixed date export -> real timestamp (all 1-17 Oct 2026)."""
    if isinstance(v, str):
        m = re.match(r"(\d+)/(\d+)/(\d+)\s+(\d+):(\d+)\s*(AM|PM)", v.strip(), re.I)
        mo, d, y, h, mi, ap = m.groups()
        h = int(h) % 12 + (12 if ap.upper() == "PM" else 0)
        return dt.datetime(int(y), int(mo), int(d), h, int(mi))
    # Excel swapped day <-> month for days 1-12
    return dt.datetime(v.year, v.day, v.month, v.hour, v.minute)


def shift_of(ts: dt.datetime):
    mins = ts.hour * 60 + ts.minute
    if 360 <= mins < 840:
        return ts.date(), "S1"
    if 840 <= mins < 1350:
        return ts.date(), "S2"
    d = ts.date() if mins >= 1350 else ts.date() - dt.timedelta(days=1)
    return d, "S3"


def machine_type(name: str) -> str:
    n = name.lower()
    if "fine" in n and "blank" in n or "fineblank" in n:
        return "Fine Blanking Press"
    if "blanking" in n:
        return "Blanking Press"
    if "cnc" in n or "lathe" in n:
        return "CNC Lathe"
    if "vmc" in n:
        return "VMC"
    if "grind" in n:
        return "Grinding"
    if any(k in n for k in ["sqf", "gncf", "gnf", "furnace", "nitrex", "rohde", "temper"]):
        return "Furnace"
    if "honing" in n:
        return "Honing"
    if "wash" in n:
        return "Washing"
    if "press" in n:
        return "Press"
    if "coil" in n:
        return "Coiling"
    return "Other"


def tonnage(name: str):
    m = re.search(r"(\d{2,4})\s*-?\s*(ton|t\b)", name, re.I)
    return int(m.group(1)) if m else None


HOUR_RATE = {"Fine Blanking Press": 4200, "Blanking Press": 3600, "CNC Lathe": 1800, "VMC": 2200,
             "Grinding": 2600, "Furnace": 3000, "Press": 3000, "Honing": 1600, "Washing": 900,
             "Coiling": 2000, "Other": 1500}


def fault_family(text: str) -> str:
    t = (text or "").lower()
    for fam, pat in FAULT_FAMILIES:
        if re.search(pat, t):
            return fam
    return "Other"


def clean_str(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).strip()
    return s if s and s not in {".", "-", "nan"} else None


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------
def build() -> dict[str, pd.DataFrame]:
    mm = pd.read_excel(RAW / "Kern Machine Master.xlsx")
    lc = pd.read_excel(RAW / "Kern Loss Code Master.xlsx")
    lt = pd.read_excel(RAW / "Kern Loss Trans.xlsx")
    mp = pd.read_excel(RAW / "Machine - Part Map & SPM.xlsx")
    bd = pd.read_csv(RAW / "Breakdown.csv")

    T: dict[str, pd.DataFrame] = {}

    # ---- access -----------------------------------------------------------
    T["roles"] = pd.DataFrame(ROLES, columns=["code", "name", "persona", "home_page", "pages", "can_approve",
                                              "accent", "sort_order"])
    T["app_users"] = pd.DataFrame(USERS, columns=["email", "full_name", "role_code"])
    T["settings"] = pd.DataFrame(SETTINGS, columns=["key", "value", "label", "unit", "description"])
    T["shifts"] = pd.DataFrame(SHIFTS, columns=["code", "name", "start_time", "end_time", "duration_min",
                                                "slots", "is_production"])

    # ---- loss events (REAL) ----------------------------------------------
    lt = lt.copy()
    lt["loss_ts"] = lt["Loss Date"].apply(fix_loss_date)
    sh = lt["loss_ts"].apply(shift_of)
    lt["prod_date"] = [s[0] for s in sh]
    lt["shift_code"] = [s[1] for s in sh]
    lt["norm_code"] = lt["Loss Code"].apply(norm_code)
    lt["unit"] = np.where(lt["Category"] == "Quality", "pcs", "min")
    lt["loss_value"] = lt["Loss Mins"].fillna(0).astype(float)
    loss = pd.DataFrame({
        "cost_center": lt["Cost Center"], "machine_no": lt["Machine NO"], "category": lt["Category"],
        "loss_code": lt["Loss Code"].apply(clean_str), "norm_code": lt["norm_code"],
        "loss_desc": lt["Loss Description"].apply(clean_str), "loss_value": lt["loss_value"],
        "unit": lt["unit"], "loss_ts": lt["loss_ts"], "prod_date": lt["prod_date"],
        "shift_code": lt["shift_code"], "raw_date": lt["Loss Date"].astype(str),
    })
    loss = loss[loss["machine_no"].notna()].reset_index(drop=True)
    loss["source"] = "import"
    T["loss_events"] = loss

    tracked = set(loss["machine_no"].unique())

    # ---- machines (REAL + derived) ---------------------------------------
    m = mm.rename(columns={"Machine Name": "machine_name", "Machine No": "machine_no", "Division": "division",
                           "Cost Center": "cost_center", "Cost Center No": "cost_center_no",
                           "Is OEE Machine (Critical)": "crit"})
    m["machine_name"] = m["machine_name"].astype(str).str.strip()
    m["is_oee_critical"] = m["crit"].astype(str).str.lower().eq("yes")
    m["machine_type"] = m["machine_name"].apply(machine_type)
    m["tonnage"] = m["machine_name"].apply(tonnage)
    m["is_tracked"] = m["machine_no"].isin(tracked)
    m["oee_mode"] = np.where(~m["is_tracked"], "none",
                             np.where(m["machine_type"].eq("Furnace") | m["cost_center"].eq("Heat Treatment"),
                                      "batch", "full"))
    rate = m["machine_type"].map(HOUR_RATE).fillna(1500)
    rate = np.where(m["tonnage"].fillna(0) >= 600, 7800, np.where(m["tonnage"].fillna(0) >= 320, 4800, rate))
    m["hour_rate_inr"] = rate
    m["spm_is_sample"] = False
    m = m.drop_duplicates("machine_no")
    T["machines"] = m[["machine_no", "machine_name", "division", "cost_center", "cost_center_no", "is_oee_critical",
                       "machine_type", "tonnage", "is_tracked", "oee_mode", "hour_rate_inr", "spm_is_sample"]].copy()
    mname = dict(zip(m["machine_no"], m["machine_name"]))
    mcc = dict(zip(m["machine_no"], m["cost_center"]))

    # ---- loss codes (REAL) ------------------------------------------------
    lc2 = pd.DataFrame({
        "loss_code": lc["Loss Code"].astype(str).str.strip(),
        "norm_code": lc["Loss Code"].apply(norm_code),
        "description": lc["Loss Desctipion"].astype(str).str.strip(),
        "category": lc["Category"].astype(str).str.strip(),
        "cost_center": lc["Cost Center"].astype(str).str.strip(),
        "is_active": lc["Is Active"].astype(str).str.lower().eq("yes"),
    }).drop_duplicates(["cost_center", "loss_code", "description"])
    T["loss_codes"] = lc2

    # ---- parts + machine map (REAL; commercial = SAMPLE) -------------------
    mp = mp.copy()
    mp["part_no"] = mp["Part No"].astype(str).str.strip()
    mp["machine_no"] = mp["Machine N0"].astype(str).str.strip()
    mp["spm"] = mp["SPM"].fillna(0).astype(float)
    mp = mp.drop_duplicates(["machine_no", "part_no"])
    parts = (mp.groupby("part_no").agg(part_desc=("Part Desc", "first"), cost_center=("Cost Center", "first"))
             .reset_index())
    parts["part_desc"] = parts["part_desc"].astype(str).str.strip()

    # sample: extra mappings for the two presses that have no SPM in the map
    fb_group = ["3088-S-00201706", "3088-S-00201902", "3088-S-00202466", "3088-S-00203471", "3088-S-00200881"]
    fb_parts = (mp[mp.machine_no.isin(fb_group) & (mp.spm > 0)].groupby("part_no").size()
                .sort_values(ascending=False).index.tolist())
    mori, seyi = "3088-S-00203151", "3088-S-00200442"
    extra = []
    for p in fb_parts[40:44]:
        extra.append({"machine_no": mori, "part_no": p, "spm": 22.0, "Cost Center": "Stamping-1", "is_sample": True})
    for p in fb_parts[44:48]:
        extra.append({"machine_no": seyi, "part_no": p, "spm": 45.0, "Cost Center": "Stamping-1", "is_sample": True})
    T["machines"].loc[T["machines"].machine_no.isin([mori, seyi]), "spm_is_sample"] = True

    mpar = mp[["machine_no", "part_no", "spm", "Cost Center"]].copy()
    mpar["is_sample"] = False
    mpar = pd.concat([mpar, pd.DataFrame(extra)], ignore_index=True)
    mpar = mpar.rename(columns={"Cost Center": "cost_center"})

    # ---- choose the primary (active) parts per tracked OEE machine ----------
    full_machines = T["machines"][T["machines"].oee_mode.eq("full")].machine_no.tolist()
    primary: dict[str, list[str]] = {}
    used: set[str] = set()

    def pick(machine, n):
        cands = mpar[(mpar.machine_no == machine) & (mpar.spm > 0)].sort_values("part_no")
        cands = [p for p in cands.part_no if p not in used]
        # deterministic but spread out
        step = max(1, len(cands) // (n + 1))
        out = cands[::step][:n] if cands else []
        used.update(out)
        return out

    order = [mori, seyi] + [x for x in full_machines if x not in (mori, seyi)]
    for mc in order:
        nparts = {"Stamping-1": 4, "Stamping-2": 2, "SMG": 3}.get(mcc.get(mc, ""), 2)
        if mc in (mori, seyi):
            nparts = 3
        primary[mc] = pick(mc, nparts)
    mpar["is_primary"] = [p in primary.get(mc, []) for mc, p in zip(mpar.machine_no, mpar.part_no)]
    T["machine_parts"] = mpar[["machine_no", "part_no", "spm", "cost_center", "is_primary", "is_sample"]]

    active = sorted({p for v in primary.values() for p in v})
    prim_machine = {p: mc for mc, ps in primary.items() for p in ps}
    spm_of = {(r.machine_no, r.part_no): r.spm for r in mpar.itertuples()}

    # sample commercial fields
    cc_price = {"Stamping-1": (4, 28), "Stamping-2": (120, 420), "SMG": (3, 20), "Heat Treatment": (1, 6)}
    cc_wt = {"Stamping-1": (0.012, 0.14), "Stamping-2": (0.25, 1.4), "SMG": (0.01, 0.12), "Heat Treatment": (0.01, 0.05)}
    parts["unit_price_inr"] = [round(float(RNG.uniform(*cc_price.get(c, (5, 50)))), 2) for c in parts.cost_center]
    parts["net_weight_kg"] = [round(float(RNG.uniform(*cc_wt.get(c, (0.01, 0.1)))), 4) for c in parts.cost_center]
    parts["is_active"] = parts.part_no.isin(active)
    # customers for active parts (BMW gets a strong share of fine-blanked parts)
    cust_codes = [c[0] for c in CUSTOMERS]
    weights = np.array([0.24, 0.14, 0.12, 0.12, 0.1, 0.1, 0.1, 0.08])
    parts["customer_code"] = None
    for p in active:
        parts.loc[parts.part_no == p, "customer_code"] = RNG.choice(cust_codes, p=weights)
    T["parts"] = parts[["part_no", "part_desc", "cost_center", "customer_code", "unit_price_inr", "net_weight_kg",
                        "is_active"]]
    T["customers"] = pd.DataFrame(CUSTOMERS, columns=["code", "name", "country", "segment"])
    price = dict(zip(parts.part_no, parts.unit_price_inr))

    # ---- SAMPLE production log, built on the REAL losses ---------------------
    days = pd.date_range("2026-10-01", "2026-10-17").date
    agg = (loss.groupby(["machine_no", "prod_date", "shift_code", "category"])["loss_value"].sum()
           .unstack("category").fillna(0))
    logged = set(agg.index)
    # changeover signals (REAL) -> part switches
    chg = loss[loss.norm_code.isin(["A06.1", "A06.5", "A05.1"]) |
               loss.loss_desc.fillna("").str.contains("order changeover|part changeover", case=False)]
    chg_keys = set(zip(chg.machine_no, chg.prod_date, chg.shift_code))

    # day-level totals for sparsely-logged machines (they log a day's losses in one go)
    agg_day = (loss.groupby(["machine_no", "prod_date", "category"])["loss_value"].sum()
               .unstack("category").fillna(0))
    rows = []
    for mc in full_machines:
        cov = sum(1 for k in logged if k[0] == mc)
        always_on = cov >= 0.5 * len(days) * 3
        logged_days = {k[1] for k in logged if k[0] == mc}
        plist = primary.get(mc) or []
        if not plist:
            continue
        pidx = 0
        carry = {"Planned": 0.0, "Availability": 0.0, "Performance": 0.0}
        carry_age = 0
        since_switch = 0
        for d in days:
            if not always_on and d not in logged_days:
                continue
            for s in ("S1", "S2", "S3"):
                key = (mc, d, s)
                smin = SHIFT_MIN[s]
                if always_on:
                    has = key in logged
                    r = agg.loc[key] if has else None
                    share = 1.0
                else:
                    has = True
                    r = agg_day.loc[(mc, d)]
                    share = smin / 1440.0
                if has:
                    pl = float(r.get("Planned", 0)) * share + carry["Planned"]
                    av = float(r.get("Availability", 0)) * share + carry["Availability"]
                    pf = float(r.get("Performance", 0)) * share + carry["Performance"]
                    q = float(r.get("Quality", 0)) * share
                    src = "real"
                else:
                    pl = 30.0 + carry["Planned"]
                    av = float(RNG.uniform(15, 70)) + carry["Availability"]
                    pf = float(RNG.uniform(10, 45)) + carry["Performance"]
                    q = 0.0
                    src = "sample"
                # spill beyond-shift losses (long NPD trials, maintenance) into at most 2 following shifts
                carry = {"Planned": 0.0, "Availability": 0.0, "Performance": 0.0}
                cap = smin * 0.98
                if pl > cap:
                    carry["Planned"] = pl - cap; pl = cap
                rem = cap - pl
                if av > rem:
                    carry["Availability"] = av - rem; av = rem
                rem2 = max(0.0, (cap - pl - av) * 0.6)
                if pf > rem2:
                    carry["Performance"] = pf - rem2; pf = rem2
                carry_age = carry_age + 1 if any(v > 0 for v in carry.values()) else 0
                if carry_age > 2:
                    carry = {"Planned": 0.0, "Availability": 0.0, "Performance": 0.0}; carry_age = 0
                run = smin - pl - av
                part = plist[pidx % len(plist)]
                spm = float(spm_of.get((mc, part), 0) or 0)
                if spm <= 0:
                    continue
                ideal = int(math.floor(run * spm))
                micro = float(RNG.uniform(0.95, 0.995))
                actual = min(ideal, int(round(max(0.0, (run - pf) * spm * micro))))
                scrap = min(int(round(q)), actual)
                rows.append({
                    "prod_date": d, "shift_code": s, "machine_no": mc, "part_no": part, "shift_min": smin,
                    "planned_loss_min": round(pl, 2), "avail_loss_min": round(av, 2), "perf_loss_min": round(pf, 2),
                    "run_min": round(run, 2), "spm": spm, "ideal_qty": ideal,
                    "actual_qty": actual, "scrap_qty": scrap, "good_qty": actual - scrap,
                    "loss_source": src,
                })
                since_switch += 1
                if key in chg_keys or since_switch >= 9:
                    pidx += 1
                    since_switch = 0
    prod = pd.DataFrame(rows)
    T["production_log"] = prod

    # ---- SAMPLE setup records tied to REAL setting-scrap (Q03) -------------
    q03 = loss[loss.norm_code.eq("Q03")].groupby(["machine_no", "prod_date", "shift_code"])["loss_value"].sum()
    chg_min = loss[loss.norm_code.isin(["A06.1", "A06.5", "A05.13", "A05.1"])] \
        .groupby(["machine_no", "prod_date", "shift_code"])["loss_value"].sum()
    pmap = {(r.machine_no, r.prod_date, r.shift_code): r.part_no for r in prod.itertuples()}
    setups = []
    for (mc, d, s), pcs in q03[q03 > 0].items():
        part = pmap.get((mc, d, s))
        if part is None:
            plist = primary.get(mc) or [None]
            part = plist[0]
        quality = max(0.0, 1 - min(pcs, 80) / 80)   # low scrap -> params near optimum
        jitter = lambda base, spread: round(base + (1 - quality) * float(RNG.uniform(-spread, spread)), 2)
        params = {
            "feed_pitch_mm": jitter(42.0, 1.6), "counter_pressure_kN": jitter(180, 35),
            "v_ring_force_kN": jitter(320, 60), "strip_lubrication": RNG.choice(["Spray 2", "Spray 3", "Roller"]),
            "stroke_rate_spm": jitter(30, 6), "guide_gap_mm": jitter(0.10, 0.06),
            "first_off_check": RNG.choice(["CMM", "Vision + gauge", "Height gauge"]),
        }
        setups.append({
            "machine_no": mc, "part_no": part, "prod_date": d, "shift_code": s,
            "operator": RNG.choice(OPERATORS), "setting_scrap_pcs": int(pcs),
            "setup_min": float(chg_min.get((mc, d, s), 0)) or None, "params": json.dumps(params),
            "notes": None,
        })
    T["setup_records"] = pd.DataFrame(setups)

    # ---- SAMPLE tools -------------------------------------------------------
    tools = []
    for mc, plist in primary.items():
        mt = T["machines"].set_index("machine_no").loc[mc, "machine_type"]
        for p in plist:
            if mt in ("Fine Blanking Press", "Blanking Press"):
                ttype, nominal = "Fine-blanking punch & die set", int(RNG.integers(140, 220)) * 1000
            elif mt == "Grinding":
                ttype, nominal = "Grinding wheel pair", int(RNG.integers(300, 500)) * 1000
            else:
                ttype, nominal = "Cutting insert set", int(RNG.integers(8, 16)) * 1000
            tools.append({"tool_id": f"T-{p.replace(' ', '')[:18]}-{mc[-4:]}", "machine_no": mc, "part_no": p,
                          "tool_type": ttype, "nominal_life_strokes": nominal,
                          "strokes_at_window_start": int(nominal * float(RNG.uniform(0.05, 0.55))),
                          "last_regrind_date": dt.date(2026, 9, int(RNG.integers(10, 29)))})
    T["tools"] = pd.DataFrame(tools)

    # ---- REAL breakdowns ----------------------------------------------------
    b = bd.copy()
    b.columns = [c.strip() for c in b.columns]
    b["start_ts"] = pd.to_datetime(b["StartDateTime"], errors="coerce")
    b["end_ts"] = pd.to_datetime(b["EndDateTime1"], errors="coerce")
    b["shift_code"] = [shift_of(t.to_pydatetime())[1] if pd.notna(t) else None for t in b["start_ts"]]
    text = (b["Problem Description"].fillna("") + " " + b["Potential Cause"].fillna("") + " " +
            b["Corrective Action"].fillna(""))
    brk = pd.DataFrame({
        "issue_id": b["Issue_ID"], "machine_no": b["Machine No"], "machine_name": b["Machine Name"].astype(str).str.strip(),
        "division": b["Division"], "cost_center": b["Cost Center"], "breakdown_type": b["Breakdown Type"],
        "is_major": b["Breakdown Type"].fillna("").str.contains("Major"), "start_ts": b["start_ts"],
        "end_ts": b["end_ts"], "duration_min": b["Sum of Duration"].fillna(0).astype(int),
        "shift_code": b["shift_code"], "problem": b["Problem Description"].apply(clean_str),
        "potential_cause": b["Potential Cause"].apply(clean_str),
        "corrective_action": b["Corrective Action"].apply(clean_str),
        "preventive_action": b["Preventive Action"].apply(clean_str), "status": b["Status"].apply(clean_str),
        "fault_family": text.apply(fault_family),
    }).drop_duplicates("issue_id")
    T["breakdowns"] = brk

    # ---- SAMPLE sales history (24 months) + schedules ----------------------
    # calibrate demand with the SAME capacity formula the backend uses (real OEE + planned time per machine)
    base_m = {}
    for mc_, gm in prod.groupby("machine_no"):
        ppt = float((gm.shift_min - gm.planned_loss_min).sum())
        ideal_ = float((gm.run_min * gm.spm).sum())
        a_ = gm.run_min.sum() / ppt if ppt else 0.6
        p_ = min(1.0, gm.actual_qty.sum() / ideal_) if ideal_ else 0.8
        q_ = gm.good_qty.sum() / gm.actual_qty.sum() if gm.actual_qty.sum() else 1
        ndays = gm.prod_date.nunique() or 1
        base_m[mc_] = {"oee": float(a_ * p_ * q_) or 0.6,
                       "ppd": min(600.0, float(gm.planned_loss_min.sum()) / ndays)}
    season = {1: 1.02, 2: 1.0, 3: 1.08, 4: 0.95, 5: 1.0, 6: 1.02, 7: 1.0, 8: 0.9, 9: 1.05, 10: 1.04, 11: 1.0, 12: 0.88}
    util_target = {mc: float(RNG.uniform(0.55, 0.78)) for mc in primary}
    util_target["3088-S-00201706"] = 0.86     # MFA-1 tight: BMW +20% tips it over
    util_target[mori] = 0.9                   # 650T Mori tight
    months = pd.date_range("2024-12-01", "2026-11-01", freq="MS")
    cust_of = dict(zip(parts.part_no, parts.customer_code))
    sales = []
    base_of = {}
    for p in active:
        mc = prim_machine[p]
        spm = float(spm_of.get((mc, p), 0))
        bm = base_m.get(mc, {"oee": 0.6, "ppd": 90.0})
        cap_month = 26.4 * (1440 - bm["ppd"]) * spm * bm["oee"]
        base = cap_month * util_target[mc] / max(1, len(primary[mc]))
        base_of[p] = base
        growth = 0.015 if cust_of[p] == "C-BMW" else float(RNG.uniform(-0.002, 0.009))
        for i, mo in enumerate(months):
            # series ends ~at today's level so the forecast continues smoothly
            level = base * (1 + growth) ** (i - len(months) + 1)
            qty = level * season[mo.month] * float(RNG.normal(1, 0.055))
            qty = int(max(0, round(qty, -2)))
            sales.append({"month": mo.date(), "customer_code": cust_of[p], "part_no": p, "qty": qty,
                          "value_inr": round(qty * price[p], 2)})
    T["sales_history"] = pd.DataFrame(sales)

    sched = []
    for p in active:
        for k, mo in enumerate(pd.date_range("2026-12-01", "2027-02-01", freq="MS")):
            frac = [1.0, 0.75, 0.45][k]
            qty = base_of[p] * season[mo.month] * (1.04 if cust_of[p] == "C-BMW" else 1.0) * float(RNG.normal(1, 0.05))
            sched.append({"month": mo.date(), "customer_code": cust_of[p], "part_no": p,
                          "qty": int(round(qty * frac, -2)), "firmness": "firm" if k == 0 else "planned"})
    T["customer_schedules"] = pd.DataFrame(sched)

    # ---- SAMPLE materials, BOM, stock, POs ----------------------------------
    T["suppliers"] = pd.DataFrame(SUPPLIERS, columns=["code", "name", "country", "otif_pct", "avg_lead_days"])
    mat = pd.DataFrame(MATERIALS, columns=["material_code", "description", "grade", "thickness_mm", "width_mm", "form",
                                           "origin_country", "supplier_code", "lead_time_days", "price_inr_per_kg",
                                           "safety_stock_kg"])
    T["materials"] = mat
    strip = [m_[0] for m_ in MATERIALS if m_[5] == "Strip coil"]
    bars = [m_[0] for m_ in MATERIALS if m_[5] == "Bar"]
    bom = []
    rr_strip = {"i": 0}
    rr_bar = {"i": 0}
    for p in active:
        cc = parts.set_index("part_no").loc[p, "cost_center"]
        if cc == "SMG":
            continue                        # grinding uses fine-blanked WIP, not coil
        wt = float(parts.set_index("part_no").loc[p, "net_weight_kg"])
        if cc == "Stamping-2":
            matc = bars[rr_bar["i"] % len(bars)]; rr_bar["i"] += 1; gross = wt * float(RNG.uniform(1.35, 1.6))
        else:
            matc = strip[rr_strip["i"] % len(strip)]; rr_strip["i"] += 1
            gross = wt * float(RNG.uniform(1.25, 1.5))   # fine-blanking web scrap
        bom.append({"part_no": p, "material_code": str(matc), "gross_kg_per_pc": round(gross, 5)})
    T["part_materials"] = pd.DataFrame(bom)

    # monthly consumption per material (from schedules) -> set stock to create a story
    bomdf = T["part_materials"]
    dec = T["customer_schedules"][T["customer_schedules"].month == dt.date(2026, 12, 1)]
    cons = dec.merge(bomdf, on="part_no")
    cons["kg"] = cons.qty * cons.gross_kg_per_pc
    per_mat = cons.groupby("material_code")["kg"].sum().to_dict()
    cover_days = [18, 26, 34, 41, 55, 68, 92, 125, 48, 150]
    stock, pos = [], []
    today = dt.date(2026, 12, 3)
    for i, r in enumerate(mat.itertuples()):
        daily = per_mat.get(r.material_code, 0) / 31 or 120.0
        days_c = cover_days[i % len(cover_days)]
        on_hand = round(daily * days_c, -1)
        coil_kg = 1800 if r.form == "Strip coil" else 900
        stock.append({"material_code": r.material_code, "on_hand_kg": on_hand,
                      "coils": max(1, int(on_hand // coil_kg)), "as_of": today})
        if i % 3 != 2:
            od = today - dt.timedelta(days=int(RNG.integers(10, 50)))
            eta = od + dt.timedelta(days=int(r.lead_time_days))
            pos.append({"po_no": f"45000{1200 + i}", "material_code": r.material_code, "supplier_code": r.supplier_code,
                        "qty_kg": round(daily * 30, -2), "order_date": od, "eta_date": eta,
                        "status": "In transit" if (eta - today).days < 30 else "Open"})
    T["material_stock"] = pd.DataFrame(stock)
    T["purchase_orders"] = pd.DataFrame(pos)
    return T


# ---------------------------------------------------------------------------
# SQL writer
# ---------------------------------------------------------------------------
def sql_lit(v):
    if v is None:
        return "NULL"
    if isinstance(v, float) and math.isnan(v):
        return "NULL"
    if isinstance(v, (np.bool_, bool)):
        return "TRUE" if bool(v) else "FALSE"
    if isinstance(v, (np.integer,)):
        return str(int(v))
    if isinstance(v, (np.floating,)):
        return "NULL" if math.isnan(float(v)) else repr(round(float(v), 4))
    if isinstance(v, (int,)):
        return str(v)
    if isinstance(v, float):
        return repr(round(v, 4))
    if isinstance(v, (list, tuple)):
        return "ARRAY[" + ",".join(sql_lit(x) for x in v) + "]::TEXT[]"
    if isinstance(v, pd.Timestamp):
        if pd.isna(v):
            return "NULL"
        return "'" + v.strftime("%Y-%m-%d %H:%M:%S") + "'"
    if isinstance(v, dt.datetime):
        return "'" + v.strftime("%Y-%m-%d %H:%M:%S") + "'"
    if isinstance(v, dt.date):
        return "'" + v.isoformat() + "'"
    if v is pd.NaT:
        return "NULL"
    s = str(v).replace("'", "''")
    return "'" + s + "'"


def inserts(table: str, df: pd.DataFrame, cols: list[str], batch: int = 400) -> str:
    out = []
    df = df[cols]
    recs = df.astype(object).where(pd.notna(df), None).values.tolist()
    for i in range(0, len(recs), batch):
        chunk = recs[i:i + batch]
        vals = ",\n".join("(" + ",".join(sql_lit(v) for v in r) + ")" for r in chunk)
        out.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES\n{vals};")
    return "\n".join(out) + "\n"


def write_sql(T):
    head = "SET search_path TO kernel, public;\n\n"
    master = [
        ("roles", ["code", "name", "persona", "home_page", "pages", "can_approve", "accent", "sort_order"]),
        ("app_users", ["email", "full_name", "role_code"]),
        ("settings", ["key", "value", "label", "unit", "description"]),
        ("shifts", ["code", "name", "start_time", "end_time", "duration_min", "slots", "is_production"]),
        ("machines", ["machine_no", "machine_name", "division", "cost_center", "cost_center_no", "is_oee_critical",
                      "machine_type", "tonnage", "is_tracked", "oee_mode", "hour_rate_inr", "spm_is_sample"]),
        ("loss_codes", ["loss_code", "norm_code", "description", "category", "cost_center", "is_active"]),
        ("customers", ["code", "name", "country", "segment"]),
        ("parts", ["part_no", "part_desc", "cost_center", "customer_code", "unit_price_inr", "net_weight_kg", "is_active"]),
        ("machine_parts", ["machine_no", "part_no", "spm", "cost_center", "is_primary", "is_sample"]),
    ]
    shop = [
        ("loss_events", ["cost_center", "machine_no", "category", "loss_code", "norm_code", "loss_desc", "loss_value",
                         "unit", "loss_ts", "prod_date", "shift_code", "source", "raw_date"]),
        ("breakdowns", ["issue_id", "machine_no", "machine_name", "division", "cost_center", "breakdown_type", "is_major",
                        "start_ts", "end_ts", "duration_min", "shift_code", "problem", "potential_cause",
                        "corrective_action", "preventive_action", "status", "fault_family"]),
    ]
    sample = [
        ("production_log", ["prod_date", "shift_code", "machine_no", "part_no", "shift_min", "planned_loss_min",
                            "avail_loss_min", "perf_loss_min", "run_min", "spm", "ideal_qty", "actual_qty",
                            "scrap_qty", "good_qty", "loss_source"]),
        ("setup_records", ["machine_no", "part_no", "prod_date", "shift_code", "operator", "setting_scrap_pcs",
                           "setup_min", "params", "notes"]),
        ("tools", ["tool_id", "machine_no", "part_no", "tool_type", "nominal_life_strokes", "strokes_at_window_start",
                   "last_regrind_date"]),
        ("sales_history", ["month", "customer_code", "part_no", "qty", "value_inr"]),
        ("customer_schedules", ["month", "customer_code", "part_no", "qty", "firmness"]),
        ("suppliers", ["code", "name", "country", "otif_pct", "avg_lead_days"]),
        ("materials", ["material_code", "description", "grade", "thickness_mm", "width_mm", "form", "origin_country",
                       "supplier_code", "lead_time_days", "price_inr_per_kg", "safety_stock_kg"]),
        ("part_materials", ["part_no", "material_code", "gross_kg_per_pc"]),
        ("material_stock", ["material_code", "on_hand_kg", "coils", "as_of"]),
        ("purchase_orders", ["po_no", "material_code", "supplier_code", "qty_kg", "order_date", "eta_date", "status"]),
    ]
    files = {
        "02_seed_master.sql": ("Master data — roles, demo users, settings, shifts (REAL), machines (REAL), "
                               "loss codes (REAL), parts & SPM map (REAL; prices/customers SAMPLE)", master),
        "03_seed_shopfloor.sql": ("Shop-floor transactions — loss events 1-17 Oct 2026 (REAL), "
                                  "breakdowns Jul-Dec 2026 (REAL)", shop),
        "04_seed_sample.sql": ("SAMPLE data — production log (derived from REAL losses x REAL SPM), setups, tools, "
                               "sales, schedules, materials, stock, purchase orders", sample),
    }
    for fname, (title, tables) in files.items():
        parts_sql = [f"-- KERNEL · {fname}\n-- {title}\n-- Generated by database/generator/generate_seed.py\n", head,
                     "BEGIN;\n"]
        for t, cols in tables:
            parts_sql.append(f"\n-- {t}: {len(T[t])} rows\n")
            parts_sql.append(inserts(t, T[t], cols))
        parts_sql.append("\nCOMMIT;\n")
        (OUT / fname).write_text("".join(parts_sql), encoding="utf-8")
        print(f"wrote {fname}: " + ", ".join(f"{t}={len(T[t])}" for t, _ in tables))


if __name__ == "__main__":
    write_sql(build())
