"""My Brief: the Morning Brief as "The KERN LIEBERS Times", one edition per role.

Every role reads the same six sections, each filled with that role's own content:
  lead      : the lead story (their best bright spot) and an editor's note: what went well first,
              then the opportunity, then what needs them (GPT-4.1 when configured, template otherwise)
  figures   : four front-page numbers for this role, each with a small trend and the page behind it
  bright    : bright spots: what went well in their area
  chart     : one main picture (plant head: where the value goes; other roles: their own breakdown)
  decide    : decisions they sign (approvers), work they own today (other roles), system upkeep (admin)
  forecast  : what to keep an eye on in the next 72 hours, each naming who or what it would hit
  asks      : questions they are likely to ask next

Money is framed as value to win back, never as "lost". No calendar dates are shown: the demo runs on
mock data, so periods are relative ("last shift", "lately"). Every number comes from the models behind
the other pages.
"""
from __future__ import annotations

import datetime as dt

from .. import actions as act
from ..config import settings
from ..llm import polish
from ..store import store
from .common import memo

# what each role reads: plan actions they own, bright-spot pages, the four figures, main chart and risks
# Every fact has ONE home on the page: the dial owns its metric, the editor's note only explains the dial and the
# opportunity (no machine or coil names), figures never repeat the dial, and the forecast skips anything already
# on the decision list.
ROLE = {
    "plant_head": {"acts": None, "wins": None, "gauge": "oee", "figures": ["recovered", "breakdowns", "scrap", "schedules"],
                   "chart": "money", "risks": ["tools", "coils", "capacity", "customers", "breakdowns", "machines"]},
    "supervisor": {"acts": {"regrind", "pm", "move", "first_off"}, "wins": {"oee", "losses", "scrap"}, "gauge": "shift_oee",
                   "figures": ["below_target", "log_gaps", "breakdowns", "quality"],
                   "chart": "shift", "risks": ["tools", "machines", "breakdowns", "repeats"]},
    "maintenance": {"acts": {"regrind", "pm"}, "wins": {"losses", "oee"}, "gauge": "availability",
                    "figures": ["breakdowns", "mttr", "repeats", "punch"],
                    "chart": "faults", "risks": ["tools", "breakdowns", "repeats", "machines"]},
    "quality": {"acts": {"first_off"}, "wins": {"scrap"}, "gauge": "quality", "figures": ["ppm", "scrap", "setups", "punch"],
                "chart": "scrap", "risks": ["setups", "tools", "machines", "breakdowns"]},   # the chart already ranks scrap by press
    "planning": {"acts": {"move", "sunday", "pr"}, "wins": {"inventory"}, "gauge": "load",
                 "figures": ["overload", "schedules", "demand"],
                 "chart": "load", "risks": ["capacity", "customers", "coils", "suppliers"]},
    "stores": {"acts": {"pr"}, "wins": {"inventory"}, "gauge": "coils", "figures": ["cover", "cash", "otif", "demand"],
               "chart": "cover", "risks": ["coils", "suppliers", "customers"]},
    "admin": {"acts": set(), "wins": set(), "gauge": "coded", "figures": ["records", "agents", "users", "voice"],
              "chart": "logging", "risks": []},   # admin's gaps are already its to-do list; nothing to repeat as a forecast
}

ASKS = {
    "plant_head": ["Where is the most value to win back?", "Which press should I worry about this week?", "What did the agents do overnight?"],
    "supervisor": ["Give me the shift handover", "Which presses are below target right now?", "Why did CNC Doosan-1 drop?"],
    "maintenance": ["Which punch will break next?", "What fixed the hydraulic leak last time?", "Raise a work order for MFA-1"],
    "quality": ["Which setups made the most scrap?", "Show the best setup recipe for MFA-1", "Where is scrap rising?"],
    "planning": ["Can we take 20% more BMW volume?", "Which customer's schedule is least reliable?", "Which presses are overloaded?"],
    "stores": ["Order the coil most likely to run out", "Which supplier is late most often?", "How much cash is locked in coil?"],
    "admin": ["How many loss entries are uncoded?", "What did agents do automatically?", "Which users logged in today?"],
}

CHART_PAGE = {"money": "losses", "shift": "oee", "faults": "breakdowns", "scrap": "scrap", "load": "capacity",
              "cover": "inventory", "logging": "trust"}
ACT_PAGE = {"pr": "inventory", "first_off": "scrap", "move": "capacity", "sunday": "capacity", "regrind": "tools", "pm": "breakdowns"}
SHIFT_NAME = {"S1": "Morning shift", "S2": "Afternoon shift", "S3": "Night shift"}


# ------------------------------------------------------------------------------------------- formatting
def _inr(v: float) -> str:
    v = abs(float(v or 0))
    return f"₹{v/1e7:.2f} Cr" if v >= 1e7 else f"₹{v/1e5:.1f} L" if v >= 1e5 else f"₹{v/1e3:.1f} K" if v >= 1e3 else f"₹{v:,.0f}"


def _pct(v: float, d: int = 0) -> str:
    return f"{float(v) * 100:.{d}f}%"


def _n(v: float) -> str:
    return f"{float(v or 0):,.0f}"


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:  # noqa: BLE001 — one missing model must never blank the whole brief
        return default


def _names(xs, n: int = 2) -> str:
    xs = sorted(xs)
    if not xs:
        return ""
    return ", ".join(xs[:n]) + (f" +{len(xs) - n}" if len(xs) > n else "")


def _lc(s: str) -> str:
    """Lower-case the first letter inside a sentence, but never a code or name like 'FB 650T' or 'C75S'."""
    s = str(s or "")
    return s[:1].lower() + s[1:] if len(s) > 1 and s[1].islower() else s


def _short(text: str, n: int = 28) -> str:
    s = str(text or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


# ------------------------------------------------------------------------------------------- shared facts
@memo
def _facts() -> dict:
    """Everything the briefs need, computed once per data version and shared by all roles."""
    from . import pulse, wins as wins_mod
    from .council import council
    from .foresee import coil_risk, truth_index
    from .plant import command
    from .quality import breakdowns, scrap
    from .tools import tool_life
    from .voice import nudges

    cmd = command()
    return {
        "cmd": cmd, "wins": _safe(wins_mod.wins, {"items": [], "momentum": {}}), "unusual": _safe(pulse.unusual, []),
        "council": _safe(council, {"agents": [], "plan": [], "simulation": {}}), "tools": _safe(tool_life, {"machines": []}),
        "coil": _safe(coil_risk, {"materials": [], "suppliers": [], "cash_locked_inr": 0}),
        "truth": _safe(truth_index, {"customers": []}), "bd": _safe(breakdowns, {"kpis": {}, "machines": [], "monthly": [], "repeats": [], "families": []}),
        "scrap": _safe(scrap, {"kpis": {}, "daily": [], "by_machine": [], "coach": {"rows": []}}),
        "nudges": _safe(nudges, []), "capacity": _safe(_capacity, {"machines": [], "months": [], "suggestions": []}),
        "replay": _safe(pulse.replay, {"frames": [], "shifts": []}), "links": _safe(_links, {"machine": {}, "material": {}}),
        "sankey": _safe(pulse.sankey, None), "shift": _safe(_last_shift, None),
    }


def _links() -> dict:
    """Who depends on whom: press → customers it makes parts for, coil → presses and customers that use it."""
    cust = store.t("customers").set_index("code")["name"].to_dict()
    pc: dict[str, set] = {}
    for r in store.t("customer_schedules")[["part_no", "customer_code"]].drop_duplicates().itertuples():
        pc.setdefault(str(r.part_no), set()).add(str(cust.get(r.customer_code, r.customer_code)).replace(" Group", ""))
    mp = store.t("machine_parts")[["machine_no", "part_no"]].drop_duplicates()
    machine: dict[str, dict] = {}
    part_machines: dict[str, set] = {}
    for r in mp.itertuples():
        e = machine.setdefault(r.machine_no, {"parts": set(), "customers": set()})
        e["parts"].add(str(r.part_no))
        e["customers"] |= pc.get(str(r.part_no), set())
        part_machines.setdefault(str(r.part_no), set()).add(r.machine_no)
    material: dict[str, dict] = {}
    for r in store.t("part_materials")[["part_no", "material_code"]].drop_duplicates().itertuples():
        e = material.setdefault(str(r.material_code), {"parts": set(), "machines": set(), "customers": set()})
        e["parts"].add(str(r.part_no))
        e["machines"] |= part_machines.get(str(r.part_no), set())
        e["customers"] |= pc.get(str(r.part_no), set())
    return {"machine": machine, "material": material}


def _capacity() -> dict:
    from .planning import capacity
    return capacity()


def _last_shift() -> dict | None:
    """The latest shift with production: OEE per press, and its downtime by cause."""
    from .pulse import replay
    frames = replay().get("frames") or []
    if not frames:
        return None
    le = store.t("loss_events")
    allmin = le[(le.unit == "min") & (le.category != "Planned")]
    per = allmin.groupby([allmin.prod_date.astype(str), allmin.shift_code]).loss_value.sum()
    avg = float(per.mean()) if len(per) else 0.0
    # the latest fully logged shift: a shift whose log is still filling in (or silent) would mislead
    idx = next((i for i in range(len(frames) - 1, -1, -1)
                if float(per.get((str(frames[i]["date"]), frames[i]["shift"]), 0)) >= 0.3 * avg), len(frames) - 1)
    last = frames[idx]
    down = allmin[(allmin.prod_date.astype(str) == str(last["date"])) & (allmin.shift_code == last["shift"])]
    causes = (down.assign(desc=down.loss_desc.fillna("Uncoded").astype(str).str.strip())
              .groupby("desc").loss_value.sum().sort_values(ascending=False))
    prev = [fr["oee"] for fr in frames[max(0, idx - 6):idx] if fr.get("oee") is not None]
    return {"shift": last["shift"], "oee": last.get("oee"), "m": last.get("m") or {},
            "prev_avg": sum(prev) / len(prev) if prev else None, "series": [fr["oee"] for fr in frames[max(0, idx - 8):idx + 1] if fr.get("oee") is not None],
            "down_min": float(down.loss_value.sum()), "avg_min": avg,
            "causes": [{"label": str(k), "value": float(v)} for k, v in causes.head(6).items()]}


# ------------------------------------------------------------------------------------------- figures
def _fig(key, label, value, sub, tone="info", delta=None, delta_good=None, spark=None, spark_kind="line", target=None,
         page=None, params=None) -> dict:
    return {"key": key, "label": label, "value": value, "sub": sub, "tone": tone, "delta": delta, "delta_good": delta_good,
            "spark": [round(float(x), 4) for x in (spark or []) if x is not None], "spark_kind": spark_kind, "target": target,
            "page": page, "params": params or {}}


def _figure(key: str, f: dict, ctx: dict) -> dict | None:
    k = f["cmd"]["kpis"]
    mo = f["wins"].get("momentum") or {}
    target = float(k.get("oee_target") or 0.75)
    bk = f["bd"]["kpis"]
    monthly = [x["count"] for x in f["bd"].get("monthly") or []]
    if key == "recovered":
        if ctx["done_inr"] > 0:
            return _fig(key, "Recovered so far", _inr(ctx["done_inr"]), f"From {ctx['done_docs']} approved actions", "good", page="impact")
        return _figure("repeats", f, ctx)   # the paragraph already carries today's plan
    if key == "records":
        n_le, n_bd = len(store.t("loss_events")), len(store.t("breakdowns"))
        return _fig(key, "Records feeding KERNEL AI", _n(n_le + n_bd), f"{_n(n_le)} loss entries · {_n(n_bd)} breakdowns", "info", page="trust")
    if key == "voice":
        le = store.t("loss_events")
        n = int((le.source == "voice").sum())
        return _fig(key, "Logged by voice", _n(n), "Entries operators spoke instead of typed" if n else "No voice entries yet", "info", page="voice")
    if key == "winback":
        return _fig(key, "Value to win back / day", _inr(ctx["per_day"]),
                    f"Today's plan recovers {_inr(ctx['plan_inr'])} across {ctx['plan_actions']} actions", "info", page="losses")
    if key == "oee":
        gap = max(0.0, target - k["oee"]) * 100
        pts = float(mo.get("pts") or 0)
        return _fig(key, "Plant OEE", _pct(k["oee"], 1),
                    f"{gap:.0f} pts to the {_pct(target)} target" if gap else f"Above the {_pct(target)} target",
                    "good" if k["oee"] >= target else "watch", f"{'+' if pts >= 0 else '−'}{abs(pts):.1f} pts lately", pts >= 0,
                    [t["oee"] for t in f["cmd"]["trend"]], target=target, page="oee")
    if key == "breakdowns":
        return _fig(key, "Open breakdowns", _n(bk.get("open", k.get("breakdowns_open", 0))),
                    f"{_n(bk.get('major'))} of {_n(bk.get('count'))} repairs on record were major", "good" if bk.get("open", 0) <= 5 else "watch",
                    spark=monthly, spark_kind="bars", page="breakdowns")
    if key == "quality":
        daily = [sum(v for kk, v in x.items() if kk.startswith("Q") and isinstance(v, (int, float))) for x in f["scrap"]["daily"]]
        return _fig(key, "Good parts", _pct(k["q"], 1), f"Scrap {_inr(k.get('scrap_value_inr', 0))} · {_n(k.get('ppm'))} PPM",
                    "good" if k["q"] >= 0.995 else "watch", spark=daily, spark_kind="bars", page="scrap")
    sh = f.get("shift")
    if key == "shift_oee" and sh:
        d = (sh["oee"] - sh["prev_avg"]) * 100 if sh.get("prev_avg") is not None and sh.get("oee") is not None else None
        return _fig(key, f"Last shift OEE · {SHIFT_NAME.get(sh['shift'], sh['shift'])}", _pct(sh["oee"] or 0, 0),
                    f"Target {_pct(target)}", "good" if (sh["oee"] or 0) >= target else "watch",
                    (f"{'+' if d >= 0 else '−'}{abs(d):.0f} pts vs recent shifts" if d is not None else None), (d or 0) >= 0,
                    sh["series"], target=target, page="oee")
    if key == "shift_down" and sh:
        d = sh["down_min"] - sh["avg_min"]
        return _fig(key, "Downtime last shift", f"{_n(sh['down_min'])} min",
                    f"Biggest cause: {_short(sh['causes'][0]['label'], 30)}" if sh["causes"] else "Nothing logged",
                    "good" if d <= 0 else "watch", f"{'+' if d > 0 else '−'}{_n(abs(d))} min vs a usual shift", d <= 0,
                    [c["value"] for c in sh["causes"]], "bars", page="losses")
    if key == "below_target" and sh:
        vals = [v for v in sh["m"].values() if v is not None]
        below = [v for v in vals if v < target]
        return _fig(key, "Presses below target", f"{len(below)} of {len(vals)}",
                    f"{len(vals) - len(below)} presses at or above {_pct(target)}", "good" if len(below) <= len(vals) / 3 else "watch",
                    spark=sorted(vals, reverse=True), spark_kind="bars", target=target, page="oee")
    if key == "log_gaps":
        n = len(f["nudges"])
        return _fig(key, "Logging gaps", _n(n), "Shifts where a press ran with nothing logged" if n else "Every shift logged",
                    "good" if n == 0 else "watch" if n <= 10 else "crit", page="voice")
    if key == "mttr":
        return _fig(key, "Average repair time", f"{bk.get('mttr_h', 0):.1f} h", "From breakdown to running again",
                    "info", page="breakdowns")
    if key == "repeats":
        rp = f["bd"].get("repeats") or []
        top = rp[0] if rp else None
        return _fig(key, "Repeat faults", _n(len(rp)),
                    "The same fault returning on the same machine" if top else "No repeat faults",
                    "good" if not rp else "watch", spark=[r["count"] for r in rp[:10]], spark_kind="bars", page="breakdowns")
    if key == "punch":
        ms = sorted(f["tools"]["machines"], key=lambda t: -(t.get("prob_24h") or 0))
        risky = [t for t in ms if (t.get("prob_24h") or 0) >= 0.25]
        top = ms[0] if ms else {}
        return _fig(key, "Presses at punch risk", _n(len(risky)),
                    "25% or more chance of a punch break in 24 h" if top else "",
                    "good" if not risky else "watch" if len(risky) <= 2 else "crit",
                    spark=[t.get("prob_24h") or 0 for t in ms], spark_kind="bars", page="tools")
    sk = f["scrap"]["kpis"]
    if key == "ppm":
        return _fig(key, "Scrap rate", f"{_n(sk.get('ppm'))} PPM", f"{_n(sk.get('steel_kg'))} kg of steel", "info",
                    spark=[x.get("ppm") or 0 for x in f["scrap"]["by_machine"][:10]], spark_kind="bars", page="scrap")
    if key == "scrap":
        return _fig(key, "Scrap pieces", _n(sk.get("pieces")), f"Worth {_inr(sk.get('value_inr', 0))} · "
                    f"{_pct((sk.get('setting') or 0) / max(1, sk.get('pieces') or 1))} from setting", "info", page="scrap")
    if key == "setups":
        n, tot = int(sk.get("over_target") or 0), int(sk.get("setups") or 0)
        return _fig(key, "Setups over scrap target", f"{n} of {tot}", f"{tot - n} setups on or under target",
                    "good" if n <= tot * 0.05 else "watch", page="scrap")
    cap = f["capacity"]
    if key == "load":
        months = cap.get("months") or []
        series = []
        for i in range(len(months)):
            need = sum((m["months"][i]["need_h"] or 0) for m in cap["machines"] if len(m["months"]) > i)
            avail = sum((m["months"][i]["avail_h"] or 0) for m in cap["machines"] if len(m["months"]) > i)
            series.append(need / avail if avail else 0)
        nxt = series[0] if series else 0
        return _fig(key, "Plant load next month", _pct(nxt), f"Peaks at {_pct(max(series) if series else 0)} in the months ahead",
                    "good" if nxt <= 0.85 else "watch" if nxt <= 1 else "crit", spark=series, spark_kind="bars", target=1.0, page="capacity")
    if key == "overload":
        ms = cap.get("machines") or []
        over = [m for m in ms if m.get("status") == "overload"]
        return _fig(key, "Presses overloaded", f"{len(over)} of {len(ms)}",
                    "Booked past 100% in at least one month ahead" if over else "Every press fits its demand",
                    "good" if not over else "watch" if len(over) <= 2 else "crit",
                    spark=sorted([m.get("peak_load") or 0 for m in ms], reverse=True), spark_kind="bars", target=1.0, page="capacity")
    cs = f["truth"]["customers"]
    if key == "schedules":
        ok = [c for c in cs if (c.get("truth_index") or 0) >= 90]
        return _fig(key, "Reliable customer schedules", f"{len(ok)} of {len(cs)}", "Schedule accuracy 90% or better",
                    "good" if len(ok) >= len(cs) * 0.7 else "watch",
                    spark=sorted([c.get("truth_index") or 0 for c in cs], reverse=True), spark_kind="bars", target=90, page="forecast")
    if key == "demand":
        says, expects = sum(c.get("says") or 0 for c in cs), sum(c.get("expects") or 0 for c in cs)
        d = (says - expects) / expects * 100 if expects else 0
        return _fig(key, "Demand ahead (corrected)", f"{expects/1e6:.1f} M pcs",
                    f"Customer schedules say {says/1e6:.1f} M ({'+' if d >= 0 else '−'}{abs(d):.0f}%)", "info", page="forecast")
    mats = f["coil"]["materials"]
    if key == "coils":
        safe = [m for m in mats if (m.get("arrival_prob") or 0) < 0.2]
        return _fig(key, "Coils safe", f"{len(safe)} of {len(mats)}", "Under 20% chance of running out",
                    "good" if len(safe) == len(mats) else "watch" if len(safe) >= len(mats) / 2 else "crit",
                    spark=[1 - (m.get("arrival_prob") or 0) for m in mats], spark_kind="bars", page="inventory")
    if key == "cover":
        cov = [(m["on_hand_kg"] / m["daily_kg"], m) for m in mats if m.get("daily_kg")]
        if not cov:
            return None
        days, m = min(cov, key=lambda x: x[0])
        return _fig(key, "Lowest days of cover", f"{days:.0f} days", f"Shortest-lasting coil · a new order takes {m.get('lead_p90', 0):.0f} days",
                    "good" if days >= (m.get("lead_p90") or 0) else "crit",
                    spark=sorted([c for c, _ in cov]), spark_kind="bars", page="inventory")
    if key == "cash":
        return _fig(key, "Cash that can be freed", _inr(f["coil"].get("cash_locked_inr", 0)), "Held in coil beyond what demand needs",
                    "info", page="inventory")
    if key == "otif":
        sup = f["coil"].get("suppliers") or []
        if not sup:
            return None
        avg = sum(s.get("otif_pct") or 0 for s in sup) / len(sup)
        worst = min(sup, key=lambda s: s.get("otif_pct") or 100)
        return _fig(key, "Suppliers on time, in full", f"{avg:.0f}%", f"Average across {len(sup)} suppliers",
                    "good" if avg >= 95 else "watch", spark=[s.get("otif_pct") or 0 for s in sup], spark_kind="bars", page="inventory")
    le = store.t("loss_events")
    if key == "coded":
        coded = 1 - float(le.norm_code.isna().mean()) if len(le) else 1.0
        return _fig(key, "Loss entries coded", _pct(coded, 1), f"{_n(le.norm_code.isna().sum())} entries still need a code",
                    "good" if coded >= 0.98 else "watch", page="trust")
    if key == "agents":
        acts = _safe(act.list_actions, []) or []
        auto = sum(1 for a in acts if a.get("mode") == "auto")
        return _fig(key, "Agent actions", _n(len(acts)), f"{auto} ran on their own within limits" if acts else "None run yet",
                    "info", page="council")
    if key == "users":
        def q():
            from ..db import query_df
            return query_df(f"SELECT COUNT(DISTINCT user_email) AS n FROM {settings.schema}.audit_log "
                            "WHERE action = 'login' AND ts > now() - interval '1 day'")
        df = _safe(q)
        n = int(df.iloc[0]["n"]) if df is not None and len(df) else 0
        tot = int(store.t("app_users").is_active.sum())
        return _fig(key, "Active users today", f"{n} of {tot}", "Signed in during the last 24 hours",
                    "good" if n else "info", page="admin")
    return None


# ------------------------------------------------------------------------------------------- bright spots
WIN_SUB = {"Best shift of the month": "Best of all shifts this period", "Yesterday beat the target": "Above the 75% target",
           "Quality is holding": "Good parts across all presses", "Most coil is safe": "Under 20% chance of running out",
           "A big loss is shrinking": "Punch breaks costing less each day"}


def _bright(role: str, cfg: dict, f: dict, pages: set) -> list[dict]:
    out: list[dict] = []

    def add(title, value, sub, icon, page, params=None):
        out.append({"title": title, "value": value, "sub": sub, "icon": icon, "page": page, "params": params or {}})

    # role-specific bright spots first, so each edition leads with its own good news
    if role == "supervisor" and f.get("shift") and f["shift"]["m"]:
        no, v = max(f["shift"]["m"].items(), key=lambda x: x[1] or 0)
        add(f"{store.mname(no)} led the last shift", _pct(v), "Best press on the line", "bolt", "oee", {"machine": no})
    elif role == "maintenance":
        ms = [m for m in f["bd"]["machines"] if (m.get("count") or 0) >= 3 and m.get("mtbf_h")]
        if ms:
            m = max(ms, key=lambda m: m["mtbf_h"])
            add(f"{_short(m['short'], 24)} runs longest between failures", f"{m['mtbf_h']:.0f} h", "Most reliable machine with a repair history",
                "wrench", "breakdowns", {"machine": m["machine_no"]})
        fam = sorted(f["bd"].get("families") or [], key=lambda x: (x["hours"] / max(1, x["count"])))
        if fam:
            x = fam[0]
            add(f"{x['fault_family']} fixed fastest", f"{x['hours'] / max(1, x['count']):.1f} h", "Average repair for this fault type",
                "check", "breakdowns")
    elif role == "quality":
        rows = f["scrap"]["coach"].get("rows") or []
        ok = [r for r in rows if not r.get("last_over")]
        if rows:
            add("Setups on or under their scrap target", f"{len(ok)} of {len(rows)}", "Latest setup per part and press", "shield", "scrap")
        bm = [m for m in f["scrap"]["by_machine"] if (m.get("total") or 0) > 0]
        if bm:
            m = min(bm, key=lambda m: m.get("ppm") or 0)
            add(f"{m['short']} has the cleanest output", f"{_n(m.get('ppm'))} PPM", "Lowest scrap rate in the plant", "check", "scrap",
                {"machine": m["machine_no"]})
    elif role == "planning":
        cs = f["truth"]["customers"]
        ok = [c for c in cs if (c.get("truth_index") or 0) >= 90]
        if cs:
            add("Customers with reliable schedules", f"{len(ok)} of {len(cs)}", "Plan on what they send", "trend", "forecast")
        ms = f["capacity"].get("machines") or []
        room = [m for m in ms if (m.get("peak_load") or 0) < 0.85]
        if ms:
            add("Presses with room to spare", f"{len(room)} of {len(ms)}", "Under 85% load in every month ahead", "layers", "capacity")
    elif role == "stores":
        best = max(f["coil"]["suppliers"], key=lambda s: s.get("otif_pct") or 0, default=None)
        if best:
            add(f"{best['name']} delivers reliably", f"{best.get('otif_pct', 0):.0f}%", "On time and in full", "box", "inventory")
        mats = [m for m in f["coil"]["materials"] if m.get("daily_kg")]
        if mats:
            ok = [m for m in mats if m["on_hand_kg"] / m["daily_kg"] >= (m.get("lead_p90") or m.get("lead_days") or 0)]
            add("Coils that last past their lead time", f"{len(ok)} of {len(mats)}", "Stock outlasts a new order's arrival", "coil", "inventory")
    elif role == "admin":
        le = store.t("loss_events")
        if (le.source == "voice").sum():
            add("Entries logged by voice", _n((le.source == "voice").sum()), "Operators speaking instead of typing", "mic", "voice")
        add("AI engine", "GPT-4.1" if settings.llm_enabled else "Built-in", "Every feature also runs without the AI", "spark", "trust")
        r = store.t("roles")
        add("Each role sees only its own pages", f"{len(r)} roles", "Access set in one place", "user", "trust")
        add("Agents work inside ₹ limits", f"{sum(1 for v in (_safe(act.policies, {}) or {}).values() if v.get('level') != 'auto')} need approval",
            "Action types that always wait for a person", "agents", "trust")

    # then the plant's wins on the pages this role cares about (plant head: all of them)
    allow = cfg["wins"]
    skip = {"quality": {"Quality is holding"}, "stores": {"Most coil is safe"}}.get(role, set())   # the dial already says it
    for w in f["wins"].get("items", []):
        if (allow is not None and w.get("page") not in allow) or w["title"] in skip:
            continue
        s = WIN_SUB.get(w["title"])
        if not s:
            s = w["text"].split(".")[0].split(" (")[0][:70]
            if any(mo in s for mo in ("Oct", "Nov", "Dec", "Sep")):
                s = ""
        add(w["title"], w["value"], s, w.get("icon", "check"), w.get("page"),
            {"machine": w["machine_no"]} if w.get("machine_no") else {})
    for b in out:
        if b["page"] not in pages:
            b["page"] = None
    return out[:5]   # the first becomes the lead story, the rest are the bright spots


# ------------------------------------------------------------------------------------------- main chart
def _chart(kind: str, f: dict, ctx: dict) -> dict | None:
    page = CHART_PAGE.get(kind)
    if kind == "money":
        s = f.get("sankey")
        if not s:
            return None
        cap, lost = float(s["capacity_inr"]), float(s["lost_inr"])
        val = {}
        for ln in s["links"]:
            if ln["t"] not in ("good",) and ln["s"] != "cap":
                val[ln["t"]] = val.get(ln["t"], 0) + ln["v"]
        label = {n["id"]: n["label"] for n in s["nodes"]}
        causes = sorted(((label[i], v) for i, v in val.items() if not i.endswith(":other")), key=lambda x: -x[1])
        top = causes[:5]
        other = max(0.0, lost - sum(v for _, v in top))
        nodes = [{"id": "cap", "label": "Full capacity", "col": 0, "color": "#3080C3"},
                 {"id": "good", "label": "Good output", "col": 1, "color": "#22A06B"},
                 {"id": "win", "label": "To win back", "col": 1, "color": "#F2A541"}]
        links = [{"s": "cap", "t": "good", "v": round(cap - lost)}, {"s": "cap", "t": "win", "v": round(lost)}]
        palette = ["#E07B39", "#F2A541", "#D9A21B", "#C98A3A", "#E5A35C"]
        for i, (lab, v) in enumerate(top):
            nodes.append({"id": f"c{i}", "label": _short(lab, 30), "col": 2, "color": palette[i % len(palette)]})
            links.append({"s": "win", "t": f"c{i}", "v": round(v)})
        if other > lost * 0.02:
            nodes.append({"id": "other", "label": "All other causes", "col": 2, "color": "#B8C2CF", "muted": True})
            links.append({"s": "win", "t": "other", "v": round(other)})
        good_share = (cap - lost) / cap if cap else 0
        return {"kind": "sankey", "title": "Follow the money", "page": page,
                "sub": f"{_pct(good_share)} of full capacity became good output. The rest is value to win back, by cause.",
                "nodes": nodes, "links": links, "unit": "inr",
                "items": [{"label": _short(lab, 32), "value": round(v), "note": _pct(v / lost) + " of the opportunity"} for lab, v in causes[:5]]}
    if kind == "shift":
        sh = f.get("shift")
        if not sh:
            return None
        return {"kind": "bars", "title": "Where the last shift's time went", "page": "losses", "unit": "min",
                "sub": f"{SHIFT_NAME.get(sh['shift'], sh['shift'])} · downtime minutes by cause",
                "items": [{"label": _short(c["label"], 34), "value": round(c["value"])} for c in sh["causes"]]}
    if kind == "faults":
        fam = sorted(f["bd"].get("families") or [], key=lambda x: -x["hours"])[:6]
        return {"kind": "bars", "title": "Repair hours by fault type", "page": page, "unit": "h",
                "sub": "Where maintenance time goes · the top bar is the biggest win",
                "items": [{"label": x["fault_family"], "value": round(x["hours"]), "note": f"{x['count']} repairs"} for x in fam]}
    if kind == "scrap":
        bm = f["scrap"]["by_machine"][:6]
        return {"kind": "bars", "title": "Scrap by press", "page": page, "unit": "pcs",
                "sub": "Pieces scrapped · setting scrap is the part a better recipe can save",
                "items": [{"label": m["short"], "value": round(m.get("total") or 0),
                           "note": f"{_n(m.get('setting'))} from setting · {_n(m.get('ppm'))} PPM"} for m in bm]}
    if kind == "load":
        cap = f["capacity"]
        items = []
        for i, mo in enumerate(cap.get("months") or []):
            need = sum((m["months"][i]["need_h"] or 0) for m in cap["machines"] if len(m["months"]) > i)
            avail = sum((m["months"][i]["avail_h"] or 0) for m in cap["machines"] if len(m["months"]) > i)
            items.append({"label": dt.date.fromisoformat(str(mo)[:10]).strftime("%b"), "need": round(need), "avail": round(avail),
                          "load": round(need / avail, 3) if avail else None})
        return {"kind": "months", "title": "Demand vs capacity", "page": page, "unit": "h",
                "sub": "Press hours needed each month against hours available", "items": items}
    if kind == "cover":
        rows = [m for m in f["coil"]["materials"] if m.get("daily_kg")]
        rows = sorted(rows, key=lambda m: m["on_hand_kg"] / m["daily_kg"])[:8]
        return {"kind": "cover", "title": "Days of cover vs supplier lead time", "page": page, "unit": "days",
                "sub": "Bar = days the stock lasts · tick = days a new order takes",
                "items": [{"label": _short(m["description"], 30), "cover": round(m["on_hand_kg"] / m["daily_kg"]),
                           "lead": round(m.get("lead_p90") or m.get("lead_days") or 0)} for m in rows]}
    if kind == "logging":
        le = store.t("loss_events")
        silent: dict[str, int] = {}
        for n in f["nudges"]:
            silent[n.get("shift")] = silent.get(n.get("shift"), 0) + 1
        items = []
        for s in ("S1", "S2", "S3"):
            g = le[le.shift_code == s]
            if not len(g):
                continue
            coded = 1 - float(g.norm_code.isna().mean())
            items.append({"label": SHIFT_NAME[s], "value": round(coded * 100, 1),
                          "note": f"{_n(len(g))} entries · {silent.get(s, 0)} silent shift{'s' if silent.get(s, 0) != 1 else ''}"})
        return {"kind": "bars", "title": "Logging health by shift", "page": page, "unit": "%",
                "sub": "Share of loss entries with a code · silent = a press ran and nothing was logged", "items": items}
    return None


# ------------------------------------------------------------------------------------------- forecast (risks)
def _risks(kinds: list[str], f: dict, pages: set) -> list[dict]:
    L = f["links"]
    asof = f["bd"]["kpis"].get("to")
    out: list[dict] = []

    def add(kind, title, metric, metric_label, text, tone, page, params=None, subject=None):
        out.append({"kind": kind, "title": title, "metric": metric, "metric_label": metric_label, "text": text, "tone": tone,
                    "page": page if page in pages else None, "params": params or {}, "subject": subject})

    for kind in kinds:
        if kind == "tools":
            tl = sorted(f["tools"]["machines"], key=lambda t: -(t.get("prob_24h") or 0))
            for t in [t for t in tl if (t.get("prob_24h") or 0) >= 0.25][:3]:
                cs = L["machine"].get(t["machine_no"], {}).get("customers", set())
                add(kind, f"Punch on {t['short']} may break", _pct(t["prob_24h"]), "chance in 24 h",
                    (f"It makes parts for {_names(cs)}. " if cs else "") + f"A regrind in {SHIFT_NAME.get(t.get('suggested_shift'), 'the next shift').lower()} avoids it.",
                    "crit" if t["prob_24h"] >= 0.6 else "watch", "tools", subject=t["machine_no"])
        elif kind == "coils":
            mats = sorted(f["coil"]["materials"], key=lambda m: -(m.get("arrival_prob") or 0))
            for m in [m for m in mats if (m.get("arrival_prob") or 0) >= 0.2][:4]:
                e = L["material"].get(str(m["material_code"]), {})
                press = [store.mname(x) for x in e.get("machines", set())]
                add(kind, f"{_short(m['description'], 34)} may run short", _pct(m["arrival_prob"]), "chance it runs out",
                    f"It feeds {_names(press) or 'production'}" + (f" for {_names(e.get('customers', set()))}" if e.get("customers") else "")
                    + ". The order is drafted and waiting.", "crit" if m["arrival_prob"] >= 0.6 else "watch", "inventory",
                    subject=str(m["material_code"]))
        elif kind == "capacity":
            over = sorted([m for m in f["capacity"].get("machines") or [] if (m.get("peak_load") or 0) > 1], key=lambda m: -(m.get("peak_load") or 0))
            for m in over[:2]:
                mv = next((s for s in f["capacity"].get("suggestions") or [] if s.get("machine_no") == m["machine_no"] and s.get("type") == "move"), None)
                cs = L["machine"].get(m["machine_no"], {}).get("customers", set())
                add(kind, f"{m['short']} is booked past capacity", _pct(m["peak_load"]), "peak load",
                    (f"{_names(cs)} deliveries depend on it." if cs else "Deliveries depend on it.")
                    + (f" Moving work to {mv['to_short']} clears it." if mv else ""), "watch", "capacity", subject=m["machine_no"])
        elif kind == "customers":
            cs = sorted(f["truth"]["customers"], key=lambda c: c.get("truth_index") or 100)
            if cs and (cs[0].get("truth_index") or 100) < 90:
                c = cs[0]
                hi = (c.get("bias_8w") or 0) > 0
                add(kind, f"{c['name']} schedules run {'high' if hi else 'low'}", f"{c.get('truth_index', 0):.0f}%", "schedule accuracy",
                    f"They order {abs(c.get('bias_8w') or 0):.0f}% {'more' if hi else 'less'} than they finally take. KERNEL AI plans on the corrected figure.",
                    "watch", "forecast", subject=c.get("code"))
        elif kind == "machines":
            for u in [u for u in f["unusual"] if u["kind"] == "machine" and u["z"] < 0][:2]:
                add(kind, f"{u['short']} is running below its normal", _pct(u["today"]), f"vs {_pct(u['normal'])} normal",
                    "Worth a look at the start of the shift.", "watch", "losses", {"machine": u["machine_no"]}, subject=u["machine_no"])
        elif kind == "breakdowns":
            ms = sorted(f["bd"]["machines"], key=lambda m: -(m.get("risk") or 0))
            for m in ms[:2]:
                when = ""
                if m.get("next_expected") and asof:
                    days = (dt.date.fromisoformat(str(m["next_expected"])[:10]) - dt.date.fromisoformat(str(asof)[:10])).days
                    when = f"Next failure likely in about {max(1, days)} days" if days > 0 else "A failure is due now"
                add(kind, f"{_short(str(m.get('name') or m['short']).split(',')[0], 28)} is due a breakdown", _pct(m.get("risk") or 0), "failure risk",
                    (when + ", usually " if when else "Usually ") + f"{str(m.get('top_family', '')).lower()}. A check now is cheaper.",
                    "crit" if (m.get("risk") or 0) >= 0.9 else "watch", "breakdowns", {"machine": m["machine_no"]}, subject=m["machine_no"])
        elif kind == "repeats":
            for r in (f["bd"].get("repeats") or [])[:2]:
                add(kind, f"{r['short']}: {str(r['family']).lower()} keeps coming back", f"×{r['count']}", "repeats",
                    str(r.get("suggestion") or "A root-cause fix stops the repeats."), "watch", "breakdowns", {"machine": r["machine_no"]},
                    subject=r["machine_no"])
        elif kind == "scrap":
            for m in f["scrap"]["by_machine"][:1]:
                add(kind, f"Scrap on {m['short']} is the plant's highest", f"{_n(m.get('ppm'))}", "PPM",
                    f"{_pct(m.get('share') or 0)} of all scrap, mostly at setting. The best recipe cuts most of it.", "watch", "scrap",
                    {"machine": m["machine_no"]}, subject=f"scrap:{m['machine_no']}")
        elif kind == "setups":
            rows = sorted([r for r in f["scrap"]["coach"].get("rows") or [] if r.get("last_over")], key=lambda r: -(r.get("saving_potential_pcs") or 0))
            for r in rows[:2]:
                add(kind, f"Next setup of {r['part_desc']} on {r['short']}", f"{_n(r['last'])} pcs", "last setup scrap",
                    f"Target is {_n(r['target'])} and the best ever was {_n(r['best'])}. Use the best recipe and a first-off check.",
                    "watch", "scrap", {"machine": r["machine_no"]}, subject=r["machine_no"])
        elif kind == "suppliers":
            for s in sorted(f["coil"].get("suppliers") or [], key=lambda s: s.get("otif_pct") or 100)[:1]:
                add(kind, f"{s['name']} deliveries", f"{s.get('otif_pct', 0):.0f}%", "on time, in full",
                    f"Late by {s.get('late_mean_days', 0):.0f} days when late. Orders from them need extra buffer.",
                    "watch" if (s.get("otif_pct") or 0) < 95 else "good", "inventory", subject=s.get("code"))
        elif kind == "logging":
            n = f["nudges"]
            if n:
                add(kind, "Shifts with nothing logged", _n(len(n)), "silent shifts",
                    f"Starting with {n[0].get('short')}. Operators get a voice prompt to fill each gap.", "watch", "voice")
        elif kind == "uncoded":
            le = store.t("loss_events")
            u = int(le.norm_code.isna().sum())
            if u:
                add(kind, "Loss entries without a code", _n(u), "entries", "They can't be valued until coded. The Trust Center lists them.",
                    "watch", "trust")
        elif kind == "autonomy":
            pol = _safe(act.policies, {}) or {}
            auto = [k for k, v in pol.items() if v.get("level") == "auto"]
            add(kind, "Agents acting on their own", _n(len(auto)), "action types on auto",
                "Each runs only within its ₹ limit. Review the limits in the Trust Center.", "good" if len(auto) <= 2 else "watch", "trust")
    return out


def _dial_sentence(kind: str, v: float, goal: float, f: dict, mo: dict) -> str:
    """One plain sentence about the role's dial, worded for what the metric means (higher or lower is better)."""
    def gap(dec=0):
        return f"{abs(goal - v) * 100:.{dec}f} points"
    if kind == "oee":
        pts = float(mo.get("pts") or 0)
        return (f"The plant made {_pct(v)} of what it could, {'up' if pts >= 0 else 'down'} {abs(pts):.1f} points lately"
                + (f" and {gap()} from the {_pct(goal)} goal." if v < goal else ", above the goal."))
    if kind == "shift_oee":
        sh = f.get("shift") or {}
        dd = (v - sh["prev_avg"]) * 100 if sh.get("prev_avg") is not None else 0
        return (f"The last shift ran at {_pct(v)}, {abs(dd):.0f} points {'above' if dd >= 0 else 'below'} recent shifts"
                + (f" and {gap()} from the {_pct(goal)} goal." if v < goal else ", above the goal."))
    if kind == "availability":
        return f"Presses were available {_pct(v)} of planned time" + (f", {gap()} short of the {_pct(goal)} goal." if v < goal else ", above the goal.")
    if kind == "quality":
        return f"{_pct(v, 1)} of parts came out right first time" + (f", {gap(1)} short of the {_pct(goal, 1)} goal." if v < goal
                                                                     else f", above the {_pct(goal, 1)} goal.")
    if kind == "load":
        return (f"Next month needs {_pct(v)} of the press hours available, " +
                ("comfortably under the 85% line." if v <= goal else "above the 85% line, so some work will need to move."))
    if kind == "coils":
        mats = f["coil"]["materials"]
        safe = sum(1 for m in mats if (m.get("arrival_prob") or 0) < 0.2)
        return f"{safe} of {len(mats)} coils are safe from running out; {len(mats) - safe} need an order soon."
    if kind == "coded":
        return f"{_pct(v)} of loss entries carry a code" + (f", {gap()} short of the {_pct(goal)} goal." if v < goal else ", above the goal.")
    return ""


def _pick_risks(cands: list[dict], taken: set) -> list[dict]:
    """Up to three risks: one per kind first, never about something already on the decision list."""
    out, kinds, seen = [], set(), set(taken)
    for strict in (True, False):
        for r in cands:
            if len(out) == 3:
                break
            if r in out or (r.get("subject") and r["subject"] in seen) or (strict and r["kind"] in kinds):
                continue
            out.append(r)
            kinds.add(r["kind"])
            if r.get("subject"):
                seen.add(r["subject"])
    return out


# ------------------------------------------------------------------------------------------- the dial
def _gauge(kind: str, f: dict, ctx: dict) -> dict | None:
    k = f["cmd"]["kpis"]
    target = float(k.get("oee_target") or 0.75)
    mo = f["wins"].get("momentum") or {}
    if kind == "oee":
        pts = float(mo.get("pts") or 0)
        return {"label": "Plant OEE", "value": k["oee"], "target": target, "page": "oee",
                "rings": [{"label": "Availability", "value": k["a"], "color": "#3080C3"},
                          {"label": "Speed", "value": k["p"], "color": "#F2A541"},
                          {"label": "Quality", "value": k["q"], "color": "#22A06B"}],
                "caption": "Availability × speed × quality, across all presses"}
    if kind == "shift_oee":
        sh = f.get("shift")
        if not sh:
            return None
        d = (sh["oee"] - sh["prev_avg"]) * 100 if sh.get("prev_avg") is not None and sh.get("oee") is not None else 0
        return {"label": "Last shift OEE", "value": sh["oee"] or 0, "target": target, "page": "oee",
                "caption": f"{SHIFT_NAME.get(sh['shift'], sh['shift'])}, the latest fully logged shift"}
    if kind == "availability":
        return {"label": "Availability", "value": k["a"], "target": 0.9, "page": "breakdowns",
                "caption": "Share of planned time the presses could run"}
    if kind == "quality":
        return {"label": "Good parts", "value": k["q"], "target": 0.995, "page": "scrap",
                "caption": "Parts made right first time"}
    if kind == "load":
        fig = _figure("load", f, ctx)
        if not fig:
            return None
        series = fig["spark"]
        return {"label": "Load next month", "value": series[0] if series else 0, "target": 0.85, "page": "capacity",
                "caption": "Press hours needed against hours available"}
    if kind == "coils":
        mats = f["coil"]["materials"]
        safe = [m for m in mats if (m.get("arrival_prob") or 0) < 0.2]
        return {"label": "Coils safe", "value": len(safe) / max(1, len(mats)), "target": 1.0, "page": "inventory",
                "caption": "Coils with under 20% chance of running out"}
    if kind == "coded":
        le = store.t("loss_events")
        coded = 1 - float(le.norm_code.isna().mean()) if len(le) else 1.0
        return {"label": "Entries coded", "value": coded, "target": 0.98, "page": "trust",
                "caption": "Loss entries that carry a code, so they can be valued"}
    return None


# ------------------------------------------------------------------------------------------- the brief
def my_brief(user: dict) -> dict:
    return _my_brief(user["role"], user.get("role_name", ""), tuple(sorted(user.get("pages") or [])))


@memo
def _my_brief(role: str, role_name: str, pages_t: tuple) -> dict:
    from .execbrief import exec_brief
    f = _facts()
    pages = set(pages_t)
    cfg = ROLE.get(role, ROLE["plant_head"])
    x = exec_brief({"role": role, "role_name": role_name, "pages": list(pages)})
    recs = x["recs"]
    k = f["cmd"]["kpis"]
    mo = f["wins"].get("momentum") or {}

    per_day = float(mo.get("loss_per_day_now") or 0) or float(k["lost_value_inr"]) / max(1, len(f["cmd"]["trend"]))
    plan_inr = sum(r["value_inr"] for r in recs)
    done_inr = float(x["hero"].get("actioned_inr") or 0)
    ctx = {"per_day": per_day, "plan_inr": plan_inr, "plan_actions": len(recs), "done_inr": done_inr,
           "done_docs": x["hero"].get("actioned", 0)}

    # 1 · four front-page figures
    figures = [v for v in (_safe(lambda kk=kk: _figure(kk, f, ctx)) for kk in cfg["figures"]) if v]
    for v in figures:
        if v["page"] not in pages:
            v["page"] = None

    # 2 · bright spots
    spots = _bright(role, cfg, f, pages)
    lead = spots[0] if spots else None
    lead_m = (lead or {}).get("params", {}).get("machine")
    bright = [x for x in spots[1:] if not (lead_m and x.get("params", {}).get("machine") == lead_m)][:3]

    # 3 · main chart
    chart = _safe(lambda: _chart(cfg["chart"], f, ctx))
    if chart and chart.get("page") not in pages:
        chart["page"] = None

    # 4 · decisions (approvers) or today's work (everyone else); admin keeps the system healthy
    acts = cfg["acts"]
    mine = [r for r in recs if acts is None or r["item"].get("action_type") in acts]
    mine.sort(key=lambda r: (r["done"] is not None, not r["can_approve"], -(r["value_inr"] or 0)))
    items = [{"key": r["key"], "title": r["title"], "where": r["where"], "value_inr": r["value_inr"], "value": _inr(r["value_inr"]),
              "evidence": r["confidence"]["basis"], "verb": r["verb"], "agent": r["agent"], "can_approve": r["can_approve"],
              "done": r["done"], "item": r["item"], "signer": (r["item"].get("approvers") or ["Plant Head"])[0],
              "page": ACT_PAGE.get(r["item"].get("action_type"), "council"),
              "params": {"machine": r["item"]["machine_no"]} if r["item"].get("machine_no") else {}} for r in mine[:3]]
    if role == "admin":
        n = f["nudges"]
        le = store.t("loss_events")
        items = [
            {"key": "nudges", "title": "Close the logging gaps", "where": f"{len(n)} shifts where a press ran with nothing logged",
             "value": _n(len(n)), "evidence": "Operators get a voice prompt for each gap", "verb": "Open", "page": "voice", "link": True,
             "agent": {"name": "Data health", "color": "#64748B"}},
            {"key": "uncoded", "title": "Code the uncoded loss entries", "where": "Entries without a code can't be valued",
             "value": _n(le.norm_code.isna().sum()), "evidence": "Listed in the Trust Center", "verb": "Open", "page": "trust", "link": True,
             "agent": {"name": "Data health", "color": "#64748B"}},
            {"key": "policy", "title": "Review agent autonomy", "where": "Which actions agents may take on their own",
             "value": _n(sum(1 for v in (_safe(act.policies, {}) or {}).values() if v.get("level") == "auto")),
             "evidence": "Suggest → approve → auto within a ₹ limit", "verb": "Review", "page": "trust", "link": True,
             "agent": {"name": "Agents", "color": "#8B7CF6"}},
        ]
    for it in items:
        it.setdefault("params", {})
        if it["page"] not in pages:
            it["page"] = None
    signs = any(i.get("can_approve") for i in items)
    decide = {"title": "Your decisions today" if signs else "Keep the system healthy" if role == "admin" else "Your work today",
              "sub": ("Approve and KERNEL AI raises the document" if signs else
                      "Data and agents that need a look" if role == "admin" else "Prepare these; the signer approves them"),
              "items": items, "total": sum(1 for r in mine if not r["done"]) if role != "admin" else len(items),
              "approver": signs}

    # 5 · forecast: what to keep an eye on in the next 72 hours, never repeating a decision
    taken = {str(v) for it in items for v in ((it.get("item") or {}).get("machine_no"), (it.get("item") or {}).get("material_code")) if v}
    forecast = _pick_risks(_risks(cfg["risks"], f, pages), taken)
    for r in forecast:
        r.pop("subject", None)

    # the dial: this role's one headline metric (the figures never repeat it)
    gauge = _safe(lambda: _gauge(cfg["gauge"], f, ctx))
    if gauge and gauge.get("page") not in pages:
        gauge["page"] = None

    # the editor's note explains the dial and the opportunity in plain words. It names no machine, coil or customer:
    # those each have their own home (bright spots, decisions, forecast), so nothing is said twice.
    my_open = [r for r in mine if not r["done"]]
    my_inr = sum(r["value_inr"] or 0 for r in my_open)
    g = gauge or {}
    gv, gt = g.get("value"), g.get("target")
    fb = []
    if gv is not None:
        fb.append(_dial_sentence(cfg["gauge"], gv, gt, f, mo))
    if role == "plant_head":
        fb.append(f"About {_inr(per_day)} a day is there to win back, and the {len(recs)} actions ready today recover {_inr(plan_inr)} of it.")
    elif my_open:
        fb.append(f"Your {len(my_open)} action{'s' if len(my_open) != 1 else ''} ready today can win back {_inr(my_inr)}.")
    elif role == "admin":
        fb.append("The agents and the data feeding them are in good shape; a few gaps are listed alongside.")
    fallback = " ".join(fb) or "A steady night at the plant, and nothing needs you right now."
    # GPT only re-words these exact facts, so the note can never pull in something shown elsewhere on the page
    facts = f"Reader: {role_name}. Facts (use only these, keep every number): {fallback}"
    text, mode = polish("You are the editor of a plant's morning newspaper, writing the opening paragraph for one manager. "
                        "Rewrite the facts as two or three short, plain sentences in second person: first how their headline metric stands, then "
                        "the opportunity framed as value to win back. Add no new facts. Never use the words 'lost' or 'loss'. Do NOT name any machine, press, coil, supplier or "
                        "customer, and do not list actions. At most one ₹ figure. No dates, no greeting, no brackets.",
                        facts, fallback, max_tokens=140)

    return {
        "role": role, "role_name": role_name, "plan_date": x["plan_date"], "can_council": "council" in pages,
        "lead": {"title": lead["title"], "value": lead["value"], "sub": lead.get("sub"), "page": lead.get("page"),
                 "params": lead.get("params", {})} if lead else None,
        "headline": {"text": text, "mode": mode}, "gauge": gauge,
        "figures": figures[:4], "bright": bright, "chart": chart, "decide": decide, "forecast": forecast,
        "asks": ASKS.get(role, ASKS["plant_head"]),
    }