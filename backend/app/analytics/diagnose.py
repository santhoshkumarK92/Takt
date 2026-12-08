"""Chapter 2 · Diagnose — causal loss tree (wraps the Why-Engine), Loss DNA + peer twins,
the Fix Library and technician copilot (technical language processing of breakdown text),
and Quality's setup-recipe recommender + scrap CO2."""
from __future__ import annotations

import json
import math
import re
from collections import Counter

import numpy as np
import pandas as pd

from ..llm import chat_json, polish
from ..store import store
from .common import lost_value, losses, memo, oee_of, prod
from .why import why

FAMILY_OF = {"Fine Blanking Press": "press", "Blanking Press": "press", "Press": "press"}


# ---------------------------------------------------------------------------- causal loss tree
def why_tree(machine: str | None = None, date: str | None = None) -> dict:
    w = why(machine, date)
    if "error" in w:
        return w
    vpm = store.value_per_min.get(machine, None) if machine else None
    if vpm is None:
        vpm = float(np.mean(list(store.value_per_min.values()))) if store.value_per_min else 30.0
    price = store.avg_price.get(machine, vpm / 30) if machine else vpm / 30
    tree: dict[str, dict] = {}
    for d in w["drivers"]:
        val = d["delta"] * (price if d["unit"] == "pcs" else vpm)
        d["value_inr"] = round(val)
        c = tree.setdefault(d["category"], {"category": d["category"], "oee_pts": 0.0, "value_inr": 0.0, "drivers": []})
        c["oee_pts"] += d["oee_pts"]
        c["value_inr"] += val
        c["drivers"].append(d)
    w["tree"] = sorted(({**v, "oee_pts": round(v["oee_pts"], 2), "value_inr": round(v["value_inr"])} for v in tree.values()),
                       key=lambda x: -x["oee_pts"])
    w["machines"] = [{"machine_no": m, "short": store.mname(m)} for m in sorted(prod().machine_no.unique(), key=store.mname)]
    return w


# ---------------------------------------------------------------------------- loss DNA & peer twins
@memo
def loss_dna() -> dict:
    p = prod()
    le = losses()
    le = le[(le.category != "Planned") & (le.unit == "min")]
    ppt = (p.shift_min - p.planned_loss_min).groupby(p.machine_no).sum().astype(float)
    top_codes = le.groupby("norm_code").loss_value.sum().sort_values(ascending=False).head(8).index.tolist()
    desc = le.drop_duplicates("norm_code").set_index("norm_code").loss_desc.to_dict()
    machines = [m for m in ppt.index if ppt[m] > 0]
    mat = []
    for m in machines:
        g = le[le.machine_no == m]
        vec = [float(g[g.norm_code == c].loss_value.sum()) / ppt[m] * 1000 for c in top_codes]
        mat.append(vec)
    X = np.array(mat)
    if not len(X):
        return {"clusters": [], "twins": [], "codes": []}
    shares = X / np.maximum(X.sum(axis=1, keepdims=True), 1e-9)
    k = min(4, len(X))
    # deterministic k-means on loss-share profiles
    order = np.argsort(-X.sum(axis=1))
    C = shares[order[:k]].copy()
    for _ in range(30):
        lab = np.argmin(((shares[:, None, :] - C[None]) ** 2).sum(-1), axis=1)
        for j in range(k):
            if (lab == j).any():
                C[j] = shares[lab == j].mean(axis=0)
    clusters = []
    for j in range(k):
        idx = [i for i in range(len(machines)) if lab[i] == j]
        if not idx:
            continue
        dom = np.argsort(-C[j])[:2]
        name = " + ".join(str(desc.get(top_codes[d], top_codes[d])).split("/")[0].strip()[:24] for d in dom)
        clusters.append({"id": j, "name": f"Lose time to {name.lower()}", "dominant": [top_codes[d] for d in dom],
                         "profile": [{"code": c, "desc": str(desc.get(c, c))[:30], "share": round(float(C[j][i]), 3)} for i, c in enumerate(top_codes)],
                         "machines": [{"machine_no": machines[i], "short": store.mname(machines[i]),
                                       "per1000": round(float(X[i].sum()), 1)} for i in idx]})
    clusters.sort(key=lambda c: -len(c["machines"]))
    # peer twins: same process family, rate per 1000 planned minutes for each top code
    twins = []
    fam = {m: FAMILY_OF.get(str(store.machine_index.loc[m, "machine_type"]), str(store.machine_index.loc[m, "machine_type"])) for m in machines}
    oee_m = {m: oee_of(g) for m, g in p.groupby("machine_no")}
    for ci, c in enumerate(top_codes):
        for f in set(fam.values()):
            ms = [i for i, m in enumerate(machines) if fam[m] == f]
            if len(ms) < 3:
                continue
            rates = np.array([X[i][ci] for i in ms])
            med = float(np.median(rates))
            best_i = ms[int(np.argmin(rates))]
            for i in ms:
                if X[i][ci] <= med * 1.3 or X[i][ci] - med < 4:
                    continue
                m = machines[i]
                save_min = (X[i][ci] - med) / 1000 * ppt[m]
                o = oee_m.get(m) or {}
                pts = save_min / ppt[m] * (o.get("p") or 0.9) * (o.get("q") or 0.99) * 100
                twins.append({"machine_no": m, "short": store.mname(m), "code": c, "desc": str(desc.get(c, c)).strip(),
                              "rate": round(float(X[i][ci]), 1), "peer_median": round(med, 1),
                              "best_peer": store.mname(machines[best_i]), "best_rate": round(float(X[best_i][ci]), 1),
                              "save_min": round(save_min), "oee_pts": round(pts, 1),
                              "value_inr": round(save_min * store.value_per_min.get(m, 30)),
                              "text": f"If {str(desc.get(c, c)).strip().lower()} on {store.mname(m)} were at its peers' median, "
                                      f"OEE would be +{pts:.1f} pts ({save_min:,.0f} min recoverable). "
                                      f"Best practice: {store.mname(machines[best_i])}."})
    twins.sort(key=lambda t: -t["value_inr"])
    return {"clusters": clusters, "twins": twins[:10], "codes": [{"code": c, "desc": str(desc.get(c, c))} for c in top_codes],
            "method": "Each machine's loss minutes per 1,000 planned minutes for the top 8 loss codes, clustered (k-means on loss shares). "
                      "Peer twin = same process family; counterfactual = bring the code to the family median."}


# ---------------------------------------------------------------------------- Fix Library (technical language processing)
STOP = set("the a an and or of to in on at is was were be been it its this that then ok okay checked check found new done after "
           "for with by from not working issue problem machine m c mc".split())


def _tok(s: str) -> list[str]:
    s = re.sub(r"[^a-z0-9 ]+", " ", str(s or "").lower())
    return [w for w in s.split() if len(w) > 2 and w not in STOP]


def _clean(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip(" .,;")
    s = re.sub(r"\b(then )?(checked )?ok\b\.?$", "", s, flags=re.I).strip(" .,;")
    return (s[:1].upper() + s[1:]) if s else "—"


def _tfidf(docs: list[list[str]]):
    vocab = {w: i for i, w in enumerate(sorted({w for d in docs for w in d}))}
    df = Counter(w for d in docs for w in set(d))
    n = len(docs)
    M = np.zeros((n, len(vocab)))
    for i, d in enumerate(docs):
        for w, c in Counter(d).items():
            M[i, vocab[w]] = c * math.log((1 + n) / (1 + df[w]))
    M /= np.maximum(np.linalg.norm(M, axis=1, keepdims=True), 1e-9)
    return M, vocab, df


@memo
def fix_library() -> dict:
    b = store.t("breakdowns")
    b = b[b.problem.notna()].copy()
    b["hours"] = b.duration_min.clip(lower=0, upper=7 * 1440) / 60
    docs = [_tok(f"{r.problem} {r.potential_cause}") for r in b.itertuples()]
    M, _, _ = _tfidf(docs)
    used = np.zeros(len(b), dtype=bool)
    groups = []
    order = np.argsort(-b.hours.values)
    rows = b.reset_index(drop=True)
    fam = rows.fault_family.fillna("Other").values
    for i in order:
        if used[i]:
            continue
        sims = M @ M[i]
        members = [j for j in range(len(rows)) if not used[j] and sims[j] >= 0.34 and fam[j] == fam[i]]
        for j in members:
            used[j] = True
        groups.append(members)
    entries = []
    for g in groups:
        if len(g) < 2:
            continue
        sub = rows.iloc[g]
        fixes = Counter(_clean(x) for x in sub.corrective_action.dropna() if not re.search(r"in analysis", str(x), re.I))
        causes = Counter(_clean(x) for x in sub.potential_cause.dropna())
        sym = Counter(_clean(x) for x in sub.problem.dropna()).most_common(1)[0][0]
        entries.append({"id": f"FX-{len(entries)+1:03d}", "family": str(sub.fault_family.iloc[0]), "symptom": sym,
                        "cause": causes.most_common(1)[0][0] if causes else "—",
                        "fix": fixes.most_common(1)[0][0] if fixes else "Under analysis",
                        "fix_share": round(fixes.most_common(1)[0][1] / len(sub), 2) if fixes else 0,
                        "occurrences": int(len(sub)), "avg_hours": round(float(sub.hours.mean()), 1),
                        "total_hours": round(float(sub.hours.sum()), 1),
                        "machines": sorted({store.mname(m) if m in store.machine_index.index else str(n)[:24]
                                            for m, n in zip(sub.machine_no, sub.machine_name)}),
                        "last": sub.start_ts.max().date().isoformat() if sub.start_ts.notna().any() else None,
                        "preventive": _clean(Counter(sub.preventive_action.dropna()).most_common(1)[0][0]) if sub.preventive_action.notna().any() else None})
    entries.sort(key=lambda e: (-e["occurrences"], -e["total_hours"]))
    entries = entries[:24]
    mode = "engine"
    js = chat_json([
        {"role": "system", "content": "You clean up maintenance knowledge-base entries written by technicians in shorthand. "
                                      "For each entry rewrite symptom, cause and fix as short, clear English (max 12 words each). "
                                      "Do not invent facts. Reply JSON {\"entries\":[{\"id\":str,\"symptom\":str,\"cause\":str,\"fix\":str}]}."},
        {"role": "user", "content": json.dumps([{k: e[k] for k in ("id", "symptom", "cause", "fix")} for e in entries])},
    ], max_tokens=1800) if entries else None
    if isinstance(js, dict) and isinstance(js.get("entries"), list):
        byid = {x.get("id"): x for x in js["entries"] if isinstance(x, dict)}
        for e in entries:
            x = byid.get(e["id"])
            if x:
                for k in ("symptom", "cause", "fix"):
                    if isinstance(x.get(k), str) and x[k].strip():
                        e[k] = x[k].strip()
        mode = "gpt-4.1"
    covered = sum(e["occurrences"] for e in entries)
    return {"entries": entries, "records": int(len(b)), "covered": int(covered), "mode": mode,
            "method": "Technical Language Processing (NIST, Brundage et al.): breakdown problem + cause text is tokenised, "
                      "TF-IDF vectors are clustered within each fault family, and each cluster's most frequent fix becomes the "
                      "library entry."}


def copilot(question: str, machine: str | None = None) -> dict:
    b = store.t("breakdowns")
    b = b[b.problem.notna()].reset_index(drop=True)
    docs = [_tok(f"{r.problem} {r.potential_cause} {r.fault_family}") for r in b.itertuples()]
    M, vocab, df = _tfidf(docs)
    q = _tok(question)
    v = np.zeros(len(vocab))
    for w, c in Counter(q).items():
        if w in vocab:
            v[vocab[w]] = c * math.log((1 + len(docs)) / (1 + df[w]))
    if not v.any():
        return {"answer": "I couldn't match that to any past breakdown. Try describing the symptom, e.g. 'hydraulic pressure drop' "
                          "or 'spindle overheating'.", "matches": [], "mode": "engine"}
    v /= np.linalg.norm(v)
    sims = M @ v
    if not machine:                                    # "MFA-1 hydraulic leak" -> lean towards that press's own history
        try:
            from .ask import _machine_in
            machine = _machine_in(question)
        except Exception:  # noqa: BLE001
            machine = None
    if machine:
        sims = sims + np.where(b.machine_no.values == machine, 0.15, 0)
    idx = [i for i in np.argsort(-sims)[:6] if sims[i] > 0.12]
    hits = b.iloc[idx]
    matches = [{"issue_id": r.issue_id, "short": store.mname(r.machine_no) if r.machine_no in store.machine_index.index else str(r.machine_name)[:24],
                "date": r.start_ts.date().isoformat() if pd.notna(r.start_ts) else None, "problem": _clean(r.problem),
                "cause": _clean(r.potential_cause), "fix": _clean(r.corrective_action),
                "hours": round(min(float(r.duration_min or 0), 7 * 1440) / 60, 1), "score": round(float(sims[i]), 2)}
               for i, r in zip(idx, hits.itertuples())]
    if not matches:
        return {"answer": "No similar breakdown in the log yet.", "matches": [], "mode": "engine"}
    real = [m for m in matches if m["fix"] and not re.search(r"analysis|^-+$|^na$|^nil$|^none$", m["fix"], re.I)]
    fixes = Counter(m["fix"] for m in real)
    top_fix, n_fix = fixes.most_common(1)[0] if fixes else ("no repeat fix recorded", 0)
    avg_h = float(np.mean([m["hours"] for m in matches]))
    where = f" on {store.mname(machine)}" if machine and machine in store.machine_index.index else ""
    lead = (f"\"{top_fix}\" fixed it {n_fix} times out of {len(matches)} similar cases" if n_fix > 1 else
            f"The closest case was fixed by \"{real[0]['fix']}\" ({real[0]['short']}, {real[0]['date']})" if real else
            "None of the similar cases has a clear fix written down")
    facts = (f"Question: {question}. {len(matches)} similar past breakdowns{where}. {lead}. "
             f"Average time to restore {avg_h:.1f} h. Cases: " + "; ".join(f"{m['date']} {m['short']}: {m['problem']} -> {m['fix']} ({m['hours']} h)" for m in matches[:4]))
    fallback = f"{lead}; they took {avg_h:.1f} h on average to restore. Check that first."
    text, mode = polish("You are a maintenance copilot. Tell the technician what fixed this last time and what to check first, "
                        "in 2-3 short sentences.", facts, fallback)
    return {"answer": text, "matches": matches, "top_fix": top_fix, "avg_hours": round(avg_h, 1), "mode": mode}


# ---------------------------------------------------------------------------- Quality: recipe + CO2
def recipe(machine: str, part: str | None = None) -> dict:
    s = store.t("setup_records")
    g = s[s.machine_no == machine]
    if part:
        g = g[g.part_no == part]
    if len(g) < 3:
        return {"ok": False, "message": "Not enough past setups for a recommendation (need 3)."}
    g = g.sort_values("setting_scrap_pcs")
    best = g.head(3)
    last = g.sort_values("prod_date").iloc[-1]

    def P(x):
        return x if isinstance(x, dict) else json.loads(x or "{}")
    bp = [P(x) for x in best.params]
    lp = P(last.params)
    params = []
    for k in bp[0].keys():
        vals = [b.get(k) for b in bp]
        if all(isinstance(v, (int, float)) for v in vals):
            rec = float(np.median(vals))
            lv = lp.get(k)
            params.append({"param": k, "recommended": round(rec, 2), "range": [round(min(vals), 2), round(max(vals), 2)],
                           "last": lv, "off": bool(isinstance(lv, (int, float)) and rec and abs(lv - rec) / abs(rec) > 0.03)})
        else:
            c = Counter(str(v) for v in vals).most_common(1)[0][0]
            params.append({"param": k, "recommended": c, "range": None, "last": lp.get(k), "off": str(lp.get(k)) != c})
    exp = float(best.setting_scrap_pcs.mean())
    return {"ok": True, "machine": store.mname(machine), "part_no": part or str(g.part_no.iloc[0]), "based_on": int(len(best)),
            "expected_scrap": round(exp, 1), "last_scrap": int(last.setting_scrap_pcs), "params": params,
            "setups": [{"date": r.prod_date.isoformat(), "shift": r.shift_code, "scrap": int(r.setting_scrap_pcs)} for r in best.itertuples()],
            "advice": f"Start from the consensus of the {len(best)} best setups (avg {exp:.0f} pcs setting scrap vs "
                      f"{int(last.setting_scrap_pcs)} last time). " +
                      ("Parameters to correct: " + ", ".join(p["param"].replace("_", " ") for p in params if p["off"]) + "."
                       if any(p["off"] for p in params) else "Last setup already matches the best recipe.")}


CO2_PER_KG_STEEL = 1.9   # kg CO2 per kg crude steel — worldsteel global average (approx.)


def scrap_co2(steel_kg: float) -> dict:
    return {"steel_kg": round(steel_kg, 1), "co2_kg": round(steel_kg * CO2_PER_KG_STEEL, 1), "factor": CO2_PER_KG_STEEL,
            "basis": "≈1.9 t CO₂ per t of steel (worldsteel global average). Scrap weight uses BOM weights."}
