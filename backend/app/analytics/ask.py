"""Ask KERNEL AI — plain-English questions over the plant data.

Route 1 (models):  forecast / why / capacity / tool-life questions go to the deterministic models.
Route 2 (GPT-4.1): text-to-SQL on Neon (read-only transaction, SELECT-only guard, 8 s timeout, LIMIT 200),
                   then GPT-4.1 summarises the returned rows.
Route 3 (engine):  built-in intent engine (works with no Azure key).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re

import pandas as pd

from ..config import settings
from ..llm import chat_json
from ..store import records, store
from .common import losses, lost_value, oee_of, prod
from .planning import TODAY, capacity, forecast_prompt, inventory
from .quality import breakdowns, scrap
from .tools import tool_life
from .why import why

SCHEMA_DOC = """
Postgres schema `kernel` (always prefix tables with kernel.):
- kernel.machines(machine_no, machine_name, cost_center, machine_type, tonnage, is_oee_critical, oee_mode)
- kernel.loss_events(machine_no, cost_center, category['Availability','Performance','Planned','Quality'], norm_code, loss_desc,
  loss_value [minutes; PIECES when category='Quality'], unit['min','pcs'], prod_date date, shift_code['S1','S2','S3'], source)
- kernel.v_losses(prod_date, shift_code, machine_no, machine_name, cost_center, category, loss_code, loss_desc, loss_value, unit)
- kernel.production_log(prod_date, shift_code, machine_no, part_no, shift_min, planned_loss_min, avail_loss_min, perf_loss_min,
  run_min, spm, ideal_qty, actual_qty, scrap_qty, good_qty)  [SAMPLE, derived]
- kernel.v_oee_shift(prod_date, shift_code, machine_no, machine_name, cost_center, part_no, availability, performance, quality, oee, run_min, shift_min, planned_loss_min, actual_qty, good_qty, scrap_qty, spm)
  For OEE over several rows use: SUM(run_min)/SUM(shift_min-planned_loss_min) * SUM(actual_qty)/SUM(run_min*spm) * SUM(good_qty)/SUM(actual_qty)
- kernel.breakdowns(issue_id, machine_no, machine_name, cost_center, breakdown_type, is_major, start_ts, end_ts, duration_min, shift_code,
  problem, potential_cause, corrective_action, preventive_action, status, fault_family)
- kernel.parts(part_no, part_desc, customer_code, unit_price_inr), kernel.customers(code, name, country)
- kernel.v_sales_monthly(month, customer_code, customer_name, part_no, part_desc, qty, value_inr) [SAMPLE]
- kernel.materials(material_code, description, grade, origin_country, lead_time_days), kernel.material_stock(material_code, on_hand_kg, coils) [SAMPLE]
Machine name hints: 'Mfa-1','Mfa-2','Mfa 250T-3','Gkp','650-Ton-Mori','Seyi','Schmid','Doosan','Makino','Kitamura','Wolters'. Use ILIKE.
Machine names can differ between tables: to filter one machine, look up machine_no in kernel.machines (ILIKE on key words only,
e.g. '%SQF 1 %') and filter other tables by machine_no.
Shop-floor data covers 2026-10-01 to 2026-10-17.
"""
BLOCK = re.compile(r"\b(insert|update|delete|drop|alter|create|grant|revoke|truncate|copy|vacuum|call|do|execute|set|reset|lock|comment)\b", re.I)
OPEN_RE = re.compile(r"\b(currently|current|right now|now|open|ongoing|pending|under break\s*-?\s*down|still down|not (yet )?(fixed|closed|resolved))\b", re.I)


def _machine_in(text: str) -> str | None:
    from .voice import _machine_aliases
    low = text.lower()
    for alias, m in _machine_aliases():
        if len(alias) >= 3 and alias in low:
            return m
    return None


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_.,/]+", " ", str(s).lower()).strip()


def _any_machine_in(text: str) -> str | None:
    """Resolve any machine (incl. furnaces, washers, etc. not tracked for OEE) by its full or short name."""
    low = f" {_norm(text)} "
    names = pd.concat([store.t("machines")[["machine_no", "machine_name"]],
                       store.t("breakdowns")[["machine_no", "machine_name"]]]).dropna().drop_duplicates()
    cands: list[tuple[str, str]] = []
    for r_ in names.itertuples():
        full = _norm(r_.machine_name)
        cands.append((full, r_.machine_no))
        head = _norm(str(r_.machine_name).split(" - ")[0])
        if head != full and len(head) >= 4:
            cands.append((head, r_.machine_no))
        tail = _norm(str(r_.machine_name).split(",")[-1])
        if tail != full and len(tail) >= 4 and re.search(r"\d", tail) and re.search(r"[a-z]", tail):
            cands.append((tail, r_.machine_no))
        cands.append((_norm(r_.machine_no), r_.machine_no))
    mi = store.machine_index
    if "short" in mi.columns:
        cands += [(_norm(s), no) for no, s in mi["short"].items() if isinstance(s, str) and len(s) >= 4]
    owners: dict[str, set] = {}
    for alias, m in cands:
        owners.setdefault(alias, set()).add(m)
    cands = [(a, m) for a, m in cands if len(owners[a]) == 1]  # drop names shared by several machines
    for alias, m in sorted(set(cands), key=lambda x: -len(x[0])):
        if len(alias) >= 3 and re.search(rf"(?<![\w]){re.escape(alias)}(?![\w])", low):
            return m
    from .voice import _machine_aliases
    al = _machine_aliases()
    amb: dict[str, set] = {}
    for a, m in al:
        amb.setdefault(a, set()).add(m)
    for alias, m in al:
        if len(alias) >= 3 and len(amb[alias]) == 1 and alias in text.lower():
            return m
    # tolerate small typos in full names, e.g. "QF 1 - 350 kg" for "SQF 1 - 350 kg"
    from difflib import SequenceMatcher
    words = low.split()
    best, best_m = 0.0, None
    for alias, m in cands:
        n = len(alias.split())
        if len(alias) < 8 or n < 2:
            continue
        for i in range(max(1, len(words) - n + 1)):
            win = " ".join(words[i:i + n])
            if re.findall(r"\d+", win) != re.findall(r"\d+", alias):
                continue
            ratio = SequenceMatcher(None, alias, win).ratio()
            if ratio > best:
                best, best_m = ratio, m
    return best_m if best >= 0.95 else None


def _date_in(text: str) -> dt.date | None:
    m = re.search(r"\b(\d{1,2})\s*(?:st|nd|rd|th)?\s*(oct|october)\b", text, re.I) or re.search(r"\b(oct|october)\s*(\d{1,2})\b", text, re.I)
    if m:
        g = [x for x in m.groups() if x and x.isdigit()]
        return dt.date(2026, 10, int(g[0]))
    m = re.search(r"2026-10-(\d{2})", text)
    return dt.date(2026, 10, int(m.group(1))) if m else None


_MON = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def _range_in(text: str) -> tuple[dt.date, dt.date] | None:
    """'from 1 to 7 Oct', '1-7 Oct', 'between 1 and 7 October', '1 Oct to 7 Oct' → (1 Oct, 7 Oct)."""
    m = (re.search(r"\b(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:-|–|to|till|until|and)\s*(\d{1,2})\s*(?:st|nd|rd|th)?\s*(oct|october)\b", text, re.I)
         or re.search(r"\b(\d{1,2})\s*(?:oct|october)\s*(?:-|–|to|till|until|and)\s*(\d{1,2})\s*(oct|october)\b", text, re.I))
    if not m:
        return None
    a, b = sorted((int(m.group(1)), int(m.group(2))))
    return dt.date(2026, 10, max(1, a)), dt.date(2026, 10, min(31, b))


def _month_in(text: str) -> tuple[dt.date, dt.date | None] | None:
    """'in November' → (1 Nov, 30 Nov); 'since July' → (1 Jul, None). Breakdown log runs Jul–Dec 2026."""
    m = re.search(r"\b(since|from|after)?\s*(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
                  r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b(?!\s*\d)", text, re.I)
    if not m or re.search(r"\b\d{1,2}\s*(?:st|nd|rd|th)?\s*" + re.escape(m.group(2)), text, re.I):
        return None
    mo = _MON[m.group(2)[:3].lower()]
    start = dt.date(2026, mo, 1)
    if m.group(1):
        return start, None
    end = (dt.date(2026 + (mo == 12), mo % 12 + 1, 1) - dt.timedelta(days=1))
    return start, end


def _shift_in(text: str) -> str | None:
    m = re.search(r"\b(s[123]|shift\s*[123])\b", text, re.I)
    return ("S" + re.sub(r"\D", "", m.group(1))) if m else None


def _table(df: pd.DataFrame, cols: list[str] | None = None) -> dict:
    df = df if cols is None else df[cols]
    return {"columns": list(df.columns), "rows": records(df.head(50))}


def _intent(q: str) -> str:
    l_ = q.lower()
    if re.search(r"\bwhy\b|reason|root cause|explain", l_):
        return "why"
    if re.search(r"forecast|will .* order|next \d+ months|demand|predict.*order", l_):
        return "forecast"
    if re.search(r"capacity|bottleneck|\bload\b|loaded|overload|can we deliver|what if", l_):
        return "capacity"
    if re.search(r"tool life|regrind|punch risk|break risk|risk", l_) or (re.search(r"punch|tool", l_) and not re.search(r"lose|lost|loss|minutes|shift", l_)):
        return "tools"
    if re.search(r"supplier|lead ?times?|from (germany|india|japan|china|korea|austria|sweden|italy)|which country|origin", l_):
        return "inventory"
    if (re.search(r"stock|inventory|order[- ]by|raw material|days of cover|purchase|\bpos?\b|which coil|coils? to order|order .*coil|coil .*order"
                  r"|in[- ]transit|\beta\b|arriv|shipment|incoming|\bmaterial\b|\b3\d{7}\b", l_)
            and not re.search(r"loading|loss|downtime|minutes", l_)):
        return "inventory"
    if re.search(r"break\s*-?\s*downs?|mtbf|mttr|failure|repeat fault|fault (types?|famil)|faults\b", l_):
        return "breakdown"
    if re.search(r"money|rupee|₹|\blakh|crore|\bcost(ing|s)?\b|\binr\b|win back", l_):
        return "money"
    if re.search(r"\boee\b|availability|performance|a\s*/\s*p\s*/\s*q", l_):
        return "oee"
    if re.search(r"scrap|ppm|reject|quality", l_):
        return "scrap"
    if re.search(r"oee|availability|performance|efficien", l_):
        return "oee"
    if re.search(r"loss|lose|lost|downtime|pareto|top|loading|changeover|punch|slow|waiting|minutes|no material|adjust", l_):
        return "losses"
    return "unknown"


def engine(q: str) -> dict:
    it = _intent(q)
    m = _machine_in(q)
    d = _date_in(q)
    s = _shift_in(q)
    rg = _range_in(q)
    if rg:
        d = None
    ds = d.isoformat() if d else None
    fa, fb = (rg[0].isoformat(), rg[1].isoformat()) if rg else (ds, ds)
    per = (f" from {rg[0]:%-d} to {rg[1]:%-d %b}" if rg else f" on {d:%d %b}" if d else "")
    if it == "forecast":
        r_ = forecast_prompt(q)
        f = r_["forecast"]
        hist = f["series"][-12:]
        rows = [{"month": x["month"], "actual": x["actual"]} for x in hist] + \
               [{"month": x["month"], "forecast": x["value"], "low": x["lo"], "high": x["hi"]} for x in f["forecast"]]
        if hist and f["forecast"]:
            rows[len(hist) - 1]["forecast"] = hist[-1]["actual"]  # joins the actual and forecast lines
        return {"answer": r_["answer"], "table": {"columns": ["month", "actual", "forecast", "low", "high"], "rows": rows},
                "chart": {"type": "line", "x": "month", "y": ["actual", "forecast"]}, "route": "forecast-model"}
    if it == "why":
        w = why(machine=m, date=ds)
        if "error" in w:
            return {"answer": w["error"], "route": "why-engine"}
        rows = [{"driver": x["desc"], "code": x["code"], "today": x["target"], "normal": x["baseline"], "oee_pts": x["oee_pts"]} for x in w["drivers"]]
        return {"answer": w["narrative"], "table": {"columns": list(rows[0].keys()) if rows else [], "rows": rows},
                "chart": {"type": "bar", "x": "driver", "y": ["oee_pts"]}, "route": "why-engine"}
    if it == "capacity":
        up = re.search(r"(\d+)\s*%", q)
        cust = None
        for c in store.t("customers").itertuples():
            if c.name.lower().split()[0] in q.lower():
                cust = c.code
        cp = capacity(uplift_customer=cust or ("ALL" if up else None), uplift_pct=float(up.group(1)) if up else 0)
        rows = [{"machine": x["short"], "peak_load_pct": round((x["peak_load"] or 0) * 100, 1), "status": x["status"]} for x in cp["machines"][:12]]
        sug = " ".join(x["text"] for x in cp["suggestions"][:2])
        over = [x for x in cp["machines"] if x["status"] == "overload"]
        ans = (f"{len(over)} machine(s) would exceed capacity" + (f": {', '.join(x['short'] for x in over[:3])}. " if over else ". ") + sug)
        return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                "chart": {"type": "bar", "x": "machine", "y": ["peak_load_pct"]}, "route": "capacity-model"}
    if it == "tools":
        t = tool_life()["machines"]
        rows = [{"machine": x["short"], "risk_24h_pct": round(x["prob_24h"] * 100, 1), "strokes_since_break": x["strokes_since_last"],
                 "learned_life": x["mean_life_strokes"], "regrind_in": x["suggested_shift"]} for x in t]
        top = t[0] if t else None
        ans = (f"Highest punch risk: {top['short']} — {top['prob_24h']*100:.0f}% chance of a break in the next 24h "
               f"({top['strokes_since_last']:,} strokes since the last break vs learned life {top['mean_life_strokes']:,}). "
               f"Suggest regrinding in {top['suggested_shift']}.") if top else "No press data."
        return {"answer": ans, "table": {"columns": list(rows[0].keys()) if rows else [], "rows": rows},
                "chart": {"type": "bar", "x": "machine", "y": ["risk_24h_pct"]}, "route": "tool-life-model"}
    if it == "inventory":
        inv = inventory()
        low = q.lower()
        mats = inv["materials"]
        code = re.search(r"\b(\d{8})\b", q)
        if code:
            hit = [x for x in mats if x["material_code"] == code.group(1)]
        else:
            # match by description, e.g. "C75S 3.0 x 62" or "16MnCr5 coil"
            words = set(_norm(q.replace(".", "_dot_")).split())
            def toks(desc: str) -> list[str]:
                return [t for t in _norm(desc.replace(".", "_dot_")).split() if t not in ("x", "mm", "strip", "wire", "coil", "bar")]
            hit = [x for x in mats if all(t in words for t in toks(x["description"]))]
            if not hit:
                hit = [x for x in mats if str(x.get("grade") or "").lower() in words]
        if re.search(r"supplier", low) and re.search(r"late|otif|on[- ]time|reliab|worst|best", low) and not code:
            sup = store.t("suppliers").copy()
            sup = sup[sup.otif_pct.notna()].sort_values("otif_pct")
            rows = [{"supplier": r_.name, "country": r_.country, "on_time_in_full_pct": round(float(r_.otif_pct)),
                     "promised_days": int(r_.avg_lead_days or 0), "late_share_pct": round(100 - float(r_.otif_pct))} for r_ in sup.itertuples()]
            w = rows[0]
            ans = (f"{w['supplier']} ({w['country']}) is most often late: only {w['on_time_in_full_pct']}% of deliveries arrive on time and in full, "
                   f"so about {w['late_share_pct']} in 100 are late. Best: {rows[-1]['supplier']} at {rows[-1]['on_time_in_full_pct']}%.")
            return {"answer": ans, "table": {"columns": list(w.keys()), "rows": rows}, "chart": {"type": "bar", "x": "supplier", "y": ["on_time_in_full_pct"]},
                    "route": "inventory-model"}
        if re.search(r"supplier|lead ?times?|from (germany|india|japan|china|korea|austria|sweden|italy)|which country|origin", low) and not code:
            sup = store.t("suppliers")
            mat = store.t("materials")
            cols = set(sup.columns)
            ctry = next((c for c in sup.get("country", pd.Series(dtype=str)).dropna().unique() if str(c).lower() in low), None)
            ms = {x["material_code"]: x for x in mats}
            rows = []
            for r_ in mat.itertuples():
                srow = sup[sup.code == getattr(r_, "supplier_code", None)]
                if not len(srow):
                    continue
                sr = srow.iloc[0]
                if ctry and str(sr.get("country")) != ctry:
                    continue
                mx = ms.get(r_.material_code, {})
                rows.append({"material_code": r_.material_code, "material": r_.description, "supplier": sr["name"],
                             "country": sr.get("country"), "promised_days": int(mx.get("lead_days") or sr.get("avg_lead_days") or 0),
                             "real_p90_days": mx.get("lead_p90"), "otif_pct": round(float(sr["otif_pct"]), 0) if "otif_pct" in cols and pd.notna(sr["otif_pct"]) else None})
            if not rows:
                return {"answer": "No material in the master comes from " + (ctry or "that country") + ".", "route": "inventory-model"}
            rows.sort(key=lambda r_: -(r_["promised_days"] or 0))
            sups = sorted({r_["supplier"] for r_ in rows})
            lo, hi = min(r_["promised_days"] for r_ in rows), max(r_["promised_days"] for r_ in rows)
            p90 = [r_["real_p90_days"] for r_ in rows if r_["real_p90_days"]]
            ans = ((f"{len(rows)} material{'s' if len(rows) != 1 else ''} come{'s' if len(rows) == 1 else ''} from {ctry}" if ctry
                    else f"{len(rows)} materials from {len(sups)} suppliers")
                   + f" ({', '.join(sups)}). Promised lead time {lo}–{hi} days"
                   + (f"; in practice 8 in 10 deliveries arrive within {min(p90):.0f}–{max(p90):.0f} days." if p90 else "."))
            return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows}, "chart": {"type": "none"}, "route": "inventory-model"}
        want_po = re.search(r"purchase order|\bpos?\b|in[- ]transit|\beta\b|arriv|deliver(y|ies)|shipment|incoming", low)
        if want_po:
            po = store.t("purchase_orders").merge(store.t("materials")[["material_code", "description"]], on="material_code", how="left")
            sup = store.t("suppliers").set_index("code")
            label = "purchase orders"
            if "transit" in low:
                po, label = po[po.status == "In transit"], "purchase orders in transit"
            elif re.search(r"\bopen\b|pending|not (yet )?(received|arrived)", low):
                po, label = po[po.status != "Received"], "open purchase orders"
            if hit:
                po = po[po.material_code.isin([x["material_code"] for x in hit])]
            elif code:
                return {"answer": f"Material {code.group(1)} is not in the material master.", "route": "inventory-model"}
            po = po.sort_values("eta_date")
            today = TODAY
            rows = [{"po_no": r_.po_no, "material_code": r_.material_code, "material": r_.description,
                     "supplier": sup.name.get(r_.supplier_code, r_.supplier_code), "qty_kg": round(float(r_.qty_kg)),
                     "eta": r_.eta_date.isoformat(), "status": r_.status,
                     "late_days": max(0, (today - r_.eta_date).days) if r_.status != "Received" else 0} for r_ in po.itertuples()]
            if not rows:
                return {"answer": f"There are no {label}" + (f" for {hit[0]['description']}" if hit else "") + ".",
                        "route": "inventory-model"}
            late = [r_ for r_ in rows if r_["late_days"] > 0]
            if len(rows) == 1:
                r1 = rows[0]
                ans = (f"Material {r1['material_code']} ({r1['material']}) has one {label.replace('purchase orders', 'purchase order')}: "
                       f"PO {r1['po_no']} from {r1['supplier']}, {r1['qty_kg']:,} kg, status {r1['status']}, expected on {r1['eta']}"
                       + (f" — {r1['late_days']} days late, chase the supplier" if r1["late_days"] else "") + ".")
                return {"answer": ans, "table": {"columns": list(r1.keys()), "rows": rows}, "chart": {"type": "none"}, "route": "inventory-model"}
            ans = (f"{len(rows)} {label}" + (f" for {hit[0]['description']}" if hit else "") + f", {sum(r_['qty_kg'] for r_ in rows):,} kg in total: "
                   + "; ".join(f"PO {r_['po_no']} — {r_['material']}, {r_['qty_kg']:,} kg, ETA {r_['eta']}" for r_ in rows[:4]) + ". "
                   + (f"{len(late)} of them {'is' if len(late) == 1 else 'are'} past the ETA (up to {max(r_['late_days'] for r_ in late)} days late) — chase the supplier. "
                      if late else ""))
            return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                    "chart": {"type": "none"}, "route": "inventory-model"}
        if code and not hit:
            return {"answer": f"Material {code.group(1)} is not in the material master. Known codes: "
                              + ", ".join(x["material_code"] for x in mats[:10]) + ".", "route": "inventory-model"}
        if hit and len(hit) <= 3:
            rows = [{"material_code": x["material_code"], "material": x["description"], "on_hand_kg": x["on_hand_kg"], "coils": x["coils"],
                     "daily_use_kg": x["daily_kg"], "days_cover": x["days_cover"], "open_po_kg": x["open_po_kg"],
                     "next_eta": x["next_eta"], "order_by": x["order_by_date"], "status": x["status"]} for x in hit]
            x = hit[0]
            ans = (f"{x['material_code']} ({x['description']}): {x['on_hand_kg']:,} kg on hand in {x['coils']} coils, "
                   + (f"about {x['days_cover']:.0f} days of cover at {x['daily_kg']:,} kg/day. " if x["days_cover"] else "no current consumption. ")
                   + f"Status: {x['status']}"
                   + (f" — order was due {x['overdue_days']} days ago" if x["overdue_days"] else (f", order by {x['order_by_date']}" if x["order_by_date"] else ""))
                   + f". Open POs: {x['open_po_kg']:,} kg" + (f", next arrival {x['next_eta']}" if x["next_eta"] else "")
                   + f". Action: {x['action']}.")
            return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                    "chart": {"type": "none"}, "route": "inventory-model"}
        rows = [{"material_code": x["material_code"], "material": x["description"], "on_hand_kg": x["on_hand_kg"],
                 "days_cover": x["days_cover"], "order_by": x["order_by_date"], "status": x["status"]} for x in mats]
        urgent = [x for x in inv["materials"] if x["status"] in ("Order now", "Order soon")]
        ans = (f"{len(urgent)} coil/bar materials need a PO: " + "; ".join(f"{x['description']} ({'overdue by ' + str(x['overdue_days']) + ' days — expedite' if x['overdue_days'] else 'order by ' + str(x['order_by_date'])}, {x['days_cover']:.0f} days cover)" for x in urgent[:3])
               + ".") if urgent else "All materials have enough cover."
        return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                "chart": {"type": "bar", "x": "material", "y": ["days_cover"]}, "route": "inventory-model"}
    if it == "breakdown":
        bm = _any_machine_in(q)
        if OPEN_RE.search(q):
            bd = store.t("breakdowns")
            st = bd.status.fillna("").str.lower()
            g = bd[st.isin(["open", "in-progress", "in progress", "in-analysis", "in analysis"])]
            if bm:
                g = g[g.machine_no == bm]
            g = g.sort_values("start_ts", ascending=False)
            if not len(g):
                return {"answer": "No machines are under breakdown right now — every logged breakdown is closed.", "route": "engine"}
            def _nm(no, full):
                s = store.mname(no) if no in store.machine_index.index else str(full)
                return str(full) if str(full).startswith(s) else s
            rows = [{"machine": _nm(r_.machine_no, r_.machine_name),
                     "area": r_.cost_center, "since": r_.start_ts.isoformat() if pd.notna(r_.start_ts) else None,
                     "problem": r_.problem or "—", "status": r_.status,
                     "impact": "Production stopped" if r_.is_major else "Production running"} for r_ in g.itertuples()]
            nm, major = g.machine_no.nunique(), int(g.is_major.sum())
            areas = g.cost_center.value_counts()
            ans = (f"{nm} machines have {len(g)} open breakdowns (status Open or In-Progress). "
                   f"{major} of them {'is a major breakdown that stops' if major == 1 else 'are major breakdowns that stop'} production. "
                   f"Most are in {areas.index[0]} ({int(areas.iloc[0])}).")
            return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                    "chart": {"type": "none"}, "route": "engine"}
        mw = _month_in(q)
        if mw or re.search(r"fault (types?|famil)|faults\b", q, re.I):
            bd = store.t("breakdowns")
            g = bd[bd.start_ts.notna()]
            if mw:
                g = g[g.start_ts.dt.date >= mw[0]]
                if mw[1]:
                    g = g[g.start_ts.dt.date <= mw[1]]
            when = ("" if not mw else f" since {mw[0]:%B}" if not mw[1] else f" in {mw[0]:%B}")
            g = g.assign(mins=g.duration_min.clip(upper=7 * 1440).fillna(0))
            if bm:
                g = g[g.machine_no == bm]
                name = store.mname(bm) if bm in store.machine_index.index else str(g.machine_name.iloc[0]) if len(g) else bm
                if not len(g):
                    return {"answer": f"{name} has no breakdowns logged{when}.", "route": "engine"}
                fam = g.fault_family.value_counts()
                n_top = int(re.search(r"top\s*(\d+)", q, re.I).group(1)) if re.search(r"top\s*(\d+)", q, re.I) else 3
                if re.search(r"fault|famil|type", q, re.I):
                    rows = [{"fault_type": f, "breakdowns": int(n), "hours": round(float(g[g.fault_family == f].mins.sum()) / 60, 1)}
                            for f, n in fam.head(max(n_top, 3)).items()]
                    ans = (f"Top {min(n_top, len(fam))} fault types on {name}{when}: "
                           + "; ".join(f"{r_['fault_type']} {r_['breakdowns']}× ({r_['hours']} h)" for r_ in rows[:n_top])
                           + f". {len(g)} breakdowns in total.")
                    return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                            "chart": {"type": "bar", "x": "fault_type", "y": ["breakdowns"]}, "route": "engine"}
                tot = float(g.mins.sum())
                rows = [{"date": r_.start_ts.date().isoformat(), "shift": r_.shift_code, "problem": r_.problem or "—",
                         "minutes": int(r_.mins), "fault": r_.fault_family, "status": r_.status} for r_ in g.sort_values("start_ts").itertuples()]
                ans = (f"{name}{when}: {len(g)} breakdown{'s' if len(g) != 1 else ''}, {tot:,.0f} min ({tot/60:.1f} h) in total, "
                       f"average repair time (MTTR) {tot/len(g)/60:.1f} h. Most common fault: {fam.index[0]} ({int(fam.iloc[0])}×).")
                return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                        "chart": {"type": "bar", "x": "date", "y": ["minutes"]}, "route": "engine"}
            if not len(g):
                return {"answer": f"No breakdowns are logged{when}.", "route": "engine"}
            if re.search(r"fault|famil|type|cause", q, re.I):
                n_top = int(re.search(r"top\s*(\d+)", q, re.I).group(1)) if re.search(r"top\s*(\d+)", q, re.I) else 5
                fr = [{"fault_type": f, "breakdowns": int(len(x)), "hours": round(float(x.mins.sum()) / 60, 1), "machines": int(x.machine_no.nunique())}
                      for f, x in g.groupby("fault_family")]
                fr.sort(key=lambda r_: -r_["hours"] if re.search(r"hour|time|duration", q, re.I) else -r_["breakdowns"])
                ans = (f"Top {min(n_top, len(fr))} fault types{when}: " + "; ".join(f"{r_['fault_type']} {r_['breakdowns']}× ({r_['hours']:,} h)" for r_ in fr[:n_top])
                       + f". {len(g)} breakdowns in total.")
                return {"answer": ans, "table": {"columns": list(fr[0].keys()), "rows": fr}, "chart": {"type": "bar", "x": "fault_type", "y": ["hours"]}, "route": "engine"}
            rows = []
            for mno, x in g.groupby("machine_no"):
                nm_ = store.mname(mno) if mno in store.machine_index.index else str(x.machine_name.iloc[0])
                rows.append({"machine": nm_, "breakdowns": int(len(x)), "hours": round(float(x.mins.sum()) / 60, 1),
                             "mttr_h": round(float(x.mins.mean()) / 60, 1), "top_fault": x.fault_family.value_counts().index[0]})
            rows.sort(key=lambda r_: (-r_["breakdowns"], -r_["hours"]))
            t1 = rows[0]
            ans = (f"{t1['machine']} had the most breakdowns{when}: {t1['breakdowns']} ({t1['hours']} h, mostly {t1['top_fault'].lower()}). "
                   f"Plant total{when}: {len(g)} breakdowns, {g.mins.sum()/60:,.0f} h on {g.machine_no.nunique()} machines.")
            return {"answer": ans, "table": {"columns": list(t1.keys()), "rows": rows[:15]},
                    "chart": {"type": "bar", "x": "machine", "y": ["breakdowns"]}, "route": "engine"}
        if bm:
            from .quality import machine_breakdowns
            h = machine_breakdowns(bm)
            name = store.mname(bm) if bm in store.machine_index.index else (h["name"] if h["count"] else bm)
            if not h["count"]:
                return {"answer": f"{name} has no breakdowns recorded in the breakdown log. Any stoppages on it appear only "
                                  f"as loss codes in the loss log — see Loss Analysis.", "route": "engine"}
            total = sum(int(x["duration_min"] or 0) for x in h["list"])
            outl = sum(1 for x in h["list"] if x["outlier"])
            n_open = sum(1 for x in h["list"] if str(x.get("status") or "").lower() in ("open", "in-progress", "in progress", "in-analysis", "in analysis"))
            rows = [{"date": str(x["start"])[:10], "shift": x["shift_code"], "problem": x["problem"] or "—",
                     "minutes": int(x["duration_min"] or 0), "type": "Major" if x["is_major"] else "Minor"} for x in h["list"]]
            ans = (f"{name}: {h['count']} breakdown{'s' if h['count'] != 1 else ''}, total {total:,} min ({total/60:.1f} h)"
                   + (f", average repair time (MTTR) {h['mttr_h']} h" if h["mttr_h"] is not None else "")
                   + (f", average time between breakdowns (MTBF) {h['mtbf_h']:,} h" if h.get("mtbf_h") is not None else "")
                   + (f". Most common fault: {h['families'][0]['family']}." if h["families"] else ".")
                   + (f" {outl} record(s) longer than 7 days look like data-entry errors." if outl else "")
                   + (f" {n_open} breakdown{' is' if n_open == 1 else 's are'} still open, so {'its' if n_open == 1 else 'their'} "
                      f"downtime is not counted yet." if n_open else ""))
            return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                    "chart": {"type": "bar", "x": "date", "y": ["minutes"]}, "route": "engine"}
        b = breakdowns()
        rows = [x for x in b["machines"] if (not m or x["machine_no"] == m)][:12]
        rows = [{"machine": x["short"], "breakdowns": x["count"], "hours": x["hours"], "mtbf_h": x["mtbf_h"], "mttr_h": x["mttr_h"],
                 "top_fault": x["top_family"]} for x in rows]
        ans = (("No machine with that name was found in the machine list or breakdown log, so here is the plant-wide picture. "
                if re.search(r"\b(?!shift|oct|nov|dec|jul|aug|sep|last|next|top|past)[a-z]{2,}\s*-?\s*\d", q, re.I) else "")
               + f"Breakdowns {b['kpis']['from']} to {b['kpis']['to']}: {b['kpis']['count']} events, {b['kpis']['hours']} h. "
               + (f"Most frequent repeat: {b['repeats'][0]['short']} — {b['repeats'][0]['family']} x{b['repeats'][0]['count']}." if b["repeats"] else ""))
        return {"answer": ans, "table": {"columns": list(rows[0].keys()) if rows else [], "rows": rows},
                "chart": {"type": "bar", "x": "machine", "y": ["hours"]}, "route": "engine"}
    if it == "scrap":
        sc = scrap(frm=fa, to=fb)
        rows = [{"machine": x["short"], "setting": x["setting"], "process": x["process"], "total": x["total"], "ppm": x["ppm"]} for x in sc["by_machine"][:12]]
        k = sc["kpis"]
        top = sc["by_machine"][0] if sc["by_machine"] else None
        ans = (f"Scrap {k['pieces']:,} pcs (setting {k['setting']:,}, process {k['process']:,}), PPM {k['ppm']}. "
               + (f"{top['short']} has {top['share']*100:.0f}% of all scrap." if top else ""))
        return {"answer": ans, "table": {"columns": list(rows[0].keys()) if rows else [], "rows": rows},
                "chart": {"type": "bar", "x": "machine", "y": ["setting", "process"]}, "route": "engine"}
    if it == "money":
        le = losses(ds, ds, machine=m)
        le = le[le.category != "Planned"]
        le = le.assign(value_inr=lost_value(le), desc=le.loss_desc.fillna("Uncoded entry"))
        g = (le.groupby(["desc", "category"]).agg(lakh=("value_inr", "sum"), minutes=("loss_value", "sum"), entries=("value_inr", "size"))
             .reset_index().sort_values("lakh", ascending=False).head(10))
        g["lakh"] = (g.lakh / 1e5).round(2)
        g = g.rename(columns={"desc": "loss_reason", "lakh": "lost_inr_lakh"})
        total = float(le.value_inr.sum()) / 1e5
        scope = (store.mname(m) if m else "the plant") + (f" on {d.strftime('%d %b')}" if d else "")
        ans = (f"Value to win back for {scope}: about ₹{total:.1f} lakh in the window. Biggest: "
               + "; ".join(f"{r_.loss_reason} ₹{r_.lost_inr_lakh:.1f} lakh" for r_ in g.head(3).itertuples())
               + ".") if len(g) else f"No losses found for {scope}."
        return {"answer": ans, "table": _table(g), "chart": {"type": "bar", "x": "loss_reason", "y": ["lost_inr_lakh"]}, "route": "engine"}
    if it == "oee":
        if re.search(r"\bshifts\b|by shift|each shift|per shift|shift[- ]wise", q, re.I):
            p = prod(frm=fa, to=fb, machine=m)
            rows = []
            for sh, g in p.groupby("shift_code"):
                o = oee_of(g)
                rows.append({"shift": sh, "oee_pct": round((o["oee"] or 0) * 100, 1), "a_pct": round((o["a"] or 0) * 100, 1),
                             "p_pct": round((o["p"] or 0) * 100, 1), "q_pct": round((o["q"] or 0) * 100, 1)})
            if rows:
                best, worst = max(rows, key=lambda x: x["oee_pct"]), min(rows, key=lambda x: x["oee_pct"])
                scope = f"{store.mname(m)}" if m else "Plant"
                ans = (f"{scope} OEE by shift: " + "; ".join(f"{x['shift']} {x['oee_pct']}%" for x in rows)
                       + f". Best is {best['shift']}, weakest is {worst['shift']} ({best['oee_pct'] - worst['oee_pct']:.1f} points lower).")
                return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                        "chart": {"type": "bar", "x": "shift", "y": ["oee_pct", "a_pct", "p_pct"]}, "route": "engine"}
        p = prod(frm=fa, to=fb, machine=m, shift=s)
        if m:
            rows = []
            for (dd, sh), g in p.groupby(["prod_date", "shift_code"]):
                o = oee_of(g)
                rows.append({"date": dd.isoformat(), "shift": sh, "oee_pct": round((o["oee"] or 0) * 100, 1),
                             "a_pct": round((o["a"] or 0) * 100, 1), "p_pct": round((o["p"] or 0) * 100, 1)})
            o = oee_of(p)
            ans = (f"{store.mname(m)} OEE{per}{' in ' + s if s else ''}: {o['oee']*100:.1f}% — availability {o['a']*100:.0f}%, "
                   f"performance {o['p']*100:.0f}%, quality {o['q']*100:.1f}%.")
            return {"answer": ans, "table": {"columns": list(rows[0].keys()) if rows else [], "rows": rows[-30:]},
                    "chart": {"type": "line", "x": "date", "y": ["oee_pct"]}, "route": "engine"}
        rows = []
        for mm, g in p.groupby("machine_no"):
            o = oee_of(g)
            rows.append({"machine": store.mname(mm), "oee_pct": round((o["oee"] or 0) * 100, 1), "a_pct": round((o["a"] or 0) * 100, 1),
                         "p_pct": round((o["p"] or 0) * 100, 1), "q_pct": round((o["q"] or 0) * 100, 1)})
        rows.sort(key=lambda x: x["oee_pct"])
        o = oee_of(p)
        ans = f"Plant OEE {o['oee']*100:.1f}%{per}{' in ' + s if s else ''}. Lowest: {rows[0]['machine']} {rows[0]['oee_pct']}%."
        return {"answer": ans, "table": {"columns": list(rows[0].keys()), "rows": rows},
                "chart": {"type": "bar", "x": "machine", "y": ["oee_pct"]}, "route": "engine"}
    if it == "losses":
        from .voice import KEYWORDS
        le = losses(frm=fa, to=fb, machine=m, shift=s)
        le = le[(le.category != "Planned") & (le.unit == "min")]
        low = q.lower()
        codes = [c for c, kws in KEYWORDS.items() if any(k.lower() in low for k in kws) and not c.startswith(("Q", "PL"))]
        scope = (store.mname(m) if m else "plant") + (f" on {d:%d %b}" if d else "") + (f" {s}" if s else "")
        DESC_RE = {"A05.0": "punch", "A05.1": "die", "A06.2": "coil", "A06.1": "changeover", "P01": "slow", "A03.0": "material",
                   "A01": "maint|breakdown|machine", "A06.3": "adjust|trouble", "P07.1": "bin", "P03.1": "measure|inspection|guardus",
                   "A05.12": "eject", "A04.2": "operator|meeting"}
        if codes:   # same code can mean different things per cost center -> match code AND description
            mask = False
            for c in codes:
                mask = mask | ((le.norm_code == c) & le.loss_desc.fillna("").str.contains(DESC_RE.get(c, "."), case=False, regex=True))
            le = le[mask] if not isinstance(mask, bool) else le.head(0)
            name = le.loss_desc.mode().iloc[0] if len(le) else codes[0]
            by = "shift_code" if "shift" in low else "machine_no"
            g = le.groupby(by).loss_value.agg(["sum", "size"]).reset_index().sort_values("sum", ascending=False)
            g.columns = [by, "minutes", "entries"]
            if by == "machine_no":
                g.insert(0, "machine", g.machine_no.map(store.mname)); g = g.drop(columns=["machine_no"])
            lab = g.columns[0]
            ans = (f"{name} — {scope}: {g.minutes.sum():,.0f} min in {int(g.entries.sum())} entries. Most: "
                   + "; ".join(f"{r_[lab]} {r_['minutes']:,.0f} min" for _, r_ in g.head(3).iterrows()) + ".") if len(g) else f"No {name} losses found for {scope}."
            return {"answer": ans, "table": _table(g), "chart": {"type": "bar", "x": lab, "y": ["minutes"]}, "route": "engine"}
        g = (le.assign(desc=le.loss_desc.fillna("Uncoded")).groupby(["norm_code", "desc", "category"], dropna=False)
             .loss_value.sum().reset_index().sort_values("loss_value", ascending=False).head(10))
        g.columns = ["code", "loss", "category", "minutes"]
        ans = (f"Top losses for {scope}: " + "; ".join(f"{r_.loss} {r_.minutes:.0f} min" for r_ in g.head(3).itertuples()) + ".") if len(g) else "No losses found."
        return {"answer": ans, "table": _table(g), "chart": {"type": "bar", "x": "loss", "y": ["minutes"]}, "route": "engine"}
    return {"answer": "Try: 'Top 5 losses on the 650T in October', 'Why was MFA-1 OEE low on 9 Oct?', "
                      "'What will BMW order in the next 3 months?', 'Which coil must I order now?', "
                      "'Punch risk on MFA-2', 'Scrap by machine'.", "route": "engine"}


def _safe_sql(sql: str) -> str | None:
    s = sql.strip().rstrip(";").strip()
    if ";" in s or not re.match(r"^(select|with)\b", s, re.I) or BLOCK.search(re.sub(r"'[^']*'", "''", s)):
        return None
    if not re.search(r"\blimit\s+\d+", s, re.I):
        s += " LIMIT 200"
    return s


def _ask(question: str) -> dict:
    it = _intent(question)
    if (it in ("forecast", "why", "capacity", "tools", "inventory", "money")
            or (it == "breakdown" and (_any_machine_in(question) or OPEN_RE.search(question) or _month_in(question)))
            or not settings.llm_enabled):
        out = engine(question)
        out["mode"] = "engine"
        return out
    plan = chat_json([
        {"role": "system", "content": "You are KERNEL AI, a manufacturing data analyst. Write ONE PostgreSQL SELECT for the question. "
                                      "Return JSON {\"sql\": str, \"title\": str, \"chart\": {\"type\": \"bar\"|\"line\"|\"none\", \"x\": str, \"y\": [str]}}.\n" + SCHEMA_DOC},
        {"role": "user", "content": question},
    ], max_tokens=600)
    sql = _safe_sql(plan.get("sql", "")) if plan else None
    if sql:
        try:
            from ..db import query_readonly
            df = query_readonly(sql)
            if df.empty or df.isna().all().all():
                out = engine(question)
                out["mode"] = "engine"
                return out
            for c in df.columns:
                df[c] = df[c].map(lambda v: float(v) if v.__class__.__name__ == "Decimal" else v)
            ans = f"{plan.get('title', 'Results')}. Quality losses are counted in pieces, all other losses in minutes."
            return {"answer": ans, "table": _table(df), "chart": plan.get("chart"),
                    "route": "text-to-sql", "mode": "gpt-4.1", "sql": sql}
        except Exception as e:  # noqa: BLE001
            logging.getLogger("kernel.ask").warning("text-to-SQL failed, using engine: %s", e)
            out = engine(question)
            out.update({"mode": "engine"})
            return out
    out = engine(question)
    out["mode"] = "engine"
    return out


TERMS = (
    "OEE (share of possible good output actually made), availability (time the machine was actually running), "
    "performance (running speed vs its best speed), PPM (bad parts per million made), MTBF (average time between breakdowns), "
    "MTTR (average time to repair), SPM (strokes per minute), punch regrind (re-sharpening the cutting tool)"
)

COMPOSE_PROMPT = (
    "You design the answer screen of KERNEL AI, a plant-data assistant for KERN LIEBERS India. Readers are plant managers and "
    "shop-floor staff with no data background. Choose the clearest combination of UI blocks for THIS question and data. "
    "Return JSON {\"blocks\": [...], \"followups\": [string, string, string]}. Block types:\n"
    "- {\"type\":\"summary\",\"text\":str}  one-sentence direct answer. Always first.\n"
    "- {\"type\":\"kpis\",\"items\":[{\"label\":str,\"value\":str,\"hint\":str}]}  2-4 headline numbers. Use for single values "
    "or totals (e.g. total minutes, count, MTTR).\n"
    "- {\"type\":\"points\",\"items\":[str]}  2-4 short insights (max ~20 words each) that add something the chart/table does not show.\n"
    "- {\"type\":\"chart\",\"kind\":\"bar\"|\"hbar\"|\"line\"|\"pie\",\"title\":str,\"x\":column,\"y\":[numeric columns]}  "
    "line = trend over time; hbar = ranking with long names; bar = few categories or dates (also for a short history of events); "
    "pie = share of a total, max 8 slices, one y.\n"
    "- {\"type\":\"table\",\"title\":str,\"columns\":[columns]}  for lists the user must read row by row (e.g. open breakdowns with "
    "their problems). Pick only the 3-6 most useful columns.\n"
    "- {\"type\":\"next\",\"text\":str}  one recommended action, if the data supports it.\n"
    "Rules: 1) Use ONLY numbers present in the answer or table; round sensibly (1,234 min = about 20.6 h); format KPI values "
    "with units. Never invent values. 2) A single-row result gets kpis, not a chart or table. 3) Use a chart only with 3+ rows "
    "and a numeric column. 4) If the user asks for a chart/graph/plot/pie, include that chart whenever there are 2+ rows "
    "(this overrides rule 3). 5) Don't repeat the same facts in "
    "several blocks. 6) Explain a technical term in brackets the first time: " + TERMS + ". 7) Name machines and loss reasons "
    "exactly as given. 8) Never mention whether data is sample, mock or real. "
    "9) followups: 3 short, specific next questions this user would likely ask (each under 10 words). "
    "10) Counts (machines, events) must come from the row count or the distinct-value counts given, never your own counting. "
    "11) For forecasts, use a line chart with the actual and forecast columns together. No markdown, no emojis."
)


def _fallback_points(answer: str) -> list[str]:
    pts: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", (answer or "").strip()):
        sent = sent.strip()
        if not sent:
            continue
        if "; " in sent:
            head, _, rest = sent.partition(": ")
            parts = [x.strip(" .") for x in (rest if rest else sent).split("; ") if x.strip(" .")]
            if rest and head:
                pts.append(head.strip() + ":")
            pts.extend(parts)
        else:
            pts.append(sent)
    return pts[:8]


def _numeric_cols(rows: list[dict], cols: list[str]) -> list[str]:
    return [c for c in cols if any(isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool) for r in rows)]


def _default_blocks(out: dict) -> list[dict]:
    pts = _fallback_points(out.get("answer", ""))
    blocks: list[dict] = []
    if pts:
        blocks.append({"type": "summary", "text": pts[0]})
    if len(pts) > 1:
        blocks.append({"type": "points", "items": pts[1:5]})
    t = out.get("table") or {}
    rows, cols = t.get("rows") or [], t.get("columns") or []
    c = out.get("chart") or {}
    nums = _numeric_cols(rows, cols)
    ys = [y for y in (c.get("y") or []) if y in nums]
    if len(rows) >= 3 and c.get("type") in ("bar", "line") and c.get("x") in cols and ys:
        long_names = all(isinstance(r.get(c["x"]), str) for r in rows) and max(len(str(r.get(c["x"]))) for r in rows) > 12
        kind = "hbar" if c["type"] == "bar" and long_names and len(ys) == 1 else c["type"]
        blocks.append({"type": "chart", "kind": kind, "x": c["x"], "y": ys, "title": ""})
    if rows and (len(rows) <= 25 and (len(cols) - len(nums) >= 2 or not ys)):
        blocks.append({"type": "table", "columns": cols[:6], "title": ""})
    return blocks


def _validate(blocks: list, table: dict | None) -> list[dict]:
    rows, cols = (table or {}).get("rows") or [], (table or {}).get("columns") or []
    nums = _numeric_cols(rows, cols)
    out: list[dict] = []
    for b in blocks if isinstance(blocks, list) else []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t in ("summary", "next") and isinstance(b.get("text"), str) and b["text"].strip():
            out.append({"type": t, "text": b["text"].strip()})
        elif t == "points":
            items = [str(x).strip() for x in b.get("items") or [] if str(x).strip()]
            if items:
                out.append({"type": "points", "items": items[:5]})
        elif t == "kpis":
            items = [{"label": str(x.get("label", "")).strip(), "value": str(x.get("value", "")).strip(),
                      "hint": str(x.get("hint") or "").strip()}
                     for x in b.get("items") or [] if isinstance(x, dict) and x.get("label") and x.get("value") not in (None, "")]
            if items:
                out.append({"type": "kpis", "items": items[:4]})
        elif t == "chart" and len(rows) >= 2:
            ys = [y for y in (b.get("y") or []) if y in nums]
            kind = b.get("kind") if b.get("kind") in ("bar", "hbar", "line", "pie") else "bar"
            if b.get("x") in cols and ys:
                out.append({"type": "chart", "kind": kind, "x": b["x"], "y": ys[:1] if kind in ("pie", "hbar") else ys[:4],
                            "title": str(b.get("title") or "")})
        elif t == "table" and rows:
            tc = [c for c in (b.get("columns") or []) if c in cols] or cols
            out.append({"type": "table", "columns": tc[:8], "title": str(b.get("title") or "")})
    return out if any(b["type"] == "summary" for b in out) else []


def compose(question: str, out: dict) -> tuple[list[dict], list[str], bool]:
    """Let the model pick the answer layout (generative UI). Returns (blocks, followups, used_llm)."""
    table = out.get("table")
    if settings.llm_enabled and out.get("answer"):
        rows, cols = (table or {}).get("rows") or [], (table or {}).get("columns") or []
        csv = pd.DataFrame(rows[:25], columns=cols).to_csv(index=False) if rows and cols else "(no table)"
        kind = "plant records"
        nums = _numeric_cols(rows, cols)
        distinct = ", ".join(f"{c}={len({str(r.get(c)) for r in rows})}" for c in cols if c not in nums)
        res = chat_json([
            {"role": "system", "content": COMPOSE_PROMPT},
            {"role": "user", "content": f"Question: {question}\nData type: {kind}\nAnswer: {out['answer']}\n"
                                        f"Table: exactly {len(rows)} rows; numeric columns: {', '.join(nums) or 'none'}; "
                                        f"distinct values per text column: {distinct or 'n/a'}\n{csv}"},
        ], max_tokens=900, temperature=0.2)
        if isinstance(res, dict):
            blocks = _validate(res.get("blocks"), table)
            fu = [str(x).strip() for x in res.get("followups") or [] if str(x).strip()][:3]
            if blocks:
                return blocks, fu, True
    return _default_blocks(out), [], False


FOLLOWUP_HINT = re.compile(r"\b(this|that|these|those|it|its|same|above|previous|them|they|graph|chart|plot|pie|visual|graphical|"
                           r"compare|instead|more detail|why so|and for|what about)\b|^regarding ", re.I)


def contextualize(question: str, history: list[dict] | None) -> str:
    """Turn a follow-up ("what about this machine?", "show it as a chart") into a standalone question."""
    if not history:
        return question
    hist = [h for h in history[-4:] if isinstance(h, dict) and h.get("q")]
    if not hist:
        return question
    # only rewrite real follow-ups (pronouns, "as a chart", or very short); a new topic stays exactly as asked
    if not (FOLLOWUP_HINT.search(question) or len(question.split()) <= 4):
        return question
    if settings.llm_enabled:
        convo = "\n".join(f"User: {h['q']}\nKERNEL AI: {str(h.get('a') or '')[:500]}" for h in hist)
        res = chat_json([
            {"role": "system", "content": "Rewrite the user's latest message as ONE standalone question for a plant-data assistant, "
             "filling in missing references (machine names, dates, shifts, metrics, customers) from the conversation. "
             "If they ask for a chart/graph of the previous result, restate the previous question and add 'as a chart'. "
             "If the message is already standalone or starts a new topic, return it unchanged — never merge two topics. Return JSON {\"question\": str}."},
            {"role": "user", "content": f"Conversation:\n{convo}\n\nLatest message: {question}"},
        ], max_tokens=150, temperature=0)
        q2 = res.get("question") if isinstance(res, dict) else None
        if isinstance(q2, str) and q2.strip():
            return q2.strip()
    if FOLLOWUP_HINT.search(question) and not _any_machine_in(question):
        return f"{hist[-1]['q']} — {question}"
    return question


def ask(question: str, history: list[dict] | None = None) -> dict:
    q2 = contextualize(question, history)
    out = _ask(q2)
    blocks, followups, used = compose(q2, out)
    out["blocks"] = blocks
    out["followups"] = followups
    out["points"] = [b["text"] for b in blocks if b["type"] in ("summary", "next")] + \
        [x for b in blocks if b["type"] == "points" for x in b["items"]]
    if q2 != question:
        out["resolved"] = q2
    if used:
        out["mode"] = "gpt-4.1"
    return out
