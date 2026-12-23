"""Compares management claims with the MIS, respecting differences in definition and period."""
import re
from core import INPUTS, SETTINGS, fmt, label, now
from calculate_metrics import engine
from ingest_mis import parse_period, unit_of

# Terms that sound alike but are not the same measure.
DISTINCT = {"bookings": "revenue", "gmv": "revenue", "annualised run rate": "revenue", "arr": "revenue", "run rate": "revenue", "contracted pipeline": "revenue", "order book": "revenue", "signed customers": "customers", "signed sites": "sites", "cash collections": "revenue"}


def extract_text(path):
    """[(page, text)] from PDF or PowerPoint. Scanned pages come back empty and need to be read visually."""
    if str(path).lower().endswith(".pdf"):
        import pdfplumber
        with pdfplumber.open(path) as d: return [(i, p.extract_text() or "") for i, p in enumerate(d.pages, 1)]
    from pptx import Presentation
    return [(i, "\n".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame)) for i, s in enumerate(Presentation(path).slides, 1)]


def compare(store, comp, claims, tolerance=3.0):
    """claims: [{document, page, claim, metric_id, stated_as, period, value, unit}]. Every comparison is calculated here."""
    e = engine(store, comp); out = []; S = SETTINGS["scales"]
    for c in claims:
        mid, p, v = c.get("metric_id"), str(c.get("period") or "")[:7], c.get("value"); u = (e.defs.get(mid) or INPUTS.get(mid) or {}).get("unit"); note, a, var, pct = "", None, None, None
        if v is not None and u == "money" and c.get("unit") in S: v = v * S[c["unit"]] / S[comp["scale"]]
        a = e.val(mid, p) if mid and p else None; term = str(c.get("stated_as") or "").lower()
        if term in DISTINCT and DISTINCT[term] == mid: st, note = "Different metric definition", f"The document states {term}; the MIS reports {mid.replace('_', ' ')}. These are not the same measure."
        elif a is None:
            other = [q for q in e.inputs.get("revenue", {}) if mid and e.val(mid, q) is not None]
            st, note = ("Different reporting period", f"The MIS covers {label(min(other))} to {label(max(other))}.") if p and other else ("Unable to verify", "The MIS does not contain this measure.")
        else:
            var = v - a; pct = var / abs(a) * 100 if a else None; g = abs(pct) if pct is not None else abs(var)
            st = "Supported" if g <= tolerance else "Partially supported" if g <= 10 else "Inconsistent"
        store.t["claims"] = [x for x in store.t["claims"] if not (x["company_id"] == comp["company_id"] and x["claim"] == c["claim"] and x["document"] == c["document"])]
        r = dict(claim_id=f"CL-{len(store.t['claims']) + 1:03d}", company_id=comp["company_id"], document=c["document"], page=c.get("page"), claim=c["claim"], metric_id=mid, period=p, claimed_value=v, unit=u, mis_value=a, variance=var, variance_pct=pct, assessment=st, note=note, created_at=now()); store.t["claims"].append(r); out.append(r)
    return out
