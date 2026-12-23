"""Management commitments: extraction proposals, automatic assessment and revision history."""
import datetime as dt, json, re
from core import fmt, label, shift, INPUTS, SETTINGS
from evaluate_alerts import OPS, f
import map_metrics as mm
from ingest_mis import parse_period, MRE

VERB = r"(reach|achieve|collect|complete|reduce|increase|launch|close|raise|deliver|hire|cut|improve|bring|sign|expect)"


def propose(text, made_on, source):
    """Draft commitments from notes. They are proposals: Claude checks each against the sentence before saving."""
    out = []
    for s in re.split(r"(?<=[.!?])\s+|\n+", text):
        d = re.search(rf"\b(?:by|before|in|until)\s+(?:the\s+end\s+of\s+)?((?:\d{{1,2}}\s+)?{MRE}[\s,]*(?:20\d\d)?)", s, re.I)
        if not (d and re.search(rf"\b{VERB}\w*\b", s, re.I) and re.search(r"\b(will|expects?|plans?|commit|target|aim|agreed|to)\b", s, re.I)): continue
        raw = d[1] if re.search(r"20\d\d", d[1]) else None
        if not raw:
            mo = re.search(MRE, d[1], re.I)[1].lower(); y, m0 = int(made_on[:4]), int(made_on[5:7]); k = parse_period(f"{mo} {y}")[1]; due = k if k >= made_on[:7] else shift(k, 12)
        else: due = parse_period(raw)[1]
        n = re.search(r"(\d[\d,.]*)\s*(%|days|lakh|crore|tonnes|months)?", s[:d.start()] + s[d.end():]); low = s.lower(); mid = None
        for a, m in sorted(mm.LOOKUP.items(), key=lambda kv: -len(kv[0])):
            if len(a) > 3 and re.search(rf"\b{re.escape(a)}\b", low): mid = "utilisation" if m == "utilisation_rep" else m; break
        if "receivable days" in low: mid = "receivable_days"
        out.append(dict(commitment=s.strip(), made_on=made_on, source=source, due=due, metric_id=mid, op="<=" if re.search(r"\b(reduce|below|under|cut)\b", low) else ">=", target_value=float(n[1].replace(",", "").rstrip(".")) if n else None))
    return out


def add(store, cid, items, by="agent"):
    ids = []
    for c in items:
        old = next((x for x in store.rows("commitments", company_id=cid) if c.get("metric_id") and x["metric_id"] == c["metric_id"] and x["status"] in ("Open", "Missed", "On track", "Revised")), None)
        same = next((x for x in store.rows("commitments", company_id=cid) if x["commitment"] == c["commitment"]), None)
        if same: ids.append(same["commitment_id"]); continue
        if old and c.get("revises", True):    # keep the original promise and add the revision
            h = json.loads(old["revisions"] or "[]"); h.append(dict(from_target=old["target_value"], from_due=old["due"], from_status=old["status"], to_target=c.get("target_value"), to_due=c["due"], on=c["made_on"], text=c["commitment"]))
            store.update("commitments", old, by=by, revisions=json.dumps(h, ensure_ascii=False), due=c["due"], target_value=c.get("target_value"), status="Revised"); ids.append(old["commitment_id"]); continue
        ids.append(store.add("commitments", commitment_id=f"{cid}-CM-{len(store.rows('commitments', company_id=cid)) + 1}", company_id=cid, status="Open", revisions="[]", updated_by=by, **{k: c.get(k) for k in ("commitment", "made_on", "source", "metric_id", "op", "target_value", "due", "evidence", "customer_specific", "source_fact")})["commitment_id"])
    return ids


def assess(store, comp, e, p):
    """Compare each measurable commitment with the latest figures. Items without a metric wait for evidence."""
    s = SETTINGS["symbols"].get(comp["currency"], "")
    for c in store.rows("commitments", company_id=comp["company_id"]):
        if str(c["made_on"])[:7] > p or c["status"] in ("Achieved", "Partially achieved"): continue
        t, due = f(c["target_value"]), str(c["due"] or "9999-12")[:7]
        if c.get("customer_specific") in (True, "TRUE"):      # totals cannot show what one customer paid
            if due <= p and c["status"] in ("Open", "On track", "Revised"): store.update("commitments", c, status="Pending verification", actual="Not shown in the MIS")
            continue
        if not c["metric_id"] or t is None:
            if due <= p and c["status"] in ("Open", "On track", "Revised"): store.update("commitments", c, status="Pending verification")
            continue
        v = e.val(c["metric_id"], min(p, due))
        if v is None:
            if due <= p: store.update("commitments", c, status="Pending verification")
            continue
        u = (e.defs.get(c["metric_id"]) or INPUTS.get(c["metric_id"]) or {}).get("unit", "count"); ok = OPS[c["op"] or ">="](v, t)
        store.update("commitments", c, actual=f"{fmt(v, u, s, comp['scale'])} ({label(min(p, due))})", status="Achieved" if ok and due <= p else "On track" if ok else "Missed" if due <= p else c["status"])
