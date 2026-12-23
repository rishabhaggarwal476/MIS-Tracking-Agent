"""Monthly review, quarterly update, meeting brief (Word and PDF) and the auditable calculation workbook."""
import ast, datetime as dt, re, shutil, subprocess, tempfile
from pathlib import Path
import openpyxl
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as L
from core import INPUTS, ROOT, SETTINGS, SECTORS, fmt, fq, fy, label, metric_name, now, parse, quarter_months, shift
from detect_anomalies import Ctx, pending_questions, positives, standard_questions
from evaluate_alerts import RANK, f, yes

STATUS = {"Red": "Intervention required", "Amber": "Monitor", "Green": "On track", "Grey": "Insufficient information"}


def listing(xs):
    xs = list(xs); return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


# an alert on a derived measure also marks the headline KPI it describes
PARENT = {"burn_vs_avg": "burn_ex_financing", "gross_margin_3m_bps": "gross_margin", "revenue_growth": "revenue", "runway_latest": "runway"}


def change(e, comp, mid, p, n=1):
    a, b = e.val(mid, p), e.val(mid, shift(p, -n * e.step)); u = (e.defs.get(mid) or INPUTS.get(mid) or {}).get("unit")
    if a is None or b is None: return None, "n/a"
    d = a - b; s = SETTINGS["symbols"].get(comp["currency"], "")
    if u in ("pct", "pp"): return d, f"{d:+.1f} pp"
    if u in ("bps", "days", "months", "x") or b <= 0 or a < 0: t = fmt(d, u, s, comp["scale"]); return d, ("+" if d > 0 else "") + t
    return d, f"{d / b * 100:+.1f}%"


def recommend(store, comp, e, p, found):
    """Five to ten KPIs with the reason each one matters now."""
    sec = SECTORS["sectors"].get(comp.get("sector") or "general", SECTORS["sectors"]["general"]); hot = {c["metric"]: c["headline"] for c in reversed(found)}
    pool = list(dict.fromkeys([c["metric"] for c in found] + SECTORS["core_priority"] + sec["priority"])); out = []
    for m in pool:
        if e.val(m, p) is None: continue
        why = f"Current concern: {hot[m]}." if m in hot else f"Core measure for {sec['name'].lower()} companies." if m in sec["priority"] else "Core liquidity and growth measure for every company."
        out.append(dict(metric_id=m, why=why))
    return out[:10]


def review(store, comp, e, p, found, ch, changed, rw, tracked, quality, retro):
    c = Ctx(store, comp, e, p, rw, tracked); F, V = c.F, c.V; cid = comp["company_id"]
    crit = [x for x in found if x["severity"] == "Critical"]; r = V("runway")
    st = "Grey" if quality == "Insufficient data" else "Red" if crit and (r is not None and r < 6 or len(crit) >= 2) else "Amber" if found else "Green"
    pr = sorted([x for x in store.rows("priorities", company_id=cid) if yes(x["active"])], key=lambda x: ({"Critical": 0, "High": 1, "Standard": 2}.get(x["level"], 3), 99 if f(x["order"]) is None else f(x["order"])))
    ids = [x["metric_id"] for x in pr if e.val(x["metric_id"], p) is not None] or [x["metric_id"] for x in recommend(store, comp, e, p, found)][:7]
    for m in ("revenue", "cash", "burn_ex_financing"):
        if m not in ids and V(m) is not None and len(ids) < 9: ids.append(m)
    alerts = {}
    for a in store.t["alert_log"]:
        if a["company_id"] == cid and a["period"] == p:
            m = (store.one("rules", rule_id=a["rule_id"]) or {}).get("metric_id"); m = PARENT.get(m, m)
            if RANK.get(a["severity"], 0) > RANK.get(alerts.get(m), 0): alerts[m] = a["severity"]
    kp = []
    for m in ids[:9]:
        t = next((x for x in tracked if x["metric_id"] == m), None); px = next((x for x in pr if x["metric_id"] == m), None); tv = f(t["value"]) if t else f(px["target"]) if px else None
        sign = "" if tv is None else ("≤" if (t or px)["direction"] == "lower" or (e.defs.get(m) or INPUTS.get(m, {})).get("dir") == "down" else "≥")
        kp.append(dict(metric_id=m, name=metric_name(m, comp, e.defs), current=F(m), previous=F(m, 1), change=change(e, comp, m, p)[1], target=sign + c.fv(tv, m) if tv is not None else "Not set", status=alerts.get(m) or ("On target" if t and t["status"] in ("On target", "Achieved") else "Off target" if t and t["status"] in ("Below target", "Above limit", "Missed") else "No breach")))
    A = []
    if V("revenue") is not None:
        g, gg = V("revenue_growth"), change(e, comp, "gross_margin", p)[0]
        if g is not None: A.append(f"Revenue {'grew' if g > 0 else 'fell' if g < 0 else 'was flat at'}{f' {abs(g):.0f}%' if g else ''} {'to ' if g else ''}{F('revenue')} in {c.M()}" + (f", {'but' if g > 0 and gg < -1 else 'and'} gross margin {'rose' if gg > 0 else 'fell'} {abs(gg):.0f} points to {F('gross_margin')}" if gg is not None and abs(gg) >= 1 else "") + ".")
        else: A.append(f"Revenue was {F('revenue')}" + (f" at a gross margin of {F('gross_margin')}" if V("gross_margin") else "") + f" in {c.M()}, the first month on record.")
    if V("collections") is not None and V("revenue"): A.append(f"The company collected {F('collections')}, {F('collection_rate')} of revenue" + (f", and receivables closed at {F('receivables')}." if V("receivables") else "."))
    if crit and crit[0]["type"] != "liquidity" and len(crit) > 1 or any(x["type"] == "concentration" for x in found):
        x = next((x for x in found if x["type"] == "concentration"), None)
        if x: A.append(f"The largest customer now supplies {F('top_customer_pct')} of revenue, which concentrates both growth and collection risk.")
    if r is not None: A.append(f"Cash of {F('cash')} covers {r:.1f} months at the average burn. " + (rw["advice"] if rw else ""))
    elif V("burn_ex_financing") is not None and V("burn_ex_financing") <= 0: A.append(f"The company generated cash in the month and holds {F('cash')}.")
    if V("equity_inflow"): A.append(f"{F('equity_inflow')} of equity was received and is excluded from operating burn.")
    top = found[:3]; pos = positives(c)
    bits = []
    if V("revenue_growth") is not None: bits.append(f"Revenue {V('revenue_growth'):+.0f}%")
    x = next((x for x in found if x["type"] in ("growth_quality", "concentration")), None)
    if x: bits.append(f"largest customer {F('top_customer_pct')} of revenue")
    if V("collection_rate") is not None and V("collection_rate") < 85: bits.append(f"collections {V('collection_rate'):.0f}% of revenue")
    if V("gross_margin_3m_bps") is not None and V("gross_margin_3m_bps") <= -300: bits.append(f"margin down {abs(V('gross_margin_3m_bps')):.0f} bps in three months")
    if r is not None: bits.append(f"{r:.1f} months of runway")
    if V("burn_ex_financing") is not None and V("burn_ex_financing") <= 0: bits.append("cash generative")
    head = "; ".join(bits) + "." if bits else "Limited data."
    if st == "Red": rec = "Intervene this month. " + (("Agree a bridge or cost plan alongside the raise, and " if rw and rw["urgency"] == "Immediate" else "") + "make further support conditional on " + listing({"collections": "a dated collection plan", "concentration": "sight of the largest contract", "margin": "a margin recovery plan"}[x["type"]] for x in found if x["type"] in ("collections", "concentration", "margin")) + "." if any(x["type"] in ("collections", "concentration", "margin") for x in found) else found[0]["action"])
    elif st == "Amber": rec = "Continue to support the company. Priority follow-up: " + top[0]["action"][0].lower() + top[0]["action"][1:] + (" " + rw["advice"] if rw and rw["urgency"] in ("Immediate", "Within 3 months") and rw["advice"] not in top[0]["action"] else "")
    elif st == "Grey": rec = "Obtain the missing figures before drawing conclusions."
    else: rec = "No intervention is needed. Continue routine monitoring."
    pq = pending_questions(c); need = list(dict.fromkeys([n for x in found for n in x["needed"]][:10 - bool(pq)] + (["Customer ledger or receivables ageing statement"] if any("ledger" in q for q in pq) else [])))[:10]
    S = rw and {k: dict(name=x["name"], opening=c.fv(x["opening"], "cash"), collections=c.fv(x["collections"], "cash"), expenditure=c.fv(x["expenditure"], "cash"), burn=c.fv(x["burn"], "cash"), runway=f"{x['runway']:.1f} months" if x["runway"] is not None else "Beyond 24 months",
                             breach=label(x["buffer_breach"]) if x["buffer_breach"] else "None", cash_out=label(x["cash_out"]) if x["cash_out"] else "Not within 24 months", recommended=label(x["recommended"]) if x.get("recommended") else "Not needed", latest=label(x["latest"]) if x.get("latest") else "Not needed",
                             cap18=c.fv(x["capital_18"], "cash"), cap24=c.fv(x["capital_24"], "cash")) for k, x in rw["scenarios"].items()}
    liq = f"Cash {F('cash')}; burn {F('burn_ex_financing')} in the month." if V("cash") is not None else "Cash was not reported."
    if S:
        d = S[rw["downside"]]; liq += f" Base case: {S['base']['runway']}, cash-out {S['base']['cash_out']}. {d['name']}: {d['runway']}, cash-out {d['cash_out']}. {rw['advice']}"
    return dict(company=comp["name"], company_id=cid, period=p, title=f"{comp['name']} | Monthly Portfolio Review | {label(p, True)}", retro=retro, status=st, status_text=STATUS[st], quality=quality, headline=head,
                overview=comp.get("description") or f"{comp['name']} is a {SECTORS['sectors'].get(comp.get('sector') or 'general', {}).get('name', 'general').lower()} company. A business description has not been supplied.",
                assessment=A[:5], kpis=kp, developments=pos, concerns=[{k: x[k] for k in ("type", "issue_id", "severity", "headline", "evidence", "implication", "action", "impact", "status", "first", "metric", "owner")} for x in found], liquidity=liq, runway=S, urgency=rw["urgency"] if rw else "None", advice=rw["advice"] if rw else "",
                questions=standard_questions(c, [x["question"] for x in found][:8 - len(pq)] + pq, {x["type"] for x in found}), followup=[x["action"] for x in top], info=need, recommendation=rec, changed=changed,
                commitments=[{k: m[k] for k in ("commitment", "due", "actual", "status", "source")} for m in store.rows("commitments", company_id=cid) if str(m["made_on"])[:7] <= p], generated_at=now())


# ---------- Word and PDF ----------
NAVY = RGBColor(0x1F, 0x3A, 0x5F); COL = {"Critical": "B3261E", "Warning": "9A6700", "Off target": "9A6700", "On target": "1E7B4F", "Red": "B3261E", "Amber": "9A6700", "Green": "1E7B4F", "Grey": "5B6570"}


def template(path, footer):
    d = Document(); s = d.sections[0]; s.page_width, s.page_height = Cm(21), Cm(29.7); s.left_margin = s.right_margin = Cm(1.9); s.top_margin, s.bottom_margin = Cm(1.5), Cm(1.4); s.footer_distance = Cm(.7)
    n = d.styles["Normal"]; n.font.name, n.font.size = "Calibri", Pt(10.5); n.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri"); n.paragraph_format.space_after, n.paragraph_format.space_before, n.paragraph_format.line_spacing = Pt(2), Pt(0), 1.0
    for st, sz, b, a in (("Title", 15, 0, 2), ("Heading 1", 10.5, 6, 1)):
        x = d.styles[st]; x.font.name, x.font.size, x.font.bold, x.font.color.rgb = "Calibri", Pt(sz), True, NAVY; x.element.rPr.rFonts.set(qn("w:asciiTheme"), "") if False else None
        rf = x.element.rPr.rFonts
        for k in list(rf.attrib): del rf.attrib[k]
        rf.set(qn("w:ascii"), "Calibri"); rf.set(qn("w:hAnsi"), "Calibri"); x.paragraph_format.space_before, x.paragraph_format.space_after, x.paragraph_format.keep_with_next = Pt(b), Pt(a), True
        for bd in x.element.pPr.findall(qn("w:pBdr")): x.element.pPr.remove(bd)
    lb = d.styles["List Bullet"]; lb.font.name, lb.font.size = "Calibri", Pt(10.5); lb.paragraph_format.space_after = Pt(1.5)
    ln = d.styles["List Number"]; ln.font.name, ln.font.size = "Calibri", Pt(10.5); ln.paragraph_format.space_after = Pt(1.5)
    fp = s.footer.paragraphs[0]; fp.text = footer; fp.runs[0].font.size = Pt(8); fp.runs[0].font.color.rgb = RGBColor(0x5B, 0x65, 0x70)
    d.save(path)


def open_template(name):
    p = ROOT / "templates" / name
    if not p.exists(): template(p, "MIS-to-Insights. Confidential. Prepared from company-reported figures." if "monthly" in name else "Draft for approval. Not for external distribution until approved.")
    d = Document(p)
    for x in list(d.element.body):
        if x.tag != qn("w:sectPr"): d.element.body.remove(x)
    return d


def shade(cell, hexv):
    e = OxmlElement("w:shd"); e.set(qn("w:val"), "clear"); e.set(qn("w:color"), "auto"); e.set(qn("w:fill"), hexv); cell._tc.get_or_add_tcPr().append(e)


def table(d, head, rows, widths, num_from=1, status_col=None):
    t = d.add_table(rows=1 + len(rows), cols=len(head)); t.alignment, t.autofit = WD_TABLE_ALIGNMENT.CENTER, False
    b = OxmlElement("w:tblBorders")
    for k in ("top", "bottom", "insideH"): x = OxmlElement("w:" + k); [x.set(qn("w:" + a), v) for a, v in (("val", "single"), ("sz", "4"), ("color", "C9D0D8"), ("space", "0"))]; b.append(x)
    t._tbl.tblPr.append(b)
    for i, w in enumerate(widths): t.columns[i].width = Cm(w)
    for ri, row in enumerate([head] + rows):
        for i, v in enumerate(row):
            c = t.cell(ri, i); c.width = Cm(widths[i]); q = c.paragraphs[0]; q.paragraph_format.space_after = Pt(1); q.paragraph_format.space_before = Pt(1); r = q.add_run(str(v)); r.font.size = Pt(9.5)
            if i >= num_from and i != status_col: q.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            if ri == 0: r.bold = True; r.font.color.rgb = RGBColor(255, 255, 255); shade(c, "1F3A5F")
            elif i == status_col and v in COL: r.bold = True; r.font.color.rgb = RGBColor.from_string(COL[v])
    tr = t.rows[0]._tr.get_or_add_trPr(); h = OxmlElement("w:tblHeader"); h.set(qn("w:val"), "true"); tr.append(h)


def rich(d, lead, text, style=None):
    p = d.add_paragraph(style=style); r = p.add_run(lead); r.bold = True; p.add_run(text); return p


def first(s, n): return " ".join(re.split(r"(?<=[.?!])\s+(?=[A-Z₹0-9])", s.strip())[:n])


def monthly_docx(rv, path, level=0):
    d = open_template("monthly_review.docx"); d.core_properties.title = rv["title"]; d.core_properties.author = "MIS-to-Insights"
    d.add_paragraph(rv["title"], style="Title"); p = d.add_paragraph(); r = p.add_run(rv["status_text"]); r.bold = True; r.font.color.rgb = RGBColor.from_string(COL[rv["status"]])
    p.add_run(f"  |  Data quality: {rv['quality']}  |  {rv['retro'] or 'Prepared from the MIS for the month'}").font.size = Pt(9)
    H = lambda t: d.add_paragraph(t, style="Heading 1")
    H("Business overview"); d.add_paragraph(first(rv["overview"], 1 if level else 2))
    H("Executive assessment"); d.add_paragraph(" ".join(rv["assessment"][:5 - (level > 2)]))
    H("Key performance indicators"); table(d, ["KPI", "Current month", "Previous month", "Change", "Target", "Status"], [[k["name"], k["current"], k["previous"], k["change"], k["target"], k["status"]] for k in rv["kpis"][:9 - level]], [5.2, 2.6, 2.7, 2.2, 2.4, 2.1], status_col=5)
    if rv["developments"]:
        H("Key developments")
        for x in rv["developments"][:3 if level < 2 else 2]: d.add_paragraph(x, style="List Bullet")
    if rv["concerns"]:
        H("Key concerns")
        for x in rv["concerns"][:3]:
            body = first(x["evidence"], 3 - min(level, 2)) + " " + (first(x["implication"], 1) if level < 3 else ""); rich(d, x["headline"] + ". ", body, "List Bullet")
    H("Liquidity and fundraising"); d.add_paragraph(rv["liquidity"])
    if rv["questions"]:
        H("Management follow-up")
        for x in rv["questions"][:3]: d.add_paragraph(x if level < 2 else first(x, 2), style="List Number")
    H("Investment team recommendation"); d.add_paragraph(rv["recommendation"]); d.save(path); return path


def to_pdf(path):
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe: return None
    with tempfile.TemporaryDirectory() as t: subprocess.run([exe, f"-env:UserInstallation=file://{t}", "--headless", "--convert-to", "pdf", "--outdir", str(Path(path).parent), str(path)], capture_output=True, timeout=180)
    q = Path(path).with_suffix(".pdf"); return q if q.exists() else None


def one_page(builder, data, path):
    """Shorten the wording, never the type size, until the rendered document is one page."""
    from pypdf import PdfReader
    for level in range(5):
        builder(data, path, level); pdf = to_pdf(path)
        if not pdf: return dict(pdf=None, pages=None, level=level)
        n = len(PdfReader(pdf).pages)
        if n == 1: break
    return dict(pdf=pdf, pages=n, level=level)


def quarter_content(store, comp, e, qe, end, rw, found, start):
    ms = quarter_months(end, start); s = SETTINGS["symbols"].get(comp["currency"], ""); p = ms[-1]; q0 = shift(p, -3); V = qe.val; have = [m for m in ms if e.val("revenue", m) is not None]
    F = lambda m, q=p: fmt(V(m, q), (qe.defs.get(m) or INPUTS.get(m) or {}).get("unit", "count"), s, comp["scale"]); name = lambda m: metric_name(m, comp, qe.defs)
    rows = []
    for m in ("revenue", "gross_profit", "gross_margin", "ebitda", "collections", "burn_ex_financing", "cash", "receivables", "top_customer_pct", "sites", "volume", "revenue_per_volume"):
        if V(m, p) is not None: rows.append([name(m), F(m), F(m, q0), change(qe, comp, m, p)[1]])
    g = V("revenue_growth", p); v, S = comp.get("volume_noun") or "unit", rw and rw["scenarios"]["base"]; types = {x["type"] for x in found}
    com, op, risk = [], [], []
    if g is not None: com.append(f"Revenue for the quarter was {F('revenue')}, {abs(g):.0f}% {'above' if g >= 0 else 'below'} the previous quarter.")
    if V("sites", p): com.append(f"{name('sites')} ended the quarter at {F('sites')}" + (f", from {F('sites', q0)}." if V("sites", q0) else "."))
    if V("revenue_ex_top", p) is not None and V("revenue_ex_top", q0) is not None: com.append(f"Revenue from customers other than the largest was {F('revenue_ex_top')}, against {F('revenue_ex_top', q0)}.")
    if V("volume", p): op.append(f"{name('volume')}: {F('volume')}" + (f", {(V('volume', p) / V('volume', q0) - 1) * 100:+.0f}% on the previous quarter." if V("volume", q0) else "."))
    if V("cogs_per_volume", p) and V("cogs_per_volume", q0): op.append(f"Cost of goods sold per {v} was {F('cogs_per_volume')}, against {F('cogs_per_volume', q0)}; revenue per {v} was {F('revenue_per_volume')}, against {F('revenue_per_volume', q0)}.")
    R = {"liquidity": "The company will need new capital in the near term.", "collections": f"Collections were {F('collection_rate')} of quarterly revenue, so receivables increased.", "concentration": f"The largest customer represented {F('top_customer_pct')} of quarterly revenue.", "margin": f"Quarterly gross margin was {F('gross_margin')}, against {F('gross_margin', q0)}.", "operating_leverage": "Operating expenses grew faster than gross profit."}
    risk = [R[x["type"]] for x in found if x["type"] in R][:4]
    cap = f"Cash at quarter end was {F('cash')}. Cash used before financing was {F('burn_ex_financing')} in the quarter." + (f" On current trends, existing cash would last until {label(S['cash_out'])}." if S and S["cash_out"] else "") + (" The company is preparing for its next funding round." if comp.get("status_note") else "")
    P = {"liquidity": "Complete the next financing", "collections": "Convert receivables to cash", "margin": "Restore gross margin", "concentration": "Broaden the customer base", "operating_leverage": "Align spending with gross profit"}
    pri = [P[x["type"]] for x in found if x["type"] in P][:4]
    sup = [x for t, x in (("liquidity", "Investor introductions and a decision on interim funding."), ("collections", "Support in agreeing payment terms with the largest customer."), ("margin", "Review of cost to serve with management.")) if t in types][:3]
    mil = [f"{metric_name(t['metric_id'], comp, e.defs)} of {fmt(f(t['value']), (e.defs.get(t['metric_id']) or INPUTS.get(t['metric_id']) or {}).get('unit', 'count'), s, comp['scale'])} by {label(str(t['period'])[:7])} ({t['source'].replace('_', ' ')} target)" for t in store.rows("targets", company_id=comp["company_id"]) if t["period_type"] == "by_date" and str(t["period"])[:7] > p and t["metric_id"]][:2]
    mil += [x for t, x in (("liquidity", "Signed terms for new capital."), ("collections", "Receivables lower than at quarter end."), ("concentration", "At least one new contract outside the largest customer.")) if t in types]
    return dict(title=f"{comp['name']} | Quarterly Investor Update | FY{str(fy(p, start))[2:]} Q{fq(p, start)}", span=f"{label(ms[0], True)} to {label(p, True)}" + ("" if len(have) == 3 else f" (partial: {len(have)} of 3 months received)"), overview=comp.get("description") or comp["name"], rows=rows, commercial=com, operating=op, risks=risk, capital=cap, priorities=pri, support=sup, milestones=mil[:3], period=p, partial=len(have) < 3)


def quarterly_docx(q, path, level=0):
    d = open_template("quarterly_update.docx"); d.core_properties.title = q["title"]; d.core_properties.author = "MIS-to-Insights"; d.add_paragraph(q["title"], style="Title"); d.add_paragraph(q["span"]); H = lambda t: d.add_paragraph(t, style="Heading 1")
    B = lambda xs: [d.add_paragraph(x, style="List Bullet") for x in xs[:4 - (level > 1)]]
    H("Business overview"); d.add_paragraph(q["overview"]); H("Quarterly performance"); table(d, ["Measure", "This quarter", "Previous quarter", "Change"], q["rows"][:12 - level], [7.2, 3.5, 3.5, 2.8])
    for t, k in (("Commercial developments", "commercial"), ("Operating developments", "operating"), ("Material risks", "risks")):
        if q[k]: H(t); B(q[k])
    H("Capital position"); d.add_paragraph(q["capital"])
    for t, k in (("Priorities for the coming quarter (to be confirmed with management)", "priorities"), ("Support from the fund", "support"), ("Next-quarter milestones (proposed)", "milestones")):
        if q[k]: H(t); d.add_paragraph("; ".join(x.rstrip(".") for x in q[k]) + ".")
    d.save(path); return path


def brief_docx(rv, prev, path):
    """Meeting brief. May run beyond one page."""
    d = open_template("monthly_review.docx"); d.add_paragraph(f"{rv['company']} | Management Meeting Brief", style="Title"); d.add_paragraph(f"Based on the {label(rv['period'], True)} MIS. {rv['headline']}"); H = lambda t: d.add_paragraph(t, style="Heading 1")
    H("Developments since the previous review")
    for k, xs in rv["changed"]: rich(d, k + ": ", "; ".join(xs) + ".", "List Bullet")
    H("Previous commitments and outcomes")
    if rv["commitments"]: table(d, ["Commitment", "Due", "Actual", "Status"], [[c["commitment"], c["due"] or "", c["actual"] or "Not reported", c["status"]] for c in rv["commitments"]], [8.5, 2.2, 3.8, 2.6], num_from=9)
    else: d.add_paragraph("No management commitments are on record. Upload meeting notes to start tracking them.")
    H("Priority metrics"); table(d, ["KPI", "Current", "Previous", "Change", "Target", "Status"], [[k["name"], k["current"], k["previous"], k["change"], k["target"], k["status"]] for k in rv["kpis"]], [5.2, 2.6, 2.7, 2.2, 2.4, 2.1], status_col=5)
    H("Five topics to cover"); [rich(d, x["headline"] + ". ", x["implication"], "List Number") for x in rv["concerns"][:5]]
    H("Questions for management"); [d.add_paragraph(x, style="List Bullet") for x in rv["questions"]]
    H("Decisions for the investment team"); d.add_paragraph(rv["recommendation"]); H("Information outstanding"); d.add_paragraph("; ".join(rv["info"]) + "." if rv["info"] else "None.")
    H("Follow-up actions"); [d.add_paragraph(x["action"], style="List Bullet") for x in rv["concerns"][:5]]; d.save(path); return path


# ---------- calculation workbook with live formulas ----------
def to_excel(formula, col, rowof, inputs, lo):
    """Translate an engine formula into an Excel formula. Missing data becomes an error, which IFERROR turns into a blank."""
    def ref(n, k):
        if n not in rowof or col - k < lo: return "NA()"
        a = f"{L(col - k)}{rowof[n]}"; return f"IF(ISNUMBER({a}),{a},NA())" if n in inputs else f"({a}+0)"

    def g(n, k=0):
        if isinstance(n, ast.Constant): return repr(n.value)
        if isinstance(n, ast.Name): return "$C$3" if n.id == "cu" else ref(n.id, k)
        if isinstance(n, ast.UnaryOp): return f"(-{g(n.operand, k)})"
        if isinstance(n, ast.BinOp): return f"({g(n.left, k)}{ {'Add': '+', 'Sub': '-', 'Mult': '*', 'Div': '/'}[type(n.op).__name__]}{g(n.right, k)})"
        fn, a = n.func.id, n.args; m = a[1].value if len(a) > 1 and fn in ("prev", "avg", "sum", "prevavg", "growth", "cagr") else 1
        if fn == "prev": return g(a[0], k + m)
        if fn == "sum": return "(" + "+".join(g(a[0], k + i) for i in range(m)) + ")"
        if fn == "prevavg": return "((" + "+".join(g(a[0], k + i + 1) for i in range(m)) + f")/{m})"
        if fn == "avg":
            xs = [g(a[0], k + i) for i in range(m)]; out = "NA()"
            for j in range(1, m + 1): out = f"IFERROR(({'+'.join(xs[:j])})/{j},{out})" if j == 1 else f"IFERROR(({'+'.join(xs[:j])})/{j},{out})"
            return out
        if fn == "growth": x, y = g(a[0], k), g(a[0], k + m); return f"IF({y}>0,({x}-{y})/{y}*100,NA())"
        if fn == "cagr": x, y = g(a[0], k), g(a[0], k + m); return f"((({x}/{y})^(1/{m})-1)*100)"
        if fn == "first":
            out = g(a[-1], k)
            for x in reversed(a[:-1]): out = f"IFERROR({g(x, k)},{out})"
            return out
        if fn == "or0": return f"IFERROR({g(a[0], k)},0)"
        if fn == "pos": x = g(a[0], k); return f"IF({x}>0,{x},NA())"
        if fn == "days": m = a[0].value if a else 1; return f"(EOMONTH({L(col - k)}$5,0)-EOMONTH({L(col - k)}$5,-{m}))"
        if fn == "months": return "1"
        return f"{fn.upper()}({','.join(g(x, k) for x in a)})"
    return f'=IFERROR({g(parse(formula))},"")'


HF, HB = Font(name="Arial", size=10, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F"); B, BL = Font(name="Arial", size=10), Font(name="Arial", size=10, color="0000FF"); YEL = PatternFill("solid", fgColor="FFFBE6")
NF = {"money": "#,##0.00;(#,##0.00);0.00", "unit_money": "#,##0.0;(#,##0.0);0.0", "pct": "0.0", "pp": "0.0", "bps": "0", "days": "0.0", "months": "0.0", "x": "0.00", "count": "#,##0.0"}


def calc_sheet(ws, comp, defs, input_ids, vals, ps, cu, title, blank=False):
    """Inputs on top, every metric below as a live formula."""
    ws["A1"], ws["A2"], ws["A3"], ws["C3"] = title, "Blue cells are inputs. Everything below 'Calculated metrics' is a live formula. Percentages are in points (48 means 48%).", "Whole currency units in one reporting unit", cu
    ws["A1"].font = Font(name="Arial", size=14, bold=True, color="1F3A5F"); ws["A2"].font = ws["A3"].font = B; ws["C3"].font, ws["C3"].fill = BL, YEL
    for i, h in enumerate(["Metric ID", "Metric", "Unit", "Category"], 1): ws.cell(5, i, h)
    for j, p in enumerate(ps):
        c = ws.cell(5, 5 + j, dt.date(int(p[:4]), int(p[5:]), 1)); c.number_format = "mmm-yy"
    for i in range(1, 5 + len(ps)): ws.cell(5, i).font, ws.cell(5, i).fill = HF, HB
    r, rowof = 6, {}
    for m in input_ids:
        d = INPUTS.get(m, {}); rowof[m] = r
        for i, v in enumerate([m, metric_name(m, comp), d.get("unit", "count"), "Input"], 1): ws.cell(r, i, v).font = B
        for j, p in enumerate(ps):
            c = ws.cell(r, 5 + j, vals.get(m, {}).get(p)); c.font, c.number_format = BL, NF.get(d.get("unit"), "#,##0.0")
            if blank: c.fill = YEL
        r += 1
    ws.cell(r, 1, "Calculated metrics").font = Font(name="Arial", size=10, bold=True, color="1F3A5F"); r += 1; order = list(defs)
    for i, m in enumerate(order): rowof[m] = r + i
    for m in order:
        d = defs[m]; k = rowof[m]
        for i, v in enumerate([m, metric_name(m, comp, defs), d["unit"], d["cat"]], 1): ws.cell(k, i, v).font = B
        for j in range(len(ps)):
            c = ws.cell(k, 5 + j, to_excel(d["formula"], 5 + j, rowof, set(input_ids), 5)); c.font, c.number_format = B, NF.get(d["unit"], "#,##0.0")
    for w, x in (("A", 28), ("B", 46), ("C", 12), ("D", 22)): ws.column_dimensions[w].width = x
    for j in range(len(ps)): ws.column_dimensions[L(5 + j)].width = 11
    ws.freeze_panes = "E6"; return rowof


def runway_sheet(wb, rw, comp):
    ws = wb.create_sheet("Runway"); s, a = rw["start"], rw["assumptions"]; ws["A1"] = f"Cash scenarios from {label(rw['period'], True)} ({comp['currency']} {comp['scale']}). Change any blue cell."; ws["A1"].font = Font(name="Arial", size=14, bold=True, color="1F3A5F")
    if s["method"] != "operating": ws["A3"] = "Revenue, margin and opex are not all available, so the projection holds average burn constant."; return
    A = [("Opening available cash", s["cash"]), ("Monthly revenue", s["revenue"]), ("Gross margin", s["margin"]), ("Operating expenses", s["opex"]), ("Collections as share of revenue", s["rate"]), ("Largest customer share of revenue", s["top"]), ("Persistent other cash movement", s["other"]), ("Revenue growth per month", a["revenue_growth_pct"] / 100), ("Opex growth per month", a["opex_growth_pct"] / 100), ("Margin change", a["margin_change_pp"] / 100), ("Capex per month", a["capex_monthly"]),
         ("Payment delay (months)", a["delay_months"]), ("Share of lost customer's COGS avoided", a["avoidable_cogs_pct"] / 100), ("Fundraising duration (months)", a["fund_duration_months"]), ("Liquidity buffer (months of burn)", a["fund_buffer_months"]), ("Contingency (months)", a["fund_contingency_months"]), ("Revenue shock", a["revenue_shock_pct"] / 100), ("Margin shock", a["margin_shock_pp"] / 100), ("Committed financing", a["fund_committed_financing"])]
    for i, (n, v) in enumerate(A, 3): ws.cell(i, 1, n).font = B; c = ws.cell(i, 2, v); c.font, c.fill, c.number_format = BL, YEL, "0.0%" if n in ("Gross margin", "Collections as share of revenue", "Largest customer share of revenue", "Revenue growth per month", "Opex growth per month", "Margin change", "Share of lost customer's COGS avoided", "Revenue shock", "Margin shock") else "#,##0.00"
    R = {n: f"$B${i}" for i, (n, _) in enumerate(A, 3)}; row = 24; out = {}
    for k, x in rw["scenarios"].items():
        ws.cell(row, 1, x["name"]).font = Font(name="Arial", size=11, bold=True, color="1F3A5F"); H = ["Month", "Opening", "Revenue", "Collections", "COGS", "Opex and capex", "Burn", "Closing", "Runway marker"]
        for i, h in enumerate(H, 1): c = ws.cell(row + 1, i, h); c.font, c.fill = HF, HB
        for i in range(1, 25):
            q = row + 1 + i; y = shift(rw["period"], i); ws.cell(q, 1, dt.date(int(y[:4]), int(y[5:]), 1)).number_format = "mmm-yy"
            gross = f"{R['Monthly revenue']}*(1+{R['Revenue growth per month']})^{i}"; mg = f"({R['Gross margin']}+{R['Margin change']})"; top = R["Largest customer share of revenue"]
            rev = {"churn": f"={gross}*(1-{top})", "shock": f"={gross}*(1-{R['Revenue shock']})"}.get(k, f"={gross}"); d = int(a["delay_months"])
            colf = f"=C{q}*{R['Collections as share of revenue']}"
            if k == "delay": colf = f"=C{q}*{R['Collections as share of revenue']}*(1-{top})" + (f"+C{q - d}*{R['Collections as share of revenue']}*{top}" if i > d else "")
            cg = {"churn": f"={gross}*(1-{mg})*(1-{top}*{R[chr(83) + 'hare of lost customer' + chr(39) + 's COGS avoided']})", "shock": f"=C{q}*(1-{mg}+{R['Margin shock']})"}.get(k, f"=C{q}*(1-{mg})")
            f_ = [f"={R['Opening available cash']}+{R['Committed financing']}" if i == 1 else f"=H{q - 1}", rev, colf, cg, f"={R['Operating expenses']}*(1+{R['Opex growth per month']})^{i}+{R['Capex per month']}-{R['Persistent other cash movement']}", f"=E{q}+F{q}-D{q}", f"=B{q}-G{q}", f'=IF(AND(B{q}>=0,H{q}<0),{i - 1}+B{q}/G{q},"")']
            for j, z in enumerate(f_, 2): c = ws.cell(q, j, z); c.font, c.number_format = B, "#,##0.00;(#,##0.00);0.00"
        ws.cell(row, 6, "Runway (months)").font = B; c = ws.cell(row, 8, f'=IF(COUNT(I{row + 2}:I{row + 25})>0,MIN(I{row + 2}:I{row + 25}),"Beyond 24")'); c.font, c.number_format = Font(name="Arial", size=11, bold=True), "0.0"; out[k] = f"H{row}"; row += 28
    ws.column_dimensions["A"].width = 40
    for i in range(2, 10): ws.column_dimensions[L(i)].width = 14
    return out


def calc_workbook(store, comp, e, ps, rw, path):
    from update_tracker import cache_values
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Calculations"; allp = sorted({p for m in e.inputs.values() for p in m}); lo = min(allp); cols = [shift(lo, i) for i in range(0, 600) if shift(lo, i) <= ps[-1]]
    used = {m: d for m, d in e.defs.items() if any(e.val(m, p) is not None for p in ps)}; rowof = calc_sheet(ws, comp, used, sorted(e.inputs), e.inputs, cols, e.cu, f"{comp['name']}: calculated metrics to {label(ps[-1], True)} ({comp['currency']} {comp['scale']})")
    cells = runway_sheet(wb, rw, comp) if rw else None
    w = wb.create_sheet("Methodology"); w.append(["Metric ID", "Metric", "Unit", "Category", "Formula", "Definition", "Assumption"])
    for m, d in used.items(): w.append([m, metric_name(m, comp, e.defs), d["unit"], d["cat"], " " + d["formula"], d["desc"], d.get("note", "")])
    w2 = wb.create_sheet("Sources"); w2.append(["Metric ID", "Original label", "Confidence", "Treatment", "Source cell (latest)"])
    for r in store.rows("mappings", company_id=comp["company_id"]): w2.append([r["metric_id"], r["label"], r["confidence"], r["treatment"], r["source_ref"]])
    w3 = wb.create_sheet("Data quality"); w3.append(["Period", "Check", "Status", "Difference", "Detail", "Implication", "Information needed"])
    for r in store.rows("quality", company_id=comp["company_id"]): w3.append([r[k] for k in ("period", "check", "status", "difference", "detail", "implication", "needed")])
    w4 = wb.create_sheet("All observations"); w4.append(["Period", "Metric ID", "Kind", "Value", "Unit", "Source or formula", "Input values", "Revision", "Current"])
    for r in store.rows("metrics", company_id=comp["company_id"]): w4.append([r["period"], r["metric_id"], r["kind"], r["value"], r["unit"], " " + str(r["source"]), r["inputs"], r["revision"], r["is_current"]])
    for x in (w, w2, w3, w4):
        for c in x[1]: c.font, c.fill = HF, HB
        for i in range(1, x.max_column + 1): x.column_dimensions[L(i)].width = 14 if x is w4 and i in (1, 3, 4, 5, 8, 9) else 34
        x.freeze_panes = "A2"
        for row in x.iter_rows(min_row=2):
            for c in row: c.font, c.alignment = B, Alignment(wrap_text=x is not w4, vertical="top")
    wb.save(path); ok = cache_values(path); chk = dict(compared=0, mismatches=[], runway=None)
    if ok:      # the spreadsheet recomputes everything independently; compare it with the engine
        v = openpyxl.load_workbook(path, data_only=True); s = v["Calculations"]
        for m in used:
            for j, p in enumerate(cols):
                if p not in ps: continue
                a, b = e.val(m, p), s.cell(rowof[m], 5 + j).value; b = b if isinstance(b, (int, float)) else None; chk["compared"] += 1
                if (a is None) != (b is None) or a is not None and abs(a - b) > 1e-6 * max(1, abs(a)): chk["mismatches"].append((m, p, a, b))
        if cells: chk["runway"] = {k: (rw["scenarios"][k]["runway"], v["Runway"][c].value) for k, c in cells.items()}
    return chk
