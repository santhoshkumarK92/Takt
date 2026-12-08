from __future__ import annotations

import datetime as dt
import json

import functools
import inspect

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel

from ..analytics import agentask, execbrief, planboard, wins as wins_mod
from ..analytics import ask as ask_mod
from ..analytics import council as council_mod
from ..analytics import diagnose, foresee, plant, planning, prove, pulse, quality, shopfloor, tools, voice, why
from ..analytics import foresight, lossstory, maint, qstory, reports
from .. import actions as act
from ..auth import audit, current_user, require, role_for_credentials, sign, user_payload
from ..config import settings
from ..store import clean, records, store


class SafeRoute(APIRoute):
    """Wraps every endpoint so analytics payloads (numpy / NaN) are always valid JSON."""

    def __init__(self, path, endpoint, **kw):
        @functools.wraps(endpoint)
        def wrapped(*a, **k):
            out = endpoint(*a, **k)
            return out if isinstance(out, Response) else JSONResponse(clean(out))
        wrapped.__signature__ = inspect.signature(endpoint)
        super().__init__(path, wrapped, **kw)


router = APIRouter(prefix="/api", route_class=SafeRoute)
S = settings.schema


# ============================================================================ auth
class LoginIn(BaseModel):
    role: str | None = None
    email: str | None = None
    password: str | None = None


@router.get("/auth/roles")
def roles():
    r = store.t("roles").sort_values("sort_order")
    u = store.t("app_users")
    out = []
    for x in r.itertuples():
        usr = u[u.role_code == x.code]
        out.append({"code": x.code, "name": x.name, "persona": x.persona, "home_page": x.home_page,
                    "pages": list(x.pages), "can_approve": bool(x.can_approve) and x.code != "admin", "accent": x.accent,
                    "email": usr.iloc[0].email if len(usr) else None})
    return out


@router.post("/auth/login")
def login(body: LoginIn):
    if body.email:
        role = role_for_credentials(body.email, body.password or "")
        method = "password"
    elif body.role:
        role, method = body.role, "role"
    else:
        raise HTTPException(status_code=422, detail="Provide email and password, or a role")
    user = user_payload(role)
    token = sign({"sub": user["email"], "role": role, "actor": role, "exp": int(dt.datetime.now().timestamp()) + 12 * 3600})
    audit(user, "login", {"role": role, "method": method})
    return {"token": token, "user": user | {"actor": role, "can_view_as": role in ("admin", "plant_head")}}


class ViewAsIn(BaseModel):
    role: str


@router.post("/auth/view-as")
def view_as(body: ViewAsIn, user: dict = Depends(current_user)):
    """Presenter switch: Admin / Plant Head can see the app exactly as another role sees it, without logging out.
    The token keeps the real actor, so the API still enforces the viewed role's access."""
    if user.get("actor") not in ("admin", "plant_head"):
        raise HTTPException(403, "Only Admin or Plant Head can switch the view.")
    target = user_payload(body.role)
    token = sign({"sub": target["email"], "role": body.role, "actor": user["actor"],
                  "exp": int(dt.datetime.now().timestamp()) + 12 * 3600})
    audit(user, "view_as", {"role": body.role})
    return {"token": token, "user": target | {"actor": user["actor"], "can_view_as": True}}


@router.get("/auth/me")
def me(user: dict = Depends(current_user)):
    return user


@router.get("/meta")
def meta(user: dict = Depends(current_user)):
    m = store.t("machines")
    tracked = m[m.is_tracked == True].sort_values(["cost_center", "short"])  # noqa: E712
    a, b = store.window
    return {"window": {"from": a.isoformat(), "to": b.isoformat()},
            "machines": [{"machine_no": x.machine_no, "short": x.short, "name": x.machine_name, "cost_center": x.cost_center,
                          "type": x.machine_type, "oee_mode": x.oee_mode} for x in tracked.itertuples()],
            "cost_centers": sorted(tracked.cost_center.dropna().unique().tolist()),
            "customers": records(store.t("customers")[["code", "name"]]),
            "llm": settings.llm_enabled, "today": "2026-12-03"}


# ============================================================================ plant
@router.get("/command")
def command(frm: str | None = None, to: str | None = None, cc: str | None = None, user=Depends(require("command"))):
    return plant.command(frm, to, cc)


@router.get("/oee/machines")
def oee_machines(frm: str | None = None, to: str | None = None, cc: str | None = None, shift: str | None = None,
                 user=Depends(require("oee"))):
    return plant.oee_machines(frm, to, cc, shift)


@router.get("/oee/machine/{machine_no}")
def oee_machine(machine_no: str, frm: str | None = None, to: str | None = None, user=Depends(require("oee"))):
    return plant.oee_machine(machine_no, frm, to)


@router.get("/losses")
def loss_analysis(frm: str | None = None, to: str | None = None, cc: str | None = None, machine: str | None = None,
                  category: str | None = None, shift: str | None = None, user=Depends(require("losses"))):
    return plant.loss_analysis(frm, to, cc, machine, category, shift)


@router.get("/breakdowns")
def breakdowns(cc: str | None = None, user=Depends(require("breakdowns"))):
    return quality.breakdowns(cc)


@router.get("/breakdowns/machine/{machine_no}")
def breakdown_machine(machine_no: str, user=Depends(require("breakdowns"))):
    return quality.machine_breakdowns(machine_no)


@router.get("/tools")
def tool_life(user=Depends(require("tools"))):
    return tools.tool_life()


@router.get("/scrap")
def scrap(frm: str | None = None, to: str | None = None, cc: str | None = None, user=Depends(require("scrap"))):
    return quality.scrap(frm, to, cc)


@router.get("/scrap/setup-memory")
def setup_memory(machine: str, part: str | None = None, user=Depends(require("scrap"))):
    return quality.setup_memory(machine, part)


# ============================================================================ planning
@router.get("/forecast")
def forecast_overview(user=Depends(require("forecast"))):
    return planning.forecast_overview()


@router.get("/forecast/series")
def forecast_series(customer: str | None = None, part: str | None = None, user=Depends(require("forecast"))):
    return planning.forecast(customer, part)


class PromptIn(BaseModel):
    prompt: str


@router.post("/forecast/prompt")
def forecast_prompt(body: PromptIn, user=Depends(require("forecast"))):
    return planning.forecast_prompt(body.prompt)


@router.get("/capacity")
def capacity(uplift_customer: str | None = None, uplift_pct: float = 0, oee_gain_pts: float = 0, sunday_working: int = 0,
             uplift_month: int | None = None, user=Depends(require("capacity"))):
    return planning.capacity(uplift_customer or None, uplift_pct, oee_gain_pts, sunday_working, uplift_month)


@router.get("/inventory")
def inventory(user=Depends(require("inventory"))):
    return planning.inventory()


# ============================================================================ AI
class AskTurn(BaseModel):
    q: str
    a: str | None = None


class AskIn(BaseModel):
    question: str
    history: list[AskTurn] | None = None


@router.post("/ask")
def ask(body: AskIn, user=Depends(require("ask"))):
    prop = agentask.propose(body.question, user)
    if prop is not None:
        audit(user, "ask:document" if prop.get("route") == "document" else "ask:draft-action",
              {"q": body.question, "type": (prop.get("proposal") or {}).get("action_type") or (prop.get("document") or {}).get("kind")})
        return prop
    out = ask_mod.ask(body.question, [h.model_dump() for h in body.history or []][-4:])
    nxt = agentask.next_action(out, body.question)
    if nxt:
        out["act_next"] = nxt
    audit(user, "ask", {"q": body.question, "route": out.get("route")})
    return out


@router.get("/ask/capabilities")
def ask_capabilities(user=Depends(require("ask"))):
    return {"actions": agentask.capabilities(user)}


@router.get("/why")
def why_engine(machine: str | None = None, date: str | None = None, user=Depends(current_user)):
    return why.why(machine or None, date or None)


@router.get("/handover")
def handover(date: str | None = None, shift: str = "S1", user=Depends(current_user)):
    return council_mod.handover(date, shift)


@router.get("/council")
def council(plan_date: str | None = None, user=Depends(require("council"))):
    c = council_mod.council_live(plan_date)
    for x in c["plan"]:
        x["can_approve"] = act.can_approve(user, x.get("action_type", "watch"))
    return c


class DecisionIn(BaseModel):
    plan_date: str
    action_key: str
    decision: str
    action: dict
    comment: str | None = None


@router.post("/council/decide")
def council_decide(body: DecisionIn, user=Depends(require("council"))):
    t = body.action.get("action_type", "watch")
    if not act.can_approve(user, t):
        raise HTTPException(403, f"{user['role_name']} cannot approve '{act.ACTION_TYPES.get(t, {}).get('label', t)}'. "
                                 f"Approvers: Plant Head, " + ", ".join(act.ACTION_TYPES.get(t, {}).get("approvers", [])))
    if body.decision not in ("approved", "rejected"):
        raise HTTPException(400, "decision must be approved or rejected")
    from ..db import execute
    execute(f"INSERT INTO {S}.council_decisions (plan_date, action_key, action, decision, decided_by, role_code, comment) "
            f"VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (body.plan_date, body.action_key, json.dumps(body.action), body.decision, user["role_name"], user["role"], body.comment))
    audit(user, f"council:{body.decision}", {"key": body.action_key})
    rec = act.execute(body.action, body.plan_date, user) if body.decision == "approved" else None
    if rec:
        audit(user, "agent:execute", {"doc_no": rec["doc_no"], "type": t})
    store.invalidate()
    return {"ok": True, "executed": rec}


class VoiceIn(BaseModel):
    text: str
    lang: str = "en-IN"
    machine_no: str | None = None


@router.post("/voice/parse")
def voice_parse(body: VoiceIn, user=Depends(require("voice"))):
    res = voice.parse(body.text, body.lang, body.machine_no)
    if res.get("ok"):
        res["talkback"] = voice.talkback(res, body.lang)
    return res


class VoiceLogIn(BaseModel):
    machine_no: str
    norm_code: str
    desc: str
    category: str
    value: float
    unit: str
    transcript: str
    lang: str = "en-IN"
    prod_date: str | None = None
    shift_code: str | None = None


@router.post("/voice/log")
def voice_log(body: VoiceLogIn, user=Depends(require("voice"))):
    if body.value <= 0 or body.value > 1440:
        raise HTTPException(400, "Value must be between 1 and 1440")
    now = dt.datetime.now()
    pdate = body.prod_date or store.window[1].isoformat()     # demo: attach to latest shop-floor day
    shift = body.shift_code or ("S1" if 6 <= now.hour < 14 else "S2" if now.hour < 22 else "S3")
    cc = store.machine_index.loc[body.machine_no, "cost_center"] if body.machine_no in store.machine_index.index else None
    from ..db import execute
    execute(f"INSERT INTO {S}.loss_events (cost_center, machine_no, category, loss_code, norm_code, loss_desc, loss_value, unit, "
            f"loss_ts, prod_date, shift_code, source, transcript, logged_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'voice',%s,%s)",
            (cc, body.machine_no, body.category, body.norm_code, body.norm_code, body.desc, body.value, body.unit,
             f"{pdate} {now:%H:%M:%S}", pdate, shift, f"[{body.lang}] {body.transcript}", user["role_name"]))
    audit(user, "voice_log", body.model_dump())
    store.invalidate()
    return {"ok": True, "prod_date": pdate, "shift": shift}


@router.get("/voice/recent")
def voice_recent(user=Depends(require("voice"))):
    le = store.t("loss_events")
    v = le[le.source == "voice"].sort_values("created_at", ascending=False).head(20) if "created_at" in le.columns else le.head(0)
    v = v.assign(short=v.machine_no.map(store.mname), logged_by=v.logged_by.map(lambda x: store.role_label(x)))
    return records(v[["id", "short", "norm_code", "loss_desc", "loss_value", "unit", "prod_date", "shift_code", "transcript",
                      "logged_by", "created_at"]]) if len(v) else []


# ============================================================================ story chapters
@router.get("/pulse/brief")
def pulse_brief(user=Depends(require("command"))):
    return pulse.brief_extras(user)


@router.get("/pulse/wins")
def pulse_wins(user=Depends(require("command"))):
    return wins_mod.wins()


@router.get("/pulse/exec")
def pulse_exec(user=Depends(require("command"))):
    return execbrief.exec_brief(user)


@router.get("/brief/me")
def brief_me(user=Depends(require("command"))):
    """The Morning Brief as a personal assistant for the signed-in role."""
    from ..analytics import mybrief
    return mybrief.my_brief(user)


@router.get("/plan/schedule")
def plan_schedule(mode: str = "kernel", user=Depends(require("capacity"))):
    return planboard.schedule("naive" if mode == "naive" else "kernel")


@router.get("/plan/mrp")
def plan_mrp(corrected: bool = True, user=Depends(require("inventory"))):
    return planboard.mrp(bool(corrected))


@router.get("/pulse/replay")
def pulse_replay(user=Depends(require("oee"))):
    return pulse.replay() | {"speed": pulse.speed_loss(), "thread": pulse.thread()}


@router.get("/shopfloor/story")
def shopfloor_story(user=Depends(require("oee"))):
    """Shop Floor told as a business story: hidden factory, waterfall, floor map, speed stories, own best."""
    return shopfloor.story()


@router.get("/shopfloor/shift-story")
def shopfloor_shift_story(machine: str | None = None, date: str | None = None, shift: str | None = None,
                          user=Depends(require("oee"))):
    """AI: what happened in one shift (one press, or the whole plant), from that shift's loss entries."""
    return shopfloor.shift_story(machine or None, date or None, shift or None)


@router.get("/diagnose/why")
def diagnose_why(machine: str | None = None, date: str | None = None, user=Depends(require("losses"))):
    return diagnose.why_tree(machine or None, date or None)


@router.get("/diagnose/dna")
def diagnose_dna(user=Depends(require("losses"))):
    return diagnose.loss_dna()


@router.get("/diagnose/fixes")
def diagnose_fixes(user=Depends(require("breakdowns"))):
    return diagnose.fix_library()


class CopilotIn(BaseModel):
    question: str
    machine: str | None = None


@router.post("/diagnose/copilot")
def diagnose_copilot(body: CopilotIn, user=Depends(require("breakdowns"))):
    audit(user, "copilot", {"q": body.question})
    return diagnose.copilot(body.question, body.machine)


@router.get("/quality/recipe")
def quality_recipe(machine: str, part: str | None = None, user=Depends(require("scrap"))):
    return diagnose.recipe(machine, part)


@router.get("/quality/co2")
def quality_co2(user=Depends(require("scrap"))):
    return diagnose.scrap_co2(float(quality.scrap()["kpis"]["steel_kg"] or 0))


@router.get("/foresee/reliability")
def foresee_reliability(user=Depends(require("tools"))):
    return foresee.reliability()


@router.get("/foresee/tournament")
def foresee_tournament(customer: str | None = None, part: str | None = None, user=Depends(require("forecast"))):
    return foresee.tournament(customer or None, part or None)


@router.get("/foresee/truth")
def foresee_truth(user=Depends(require("forecast"))):
    return foresee.truth_index()


@router.post("/foresee/scenario")
def foresee_scenario(body: PromptIn, user=Depends(require("capacity"))):
    sc = foresee.parse_scenario(body.prompt)
    return sc


@router.get("/foresee/optimise")
def foresee_optimise(uplift_customer: str | None = None, uplift_pct: float = 0, oee_gain_pts: float = 0, sunday_working: int = 0,
                     uplift_month: int | None = None, user=Depends(require("capacity"))):
    cap = planning.capacity(uplift_customer or None, uplift_pct, oee_gain_pts, sunday_working, uplift_month)
    return foresee.optimise(cap)


@router.get("/foresee/coil")
def foresee_coil(user=Depends(require("inventory"))):
    return foresee.coil_risk()


class ActionIn(BaseModel):
    action: dict
    plan_date: str | None = None


@router.post("/agents/execute")
def agents_execute(body: ActionIn, user=Depends(current_user)):
    """Run a single agent action from a page (e.g. Draft PR on Coil, Create work order on Maintenance)."""
    t = body.action.get("action_type", "watch")
    if not act.can_approve(user, t):
        raise HTTPException(403, f"{user['role_name']} cannot approve '{act.ACTION_TYPES.get(t, {}).get('label', t)}'.")
    pdate = body.plan_date or (store.window[1] + dt.timedelta(days=1)).isoformat()
    body.action.setdefault("key", f"{t}:{body.action.get('machine_no') or body.action.get('material_code')}:{dt.datetime.now():%H%M%S}")
    rec = act.execute(body.action, pdate, user)
    audit(user, "agent:execute", {"doc_no": rec["doc_no"], "type": t})
    return {"ok": True, "executed": rec}


@router.post("/agents/reset")
def agents_reset(user=Depends(require("trust"))):
    """Admin: clear tomorrow's agent actions and council decisions so the Agent Council demo can be run again."""
    if not (user["role"] == "admin" or user.get("actor") == "admin"):
        raise HTTPException(403, "Only Admin can reset the demo.")
    pdate = (store.window[1] + dt.timedelta(days=1)).isoformat()
    act.reset_demo(pdate)
    council_mod.council.cache_clear()
    store.invalidate()
    audit(user, "agents:reset", {"plan_date": pdate})
    return {"ok": True, "plan_date": pdate}


@router.get("/agents/actions")
def agents_actions(user=Depends(current_user)):
    return act.list_actions(100)


@router.get("/voice/nudges")
def voice_nudges(user=Depends(require("voice"))):
    return voice.nudges()


@router.get("/impact")
def impact(user=Depends(require("impact"))):
    """Impact Ledger: opportunity (nested, a month) → committed actions → proven; demo verdicts clearly labelled."""
    return prove.impact(user["role"])


@router.get("/trust")
def trust(user=Depends(require("trust"))):
    t = prove.trust()
    from ..db import query_df
    t["audit"] = prove.audit_rows(query_df(f"SELECT ts, user_email, role_code, action, detail FROM {S}.audit_log ORDER BY ts DESC LIMIT 300"))
    t["can_edit"] = user["role"] == "admin" or user.get("actor") == "admin"
    return t


class PolicyIn(BaseModel):
    level: str
    limit_inr: float = 0


@router.put("/trust/policy/{action_type}")
def trust_policy(action_type: str, body: PolicyIn, user=Depends(require("trust"))):
    if not (user["role"] == "admin" or user.get("actor") == "admin"):
        raise HTTPException(403, "Only Admin can change agent autonomy.")
    try:
        act.set_policy(action_type, body.level, body.limit_inr)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    audit(user, "policy", {"type": action_type, **body.model_dump()})
    council_mod.council.cache_clear()
    return {"ok": True}


# ============================================================================ admin
@router.get("/admin/overview")
def admin_overview(user=Depends(require("trust"))):
    from ..db import query_df
    counts = query_df(
        "SELECT relname AS table, n_live_tup AS rows FROM pg_stat_user_tables WHERE schemaname = %s ORDER BY relname", (S,))
    audit_log = query_df(f"SELECT ts, user_email, role_code, action, detail FROM {S}.audit_log ORDER BY ts DESC LIMIT 60")
    le = store.t("loss_events")
    bd = store.t("breakdowns")
    users = store.t("app_users").merge(store.t("roles")[["code", "name"]], left_on="role_code", right_on="code")
    real = {"machines", "loss_codes", "loss_events", "breakdowns", "machine_parts", "shifts"}
    return {
        "users": records(users[["id", "email", "full_name", "role_code", "name", "is_active"]]),
        "roles": [{**r, "pages": list(r["pages"]), "can_approve": bool(r["can_approve"]) and r["code"] != "admin"} for r in records(store.t("roles").sort_values("sort_order"))],
        "settings": records(store.t("settings")),
        "tables": [{"table": r["table"], "rows": int(r["rows"]), "source": "REAL" if r["table"] in real else
                    ("APP" if r["table"] in ("audit_log", "council_decisions", "app_users", "roles", "settings") else "SAMPLE")}
                   for r in records(counts)],
        "health": {"window": f"{store.window[0]} → {store.window[1]}", "loss_events": int(len(le)),
                   "uncoded": int(le.norm_code.isna().sum()), "voice_logs": int((le.source == "voice").sum()),
                   "quality_unit": "pieces (confirmed by Kern Liebers)",
                   "date_fix": "Mixed MM/DD text + day/month-swapped Excel dates resolved to 1–17 Oct 2026",
                   "breakdown_outliers": int((bd.duration_min > 7 * 1440).sum()),
                   "sample_spm_machines": [store.mname(m) for m in store.t("machines").query("spm_is_sample == True").machine_no]},
        "audit": records(audit_log), "llm": settings.llm_enabled,
    }


class SettingIn(BaseModel):
    value: str


@router.put("/admin/settings/{key}")
def admin_setting(key: str, body: SettingIn, user=Depends(require("trust"))):
    if not (user["role"] == "admin" or user.get("actor") == "admin"):
        raise HTTPException(403, "Only Admin can change this.")
    from ..db import execute
    n = execute(f"UPDATE {S}.settings SET value = %s WHERE key = %s", (body.value, key))
    if not n:
        raise HTTPException(404, "Unknown setting")
    audit(user, "setting", {"key": key, "value": body.value})
    store.invalidate()
    return {"ok": True}


class UserIn(BaseModel):
    role_code: str | None = None
    is_active: bool | None = None


@router.put("/admin/users/{uid}")
def admin_user(uid: int, body: UserIn, user=Depends(require("trust"))):
    if not (user["role"] == "admin" or user.get("actor") == "admin"):
        raise HTTPException(403, "Only Admin can change this.")
    from ..db import execute
    if body.role_code is not None:
        execute(f"UPDATE {S}.app_users SET role_code = %s WHERE id = %s", (body.role_code, uid))
    if body.is_active is not None:
        execute(f"UPDATE {S}.app_users SET is_active = %s WHERE id = %s", (body.is_active, uid))
    audit(user, "user_update", {"id": uid, **body.model_dump()})
    store.invalidate()
    return {"ok": True}


@router.post("/admin/refresh")
def admin_refresh(user=Depends(require("trust"))):
    store.invalidate()
    store.data()
    return {"ok": True, "version": store.version}


# ============================================================================ chapter stories (Loss Analysis → Trust Center)
class FixIdeaIn(BaseModel):
    code: str
    machine: str | None = None


@router.get("/losses/story")
def losses_story(user=Depends(require("losses"))):
    """Loss Analysis as a story: bridge to Shop Floor, fix list ranked by recoverable ₹/month, matrix, chains, planned stops."""
    return lossstory.story()


@router.post("/losses/fix-idea")
def losses_fix_idea(body: FixIdeaIn, user=Depends(require("losses"))):
    """AI: 'What would fix this?' — the twin to learn from, the knock-on loss and past fixes, worded by GPT-4.1."""
    return lossstory.fix_idea(body.code, body.machine or None)


@router.get("/breakdowns/story")
def breakdowns_story(user=Depends(require("breakdowns"))):
    """Breakdowns as a story: cost on the production machines, repeat offenders, Fix Library with durability, who fails next."""
    return maint.story()


class PreflightIn(BaseModel):
    machine: str
    part: str
    params: dict


@router.get("/quality/story")
def quality_story(user=Depends(require("scrap"))):
    """Scrap & Quality as a story: consistency, groups, setting drivers, setters (coaching roles only), model accuracy."""
    return qstory.story(user["role"])


@router.get("/quality/recipe2")
def quality_recipe2(machine: str, part: str, user=Depends(require("scrap"))):
    """One press + part: best recipe and the last setup, flagged only where it left the best range."""
    return qstory.recipe(machine, part, user["role"])


@router.post("/quality/preflight")
def quality_preflight(body: PreflightIn, user=Depends(require("scrap"))):
    """ML: predicted setting scrap for planned settings, before the setup starts."""
    return qstory.preflight(body.machine, body.part, body.params)


@router.get("/tools/board")
def tools_board(user=Depends(require("tools"))):
    """Tool Life as one decision board for the next 24 hours: regrind / fix the cause / leave it."""
    return foresight.tools_board()


@router.get("/demand/story")
def demand_story(user=Depends(require("forecast"))):
    """Demand as one pipeline per customer: forecast → what the schedule says → what the track record says (Truth Index)."""
    return foresight.demand_story()


@router.get("/demand/buyer-note")
def demand_buyer_note(customer: str, user=Depends(require("forecast"))):
    """AI: a draft email asking the customer's buyer to confirm firm quantities."""
    return foresight.buyer_note(customer)


@router.get("/coil/story")
def coil_story(user=Depends(require("inventory"))):
    """Coil as one action list: risk, order-by, quantity, presses and customers at stake, expedite vs wait."""
    return foresight.coil_story()


@router.get("/coil/expedite-note")
def coil_expedite_note(material: str, user=Depends(require("inventory"))):
    """AI: a draft expedite request to the supplier."""
    return foresight.expedite_note(material)


# ---------------------------------------------------------------------------- Ask KERNEL AI: library + documents
class ExportIn(BaseModel):
    answer: dict
    question: str = ""
    format: str = "pdf"


@router.get("/ask/library")
def ask_library(user=Depends(require("ask"))):
    """The prompt library, written from live data: Ask · Act · Documents · For my role."""
    return agentask.library(user)


@router.post("/ask/export")
def ask_export(body: ExportIn, user=Depends(require("ask"))):
    """Any Ask KERNEL AI answer as a PDF or Excel file (logged as a document action)."""
    fmt = "xlsx" if body.format.lower() in ("xlsx", "excel") else "pdf"
    doc = reports.build_answer(body.answer, body.question, fmt)
    pdate = (store.window[1] + dt.timedelta(days=1)).isoformat()
    rec = act.execute({"action_type": "report", "key": f"doc:{doc['id']}", "short": doc["title"], "format": fmt.upper(), "report": "answer",
                       "title": doc["title"], "action": f"Answer export · {fmt.upper()}", "reason": body.question[:200], "value_inr": 0},
                      pdate, user, mode="auto")
    audit(user, "ask:export", {"format": fmt, "doc_no": rec.get("doc_no")})
    return {"ok": True, "document": {**doc, "doc_no": rec.get("doc_no")}}


@router.get("/reports/file/{fid}")
def report_file(fid: str, user=Depends(require("ask"))):
    """Download a generated document (once built, kept for this server session)."""
    from fastapi.responses import FileResponse
    meta = reports.file_of(fid)
    if not meta:
        raise HTTPException(404, "This document has expired — ask KERNEL AI to make it again.")
    media = "application/pdf" if meta["format"] == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return FileResponse(meta["path"], media_type=media, filename=meta["filename"])


@router.get("/trust/cards")
def trust_cards(user=Depends(current_user)):
    """Plain-language method cards — behind every 'How it's calculated' link, for every role."""
    return {"cards": prove.cards()}

