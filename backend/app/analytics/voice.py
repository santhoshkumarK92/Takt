"""Speak-to-Log — operators log a loss by voice, in the language of their plant.

India: English, Hindi, Kannada, Marathi, Tamil (native script + transliteration, base table below).
KERN LIEBERS network: German, French, Italian, Spanish, Portuguese, Romanian, Czech, Polish, Estonian, Russian,
Chinese, Japanese, Korean, Thai (language packs in voice_langs.py).

The browser does speech-to-text (Web Speech API, language selectable). This module maps the transcript to
machine + Kern loss code + minutes/pieces. GPT-4.1 is used when configured (constrained to the real code list
of that cost center); otherwise a multilingual keyword engine does the mapping.
"""
from __future__ import annotations

import re

from ..llm import chat_json
from ..store import store
from .voice_langs import all_unit_words, pack

# norm_code -> keywords (lower-case; native script + transliteration)
KEYWORDS: dict[str, list[str]] = {
    "A05.0": ["punch", "panch", "पंच", "ಪಂಚ್", "பஞ்ச்", "chip off", "chip-off", "punch broken", "पंच टूट", "पंच तुटला"],
    "A05.1": ["die break", "die crack", "dai", "डाई", "ಡೈ", "crack"],
    "A06.2": ["coil", "कॉइल", "ಕಾಯಿಲ್", "காயில்", "coil loading"],
    "A06.1": ["changeover", "change over", "tool change", "part change", "बदल", "ಬದಲಾವಣೆ", "badal"],
    "P01": ["slow", "speed", "धीमा", "ನಿಧಾನ", "dheema", "nidhana", "மெதுவாக"],
    "A03.0": ["no material", "material illa", "material nahi", "माल नहीं", "ಮೆಟೀರಿಯಲ್ ಇಲ್ಲ", "raw material", "मटेरियल नहीं"],
    "A01": ["breakdown", "hydraulic", "oil leak", "leak", "motor", "machine problem", "मशीन खराब", "ಮೆಷಿನ್", "machine kharab"],
    "A06.3": ["adjust", "adjustment", "trouble", "सेटिंग", "setting"],
    "Q03": ["setting scrap", "setup scrap", "first off reject", "first-off"],
    "Q01": ["process scrap", "scrap", "reject", "रिजेक्ट", "ಸ್ಕ್ರ್ಯಾಪ್"],
    "PL02": ["lunch", "खाना", "ಊಟ", "oota", "khana", "break"],
    "P07.1": ["bin", "बिन", "ಬಿನ್", "bin change"],
    "P03.1": ["measurement", "inspection", "cmm", "guardus", "report entry"],
    "A05.12": ["ejection", "eject"],
    "A04.2": ["no operator", "operator nahi", "operator illa", "meeting"],
}
NUM_WORDS = {
    "five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30, "forty": 40, "forty five": 45,
    "fifty": 50, "sixty": 60, "ninety": 90, "hundred": 100,
    "पांच": 5, "दस": 10, "पंद्रह": 15, "बीस": 20, "पच्चीस": 25, "तीस": 30, "चालीस": 40, "पैंतालीस": 45, "पचास": 50, "साठ": 60,
    "das": 10, "pandrah": 15, "bees": 20, "pachees": 25, "tees": 30, "chalees": 40, "pachas": 50, "saath": 60,
    "ಐದು": 5, "ಹತ್ತು": 10, "ಹದಿನೈದು": 15, "ಇಪ್ಪತ್ತು": 20, "ಇಪ್ಪತ್ತೈದು": 25, "ಮೂವತ್ತು": 30, "ನಲವತ್ತು": 40, "ಐವತ್ತು": 50, "ಅರವತ್ತು": 60,
    "hattu": 10, "hadinaidu": 15, "ippattu": 20, "moovattu": 30, "nalavattu": 40, "aivattu": 50, "aravattu": 60,
    "பத்து": 10, "இருபது": 20, "முப்பது": 30, "நாற்பது": 40, "ஐம்பது": 50, "அறுபது": 60,
    "दहा": 10, "पंधरा": 15, "वीस": 20, "पंचवीस": 25, "चाळीस": 40, "पन्नास": 50,
    "dahā": 10, "vīs": 20, "tīs": 30, "pandhra": 15, "vees": 20,
}


def _machine_aliases() -> list[tuple[str, str]]:
    out = []
    for m in store.t("machines").query("is_tracked == True").itertuples():
        s = str(m.short).lower()
        name = str(m.machine_name).lower()
        cands = {s, name}
        for tok in re.findall(r"(mfa[- ]?\d|gkp|schmid|mori|seyi|doosan[- ]?\d|makino[- ]?\d|kitamura|wolters|ac700[\w-]*|\d{3}\s*-?\s*t(?:on)?)", name + " " + s):
            cands.add(tok)
        ton = m.tonnage if m.tonnage == m.tonnage else None   # NaN-safe
        if ton and ton != 250:        # 250T is ambiguous (several presses)
            cands.update({f"{int(ton)}", f"{int(ton)} ton", f"{int(ton)}t", f"{int(ton)}-ton"})
        for c in cands:
            out.append((c.strip(), m.machine_no))
    out.sort(key=lambda x: -len(x[0]))
    return out


_BASE_UNITS = ["minutes", "minute", "mins", "min", "nimishagalu", "nimisha", "ನಿಮಿಷ", "मिनट", "मिनिट", "நிமிடம்",
               "pieces", "piece", "pcs", "nos", "पीस", "ಪೀಸ್"]
UNIT_RE = "(" + "|".join(re.escape(u) for u in sorted(set(_BASE_UNITS + all_unit_words()), key=len, reverse=True)) + ")"
MACHINE_RE = r"(mfa\s*-?\s*\d|250\s*t\s*-?\s*\d|\d{3}\s*-?\s*(?:ton|t)\b|doosan\s*-?\s*\d|makino\s*-?\s*\d|ac\s*\d{3}\w*(?:-\d)?|-\d\b)"


def _number(text: str, strip: str | None = None) -> float | None:
    t = text.lower()
    if strip:
        t = t.replace(strip, " ")
    t = re.sub(MACHINE_RE, " ", t, flags=re.I)
    m = re.search(r"(\d+(?:\.\d+)?)\s*" + UNIT_RE, t, re.I)       # number next to a unit wins
    if m:
        return float(m.group(1))
    nums = re.findall(r"(\d+(?:\.\d+)?)", t)
    if nums:
        return float(nums[-1])
    low = text.lower()
    for w in sorted(NUM_WORDS, key=len, reverse=True):
        if w in low:
            return float(NUM_WORDS[w])
    return None


def _code_desc(machine_no: str | None, norm: str) -> tuple[str, str]:
    lc = store.t("loss_codes")
    cc = store.machine_index.loc[machine_no, "cost_center"] if machine_no in store.machine_index.index else None
    hit = lc[(lc.norm_code == norm) & (lc.cost_center == cc)] if cc else lc[lc.norm_code == norm]
    if not len(hit):
        hit = lc[lc.norm_code == norm]
    if len(hit):
        return str(hit.iloc[0].description), str(hit.iloc[0].category)
    le = store.t("loss_events")
    h2 = le[le.norm_code == norm]
    if len(h2):
        return str(h2.iloc[0].loss_desc), str(h2.iloc[0].category)
    return norm, "Availability"


def parse(text: str, lang: str = "en-IN", machine_hint: str | None = None) -> dict:
    low = (text or "").lower()
    # machine
    machine = machine_hint
    matched_m = None
    if not machine:
        for alias, mno in _machine_aliases():
            if alias and len(alias) >= 3 and alias in low:
                machine, matched_m = mno, alias
                break
    # code via keywords: the base table (English + Indian languages) plus the selected language's pack
    table = {c: list(v) for c, v in KEYWORDS.items()}
    lp = pack(lang)
    if lp:
        for c, v in lp["kw"].items():
            table.setdefault(c, []).extend(v)
    scores = {}
    for code, kws in table.items():
        for k in kws:
            if k.lower() in low:
                scores[code] = scores.get(code, 0) + len(k)
    ranked = sorted(scores.items(), key=lambda x: -x[1])
    code = ranked[0][0] if ranked else None
    value = _number(text, matched_m)
    mode = "engine"
    translation = None
    # GPT-4.1 refinement constrained to real codes of the cost center
    cc = store.machine_index.loc[machine, "cost_center"] if machine in store.machine_index.index else None
    lc = store.t("loss_codes")
    opts = lc[lc.cost_center == cc] if cc else lc
    choices = "\n".join(f"{r.norm_code} | {r.description} | {r.category}" for r in opts.drop_duplicates("norm_code").head(120).itertuples())
    js = chat_json([
        {"role": "system", "content": "You map a factory operator's spoken loss report (any language: English, Indian languages, German, French, Italian, Spanish, Portuguese, Romanian, Czech, Polish, Estonian, Russian, Chinese, Japanese, Korean, Thai) to "
                                      "exactly one loss code from the list. Reply JSON: {\"norm_code\":str,\"value\":number|null,"
                                      "\"unit\":\"min\"|\"pcs\",\"english\":str,\"confidence\":0-1}. Quality codes (Q..) use pcs."},
        {"role": "user", "content": f"Transcript ({lang}): {text}\nAllowed codes:\n{choices}"},
    ], max_tokens=200)
    if js and js.get("norm_code") in set(opts.norm_code):
        code = js["norm_code"]
        value = js.get("value") or value
        translation = js.get("english")
        mode = "gpt-4.1"
    if not code:
        return {"ok": False, "message": "I couldn't recognise the loss. Try: 'MFA-1 punch broken 20 minutes'.",
                "machine_no": machine, "short": store.mname(machine) if machine else None}
    desc, cat = _code_desc(machine, code)
    unit = "pcs" if cat == "Quality" else "min"
    conf = 0.55 + (0.2 if machine else 0) + (0.15 if value else 0) + (0.1 if len(ranked) == 1 or mode != "engine" else 0)
    alts = [{"norm_code": c, "desc": _code_desc(machine, c)[0]} for c, _ in ranked[1:4]]
    return {"ok": True, "machine_no": machine, "short": store.mname(machine) if machine else None, "matched_machine": matched_m,
            "norm_code": code, "desc": desc, "category": cat, "value": value, "unit": unit,
            "confidence": round(min(conf, 0.98), 2), "alternatives": alts, "mode": mode, "translation": translation}


# ---------------------------------------------------------------------------- talk-back & nudges
TALKBACK = {
    "en": "{m}: {d}, {v} {u}. Shall I log it?",
    "hi": "{m}: {d}, {v} {u}. क्या मैं इसे दर्ज करूँ?",
    "kn": "{m}: {d}, {v} {u}. ಇದನ್ನು ದಾಖಲಿಸಲೇ?",
    "ta": "{m}: {d}, {v} {u}. இதைப் பதிவு செய்யவா?",
    "mr": "{m}: {d}, {v} {u}. हे नोंदवू का?",
}
UNITS = {"en": ("minutes", "pieces"), "hi": ("मिनट", "पीस"), "kn": ("ನಿಮಿಷ", "ಪೀಸ್"), "ta": ("நிமிடம்", "பீஸ்"), "mr": ("मिनिटे", "नग")}


def talkback(res: dict, lang: str) -> dict:
    """Confirmation sentence in the operator's own language (spoken by the browser's text-to-speech)."""
    v = res.get("value")
    vs = f"{v:g}" if isinstance(v, (int, float)) else "?"
    lp = pack(lang)
    if lp:
        name = lp["names"].get(res.get("norm_code") or "")
        if not name:
            js = chat_json([{"role": "system", "content": "Translate this factory loss-code description into the target language, "
                                                          "max 6 words, plain shop-floor words. Reply JSON {\"text\": str}."},
                            {"role": "user", "content": f"Target: {lang}. Text: {res.get('desc') or ''}"}], max_tokens=60)
            name = js["text"].strip() if isinstance(js, dict) and isinstance(js.get("text"), str) and js["text"].strip() else res.get("desc") or ""
        u = lp["unit_say"][1 if res.get("unit") == "pcs" else 0]
        sep = "" if (lang or "")[:2] in ("zh", "ja", "ko") else " "
        return {"text": f"{res.get('short') or ''}: {name}, {vs}{sep}{u}. {lp['ask']}", "lang": lang}
    k = (lang or "en").split("-")[0]
    k = k if k in TALKBACK else "en"
    desc = res.get("desc") or ""
    if k != "en":
        js = chat_json([{"role": "system", "content": "Translate this factory loss-code description into the target language, "
                                                      "max 6 words, plain shop-floor words. Reply JSON {\"text\": str}."},
                        {"role": "user", "content": f"Target: {lang}. Text: {desc}"}], max_tokens=60)
        if isinstance(js, dict) and isinstance(js.get("text"), str) and js["text"].strip():
            desc = js["text"].strip()
    u = UNITS[k][1 if res.get("unit") == "pcs" else 0]
    return {"text": TALKBACK[k].format(m=res.get("short") or "", d=desc, v=vs, u=u), "lang": lang}


def nudges() -> list[dict]:
    """Data-quality prompts for operators: uncoded entries and shifts where a press ran but nothing was logged."""
    le = store.t("loss_events")
    p = store.t("production_log")
    out = []
    unc = le[le.norm_code.isna()]
    for (m, d, s), g in unc.groupby(["machine_no", "prod_date", "shift_code"]):
        out.append({"kind": "uncoded", "machine_no": m, "short": store.mname(m), "date": d.isoformat(), "shift": s,
                    "minutes": round(float(g.loss_value.sum())),
                    "text": f"{store.mname(m)} · {d:%d %b} {s}: {g.loss_value.sum():.0f} min logged without a loss code. What happened?"})
    logged = le[le.category != "Planned"].groupby(["machine_no", "prod_date", "shift_code"]).size()
    tracked = set(store.t("machines").query("oee_mode == 'full'").machine_no)
    for r in p[p.machine_no.isin(tracked)].itertuples():
        if (r.machine_no, r.prod_date, r.shift_code) not in logged.index and r.run_min > 60:
            out.append({"kind": "silent", "machine_no": r.machine_no, "short": store.mname(r.machine_no), "date": r.prod_date.isoformat(),
                        "shift": r.shift_code, "minutes": None,
                        "text": f"{store.mname(r.machine_no)} · {r.prod_date:%d %b} {r.shift_code}: the machine ran, but not a single loss "
                                f"was logged. Was it really a perfect shift?"})
    out.sort(key=lambda x: (x["date"], x["shift"]), reverse=True)
    return out[:12]