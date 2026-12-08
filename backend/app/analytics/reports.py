"""Documents as agent actions: Ask KERNEL AI can produce a PDF or an Excel file on request.

Every document is built from the same analytics the pages show (no separate numbers), written to a temporary folder and
served once through /api/reports/file/{id}. Generating one is logged as a 'report' agent action, so it appears in the
audit trail and the Impact Ledger like any other action.

  plant     PDF   plant report: OEE, value to win back, top fixes, breakdowns, tool decisions, coil orders
  losses    XLSX  fix list, every code, machine × cause, planned stops
  breakdowns XLSX log, repeat faults, who is likely to fail next, fix durability
  coil      XLSX  order list (with expedite vs wait), suppliers, stock beyond need
  tools     XLSX  24-hour tool decision board
  demand    XLSX  customer pipeline: forecast, schedule, expected call-off
  quality   XLSX  setup groups, drivers, setups
  handover  PDF   the AI shift handover for the latest logged shift
  answer    PDF / XLSX  any Ask KERNEL AI answer (its table, or its text)"""
from __future__ import annotations

import datetime as dt
import io
import os
import re
import tempfile
import threading
import uuid

from ..store import store

DIR = os.path.join(tempfile.gettempdir(), "kernel_docs")
_lock = threading.Lock()
_files: dict[str, dict] = {}

KINDS = {
    "plant": {"title": "Plant report", "fmt": "pdf", "page": "command"},
    "losses": {"title": "Loss analysis", "fmt": "xlsx", "page": "losses"},
    "breakdowns": {"title": "Breakdowns", "fmt": "xlsx", "page": "breakdowns"},
    "coil": {"title": "Coil order plan", "fmt": "xlsx", "page": "inventory"},
    "tools": {"title": "Tool decisions, next 24 h", "fmt": "xlsx", "page": "tools"},
    "demand": {"title": "Demand plan", "fmt": "xlsx", "page": "forecast"},
    "quality": {"title": "Setup scrap analysis", "fmt": "xlsx", "page": "scrap"},
    "handover": {"title": "Shift handover", "fmt": "pdf", "page": "oee"},
}
KIND_RX = [
    ("handover", r"hand ?over|shift (report|note|summary)"),
    ("losses", r"\bloss|why[- ]engine|fix list|downtime code"),
    ("breakdowns", r"break ?down|maintenance|repair|fault|mttr|mtbf"),
    ("coil", r"\bcoil|steel|material|inventory|stock|purchase|supplier|\bpr\b"),
    ("tools", r"\btool|punch|regrind|die\b"),
    ("demand", r"demand|forecast|customer|schedule|call.?off"),
    ("quality", r"scrap|quality|setup|recipe|setter"),
    ("plant", r"plant|monthly|management|summary|overview|report"),
]


def kind_of(q: str) -> str:
    low = q.lower()
    return next((k for k, rx in KIND_RX if re.search(rx, low)), "plant")


def fmt_of(q: str, kind: str) -> str:
    low = q.lower()
    if re.search(r"\bpdf\b", low):
        return "pdf"
    if re.search(r"excel|xlsx|spreadsheet|\bsheet\b|workbook|csv", low):
        return "xlsx"
    return KINDS.get(kind, {}).get("fmt", "pdf")


def _money(v) -> str:
    try:
        v = float(v)
    except Exception:  # noqa: BLE001
        return "—"
    a = abs(v)
    return f"₹{v/1e7:.2f} Cr" if a >= 1e7 else f"₹{v/1e5:.1f} L" if a >= 1e5 else f"₹{v/1e3:.1f} K" if a >= 1e3 else f"₹{v:,.0f}"


# ============================================================================ the content of each document
def _sections(kind: str) -> tuple[str, list[dict]]:
    """A document = a title + sections. A section is {"h": heading, "p": [paragraphs], "rows": [dict], "cols": [(key, label)]}."""
    if kind == "losses":
        from .lossstory import story
        s = story()
        return "Loss analysis", [
            {"h": "Summary", "p": [s["headline"], f"Logged in the loss sheet: {_money(s['bridge']['logged_inr'])} a month "
                                                  f"({(s['bridge']['share'] or 0)*100:.0f}% of Shop Floor's value to win back)."]},
            {"h": "Fix list", "rows": [{**r, "twin": (r["twin"] or {}).get("peer_short"), "where": ", ".join(t["short"] for t in r["top"])} for r in s["fixes"]],
             "cols": [("desc", "Cause"), ("kind", "Kind"), ("recoverable_inr", "Recoverable ₹/month"), ("value_inr", "₹/month"),
                      ("hours", "Hours/month"), ("where", "Where it sits"), ("twin", "Learn from"), ("what", "Suggested approach")]},
            {"h": "Every code", "rows": s["codes"], "cols": [("code", "Code"), ("desc", "Cause"), ("category", "Type"), ("hours", "Hours/month"),
                                                             ("value_inr", "₹/month"), ("recoverable_inr", "Recoverable ₹/month"), ("machines", "Machines")]},
            {"h": "Machine × cause (₹ a month)", "rows": [{"short": r["short"], **{c["desc"]: v for c, v in zip(s["matrix"]["cols"], r["cells"])}, "total": r["total"]}
                                                          for r in s["matrix"]["rows"]],
             "cols": [("short", "Machine")] + [(c["desc"], c["desc"]) for c in s["matrix"]["cols"]] + [("total", "All causes")]},
            {"h": "Planned stops", "rows": s["planned"]["rows"], "cols": [("desc", "Planned stop"), ("hours", "Hours/month"), ("value_inr", "₹/month"), ("spellings", "Spellings merged")]},
        ]
    if kind == "breakdowns":
        from .maint import story
        s = story()
        b = store.t("breakdowns").sort_values("start_ts", ascending=False)
        log = [{"issue": r.issue_id, "machine": store.mname(r.machine_no) if r.machine_no in store.machine_index.index else str(r.machine_name),
                "start": r.start_ts, "hours": round(min(float(r.duration_min or 0), 10080) / 60, 1), "family": r.fault_family,
                "problem": r.problem, "cause": r.potential_cause, "fix": r.corrective_action, "status": r.status} for r in b.itertuples()]
        return "Breakdowns", [
            {"h": "Summary", "p": [s["headline"]]},
            {"h": "Repeat faults", "rows": [{**r, "held": (r["best_fix"] or {}).get("fix")} for r in s["repeats"]],
             "cols": [("short", "Machine"), ("family", "Fault family"), ("count", "Times"), ("hours", "Hours"), ("value_inr", "₹/month"), ("held", "Fix that held longest")]},
            {"h": "Who is likely to fail next (7 days)", "rows": s["next"],
             "cols": [("short", "Machine"), ("family", "Fault family"), ("p7", "Chance in 7 days"), ("days_since", "Days since last"), ("risk_inr", "₹ at risk"), ("mttr_h", "Usual repair (h)")]},
            {"h": "How long fixes hold", "rows": s["durability"], "cols": [("type", "Kind of fix"), ("fixes", "Fixes"), ("back_30d", "Back within 30 days"), ("median_days", "Median days to the next")]},
            {"h": "Breakdown log", "rows": log, "cols": [("issue", "Issue"), ("machine", "Machine"), ("start", "Start"), ("hours", "Hours"), ("family", "Family"),
                                                         ("problem", "Problem"), ("cause", "Cause"), ("fix", "Fix"), ("status", "Status")]},
        ]
    if kind == "coil":
        from .foresight import coil_story
        s = coil_story()
        return "Coil order plan", [
            {"h": "Summary", "p": [s["headline"]]},
            {"h": "Coils to order", "rows": [{**r, "presses": ", ".join(r["presses"]), "customers": ", ".join(r["customers"])} for r in s["actions"]],
             "cols": [("description", "Coil"), ("material_code", "Material"), ("status", "Status"), ("arrival_risk", "Risk before arrival"), ("order_by", "Order by"),
                      ("stockout", "Likely out"), ("qty_kg", "Order kg"), ("value_inr", "Order ₹"), ("short_days", "Days short"), ("bridge_kg", "Bridge kg"),
                      ("wait_inr", "Cost of waiting ₹"), ("supplier", "Supplier"), ("presses", "Presses"), ("customers", "Customers")]},
            {"h": "Suppliers", "rows": s["suppliers"], "cols": [("name", "Supplier"), ("country", "Country"), ("promised_days", "Promised days"),
                                                                 ("actual_p90", "8 in 10 within (days)"), ("otif_pct", "OTIF %")]},
            {"h": "Stock beyond need", "rows": s["excess"], "cols": [("description", "Material"), ("excess_inr", "₹ beyond need"), ("on_hand_kg", "On hand kg")]},
        ]
    if kind == "tools":
        from .foresight import tools_board
        s = tools_board()
        lab = {"regrind": "Regrind now", "cause": "Fix the cause", "leave": "Leave it"}
        return "Tool decisions, next 24 hours", [
            {"h": "Summary", "p": [s["headline"]]},
            {"h": "Decisions", "rows": [{**r, "decision": lab[r["decision"]]} for r in s["rows"]],
             "cols": [("short", "Press"), ("decision", "Decision"), ("p24", "Break in 24 h"), ("pattern", "Failure pattern"), ("beta", "β"),
                      ("since", "Strokes since last break"), ("mean_life", "Usual life (strokes)"), ("risk_inr", "₹ at stake"), ("why", "Why")]},
        ]
    if kind == "demand":
        from .foresight import demand_story
        s = demand_story()
        rows = []
        for c in s["customers"]:
            for x in c["corrected"]:
                f = next((y for y in c["fan"] if y["month"] == x["month"]), {})
                rows.append({"customer": c["name"], "month": x["month"], "forecast": f.get("p50"), "low": f.get("p10"), "high": f.get("p90"),
                             "says": x["customer_says"], "expect": x["kernel_expects"], "truth": c["truth"]})
        return "Demand plan (pieces)", [
            {"h": "Summary", "p": [s["headline"]]},
            {"h": "By customer and month", "rows": rows, "cols": [("customer", "Customer"), ("month", "Month"), ("forecast", "Forecast pcs"), ("low", "Low"),
                                                                    ("high", "High"), ("says", "Schedule says"), ("expect", "Expect"), ("truth", "Schedule accuracy %")]},
        ]
    if kind == "quality":
        from .qstory import _setups, story
        s = story("quality")
        st = _setups()
        setups = [{"machine": store.mname(r.machine_no), "part": r.part_no, "date": r.prod_date, "shift": r.shift_code, "scrap": r.setting_scrap_pcs,
                   **{k: getattr(r, k) for k in ("stroke_rate_spm", "guide_gap_mm", "v_ring_force_kN", "feed_pitch_mm", "counter_pressure_kN",
                                                  "strip_lubrication", "first_off_check")}} for r in st.itertuples()]
        return "Setup scrap analysis", [
            {"h": "Summary", "p": [s["headline"]]},
            {"h": "Press + part groups", "rows": s["groups"], "cols": [("short", "Press"), ("part_no", "Part"), ("setups", "Setups"), ("best3", "Best three avg"),
                                                                      ("median", "Normal"), ("worst", "Worst"), ("pcs_month", "Pcs/month to win back"), ("value_inr", "₹/month")]},
            {"h": "What drives setting scrap", "rows": s["drivers"], "cols": [("label", "Setting"), ("times", "× scrap when > 5% off"), ("off_share", "Share of setups off"), ("corr", "Correlation")]},
            {"h": "Every setup", "rows": setups, "cols": [(k, k.replace("_", " ")) for k in setups[0].keys()] if setups else []},
        ]
    if kind == "handover":
        from .council import handover
        h = handover(None, _latest_shift())
        return f"Shift handover · {h['date']} · {h['shift']} → {h['next_shift']}", [
            {"h": "Handover", "p": [h["note"]]},
            {"h": "Shift in numbers", "p": [f"OEE {h['kpis']['oee']*100:.1f}% · good pieces {h['kpis'].get('good', 0):,} · scrap {h['kpis'].get('scrap', 0):,}"]},
            {"h": "Machines", "rows": h["machines"], "cols": [("short", "Machine"), ("part_no", "Part"), ("oee", "OEE"), ("good", "Good"), ("top_loss", "Top loss")]},
            {"h": "Open issues", "p": h["issues"] or ["None"]},
            {"h": f"Watch in {h['next_shift']}", "p": h["risks"] or ["Nothing critical"]},
        ]
    # plant report
    from .foresight import coil_story, tools_board
    from .lossstory import story as ls
    from .maint import story as ms
    from .shopfloor import story as sf
    f = sf()
    h = f["hidden"]
    l_ = ls()
    m_ = ms()
    t_ = tools_board()
    c_ = coil_story()
    return "Plant report", [
        {"h": "Where we stand", "p": [f"Plant OEE {h['oee']*100:.1f}% against a {h['target']*100:.0f}% target, over {f['days']} production days.",
                                      f"Value to win back: {_money(h['to_target_inr'])} a month to reach target, {_money(h['to_own_best_inr'])} a month "
                                      f"if every press ran at its own best, {_money(h['to_full_inr'])} a month at full potential."]},
        {"h": "What to fix first", "p": [l_["headline"]], "rows": l_["fixes"][:6],
         "cols": [("desc", "Cause"), ("recoverable_inr", "Recoverable ₹/month"), ("value_inr", "₹/month"), ("what", "Approach")]},
        {"h": "Breakdowns", "p": [m_["headline"]]},
        {"h": "Tools, next 24 hours", "p": [t_["headline"]]},
        {"h": "Coil", "p": [c_["headline"]], "rows": c_["actions"][:5], "cols": [("description", "Coil"), ("order_by", "Order by"), ("qty_kg", "Order kg"), ("value_inr", "₹")]},
    ]


def _latest_shift() -> str:
    p = store.t("production_log")
    last = p[p.prod_date == p.prod_date.max()]
    order = {"S1": 0, "S2": 1, "S3": 2}
    return max(last.shift_code.unique(), key=lambda s: order.get(s, 0)) if len(last) else "S1"


# ============================================================================ writers
def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v != v:
        return ""
    if hasattr(v, "isoformat"):
        return v.isoformat()[:16].replace("T", " ")
    if isinstance(v, (list, dict, tuple)):
        return str(v)
    return v


def _xlsx(title: str, sections: list[dict]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = title
    ws["A1"].font = Font(size=16, bold=True, color="1A3258")
    ws["A2"] = (f"KERNEL AI · KERN LIEBERS India · data {store.window[0]:%d %b} – {store.window[1]:%d %b %Y} · "
                f"generated {dt.datetime.now():%d %b %Y %H:%M}")
    ws["A2"].font = Font(size=9, color="6B819A")
    r = 4
    head = PatternFill("solid", fgColor="1A3258")
    for sec in sections:
        for ptxt in sec.get("p", []):
            ws.cell(r, 1, sec["h"] if ptxt == sec.get("p", [None])[0] else "").font = Font(bold=True)
            ws.cell(r, 2, ptxt).alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 110
    used = {"Summary"}
    for sec in sections:
        if not sec.get("rows") or not sec.get("cols"):
            continue
        name = re.sub(r"[\[\]\*\?/\\:]", "", sec["h"])[:31] or "Sheet"
        while name in used:
            name = name[:28] + str(len(used))
        used.add(name)
        sh = wb.create_sheet(name)
        for j, (_, lab) in enumerate(sec["cols"], 1):
            c = sh.cell(1, j, lab)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = head
            c.alignment = Alignment(wrap_text=True, vertical="center")
        for i, row in enumerate(sec["rows"], 2):
            for j, (k, lab) in enumerate(sec["cols"], 1):
                v = _cell(row.get(k))
                c = sh.cell(i, j, v)
                if isinstance(v, float) and ("%" in lab or "chance" in lab.lower() or "risk" in lab.lower() and v <= 1) and v <= 1.5:
                    c.number_format = "0%"
                elif isinstance(v, (int, float)) and "₹" in lab:
                    c.number_format = '"₹"#,##0'
                elif isinstance(v, (int, float)):
                    c.number_format = "#,##0.##" if isinstance(v, float) else "#,##0"
        for j, (k, lab) in enumerate(sec["cols"], 1):
            width = max([len(str(lab))] + [len(str(_cell(x.get(k)))) for x in sec["rows"][:200]])
            sh.column_dimensions[get_column_letter(j)].width = min(60, max(10, width + 2))
        sh.freeze_panes = "A2"
        sh.auto_filter.ref = sh.dimensions
        sh.row_dimensions[1].height = 30
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _font() -> tuple[str, str, bool]:
    """A font with the ₹ sign; falls back to Helvetica (and 'Rs') where DejaVu isn't installed."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for base in ("/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts", "/Library/Fonts"):
        reg, bold = os.path.join(base, "DejaVuSans.ttf"), os.path.join(base, "DejaVuSans-Bold.ttf")
        if os.path.exists(reg) and os.path.exists(bold):
            try:
                pdfmetrics.registerFont(TTFont("KSans", reg))
                pdfmetrics.registerFont(TTFont("KSans-Bold", bold))
                return "KSans", "KSans-Bold", True
            except Exception:  # noqa: BLE001
                pass
    return "Helvetica", "Helvetica-Bold", False


def _pdf(title: str, sections: list[dict]) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    reg, bold, rupee = _font()

    def t(x) -> str:
        s = str(_cell(x))
        return escape(s if rupee else s.replace("₹", "Rs "))

    wide = any(len(sec.get("cols") or []) > 6 for sec in sections)
    size = landscape(A4) if wide else A4
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=title, author="KERNEL AI")
    ink = colors.HexColor("#1A3258")
    H1 = ParagraphStyle("h1", fontName=bold, fontSize=18, leading=22, textColor=ink, spaceAfter=2)
    SUB = ParagraphStyle("sub", fontName=reg, fontSize=8.5, leading=11, textColor=colors.HexColor("#6B819A"), spaceAfter=10)
    H2 = ParagraphStyle("h2", fontName=bold, fontSize=12, leading=15, textColor=ink, spaceBefore=10, spaceAfter=4)
    P = ParagraphStyle("p", fontName=reg, fontSize=10, leading=14, spaceAfter=4)
    C = ParagraphStyle("c", fontName=reg, fontSize=7.8, leading=9.5)
    CH = ParagraphStyle("ch", fontName=bold, fontSize=7.8, leading=9.5, textColor=colors.white)
    story = [Paragraph(t(title), H1),
             Paragraph(t(f"KERNEL AI · KERN LIEBERS India · data {store.window[0]:%d %b} – {store.window[1]:%d %b %Y} · "
                         f"generated {dt.datetime.now():%d %b %Y %H:%M}"), SUB)]
    width = size[0] - 32 * mm
    for sec in sections:
        story.append(Paragraph(t(sec["h"]), H2))
        for ptxt in sec.get("p", []):
            story.append(Paragraph(t(ptxt).replace("\n", "<br/>"), P))
        rows, cols = sec.get("rows") or [], sec.get("cols") or []
        if rows and cols:
            def fmt(k, lab, v):
                if isinstance(v, (int, float)) and "₹" in lab:
                    return _money(v)
                if isinstance(v, float) and v <= 1.5 and ("%" in lab or "chance" in lab.lower() or "risk" in lab.lower()):
                    return f"{v*100:.0f}%"
                if isinstance(v, float):
                    return f"{v:,.0f}" if v.is_integer() else f"{v:,.1f}"
                if isinstance(v, int):
                    return f"{v:,}"
                return v
            data = [[Paragraph(t(lab), CH) for _, lab in cols]]
            for row in rows[:60]:
                data.append([Paragraph(t(fmt(k, lab, row.get(k))), C) for k, lab in cols])
            tbl = Table(data, repeatRows=1, colWidths=[width / len(cols)] * len(cols))
            tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), ink), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                     ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7FB")]),
                                     ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#D6DEE8")),
                                     ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            story.append(tbl)
            if len(rows) > 60:
                story.append(Paragraph(t(f"… and {len(rows) - 60} more rows (ask for the Excel version for all of them)."), SUB))
        story.append(Spacer(1, 4))

    def foot(canvas, d_):
        canvas.saveState()
        canvas.setFont(reg, 7.5)
        canvas.setFillColor(colors.HexColor("#6B819A"))
        canvas.drawString(16 * mm, 9 * mm, "KERNEL AI · Plant Intelligence Core · numbers from KERNEL AI analytics; wording may be AI-assisted")
        canvas.drawRightString(size[0] - 16 * mm, 9 * mm, f"Page {d_.page}")
        canvas.restoreState()
    doc.build(story, onFirstPage=foot, onLaterPages=foot)
    return buf.getvalue()


# ============================================================================ build, store, serve
def _save(data: bytes, title: str, fmt: str, kind: str) -> dict:
    os.makedirs(DIR, exist_ok=True)
    fid = uuid.uuid4().hex[:16]
    stamp = f"{store.window[1]:%Y-%m-%d}"
    clean = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 _.-]", " ", title.split("·")[0])).strip()
    fname = f"KERNEL AI {clean} {stamp}.{fmt}"
    path = os.path.join(DIR, f"{fid}.{fmt}")
    with open(path, "wb") as fh:
        fh.write(data)
    meta = {"id": fid, "kind": kind, "title": title, "format": fmt, "filename": fname, "size": len(data), "path": path,
            "created": dt.datetime.now().isoformat(timespec="seconds"), "url": f"/api/reports/file/{fid}"}
    with _lock:
        _files[fid] = meta
        if len(_files) > 200:
            for k in list(_files)[:50]:
                try:
                    os.remove(_files[k]["path"])
                except OSError:
                    pass
                _files.pop(k, None)
    return {k: v for k, v in meta.items() if k != "path"}


def build(kind: str, fmt: str) -> dict:
    title, secs = _sections(kind)
    data = _pdf(title, secs) if fmt == "pdf" else _xlsx(title, secs)
    out = _save(data, title, fmt, kind)
    out["sections"] = [s["h"] for s in secs]
    out["rows"] = sum(len(s.get("rows") or []) for s in secs)
    return out


def build_answer(answer: dict, question: str, fmt: str) -> dict:
    """Export one Ask KERNEL AI answer: its text, KPIs and table."""
    secs: list[dict] = []
    paras = []
    for b in answer.get("blocks") or []:
        if b.get("type") in ("summary", "next") and b.get("text"):
            paras.append(b["text"])
        elif b.get("type") == "points":
            paras += list(b.get("items") or [])
        elif b.get("type") == "kpis":
            paras.append(" · ".join(f"{k.get('label')}: {k.get('value')}" for k in b.get("items") or []))
    if not paras:
        paras = list(answer.get("points") or []) or [answer.get("answer") or ""]
    secs.append({"h": question[:120] or "Answer", "p": paras})
    tbl = answer.get("table") or {}
    rows = tbl.get("rows") or []
    if rows:
        cols = [(k, k.replace("_", " ")) for k in rows[0].keys()]
        secs.append({"h": "Data", "rows": rows, "cols": cols})
    title = "Ask KERNEL AI answer"
    data = _pdf(title, secs) if fmt == "pdf" else _xlsx(title, secs)
    return _save(data, title, fmt, "answer")


def file_of(fid: str) -> dict | None:
    with _lock:
        return _files.get(fid)
