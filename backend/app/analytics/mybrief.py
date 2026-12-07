"""My Brief: the Morning Brief as a personal assistant, one version per role.

Each role gets the same shape:
  headline  : three plain sentences, written by GPT-4.1 when configured (engine template otherwise)
  meter     : the plant's loss rate in ₹ per second, and what the agents' plan can win back
  relay     : what each agent did overnight, ending at "decisions for you"
  need      : decisions this person can take now (approve → SAP-shaped document) or open
  good      : what went well in their area
  watch     : what the agents keep watching for them, each with the line that triggers an alert
  vitals    : their department's vital signs as small traces (plant head: one per department)
  asks      : questions they are likely to ask next

Nothing here shows calendar dates: the demo is pitched on mock data, so periods are relative
("yesterday", "lately", "this period"). Every number comes from the models behind the other pages.
"""
from __future__ import annotations

from .. import actions as act
from ..llm import polish
from ..store import store
from .common import memo
from .execbrief import family_label

DEPTS = {
    "production": {"label": "Production", "icon": "gauge", "page": "oee"},
    "maintenance": {"label": "Maintenance", "icon": "wrench", "page": "breakdowns"},
    "tools": {"label": "Tool room", "icon": "coil", "page": "tools"},
    "quality": {"label": "Quality", "icon": "shield", "page": "scrap"},
    "sales": {"label": "Sales & demand", "icon": "trend", "page": "forecast"},
    "capacity": {"label": "Capacity", "icon": "layers", "page": "capacity"},
    "stores": {"label": "Stores & procurement", "icon": "box", "page": "inventory"},
}

# what each role reads first — departments in their vitals monitor, plan items they own, wins pages they care about
ROLE = {
    "plant_head": {"vitals": ["production", "maintenance", "quality", "sales", "stores"], "acts": None, "wins": None,
                   "watch": ["machines", "codes", "tools", "coils", "customers"]},
    "supervisor": {"vitals": ["production", "quality", "maintenance"], "acts": {"regrind", "pm", "move", "first_off"},
                   "wins": {"oee", "losses", "scrap"}, "watch": ["machines", "codes", "tools"]},
    "maintenance": {"vitals": ["maintenance", "tools", "production"], "acts": {"regrind", "pm"},
                    "wins": {"losses", "oee"}, "watch": ["tools", "breakdowns", "machines"]},
    "quality": {"vitals": ["quality", "production"], "acts": {"first_off"}, "wins": {"scrap", "oee"},
                "watch": ["scrap", "codes", "machines"]},
    "planning": {"vitals": ["sales", "capacity", "production", "stores"], "acts": {"move", "sunday", "pr"},
                 "wins": {"oee", "inventory"}, "watch": ["customers", "capacity", "coils"]},
    "stores": {"vitals": ["stores", "sales"], "acts": {"pr"}, "wins": {"inventory"}, "watch": ["coils", "suppliers", "customers"]},
    "admin": {"vitals": ["production", "maintenance", "quality", "sales", "stores"], "acts": set(), "wins": None,   # the plant, not the software
              "watch": ["machines", "tools", "coils"]},
}

ASKS = {
    "plant_head": ["Where are we losing the most money?", "Which press should I worry about this week?", "What did the agents do overnight?"],
    "supervisor": ["Give me the shift handover", "Which presses are below target right now?", "Why did CNC Doosan-1 drop?"],
    "maintenance": ["Which punch will break next?", "What fixed the hydraulic leak last time?", "Raise a work order for MFA-1"],
    "quality": ["Which setups made the most scrap?", "Show the best setup recipe for MFA-1", "Where is scrap rising?"],
    "planning": ["Can we take 20% more BMW volume?", "Which customer's schedule is least reliable?", "Which presses are overloaded?"],
    "stores": ["Order the coil most likely to run out", "Which supplier is late most often?", "How much cash is locked in coil?"],
    "admin": ["How many loss entries are uncoded?", "What did agents do automatically?", "Which users logged in today?"],
}


def _inr(v: float) -> str:
    v = abs(float(v or 0))
    return f"₹{v/1e7:.2f} Cr" if v >= 1e7 else f"₹{v/1e5:.1f} L" if v >= 1e5 else f"₹{v/1e3:.1f} K" if v >= 1e3 else f"₹{v:,.0f}"


def _pct(v: float, d: int = 0) -> str:
    return f"{float(v) * 100:.{d}f}%"


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:  # noqa: BLE001 — one missing model must never blank the whole brief
        return default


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
        "truth": _safe(truth_index, {"customers": []}), "bd": _safe(breakdowns, {"kpis": {}, "machines": [], "monthly": [], "repeats": []}),
        "scrap": _safe(scrap, {"kpis": {}, "daily": [], "by_machine": [], "coach": {"rows": []}}),
        "nudges": _safe(nudges, []), "capacity": _safe(_capacity, {"machines": []}),
        "replay": _safe(pulse.replay, {"frames": [], "shifts": []}), "links": _safe(_links, {"machine": {}, "material": {}}),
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


def _names(xs, n: int = 2) -> str:
    xs = sorted(xs)
    if not xs:
        return ""
    return ", ".join(xs[:n]) + (f" +{len(xs) - n}" if len(xs) > n else "")


def _capacity() -> dict:
    from .planning import capacity
    return capacity()


# ------------------------------------------------------------------------------------------- vitals
def _status(v, good, crit, higher_is_better=True) -> str:
    if v is None:
        return "watch"
    if higher_is_better:
        return "good" if v >= good else "crit" if v < crit else "watch"
    return "good" if v <= good else "crit" if v > crit else "watch"


def _vital(key: str, f: dict) -> dict | None:
    k = f["cmd"]["kpis"]
    base = {"key": key, **DEPTS[key]}
    if key == "production":
        series = [t["oee"] or 0 for t in f["cmd"]["trend"]]
        m = f["wins"].get("momentum") or {}
        return {**base, "metric": "Plant OEE", "value": _pct(k["oee"], 1), "status": _status(k["oee"], k["oee_target"], 0.6),
                "series": series, "target": k["oee_target"], "unit": "pct",
                "note": f"{'up' if m.get('up') else 'down'} {abs(m.get('pts', 0)):.1f} pts lately · target {_pct(k['oee_target'])}"}
    if key == "maintenance":
        bk = f["bd"]["kpis"]
        series = [x["count"] for x in f["bd"]["monthly"]]
        return {**base, "metric": "Open breakdowns", "value": f"{bk.get('open', k['breakdowns_open'])}",
                "status": _status(bk.get("open", 0), 5, 15, higher_is_better=False), "series": series, "unit": "count",
                "note": f"repair takes {bk.get('mttr_h', 0):.1f} h on average · {len(f['bd']['repeats'])} repeat faults"}
    if key == "tools":
        ms = sorted(f["tools"]["machines"], key=lambda t: -(t.get("prob_24h") or 0))
        top = ms[0] if ms else {}
        series = [round((t.get("prob_24h") or 0) * 100) for t in ms]
        return {**base, "metric": "Highest punch-break risk", "value": _pct(top.get("prob_24h", 0)),
                "status": _status(top.get("prob_24h", 0), 0.3, 0.7, higher_is_better=False), "series": series, "unit": "bars",
                "note": f"{top.get('short', '—')} in the next 24 h · {k['tools_at_risk']} presses at risk"}
    if key == "quality":
        daily = f["scrap"]["daily"]
        series = [sum(v for kk, v in d.items() if kk.startswith("Q") and isinstance(v, (int, float))) for d in daily]
        sk = f["scrap"]["kpis"]
        return {**base, "metric": "Good parts", "value": _pct(k["q"], 1), "status": _status(k["q"], 0.995, 0.98),
                "series": series, "unit": "count", "invert": True,
                "note": f"{sk.get('ppm', 0):,.0f} PPM · {sk.get('over_target', 0)} setups over target"}
    if key == "sales":
        cs = f["truth"]["customers"]
        poor = [c for c in cs if (c.get("truth_index") or 100) < 90]
        series = [c.get("truth_index") or 0 for c in cs]
        worst = min(cs, key=lambda c: c.get("truth_index") or 100) if cs else {}
        return {**base, "metric": "Reliable customer schedules", "value": f"{len(cs) - len(poor)} of {len(cs)}",
                "status": "good" if not poor else "watch" if len(poor) <= 3 else "crit", "series": series, "unit": "bars", "target": 90,
                "note": f"{worst.get('name', '—')} schedules run {abs(worst.get('bias_8w', 0)):.0f}% {'high' if (worst.get('bias_8w') or 0) > 0 else 'low'}"}
    if key == "capacity":
        ms = f["capacity"]["machines"]
        over = [m for m in ms if m.get("status") == "overload"]
        series = [round((m.get("peak_load") or 0) * 100) for m in sorted(ms, key=lambda m: -(m.get("peak_load") or 0))]
        return {**base, "metric": "Presses overloaded", "value": f"{len(over)} of {len(ms)}",
                "status": "good" if not over else "watch" if len(over) <= 2 else "crit", "series": series, "unit": "bars", "target": 100,
                "note": f"peak load {max(series) if series else 0}% in the coming months"}
    if key == "stores":
        mats = f["coil"]["materials"]
        risky = [m for m in mats if (m.get("arrival_prob") or 0) >= 0.2]   # same rule as the "Most coil is safe" win
        worst = max(mats, key=lambda m: m.get("arrival_prob") or 0) if mats else {}
        series = [x["p50"] for x in (worst.get("fan") or [])]
        return {**base, "metric": "Coils safe", "value": f"{len(mats) - len(risky)} of {len(mats)}",
                "status": "good" if not risky else "watch" if len(risky) <= len(mats) / 2 else "crit", "series": series, "unit": "kg",
                "note": f"{_inr(f['coil'].get('cash_locked_inr', 0))} locked in excess coil · riskiest: {str(worst.get('description', '—'))[:22]}"}
    return None


# ------------------------------------------------------------------------------------------- watch list
def _watch(kinds: list[str], f: dict) -> list[dict]:
    out: list[dict] = []
    for kind in kinds:
        if kind == "machines":
            for u in [u for u in f["unusual"] if u["kind"] == "machine" and u["z"] < 0][:2]:
                out.append({"title": f"{u['short']} below its normal", "now": u["today"], "normal": u["normal"],
                            "limit": round(max(0.0, u["today"] - 0.05), 2), "dir": "below", "fmt": "pct", "tone": "crit",
                            "rule": f"I'll alert you if it drops under {_pct(max(0.0, u['today'] - 0.05))}",
                            "page": "losses", "params": {"machine": u["machine_no"]}})
        elif kind == "codes":
            for u in [u for u in f["unusual"] if u["kind"] == "code"][:1]:
                out.append({"title": family_label(u.get("code")), "now": u["today"], "normal": u["normal"],
                            "limit": round(u["today"] * 1.25), "dir": "above", "fmt": u.get("unit", "min"), "tone": "watch",
                            "rule": f"Yesterday {u['today']:,} {u.get('unit', 'min')} vs {u['normal']:,} usual · I'll alert you if it repeats",
                            "page": "losses", "params": {}})
        elif kind == "tools":
            ms = sorted([t for t in f["tools"]["machines"] if (t.get("prob_24h") or 0) < 0.85], key=lambda t: -(t.get("prob_24h") or 0))
            for t in ms[:1]:
                out.append({"title": f"Punch on {t['short']}", "now": t["prob_24h"], "normal": 0.1, "limit": 0.5, "dir": "above",
                            "fmt": "pct", "tone": "watch", "rule": "Break risk in 24 h · I'll schedule a regrind at 50%",
                            "page": "tools", "params": {}})
        elif kind == "breakdowns":
            ms = sorted(f["bd"]["machines"], key=lambda m: -(m.get("risk") or 0))
            counts = sorted(m.get("count") or 0 for m in ms)
            for m in ms[:1]:
                name = store.mname(m["machine_no"]) if hasattr(store, "mname") else m["short"]
                out.append({"title": f"{str(name).split(',')[0]} keeps failing", "now": m.get("count") or 0,
                            "normal": counts[len(counts) // 2] if counts else 0, "limit": (m.get("count") or 0) + 2, "dir": "above",
                            "fmt": "count", "tone": "watch",
                            "rule": f"{m.get('count')} breakdowns lately, mostly {str(m.get('top_family', '')).lower()} · next one is due soon",
                            "page": "breakdowns", "params": {"machine": m["machine_no"]}})
        elif kind == "coils":
            mats = sorted([m for m in f["coil"]["materials"] if 0.02 <= (m.get("arrival_prob") or 0) < 0.6], key=lambda m: -(m.get("arrival_prob") or 0))
            for m in mats[:1]:
                out.append({"title": str(m["description"]), "now": m["arrival_prob"], "normal": 0.1, "limit": 0.6, "dir": "above",
                            "fmt": "pct", "tone": "watch", "rule": "Chance of running out before a new order lands · I'll draft the order at 60%",
                            "page": "inventory", "params": {}})
        elif kind == "suppliers":
            for s in sorted(f["coil"]["suppliers"], key=lambda s: s.get("otif_pct") or 100)[:1]:
                out.append({"title": f"{s['name']} delivery", "now": (s.get("otif_pct") or 0) / 100, "normal": 0.95, "limit": 0.8,
                            "dir": "below", "fmt": "pct", "tone": "watch",
                            "rule": f"On time and in full · late by {s.get('late_mean_days', 0):.1f} days when late · alert under 80%",
                            "page": "inventory", "params": {}})
        elif kind == "customers":
            cs = sorted(f["truth"]["customers"], key=lambda c: c.get("truth_index") or 100)
            for c in cs[:1]:
                out.append({"title": f"{c['name']} schedules", "now": (c.get("truth_index") or 0) / 100, "normal": 0.9, "limit": 0.7,
                            "dir": "below", "fmt": "pct", "tone": "watch",
                            "rule": f"Orders run {abs(c.get('bias_8w') or 0):.0f}% {'above' if (c.get('bias_8w') or 0) > 0 else 'below'} what they take · I plan on the corrected figure",
                            "page": "forecast", "params": {}})
        elif kind == "capacity":
            ms = sorted(f["capacity"]["machines"], key=lambda m: -(m.get("peak_load") or 0))
            for m in ms[:1]:
                out.append({"title": f"{m['short']} load", "now": m.get("peak_load") or 0, "normal": 0.85, "limit": 1.0, "dir": "above",
                            "fmt": "pct", "tone": "crit" if (m.get("peak_load") or 0) > 1 else "watch",
                            "rule": "Peak monthly load · above 100% we cannot deliver without a re-route or Sunday",
                            "page": "capacity", "params": {}})
        elif kind == "scrap":
            for m in f["scrap"]["by_machine"][:1]:
                out.append({"title": f"Scrap on {m['short']}", "now": m.get("ppm") or 0, "normal": f["scrap"]["kpis"].get("ppm") or 0,
                            "limit": round((m.get("ppm") or 0) * 1.2), "dir": "above", "fmt": "ppm", "tone": "watch",
                            "rule": f"{_pct(m.get('share') or 0)} of all scrap · I'll flag the next setup over target",
                            "page": "scrap", "params": {"machine": m["machine_no"]}})
    return out[:3]


# ------------------------------------------------------------------------------------------- the brief
def _good(allow: set | None, f: dict, pages: set) -> list[dict]:
    sub = {"Best shift of the month": "Best of all shifts this period", "Yesterday beat the target": "Above the 75% target",
           "Quality is holding": "Good parts across all presses", "Most coil is safe": "Under 20% chance of running out",
           "A big loss is shrinking": "Punch breaks costing less each day"}
    out = []
    items = f["wins"].get("items", [])
    mine = [w for w in items if allow is None or w.get("page") in allow]
    if len(mine) < 2:   # never a thin lane: top up with plant-wide good news
        mine += [w for w in items if w not in mine][: 2 - len(mine)]
    for w in mine:
        s = sub.get(w["title"])
        if not s:
            s = w["text"].split(".")[0].split(" (")[0][:70]
            if any(mo in s for mo in ("Oct", "Nov", "Dec", "Sep")):
                s = ""
        out.append({"title": w["title"], "value": w["value"], "sub": s, "icon": w.get("icon", "check"),
                    "page": w.get("page") if w.get("page") in pages else None,
                    "params": {"machine": w["machine_no"]} if w.get("machine_no") else {}})
    return out[:3]


def _relay(f: dict, recs: list[dict], pages: set, scope_n: int) -> list[dict]:
    c = f["council"]
    by = {}
    for r in recs:
        by.setdefault(r["item"].get("agent"), []).append(r)
    setups = f["scrap"]["kpis"].get("setups", 0)
    n_coils = len(f["coil"]["materials"])
    lines = {
        "maintenance": (f"Checked punch life on {len(f['tools']['machines'])} presses and {f['bd']['kpis'].get('count', 0)} repair notes", "tools"),
        "quality": (f"Compared {setups} setups with each press's best recipe", "scrap"),
        "planning": ("Matched customer schedules to machine load", "capacity"),
        "supply": (f"Ran 2,000 possible futures for each of {n_coils} coils", "inventory"),
        "coordinator": (f"Settled the conflicts and agreed one plan: {len(recs)} actions, {_inr(sum(r['value_inr'] for r in recs))}", "council"),
    }
    out = []
    for a in c.get("agents", []):
        line, page = lines.get(a["id"], ("Reviewed the plant", "council"))
        mine = by.get(a["id"], [])
        out.append({"id": a["id"], "name": a["name"], "color": a["color"], "icon": a["icon"], "did": line,
                    "found": len(mine) if a["id"] != "coordinator" else len(recs),
                    "page": page if page in pages else None})
    return out


# ------------------------------------------------------------------------------------------- the newspaper sections
ROLE_DEPTS = {
    "plant_head": None, "admin": None, "supervisor": {"production", "maintenance", "quality"},
    "maintenance": {"maintenance", "tools", "production"}, "quality": {"quality", "maintenance", "production"},
    "planning": {"sales", "capacity", "stores", "production"}, "stores": {"stores", "sales", "production"},
}
SHIFT_NAME = {"S1": "Morning", "S2": "Afternoon", "S3": "Night"}


def _ticker(f: dict, meter: dict) -> list[dict]:
    k = f["cmd"]["kpis"]
    mo = f["wins"].get("momentum") or {}
    mats = f["coil"]["materials"]
    safe = sum(1 for m in mats if (m.get("arrival_prob") or 0) < 0.2)
    ms = [m for m in f["cmd"]["machines"] if m.get("oee") is not None]
    best = max(ms, key=lambda m: m["oee"]) if ms else None
    pts = float(mo.get("pts") or 0)
    out = [
        {"label": "Plant OEE", "value": _pct(k["oee"], 1), "delta": f"{'+' if pts >= 0 else '−'}{abs(pts):.1f} pts", "up": pts >= 0, "page": "oee"},
        {"label": "Good parts", "value": _pct(k["q"], 1), "delta": f"{k.get('ppm', 0):,.0f} PPM", "up": k["q"] >= 0.99, "page": "scrap"},
        {"label": "Coils safe", "value": f"{safe}/{len(mats)}", "delta": "on order" if safe < len(mats) else "all safe", "up": safe >= len(mats) / 2, "page": "inventory"},
        {"label": "Open breakdowns", "value": str(k.get("breakdowns_open", 0)), "delta": f"{k.get('tools_at_risk', 0)} tools at risk", "up": k.get("breakdowns_open", 0) <= 5, "page": "breakdowns"},
        {"label": "Agents' plan", "value": _inr(meter["plan_inr"]), "delta": f"{meter['plan_actions']} actions", "up": True, "page": "council"},
        {"label": "Already actioned", "value": _inr(meter["done_inr"]), "delta": f"{meter['done_docs']} SAP docs", "up": True, "page": "impact"},
    ]
    if best:
        out.insert(1, {"label": "Top press", "value": best["short"], "delta": _pct(best["oee"]), "up": True, "page": "oee",
                       "params": {"machine": best["machine_no"]}})
    return out


def _forecast(f: dict) -> list[dict]:
    """Next three shifts: each shift's recent OEE, with the work the agents planned into it."""
    frames = f["replay"].get("frames") or []
    plan = f["council"].get("plan") or []
    target = f["cmd"]["kpis"]["oee_target"]
    out = []
    for s in ("S1", "S2", "S3"):
        recent = [fr["oee"] for fr in frames if fr["shift"] == s and fr.get("oee") is not None][-6:]
        v = sum(recent) / len(recent) if recent else None
        work = [p for p in plan if p.get("shift") == s]
        sky = "sun" if v is not None and v >= target - 0.08 else "part" if v is not None and v >= 0.6 else "cloud"
        if any(p.get("action_type") in ("regrind", "pm") for p in work) and sky == "sun":
            sky = "part"
        note = ""
        if work:
            p = work[0]
            verb = {"regrind": "Regrind", "pm": "Check", "first_off": "First-off gate", "move": "Move job", "sunday": "Extra shift"}.get(p.get("action_type"), "Planned")
            note = f"{verb} · {p.get('short') or ''}".strip(" ·")
        out.append({"shift": s, "name": SHIFT_NAME[s], "oee": round(v, 3) if v is not None else None, "sky": sky,
                    "note": note or "Clear run", "works": len(work), "trend": [round(x, 3) for x in recent]})
    return out


def _crossteam(f: dict, role: str, pages: set) -> list[dict]:
    """One team's problem, seen from the team it lands on."""
    L = f["links"]
    out = []
    # maintenance → customers: the punch most likely to break, and whose parts it makes
    tl = sorted(f["tools"]["machines"], key=lambda t: -(t.get("prob_24h") or 0))
    if tl and (tl[0].get("prob_24h") or 0) >= 0.3:
        t = tl[0]
        cs = L["machine"].get(t["machine_no"], {}).get("customers", set())
        out.append({"from": "maintenance", "to": "sales", "tone": "crit" if t["prob_24h"] >= 0.6 else "watch",
                    "title": f"A worn punch reaches {_names(cs) or 'customers'}",
                    "text": f"{t['short']} has a {_pct(t['prob_24h'])} chance of a punch break in 24 h, and it makes parts for {len(cs) or 'several'} customer{'s' if len(cs) != 1 else ''}.",
                    "metric": _pct(t["prob_24h"]), "metric_label": "break risk", "page": "tools"})
    # stores → production: the coil most likely to run out, and the presses that would stop
    mats = sorted(f["coil"]["materials"], key=lambda m: -(m.get("arrival_prob") or 0))
    if mats and (mats[0].get("arrival_prob") or 0) >= 0.2:
        m = mats[0]
        e = L["material"].get(str(m["material_code"]), {})
        press = [store.machine_index.loc[x, "short"] if x in store.machine_index.index else x for x in e.get("machines", set())]
        out.append({"from": "stores", "to": "production", "tone": "crit" if m["arrival_prob"] >= 0.6 else "watch",
                    "title": f"Coil risk would stop {len(press) or 'some'} press{'es' if len(press) != 1 else ''}",
                    "text": f"{str(m['description'])} may run short. It feeds {_names(press) or 'production'} and orders for {_names(e.get('customers', set())) or 'customers'}. The Supply Agent has the order ready.",
                    "metric": _pct(m["arrival_prob"]), "metric_label": "chance it runs out", "page": "inventory"})
    # quality ↔ maintenance: the same press at the top of both lists
    scrap_top = [m["machine_no"] for m in f["scrap"]["by_machine"][:4]]
    bd_top = [m["machine_no"] for m in sorted(f["bd"]["machines"], key=lambda m: -(m.get("count") or 0))[:4]]
    both = [m for m in scrap_top if m in bd_top]
    if both:
        no = both[0]
        short = next((m["short"] for m in f["scrap"]["by_machine"] if m["machine_no"] == no), no)
        out.append({"from": "quality", "to": "maintenance", "tone": "watch",
                    "title": f"{short} tops both scrap and breakdowns",
                    "text": "One root cause is likely, usually worn tooling. Fixing it once helps both teams.",
                    "metric": f"#{scrap_top.index(no) + 1} · #{bd_top.index(no) + 1}", "metric_label": "scrap · breakdown rank",
                    "page": "losses", "params": {"machine": no}})
    # sales → stores: the customer whose schedules run high would make stores over-buy
    cs = sorted(f["truth"]["customers"], key=lambda c: -abs(c.get("bias_8w") or 0))
    if cs and abs(cs[0].get("bias_8w") or 0) >= 5:
        c = cs[0]
        hi = (c.get("bias_8w") or 0) > 0
        out.append({"from": "sales", "to": "stores", "tone": "good",
                    "title": f"{c['name']} schedules corrected before buying",
                    "text": f"Their orders run {abs(c['bias_8w']):.0f}% {'above' if hi else 'below'} what they take. KERNEL plans coil on the corrected figure, so Stores {'does not over-buy' if hi else 'is not caught short'}.",
                    "metric": f"{'+' if hi else '−'}{abs(c['bias_8w']):.0f}%", "metric_label": "schedule bias", "page": "forecast"})
    # capacity → sales: an overloaded press and the move that saves the delivery
    sug = (f["capacity"].get("suggestions") or [])
    over = sorted([m for m in f["capacity"]["machines"] if (m.get("peak_load") or 0) > 1], key=lambda m: -(m.get("peak_load") or 0))
    if over:
        m = over[0]
        mv = next((s for s in sug if s.get("machine_no") == m["machine_no"] and s.get("type") == "move"), None)
        cs2 = L["machine"].get(m["machine_no"], {}).get("customers", set())
        out.append({"from": "capacity", "to": "sales", "tone": "watch",
                    "title": f"{m['short']} is booked past 100%",
                    "text": f"Peak load {_pct(m['peak_load'])} puts {_names(cs2) or 'customer'} deliveries at risk."
                            + (f" Moving work to {mv['to_short']} clears it." if mv else ""),
                    "metric": _pct(m["peak_load"]), "metric_label": "peak load", "page": "capacity"})
    scope = ROLE_DEPTS.get(role)
    mine = [c for c in out if scope is None or c["from"] in scope or c["to"] in scope]
    if len(mine) < 2:
        mine += [c for c in out if c not in mine][: 2 - len(mine)]
    for c in mine:
        c.setdefault("params", {})
        c["from_label"], c["to_label"] = DEPTS[c["from"]]["label"], DEPTS[c["to"]]["label"]
        if c["page"] not in pages:
            c["page"] = None
    return mine[:4]


RITUAL = {
    "plant_head": ("09:00", "Production review with the leads", "oee"),
    "supervisor": ("Start of shift", "Shift handover and huddle", "oee"),
    "maintenance": ("08:30", "Tool room: confirm regrind slots", "tools"),
    "quality": ("First hour", "First-off checks on new setups", "scrap"),
    "planning": ("10:00", "Lock the shift schedule", "capacity"),
    "stores": ("10:30", "Supplier follow-up calls", "inventory"),
    "admin": ("Morning", "Data health check", "trust"),
}


def _agenda(role: str, need: list, watch: list, pages: set) -> list[dict]:
    out = []
    t, title, page = RITUAL.get(role, RITUAL["plant_head"])
    out.append({"when": t, "title": title, "kind": "ritual", "page": page if page in pages else None, "params": {}, "done": False})
    for nd in need:
        out.append({"when": "Now" if not nd.get("done") else "Done", "title": ("Decide: " if not nd.get("link") else "") + nd["title"],
                    "kind": "decide", "value": nd.get("value"), "key": nd.get("key"), "done": bool(nd.get("done")),
                    "page": nd.get("page"), "params": nd.get("params", {})})
    for w in watch[:2]:
        out.append({"when": "Before noon", "title": f"Check: {w['title']}", "kind": "check", "page": w.get("page"),
                    "params": w.get("params", {}), "done": False})
    return out[:6]


def _scoreboard(f: dict) -> list[dict]:
    ms = [m for m in f["cmd"]["machines"] if m.get("oee") is not None]
    frames = f["replay"].get("frames") or []
    def trend(no):
        xs = [fr["m"].get(no) for fr in frames[-9:] if fr.get("m", {}).get(no) is not None]
        if len(xs) < 4:
            return 0
        return sum(xs[-3:]) / 3 - sum(xs[:-3]) / len(xs[:-3])   # last 3 shifts vs the 6 before
    ms = sorted(ms, key=lambda m: -m["oee"])
    pick = ms[:3] + ms[-3:] if len(ms) > 6 else ms
    return [{"machine_no": m["machine_no"], "short": m["short"], "oee": m["oee"], "rank": ms.index(m) + 1,
             "move": round(trend(m["machine_no"]), 3), "status": m.get("status")} for m in pick]


def my_brief(user: dict) -> dict:
    return _my_brief(user["role"], user.get("role_name", ""), tuple(sorted(user.get("pages") or [])))


@memo
def _my_brief(role: str, role_name: str, pages_t: tuple) -> dict:
    from .execbrief import exec_brief
    f = _facts()
    pages = set(pages_t)
    cfg = ROLE.get(role, ROLE["plant_head"])
    user = {"role": role, "role_name": role_name, "pages": list(pages)}
    x = exec_brief(user)
    recs = x["recs"]
    k = f["cmd"]["kpis"]

    # Needs you — the decisions this role owns (plant head: the most valuable across the plant)
    acts = cfg["acts"]
    mine = [r for r in recs if acts is None or r["item"].get("action_type") in acts]
    mine.sort(key=lambda r: (r["done"] is not None, not r["can_approve"], -(r["value_inr"] or 0)))
    need = [{"key": r["key"], "title": r["title"], "where": r["where"], "value_inr": r["value_inr"], "value": _inr(r["value_inr"]),
             "evidence": r["confidence"]["basis"], "confidence": r["confidence"]["level"], "verb": r["verb"], "dept": r["dept"],
             "agent": r["agent"], "can_approve": r["can_approve"], "done": r["done"], "sap": r.get("sap"), "item": r["item"],
             "page": {"pr": "inventory", "first_off": "scrap", "move": "capacity", "sunday": "capacity", "regrind": "tools", "pm": "breakdowns"}
             .get(r["item"].get("action_type"), "council"),
             "params": {"machine": r["item"]["machine_no"]} if r["item"].get("machine_no") else {}} for r in mine[:3]]
    for nd in need:
        if nd["page"] not in pages:
            nd["page"] = None
    if role == "admin":
        n = f["nudges"]
        le = store.t("loss_events")
        need = [
            {"key": "nudges", "title": "Close the logging gaps", "where": f"{len(n)} shifts where a press ran with nothing logged",
             "value": str(len(n)), "evidence": "Operators get a voice prompt for each gap", "verb": "Open", "page": "voice" if "voice" in pages else None,
             "params": {}, "link": True},
            {"key": "uncoded", "title": "Code the uncoded loss entries", "where": "Entries without a loss code can't be valued",
             "value": str(int(le.norm_code.isna().sum())), "evidence": "Shown in data health", "verb": "Open", "page": "trust", "params": {}, "link": True},
            {"key": "policy", "title": "Review agent autonomy", "where": "Which actions agents may take on their own",
             "value": f"{sum(1 for v in act.policies().values() if v.get('level') == 'auto')}", "evidence": "Suggest → approve → auto within a ₹ limit",
             "verb": "Review", "page": "trust", "params": {}, "link": True},
        ]

    good = _good(None if role == "admin" else cfg["wins"], f, pages)   # always plant news, never software stats
    if role in ("stores", "planning"):
        best = max(f["coil"]["suppliers"], key=lambda s: s.get("otif_pct") or 0, default=None)
        if best:
            good.insert(1, {"title": f"{best['name']} delivers reliably", "value": f"{best.get('otif_pct', 0):.0f}%",
                            "sub": "On time and in full", "icon": "box", "page": "inventory" if "inventory" in pages else None, "params": {}})
        good = good[:3]
    watch = _watch(cfg["watch"], f)
    for w in watch:
        if w["page"] not in pages:
            w["page"] = None
    vitals = [v for v in (_safe(lambda kk=kk: _vital(kk, f)) for kk in cfg["vitals"]) if v]
    for v in vitals:
        if v["page"] not in pages:
            v["page"] = None

    # ₹ meter: today's loss rate and what the plan can win back
    mo = f["wins"].get("momentum") or {}
    per_day = float(mo.get("loss_per_day_now") or 0) or float(k["lost_value_inr"]) / max(1, len(f["cmd"]["trend"]))
    plan_inr = sum(r["value_inr"] for r in recs)
    done_inr = float(x["hero"].get("actioned_inr") or 0)
    meter = {"per_day": round(per_day), "per_sec": round(per_day / 86400, 2), "plan_inr": round(plan_inr), "plan_actions": len(recs),
             "done_inr": round(done_inr), "done_docs": x["hero"].get("actioned", 0), "oee_pts": x["hero"].get("oee_pts")}

    # headline: facts → GPT-4.1 (or the template)
    open_n = sum(1 for nd in need if not nd.get("done") and not nd.get("link"))
    bad = need[0] if need else None
    lead_good = good[0] if good else None
    fb = []
    if lead_good:
        fb.append(f"{lead_good['title']} ({lead_good['value']}).")
    if bad:
        fb.append(f"{'Your first decision' if open_n else 'Top item'}: {bad['title'].lower()} — worth {bad['value']}." if not bad.get("link")
                  else f"{bad['title']}: {bad['where'].lower()}.")
    if watch:
        fb.append(f"I'm watching {len(watch)} thing{'s' if len(watch) > 1 else ''} for you, starting with {watch[0]['title']}.")
    fallback = " ".join(fb) or "A quiet night — nothing needs you right now."
    facts = (f"Reader: {role_name}. Good news: {[g['title'] + ' ' + g['value'] for g in good]}. "
             f"Decisions waiting for them: {[(nd['title'], nd['value']) for nd in need]}. "
             f"Being watched: {[w['title'] for w in watch]}. Plant OEE {_pct(k['oee'], 1)} vs target {_pct(k['oee_target'])}, "
             f"trend {'up' if mo.get('up') else 'down'} {abs(mo.get('pts', 0)):.1f} pts.")
    text, mode = polish("You are KERNEL, the plant's AI assistant, greeting one manager at the start of their day. "
                        "Write exactly three short sentences, in second person: what went well, what needs them, what you are watching. "
                        "At most 50 words in total and at most one ₹ figure. Name at most two items per sentence. "
                        "Never mention dates, days of the month or the data period. No greeting, no bullet points, no brackets.",
                        facts, fallback, max_tokens=160)

    return {
        "role": role, "role_name": role_name, "headline": {"text": text, "mode": mode},
        "mood": "good" if k["oee"] >= k["oee_target"] else "mixed" if (mo.get("up") or k["oee"] >= 0.6) else "tough",
        "meter": meter, "relay": _relay(f, recs, pages, len(need)), "plan_date": x["plan_date"],
        "need": need, "need_total": sum(1 for r in mine if not r["done"]), "good": good, "watch": watch, "vitals": vitals,
        "asks": ASKS.get(role, ASKS["plant_head"]),
        "can_council": "council" in pages,
        # the newspaper sections
        "ticker": _safe(lambda: _ticker(f, meter), []), "forecast": _safe(lambda: _forecast(f), []),
        "crossteam": _safe(lambda: _crossteam(f, role, pages), []), "agenda": _agenda(role, need, watch, pages),
        "scoreboard": _safe(lambda: _scoreboard(f), []), "trend": [t["oee"] for t in f["cmd"]["trend"] if t["oee"] is not None],
        "kpis": {**{kk: k.get(kk) for kk in ("oee", "a", "p", "q", "oee_target", "ppm", "breakdowns_open", "tools_at_risk")},
                 "oee_pts": round(float(mo.get("pts") or 0), 1), "oee_up": bool(mo.get("up")),
                 "coils_safe": sum(1 for m in f["coil"]["materials"] if (m.get("arrival_prob") or 0) < 0.2),
                 "coils_total": len(f["coil"]["materials"])},
        "series": {kk: [t[kk] for t in f["cmd"]["trend"] if t.get(kk) is not None] for kk in ("oee", "a", "p", "q")},
    }
