"""Issue continuity and the What Changed section."""
import json
from core import DEFS, INPUTS, label, shift


def update_issues(store, comp, e, p, found):
    """Give each concern a lasting ID and state how it moved. A concern that stops appearing is not marked resolved."""
    cid = comp["company_id"]; seen = set(); ch = dict(new=[], worse=[], better=[], pending=[], resolved=[], unchanged=[])
    for c in found:
        iid = f"{cid}|{c['type']}"; seen.add(iid); r = store.one("issues", issue_id=iid)
        d = (e.defs.get(c["metric"]) or INPUTS.get(c["metric"]) or {}).get("dir", "up"); v = c["value"]
        kw = dict(severity=c["severity"], headline=c["headline"], evidence=c["evidence"], implication=c["implication"], impact=c["impact"] or "", question=c["question"], info_needed="; ".join(c["needed"]), measure=c["metric"], value=v, last_period=p, next_review=shift(p, 1))
        if not r:
            r = store.add("issues", issue_id=iid, company_id=cid, issue_type=c["type"], status="New", first_period=p, workflow="Open", action=c["action"], original_observation=f"{label(p)}: {c['headline']}. {c['evidence']}", timeline="[]", owner=owner(store, cid), **kw); st = "New"
        else:
            # compare with the previous month on record, so recalculating a month gives the same answer
            past = [x for x in json.loads(r["timeline"] or "[]") if x["period"] < p]; old = past[-1]["value"] if past else None; was = past[-1]["severity"] if past else None; moved = None if old is None or v is None else v - float(old)
            tol = 0.02 * abs(float(old)) if old else 0
            bad = moved is not None and (moved > tol if d == "down" else moved < -tol); good = moved is not None and (moved < -tol if d == "down" else moved > tol)
            st = "New" if r["workflow"] == "Resolved" or not past else "Worsening" if bad or was != "Critical" and c["severity"] == "Critical" else "Improving" if good else "Unchanged"
            if r["workflow"] == "Resolved": kw["workflow"] = "Open"; kw["resolved_on"] = None
            store.update("issues", r, status=st, **kw)
        tl = json.loads(r["timeline"] or "[]"); tl = [x for x in tl if x["period"] != p] + [dict(period=p, status=st, severity=c["severity"], value=v, headline=c["headline"])]; r["timeline"] = json.dumps(tl, ensure_ascii=False)
        c["status"], c["issue_id"], c["first"] = st, iid, r["first_period"]; c["owner"] = r["owner"]
        ch[{"New": "new", "Worsening": "worse", "Improving": "better"}.get(st, "unchanged")].append(c["headline"])
    for r in store.rows("issues", company_id=cid):
        if r["issue_id"] in seen or r["workflow"] == "Resolved" or r["first_period"] > p: continue
        if r["status"] != "Pending verification":
            store.update("issues", r, status="Pending verification", last_period=p)
            tl = json.loads(r["timeline"] or "[]") + [dict(period=p, status="Pending verification", severity=r["severity"], value=e.val(r["measure"], p), headline="The threshold is no longer breached. Confirm before closing.")]; r["timeline"] = json.dumps(tl, ensure_ascii=False)
            ch["pending"].append(r["headline"])
    return ch


def owner(store, cid):
    a = next((x for x in reversed(store.t["assignments"]) if x["company_id"] == cid and x["role"] == "Primary" and not x["to"]), None)
    return (store.one("managers", manager_id=a["manager_id"]) or {}).get("name") if a else None


def what_changed(ch, alerts_log, tracked, prev_tracked, rw, prev_rw, thesis):
    out = []
    if ch["new"]: out.append(["New concerns", ch["new"]])
    if ch["worse"]: out.append(["Worsened", ch["worse"]])
    if ch["better"]: out.append(["Improving, still open", ch["better"]])
    if ch["pending"]: out.append(["No longer breached, to be confirmed", ch["pending"]])
    if rw and prev_rw:
        a, b = prev_rw["scenarios"]["base"], rw["scenarios"]["base"]
        if a["cash_out"] != b["cash_out"]: out.append(["Fundraising", [f"Base-case cash-out moved from {label(a['cash_out']) if a['cash_out'] else 'none in 24 months'} to {label(b['cash_out']) if b['cash_out'] else 'none in 24 months'}"]])
    pt = {t["target_id"]: t["status"] for t in prev_tracked}; bad = {"Missed", "Below target", "Above limit"}; good = {"Achieved", "On target"}
    x = [f"{t['name']} against the {t['source']} target" for t in tracked if t["status"] in bad and pt.get(t["target_id"]) in good]; y = [f"{t['name']} against the {t['source']} target" for t in tracked if t["status"] in good and pt.get(t["target_id"]) in bad]
    if x: out.append(["New target breaches", x])
    if y: out.append(["Targets now achieved", y])
    if thesis: out.append(["Investment thesis", thesis])
    return out
