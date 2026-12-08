"""Chapter 5 · Prove — the Impact Ledger and the Trust Center, written for business readers.

Impact Ledger: one funnel, a month at a time, nothing counted twice.
    Opportunity   Shop Floor's ladder: to target ⊂ to each press's own best ⊂ full potential (nested, never added)
    Committed     agent actions that were approved or ran automatically, with the ₹ each expects
    Proven        before-vs-after on each action's own metric, 30 days later. The live window can't show results yet,
                  so clearly labelled DEMO examples show what a verdict looks like (they can be hidden).
    Working capital (cash in stock, phantom demand) is one-off money, shown apart from the monthly figures.
    No payback figure: this is a POC.

Trust Center: who may do what (plain words, admin-editable), plain-language method cards (one per "How it's calculated"
link), data-health lights, a readable audit trail, and what the AI does and does not do."""
from __future__ import annotations

import datetime as dt

from .. import actions as act
from ..config import settings
from ..store import store

ROLE = {"maintenance": "Maintenance", "supervisor": "Supervisor", "planning": "Planning", "quality": "Quality",
        "stores": "Stores", "plant_head": "Plant Head", "admin": "Admin"}
METRIC = {
    "regrind": ("Punch-break minutes a day on {m}", "min/day"),
    "pm": ("Breakdown and punch-break minutes a day on {m}", "min/day"),
    "move": ("Overload hours on the source press", "h"),
    "first_off": ("Setting scrap per setup on {m}", "pcs/setup"),
    "pr": ("Line-stop minutes for 'no material'", "min/day"),
    "sunday": ("Overload hours closed in the month", "h"),
    "transfer": ("Minutes of the copied loss per 1,000 planned minutes on {m}", "min"),
    "spares": ("Repair time of the next breakdown on {m}", "h"),
    "recipe": ("Setting scrap per setup on {m}", "pcs/setup"),
}
NO_VALUE = {"notify", "watch", "report"}


def _fmt(v: float) -> str:
    a = abs(v)
    return f"₹{v/1e7:.2f} Cr" if a >= 1e7 else f"₹{v/1e5:.1f} L" if a >= 1e5 else f"₹{v/1e3:.1f} K" if a >= 1e3 else f"₹{v:,.0f}"


def _baseline(kind: str, m: str | None) -> float | None:
    le = store.t("loss_events")
    days = max(1, le.prod_date.nunique())
    if kind in ("regrind", "pm") and m:
        return float(le[(le.machine_no == m) & (le.norm_code == "A05.0")].loss_value.sum()) / days
    if kind in ("first_off", "recipe") and m:
        s = store.t("setup_records")
        g = s[s.machine_no == m]
        return float(g.setting_scrap_pcs.mean()) if len(g) else None
    if kind == "pr":
        return float(le[le.norm_code == "A03.0"].loss_value.sum()) / days
    return None


# ============================================================================ Impact Ledger
def impact(role: str = "plant_head") -> dict:
    from .foresight import coil_story
    from .lossstory import story as ls
    from .shopfloor import story as sf
    h = sf()["hidden"]
    l_ = ls()
    c_ = coil_story()
    ladder = [
        {"key": "target", "label": f"Reach the {h['target']*100:.0f}% OEE target", "value_inr": round(h["to_target_inr"]),
         "note": "Realistic first goal — other plants run here."},
        {"key": "own_best", "label": "Every press at its own best", "value_inr": round(h["to_own_best_inr"]),
         "note": "Each press has already done this on good shifts."},
        {"key": "full", "label": "Full potential", "value_inr": round(h["to_full_inr"]),
         "note": "Every planned minute making good parts — the ceiling, not a target."},
    ]
    see_all = role in ("plant_head", "admin")
    rows = []
    for a in act.list_actions(500):
        t = a.get("action_type")
        if t in NO_VALUE and t != "report":
            continue
        owner = a.get("owner_role") or act.ACTION_TYPES.get(t, {}).get("owner")
        if not see_all and owner != role and a.get("role_code") != role:
            continue
        m = a.get("machine_no")
        short = store.mname(m) if m else None
        pdate = dt.date.fromisoformat(str(a["plan_date"])[:10]) if a.get("plan_date") else store.window[1]
        mt = METRIC.get(t)
        base = _baseline(t, m)
        rows.append({"doc_no": a.get("doc_no"), "title": a.get("title"), "type": t, "label": act.ACTION_TYPES.get(t, {}).get("label", t),
                     "machine": short, "owner": ROLE.get(owner, owner), "by": a.get("decided_by"), "mode": a.get("mode"),
                     "at": str(a.get("created_at"))[:16].replace("T", " "), "expected_inr": 0 if t in NO_VALUE else round(float(a.get("value_inr") or 0)),
                     "metric": mt[0].format(m=short or "the line") if mt else None, "unit": mt[1] if mt else None,
                     "before": round(base, 1) if base is not None else None, "verify_on": (pdate + dt.timedelta(days=30)).isoformat(),
                     "status": "document" if t == "report" else "measuring"})
    committed = sum(r["expected_inr"] for r in rows)
    by_owner: dict[str, float] = {}
    for r in rows:
        if r["expected_inr"]:
            by_owner[r["owner"]] = by_owner.get(r["owner"], 0) + r["expected_inr"]
    demo = _demo_examples()
    proven_demo = sum(d_["verified_inr"] for d_ in demo if d_["verdict"] != "No change")
    return {
        "ladder": ladder, "fixlist_inr": l_["recoverable_inr"],
        "committed_inr": round(committed), "committed_n": sum(1 for r in rows if r["expected_inr"]), "documents_n": sum(1 for r in rows if r["type"] == "report"),
        "by_owner": [{"owner": k, "value_inr": round(v)} for k, v in sorted(by_owner.items(), key=lambda kv: -kv[1])],
        "proven_live_inr": 0, "actions": rows, "demo": demo, "proven_demo_inr": round(proven_demo),
        "working_capital": {"cash_locked_inr": c_["cash_locked_inr"], "top": (c_["top_excess"] or {}).get("description"),
                            "top_inr": (c_["top_excess"] or {}).get("excess_inr"), "phantom_inr": (c_["phantom"] or {}).get("inr")},
        "scope": "all departments" if see_all else f"{ROLE.get(role, role)} actions",
        "headline": (f"Up to {_fmt(h['to_own_best_inr'])} a month is within reach on this floor — every press running at its own best. "
                     + (f"{_fmt(committed)} a month of it is already committed through {sum(1 for r in rows if r['expected_inr'])} actions."
                        if committed else "No action has been committed yet: start from Loss Analysis, Breakdowns or Ask KERNEL AI.")),
        "method": {"opportunity": "From Shop Floor. The three steps are nested — reaching target is part of reaching own best, which is "
                                  "part of full potential — so they are never added together.",
                   "committed": "The ₹ each approved or automatic action expects, as drafted (per month where the action is recurring).",
                   "proven": "30 days after an action, KERNEL AI compares its own metric with the baseline before it. Verified ₹ = the change "
                             "× the value of one unit (minute, piece). Below 10 % change = 'No change'."},
    }


def _demo_examples() -> list[dict]:
    """Five worked verdicts on real presses, clearly marked DEMO: what Prove will show once actions have run 30 days."""
    from .foresight import tools_board
    from .lossstory import story as ls
    out = []
    try:
        tb = tools_board()["rows"]
        rg = next((r for r in tb if r["decision"] == "regrind"), None)
        cz = next((r for r in tb if r["decision"] == "cause"), None)
        f = ls()["fixes"]
        tw = f[0]["twin"] if f and f[0].get("twin") else None
        vpm = lambda m: store.value_per_min.get(m, 30.0)  # noqa: E731
        if rg:
            b = _baseline("regrind", rg["machine_no"]) or 30
            a = b * 0.48
            out.append({"title": f"Regrind on schedule · {rg['short']}", "type": "regrind", "metric": "Punch-break minutes a day", "unit": "min/day",
                        "before": round(b, 1), "after": round(a, 1), "verified_inr": round((b - a) * 30 * vpm(rg["machine_no"])), "verdict": "Worked"})
        if tw:
            a = tw["rate"] * 0.62
            out.append({"title": f"Copy {tw['peer_short']}'s way · {f[0]['desc'].lower()} on {tw['short']}", "type": "transfer",
                        "metric": "Minutes per 1,000 planned min", "unit": "min", "before": tw["rate"], "after": round(a, 1),
                        "verified_inr": round(tw["gain_inr"] * (tw["rate"] - a) / max(0.1, tw["rate"] - tw["median"]) * 0.8), "verdict": "Worked"})
        from .qstory import story as qs
        g = qs("plant_head")["groups"]
        if g:
            x = g[0]
            out.append({"title": f"First-off gate · {x['short']} · part {x['part_no']}", "type": "first_off", "metric": "Setting scrap per setup",
                        "unit": "pcs/setup", "before": x["median"], "after": round(x["median"] * 0.7), "verified_inr": round(x["value_inr"] * 0.5),
                        "verdict": "Partly"})
        if cz:
            b = _baseline("pm", cz["machine_no"]) or 20
            out.append({"title": f"Root-cause work order · {cz['short']}", "type": "pm", "metric": "Punch-break minutes a day", "unit": "min/day",
                        "before": round(b, 1), "after": round(b * 0.95, 1), "verified_inr": 0, "verdict": "No change",
                        "lesson": "Breaks continued at the same rate — the next step is the die alignment check, not more regrinds."})
        out.append({"title": "Expedited coil · C75S strip 3.0 × 62 mm", "type": "pr", "metric": "Line-stop minutes for 'no material'", "unit": "min/day",
                    "before": round(_baseline("pr", None) or 0, 1), "after": 0.0, "verified_inr": 0, "verdict": "Worked",
                    "lesson": "No stop for this coil. Value counted under working capital, not as monthly gain."})
    except Exception:  # noqa: BLE001
        pass
    for d_ in out:
        d_["demo"] = True
    return out


# ============================================================================ Trust Center
CARDS = [
    # key, title, method, sentence, example (format with live numbers in trust()), accuracy, limits, technical
    ("oee", "OEE and the hidden factory", "analytics",
     "OEE = how much of the planned time became good parts: availability × speed × quality.",
     "Plant OEE {oee} over {days} days → {to_full} a month of value to win back at full potential.",
     "Matches the shop-floor export minute for minute.", "Speed uses the rated strokes per minute; where that rate is estimated, it says so.",
     "Time-weighted A × P × Q per shift; P capped at 1. ₹ = minutes × the machine's contribution per running minute (actual pieces × part price × 30 % margin ÷ run minutes)."),
    ("recoverable", "Recoverable value (fix list)", "analytics",
     "For each cause, every machine is compared only with machines of its own type. Bringing those above the typical level down to it is the recoverable value.",
     "Coil loading: one press needs 40 minutes per 1,000 planned minutes, its best sister 7 → about {rec_top} a month if it reaches typical.",
     "Uses the plant's own numbers; no outside benchmark.", "Different parts on different machines can explain part of a gap.",
     "Rate = loss minutes (or pieces) per 1,000 planned minutes, per machine type with ≥ 3 machines that have the cause ≥ 3 times; median as 'typical'; ₹ per month = window × 30 ÷ days."),
    ("why", "Why-Engine", "analytics",
     "Takes one bad day and compares every cause with its usual level on all other days, turning each change into OEE points.",
     "Plant on its worst day: each cause that grew is listed with its points; the part the loss sheet can't explain is shown separately.",
     "The explained points add up to the gap that was observed.", "Shows association, not a controlled experiment.",
     "Δ minutes ÷ planned production time × the other two OEE factors; counterfactual adds the top three back."),
    ("chains", "Loss chains", "analytics",
     "Checks whether one cause makes another more likely in the next shift on the same machine.",
     "After a bin changeover, coil loading follows in the next shift twice as often as normal.",
     "Shown only when seen at least 4 times and at least 1.8× normal.", "Co-occurrence, not proof of cause.",
     "Lift = P(B in shift t+1 | A in shift t) ÷ P(B in any shift)."),
    ("breakdown-cost", "What breakdowns cost", "analytics",
     "Breakdown minutes on production machines × what that machine earns per running minute.",
     "Production machines: {bd_cost} a month.", "Records longer than 7 days are capped as logging errors.",
     "Machines without a production record have hours but no ₹.", "Monthly = log value × 30 ÷ days the log covers."),
    ("reliability", "Who is likely to fail next", "ml",
     "Learns, for each kind of fault, how long machines usually run between failures, and turns the days since the last one into a chance of failing this week.",
     "The top machine on the list has a {nxt_p}% chance of a breakdown in the next 7 days.",
     "Fitted on the plant's own gaps between failures (pooled per fault family).",
     "Few failures per family mean wide uncertainty; improves as the log grows.",
     "Weibull MLE per fault family on days between failures; P(fail in 7 d | survived s) = 1 − exp(−((s+7)/η)^β + (s/η)^β)."),
    ("fixlib", "Fix Library", "ml",
     "Groups past breakdown notes that describe the same symptom, and shows the fix that was used most — and how often that kind of fix held.",
     "Hydraulic oil leaks: 'replaced the O-ring' 11 times.", "Every answer lists the past cases it is based on.",
     "Only as good as the technicians' notes; notes with no real fix are left out.",
     "TF-IDF on problem + cause text, cosine clustering within fault family; GPT-4.1 only rewrites the wording."),
    ("setup-win", "Setup consistency", "analytics",
     "For each press and part, compares every setup with the average of its three best.",
     "{win_pcs} pieces a month would be saved if every setup were as good as the best third.",
     "Uses the plant's own setup records.", "Only press + part combinations with 3 or more setups are counted.",
     "Σ max(0, setup scrap − mean of best 3) per group; monthly = × 30 ÷ days of setups."),
    ("setup-drivers", "What makes a good setup", "analytics",
     "Compares setting scrap with how far each setting drifted from that press and part's own best recipe.",
     "When stroke rate drifts more than 5 % from the best recipe, setups make about 3× the scrap.",
     "Relative to each group's normal, so different parts compare fairly.", "Correlation, not a designed experiment.",
     "|setting − best recipe| ÷ best recipe vs setup scrap ÷ group median; 'off' = > 5 %."),
    ("preflight", "Pre-flight check", "ml",
     "Before a setup starts, predicts its setting scrap from the planned settings.",
     "A plan with stroke rate and V-ring force off-recipe is predicted at about twice the normal scrap.",
     "Typical miss ±{pf_mae} pieces vs ±{pf_base} for simply guessing the normal (cross-validated).",
     "Learned from {pf_n} setups; a few very bad setups are hard to predict exactly.",
     "Ridge regression of log(scrap ÷ group median) on relative deviations from the best recipe; 5-fold CV, median absolute error."),
    ("toollife", "Tool life: regrind, fix the cause, or leave it", "ml",
     "Each press gets its own failure pattern from its punch breaks: wears out, random, or early. That decides whether a regrind helps.",
     "{tl_head}", "Same numbers on the Morning Brief and the Agent Council.",
     "Presses with fewer than 4 gaps between breaks use the plant default pattern.",
     "Weibull per press on strokes between T01 break episodes (β fitted when ≥ 4 gaps); P(break in 24 h | strokes survived)."),
    ("truth", "Customer Truth Index", "analytics",
     "How close each customer's 8-week schedule is to what they finally call off.",
     "{truth_low}", "Industry guidance (VDA) calls under 90 % poor.", "Needs the history of schedule versions from EDI.",
     "1 − Σ|schedule − call-off| ÷ Σ call-off per horizon; expected = schedule ÷ (1 + bias)."),
    ("forecast", "Demand forecast", "ml",
     "Five forecasting methods compete on each customer's own history; the one that would have been most accurate wins.",
     "Back-tested on the last six months, three months ahead.", "Typical error shown next to every customer.",
     "Longer history makes it better.", "Rolling-origin back-test, WAPE; P10–P90 from the winner's own errors."),
    ("capacity", "Capacity", "analytics",
     "Hours each machine needs for the forecast, divided by the hours it has, at its own OEE.",
     "Above 100 % means more work than time in that month.", "Uses each machine's measured OEE.", "Sundays off unless the scenario says otherwise.",
     "need_h = Σ qty ÷ (SPM × 60 × OEE); avail_h = working days × (1,440 − planned stop minutes) ÷ 60."),
    ("optimiser", "The cheapest way through", "optimiser",
     "Tries every mix of OEE recovery, moving parts to a sister press and Sunday shifts, and picks the cheapest that closes every gap.",
     "Shows the plan and its total cost.", "Exact for the costs given.", "The costs of each lever are assumptions an admin can change.",
     "Linear programme (SciPy HiGHS)."),
    ("coil", "Coil risk", "simulation",
     "Plays out 2,000 possible futures for every coil — different demand, different supplier delays — and counts how often stock runs out.",
     "{coil_head}", "A probability, not a single date.", "Depends on stock and open-order accuracy.",
     "Monte Carlo: lognormal daily demand (σ 25 %), supplier lateness from OTIF with Gamma delays."),
    ("cash", "Money in the store", "analytics",
     "Stock beyond safety stock + lead time + 30 days, and steel the plan would buy for volume customers won't call off.",
     "{cash}", "From the stock position and the Truth Index.", "One-off money, never added to monthly figures.",
     "Excess = on hand − (safety + daily use × (lead time + 30)) × price."),
]


def _examples() -> dict:
    ex = {}
    try:
        from .shopfloor import story as sf
        s = sf()
        ex.update(oee=f"{s['hidden']['oee']*100:.1f}%", days=s["days"], to_full=_fmt(s["hidden"]["to_full_inr"]))
    except Exception:  # noqa: BLE001
        pass
    try:
        from .lossstory import story as ls
        f = ls()["fixes"]
        ex["rec_top"] = _fmt(f[0]["twin"]["gain_inr"]) if f and f[0].get("twin") else "—"
    except Exception:  # noqa: BLE001
        pass
    try:
        from .maint import story as ms
        m = ms()
        ex.update(bd_cost=_fmt(m["cost"]["press_inr"]), nxt_p=f"{(m['next'][0]['p7'] if m['next'] else 0)*100:.0f}")
    except Exception:  # noqa: BLE001
        pass
    try:
        from .qstory import story as qs
        q = qs("plant_head")
        ex.update(win_pcs=f"{q['kpis']['win_pcs']:,}", pf_mae=f"{q['model']['mae']:.0f}", pf_base=f"{q['model']['mae_base']:.0f}", pf_n=q["model"]["n"])
    except Exception:  # noqa: BLE001
        pass
    try:
        from .foresight import coil_story, demand_story, tools_board
        ex["tl_head"] = tools_board()["headline"]
        d = demand_story()
        low = min((c for c in d["customers"] if c["truth"] is not None), key=lambda c: c["truth"], default=None)
        ex["truth_low"] = low["text"] if low else "—"
        c = coil_story()
        ex["coil_head"] = c["headline"].split(" Separately")[0]
        ex["cash"] = (f"{_fmt(c['cash_locked_inr'])} beyond need; {c['top_excess']['description']} is "
                      f"{c['top_excess']['excess_inr']/max(1, c['cash_locked_inr'])*100:.0f}% of it." if c.get("top_excess") else _fmt(c["cash_locked_inr"]))
    except Exception:  # noqa: BLE001
        pass
    return ex


class _Safe(dict):
    def __missing__(self, k):
        return "—"


def _health() -> list[dict]:
    le = store.t("loss_events")
    p = store.t("production_log")
    b = store.t("breakdowns")
    s = store.t("setup_records")
    days = int(p.prod_date.nunique())
    unc = float(le.norm_code.isna().mean())
    keys = set(zip(le.machine_no, le.prod_date, le.shift_code))
    silent = sum(1 for k in zip(p.machine_no, p.prod_date, p.shift_code) if k not in keys)
    nofix = int(b.corrective_action.isna().sum())
    nosetup = int(s.setup_min.isna().sum())
    try:
        from .planboard import mrp
        nobom = int(mrp(True)["kpis"]["parts_without_bom"])
    except Exception:  # noqa: BLE001
        nobom = 0

    def light(v, g, a):
        return "green" if v <= g else "amber" if v <= a else "red"
    return [
        {"key": "window", "label": "History available", "value": f"{days} production days", "status": "amber" if days < 30 else "green",
         "affects": "Monthly ₹ figures are scaled from this window; trends need 3+ months.", "fix": "Connect the live loss-code feed."},
        {"key": "uncoded", "label": "Loss entries without a code", "value": f"{unc*100:.1f}%", "status": light(unc, 0.02, 0.06),
         "affects": "Their minutes can't be placed in the fix list.", "fix": "Make the loss code mandatory in the shop-floor entry."},
        {"key": "silent", "label": "Shifts with production but no loss entry", "value": f"{silent} of {len(p)}", "status": light(silent / max(1, len(p)), 0.05, 0.2),
         "affects": "Stops in those shifts show up only as 'not in the loss sheet'.", "fix": "Ask supervisors to confirm 'no loss' explicitly."},
        {"key": "nofix", "label": "Breakdowns without a fix note", "value": f"{nofix} of {len(b)}", "status": light(nofix / max(1, len(b)), 0.03, 0.1),
         "affects": "The Fix Library and fix durability can't learn from them.", "fix": "Close-out list on the Breakdowns page."},
        {"key": "nobom", "label": "Parts without a bill of material", "value": f"{nobom}", "status": light(nobom, 0, 10),
         "affects": "Their steel isn't in the coil plan.", "fix": "Add kg per piece in SAP (material master)."},
        {"key": "setupmin", "label": "Setups without a duration", "value": f"{nosetup} of {len(s)}", "status": light(nosetup / max(1, len(s)), 0.1, 0.4),
         "affects": "Setup time can't be compared with setup scrap yet.", "fix": "Record start and end of each setup."},
    ]


def cards() -> list[dict]:
    ex = _Safe(_examples())
    return [{"key": k, "title": t, "method": m, "sentence": s1, "example": e.format_map(ex), "accuracy": acc.format_map(ex),
             "limits": lim.format_map(ex), "technical": tech} for k, t, m, s1, e, acc, lim, tech in CARDS]


def trust() -> dict:
    from ..db import query_df
    counts = query_df("SELECT relname AS table, n_live_tup AS rows FROM pg_stat_user_tables WHERE schemaname = %s ORDER BY relname",
                      (settings.schema,))
    tables = [{"table": r.table, "rows": int(r.rows)} for r in counts.itertuples()]
    pol = act.policies()
    rules = []
    for k, v in pol.items():
        appr = ["Plant Head"] + [ROLE.get(r_, r_) for r_ in v.get("approvers", []) if r_ != "plant_head"]
        lvl = v["level"]
        what = (f"runs on its own up to {_fmt(v['limit_inr'])}; above that a person approves" if lvl == "auto" and v.get("limit_inr")
                else "runs on its own" if lvl == "auto" else "is only suggested — nobody can post it from KERNEL AI" if lvl == "suggest"
                else "needs a person to approve it")
        lab = v.get("label", k)
        lab = lab if lab.split()[0] in ("Sunday",) else lab[:1].lower() + lab[1:]
        art = "An" if lab[:1].lower() in "aeiou" else "A"
        rules.append({"action_type": k, "label": v.get("label", k), "sap": v.get("sap"), "level": lvl, "limit_inr": v.get("limit_inr", 0),
                      "approvers": appr, "sentence": f"{art} {lab} ({v.get('sap')}) {what}. Who can approve: {', '.join(appr)}."})
    return {"tables": tables, "cards": cards(), "rules": rules, "levels": act.LEVELS, "health": _health(), "llm": settings.llm_enabled,
            "window": f"{store.window[0]:%d %b} – {store.window[1]:%d %b %Y}",
            "ai": {"does": ["Writes sentences (headlines, shift stories, buyer and supplier notes) from numbers KERNEL AI calculated",
                            "Understands questions typed in Ask KERNEL AI and what-ifs typed on Capacity",
                            "Rewrites technicians' breakdown notes into clear English for the Fix Library"],
                   "never": ["Never invents a number — it is told to use only the figures given, and every figure on screen comes from SQL or Python",
                             "Never posts to SAP or approves anything — agents draft, people approve",
                             "Never sees passwords or personal data beyond names already in the plant records"],
                   "fallback": "Without the AI key every page still works: the same facts, written by KERNEL AI's own sentence templates."}}


AUDIT_WORDS = {
    "login": "signed in", "ask": "asked KERNEL AI", "ask:draft-action": "had KERNEL AI draft an action", "ask:export": "exported an answer", "ask:document": "had KERNEL AI write a document",
    "agent:execute": "approved and posted", "policy": "changed what an agent may do", "agents:reset": "reset the demo actions",
    "copilot": "asked the maintenance copilot", "settings": "changed a setting", "user": "changed a user", "refresh": "reloaded the data",
}


def audit_rows(df) -> list[dict]:
    out = []
    for r in df.itertuples():
        d = r.detail if isinstance(r.detail, dict) else {}
        verb = AUDIT_WORDS.get(r.action, r.action.replace(":", " "))
        what = d.get("q") or d.get("doc_no") or d.get("type") or d.get("key") or ""
        out.append({"ts": str(r.ts)[:16].replace("T", " "), "who": ROLE.get(r.role_code, r.role_code or "—"), "email": r.user_email,
                    "action": r.action, "kind": "sign-in" if r.action == "login" else "action" if r.action in ("agent:execute", "ask:draft-action", "ask:export", "ask:document")
                    else "setting" if r.action in ("policy", "settings", "user", "agents:reset", "refresh") else "question",
                    "sentence": f"{ROLE.get(r.role_code, r.role_code or 'Someone')} {verb}" + (f": {what}" if what else ""), "detail": d})
    return out
