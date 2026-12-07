"""Chapter 5 · Prove — the Impact Ledger (what was found, what was actioned, how each action will be verified)
and the Trust Center (data provenance, model cards, guardrails, agent autonomy)."""
from __future__ import annotations

import datetime as dt

from .. import actions as act
from ..config import settings
from ..store import store
from .common import losses

METRIC = {
    "regrind": "Unplanned T01 break minutes on {m} vs 17-day baseline",
    "pm": "T01 / breakdown minutes on {m} vs 17-day baseline",
    "move": "Pieces delivered on schedule for the moved batch",
    "first_off": "Setting scrap per setup on {m} vs learned target",
    "pr": "Line-stop minutes for 'no material' (A03.0)",
    "sunday": "Overload hours closed in the month",
}


def _baseline(kind: str, m: str | None) -> str:
    le = losses()
    days = max(1, le.prod_date.nunique())
    if kind in ("regrind", "pm") and m:
        v = float(le[(le.machine_no == m) & (le.norm_code == "A05.0")].loss_value.sum()) / days
        return f"{v:,.0f} min/day"
    if kind == "first_off" and m:
        s = store.t("setup_records")
        g = s[s.machine_no == m]
        return f"{g.setting_scrap_pcs.mean():,.0f} pcs/setup" if len(g) else "—"
    if kind == "pr":
        v = float(le[le.norm_code == "A03.0"].loss_value.sum()) / days
        return f"{v:,.0f} min/day plant-wide"
    return "—"


def impact() -> dict:
    from .diagnose import loss_dna
    from .foresee import coil_risk, reliability
    from .pulse import sankey, speed_loss, thread
    sk = sankey()
    found = [
        {"chapter": "Pulse", "item": "Hidden factory — non-planned losses valued in ₹", "value_inr": sk["lost_inr"], "basis": "Loss codes × part prices"},
        {"chapter": "Pulse", "item": "Hidden speed loss vs each press's own best rate", "value_inr": speed_loss()["total_inr"], "basis": "Derived counts"},
        {"chapter": "Diagnose", "item": "Peer-twin gaps (bring each loss code to the family median)", "value_inr": sum(t["value_inr"] for t in loss_dna()["twins"]), "basis": "Loss codes"},
        {"chapter": "Foresee", "item": "Optimal regrind intervals vs run-to-failure (per month)", "value_inr": sum(m.get("saving_month_inr") or 0 for m in reliability()["machines"]), "basis": "T01 records"},
        {"chapter": "Foresee", "item": "Cash locked in excess coil", "value_inr": coil_risk()["cash_locked_inr"], "basis": "Stock position"},
    ]
    rows = []
    for a in act.list_actions(500):
        if a.get("action_type") in ("notify", "watch"):
            continue
        t = a["action_type"]
        pdate = dt.date.fromisoformat(a["plan_date"]) if a.get("plan_date") else store.window[1]
        rows.append({"doc_no": a["doc_no"], "title": a["title"], "type": t, "label": act.ACTION_TYPES.get(t, {}).get("label", t),
                     "machine": store.mname(a["machine_no"]) if a.get("machine_no") else None, "mode": a.get("mode"),
                     "by": a.get("decided_by"), "at": a.get("created_at"), "predicted_inr": a.get("value_inr") or 0,
                     "metric": METRIC.get(t, "—").format(m=store.mname(a["machine_no"]) if a.get("machine_no") else "the line"),
                     "baseline": _baseline(t, a.get("machine_no")), "verify_on": (pdate + dt.timedelta(days=30)).isoformat(),
                     "realised_inr": None, "status": "Verifying" if a.get("status") == "executed" else a.get("status")})
    actioned = sum(r["predicted_inr"] for r in rows)
    th = thread()
    return {
        "found": found, "found_total_inr": sum(f["value_inr"] for f in found if "Cash" not in f["item"]),
        "cash_inr": coil_risk()["cash_locked_inr"], "actioned_inr": round(actioned), "actions": rows,
        "verified_inr": 0, "thread": th,
        "proof_plan": [
            {"days": "Day 0–14", "title": "Connect", "text": "Live loss-code feed from the shop floor + read-only SAP (sales, schedules, stock, POs)."},
            {"days": "Day 15–45", "title": "Run", "text": "Agents in approve-mode on two presses (incl. MFA-1). Every action posts a SAP document after approval."},
            {"days": "Day 46–90", "title": "Prove", "text": "Measure each action against its baseline below; publish realised ₹ here. Template the rollout for Pune."},
        ],
        "closing": (f"KERNEL found ₹{sum(f['value_inr'] for f in found if 'Cash' not in f['item'])/1e5:,.1f} L of "
                    f"recoverable value. {len(rows)} actions are already executed and waiting to be verified."),
    }


MODEL_CARDS = [
    {"name": "OEE & Hidden-factory ledger", "chapter": "Pulse", "method": "Time-weighted A × P × Q; lost minutes × SPM × part price × margin",
     "data": "Loss codes and part prices", "validation": "Reconciles to the loss export minute-for-minute",
     "limits": "Piece counts are derived from losses × SPM until production counts are shared"},
    {"name": "Why-Engine (causal loss tree)", "chapter": "Diagnose", "method": "Day-vs-baseline decomposition of each loss code into OEE points + counterfactual add-back",
     "data": "Loss events", "validation": "Explained points vs observed OEE gap shown on every answer", "limits": "Attribution, not a controlled experiment"},
    {"name": "Loss DNA & peer twins", "chapter": "Diagnose", "method": "k-means on loss-share profiles; counterfactual to family median",
     "data": "Loss events", "validation": "Same process family only", "limits": "Different parts can explain part of a gap"},
    {"name": "Fix Library & technician copilot", "chapter": "Diagnose", "method": "Technical Language Processing (NIST): TF-IDF clustering of breakdown text; GPT-4.1 only rewrites wording",
     "data": "Breakdown log (222)", "validation": "Every answer lists the past cases it used", "limits": "Only as good as the technicians' notes"},
    {"name": "Tool reliability (Weibull + age replacement)", "chapter": "Foresee", "method": "Weibull MLE on strokes between T01 breaks; bootstrap band; Barlow–Proschan cost rate",
     "data": "T01 records · derived strokes", "validation": "β band shown; no interval recommended when β ≤ 1",
     "limits": "Short history — bands are wide; improves every week"},
    {"name": "Demand model tournament", "chapter": "Foresee", "method": "Seasonal regression, Holt-Winters, seasonal naive, Croston-TSB, moving average (Chronos-Bolt pluggable)",
     "data": "Sales history", "validation": "Rolling-origin back-test, WAPE + bias", "limits": "Accuracy improves with longer sales history"},
    {"name": "Customer Truth Index", "chapter": "Foresee", "method": "Schedule accuracy & bias per horizon (VDA < 90 % = poor); corrected demand = schedule ÷ (1 + bias)",
     "data": "Delivery-schedule versions", "validation": "Per-customer, per-horizon", "limits": "Needs EDI/VDA 4905 history"},
    {"name": "Capacity optimiser", "chapter": "Foresee", "method": "Linear programme (SciPy HiGHS) over OEE recovery, Sundays, re-routes, unmet",
     "data": "SPM, OEE and demand", "validation": "Constraints shown with the plan", "limits": "Lever costs are assumptions (editable)"},
    {"name": "Coil Monte Carlo", "chapter": "Foresee", "method": "2,000 runs: lognormal demand error × supplier OTIF-driven lead-time delays",
     "data": "Stock, POs, suppliers", "validation": "Probability, not a single date", "limits": "Depends on stock and PO accuracy"},
    {"name": "Agent Council", "chapter": "Act", "method": "Deterministic rules on the models above; GPT-4.1 writes the summary only",
     "data": "Mixed", "validation": "Every claim carries its number; every action needs its owner's approval unless policy says auto",
     "limits": "SAP posting simulated in the POC"},
]

GUARDRAILS = [
    "Numbers come from SQL / Python. GPT-4.1 only explains them and is told never to invent values.",
    "Ask KERNEL runs read-only SQL: SELECT only, one statement, 8-second timeout, row limit.",
    "Agents never act outside their autonomy level; 'auto' is limited by a ₹ ceiling per action type.",
    "Each action type has named approver roles; approvals and executions are written to the audit trail.",
    "Without an AI key KERNEL still works on its built-in engine — no hidden dependency.",
]

REAL = {"machines", "loss_codes", "loss_events", "breakdowns", "machine_parts", "shifts"}
APP = {"audit_log", "council_decisions", "app_users", "roles", "settings", "agent_actions", "agent_policies"}


def trust() -> dict:
    from ..db import query_df
    counts = query_df("SELECT relname AS table, n_live_tup AS rows FROM pg_stat_user_tables WHERE schemaname = %s ORDER BY relname",
                      (settings.schema,))
    tables = [{"table": r.table, "rows": int(r.rows), "source": "REAL" if r.table in REAL else "APP" if r.table in APP else "MOCK SAP"}
              for r in counts.itertuples()]
    pol = act.policies()
    roles = store.t("roles").set_index("code").name.to_dict()
    return {"tables": tables, "models": MODEL_CARDS, "guardrails": GUARDRAILS, "llm": settings.llm_enabled,
            "policies": [{"action_type": k, **v, "approvers": ["Plant Head"] + [roles.get(r_, r_) for r_ in v.get("approvers", [])]}
                         for k, v in pol.items() if k != "notify"],
            "levels": act.LEVELS, "window": f"{store.window[0]} → {store.window[1]}"}
