"""Records exchanged with other Artifacts: cleaning, matching, comparison with the MIS, and acceptance.
Imported facts are evidence. They never change reported financials, and nothing is accepted without a person choosing it."""
import re
from core import INPUTS, SETTINGS, fmt, label, now, slug
from evaluate_alerts import yes

KINDS = {"underwriting": "Investment assumption", "commitment": "Management commitment", "claim": "Management claim", "meeting_note": "Meeting note", "benchmark": "External benchmark", "deal": "Market transaction", "risk": "Concern or risk", "milestone": "Milestone", "alias": "Company alias", "followup": "Follow-up", "other": "Other"}
FROM = {"investment assessment": "meeting_note", "decision": "meeting_note", "team observation": "meeting_note", "meeting note": "meeting_note", "call brief": "meeting_note", "funding history": "deal", "competitor research": "benchmark", "sector intelligence": "benchmark", "concern": "risk"}
TEXT = dict(id=160, company=200, company_id=40, title=200, text=4000, date=40, author=100, metric=60, unit=20, currency=8, basis=20, scope=40, period=7, due=10, ref=200, revision=40, origin=40)


def fnv(s):
    h = 0x811C9DC5
    for ch in str(s): h = ((h ^ ord(ch)) * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


def clean(r):
    """Treat an incoming record as untrusted data: keep known fields as plain text, within limits."""
    if not isinstance(r, dict): return None
    o = {k: re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(r[k])).strip()[:n] for k, n in TEXT.items() if r.get(k) not in (None, "")}; k = str(r.get("kind") or r.get("type") or "other").lower().strip(); o["kind"] = k if k in KINDS else FROM.get(k, "other")
    if isinstance(r.get("value"), (int, float)) and not isinstance(r["value"], bool): o["value"] = r["value"]
    if str(r.get("url") or "").startswith("https://"): o["url"] = str(r["url"])[:500]
    o["customer_specific"] = r.get("customer_specific") is True
    if not (o.get("text") or o.get("title")) or o.get("origin") == "mis-to-insights": return None      # never take back what we sent
    o.setdefault("id", slug("|".join(o.get(k, "") for k in ("company", "kind", "title", "date")))); o["hash"] = fnv("|".join(str(o.get(k, "")) if k != "value" else (f"{o[k]:g}" if k in o else "") for k in ("company", "kind", "title", "text", "date", "metric", "value", "unit", "period", "due"))); return o


plain = lambda s: re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", re.sub(r"\b(private|limited|pvt|ltd|inc|llp)\b\.?", "", str(s or "").lower()))).strip()


def match_company(store, r):
    """Stable ID first, then exact name or alias. A partial match is offered as a choice, never assumed."""
    c = store.one("companies", company_id=r.get("company_id")) if r.get("company_id") else None
    if c: return c, "id"
    n = plain(r.get("company")); near = []
    if not n: return None, "none"
    for c in store.t["companies"]:
        names = {plain(x) for x in [c["name"], *str(c["aliases"] or "").split(";")] if x}
        if n in names: return c, "name"
        if any(min(len(n), len(x)) >= 4 and (f" {n} " in f" {x} " or f" {x} " in f" {n} ") for x in names): near.append(c)
    return (near[0], "possible") if len(near) == 1 else (None, "none")


def compare(e, comp, r):
    """Compare only like with like. Returns (assessment, MIS value, variance %, value in the company's unit)."""
    m, p, v = r.get("metric"), r.get("period"), r.get("value")
    if not m or v is None: return "", None, None, None
    d = e.defs.get(m) or INPUTS.get(m)
    if not d: return "Unable to verify", None, None, v
    if d.get("unit") == "money":
        if r.get("currency") and r["currency"] != comp["currency"]: return "Different currency", None, None, v
        if r.get("unit") in SETTINGS["scales"]: v = v * SETTINGS["scales"][r["unit"]] / SETTINGS["scales"][comp["scale"]]
    if r.get("scope") and r["scope"].lower() not in ("company", "consolidated"): return "Different reporting scope", None, None, v
    if r.get("basis") and r["basis"].lower() not in ("actual", "actuals"): return "Different basis", e.val(m, p) if p else None, None, v
    a = e.val(m, p) if p else None
    if a is None: return "Different reporting period" if p else "Unable to verify", None, None, v
    pct = (v - a) / abs(a) * 100 if a else None; g = abs(pct) if pct is not None else abs(v - a)
    if r["kind"] in ("benchmark", "deal", "underwriting"): return "For reference", a, pct, v
    return ("Supported" if g <= 3 else "Partially supported" if g <= 10 else "Inconsistent"), a, pct, v


def reconcile(store, conn, records, engine_of):
    """Sort incoming records into add, change, skip, dispute, choose (company unclear) and outside scope. Saves nothing."""
    scope = {x for x in str(conn.get("companies") or "").split(";") if x}; kinds = {x for x in str(conn.get("fields") or "").split(";") if x}; since = str(conn.get("periods") or ""); out, seen = [], set()
    for raw in records:
        r = clean(raw)
        if not r or r["id"] in seen: continue
        seen.add(r["id"]); c, how = match_company(store, r); it = dict(record=r, company_id=c["company_id"] if c else None, matched=how, fact_id=f"{conn['connection_id']}|{r['id']}", mis_value=None, variance_pct=None, assessment="", recommendation=""); out.append(it)
        if not c: it.update(action="choose", why="No company in the portfolio matches this record."); continue
        if scope and c["company_id"] not in scope: it.update(action="outside", why=f"{c['name']} is not in this connection's scope."); continue
        if kinds and r["kind"] not in kinds: it.update(action="outside", why=f"{KINDS[r['kind']]} records are not selected for this connection."); continue
        if since and (r.get("period") or r.get("date") or "9999")[:7] < since: it.update(action="outside", why=f"Older than {label(since)}, the earliest month selected."); continue
        a, mv, pct, v = compare(engine_of(c), c, r); it.update(mis_value=mv, variance_pct=pct, assessment=a, value=v)
        if how == "possible": it.update(action="choose", why=f"The name is close to {c['name']} but not the same."); continue
        old = store.one("facts", fact_id=it["fact_id"])
        if old and old["hash"] == r["hash"]: it.update(action="skip", why="Already on record and unchanged."); continue
        if old and old["decision"]: it.update(action="dispute", why="The source changed after you recorded a decision.", recommendation="Read the new version, then keep or revise your decision."); continue
        if a == "Inconsistent": it.update(action="dispute", why="The value differs from the MIS for the same month.", recommendation="Keep the MIS figure and ask the source what it measures. Company-reported financials are not changed by a linked record."); continue
        it.update(action="change" if old else "add", why="Changed at the source since the last exchange." if old else "New.")
    return out


def accept(store, conn, items, by, everything=None):
    """Save the chosen records as evidence, with the follow-on record each kind calls for."""
    cids = set()
    for it in items:
        r, cid = it["record"], it["company_id"]; old = store.one("facts", fact_id=it["fact_id"]); comp = store.one("companies", company_id=cid)
        kw = dict(company_id=cid, connection_id=conn["connection_id"], record_id=r["id"], revision=r.get("revision") or (str(int(re.sub(r"\D", "", str(old["revision"])) or 1) + 1) if old else "1"), hash=r["hash"], kind=r["kind"], title=r.get("title"), text=r.get("text"), metric_id=r.get("metric"), value=it.get("value"), original_value=None if r.get("value") is None else f"{r['value']:g} {r.get('unit') or ''}".strip(), unit=r.get("unit"), currency=r.get("currency"), basis=r.get("basis"),
                  reporting_scope=r.get("scope"), period=r.get("period"), as_of=r.get("date"), due=r.get("due"), customer_specific=r["customer_specific"], source_ref=r.get("ref"), source_url=r.get("url"), author=r.get("author"), status="Disputed" if it["action"] == "dispute" else "Accepted", decided_by=by, mis_value=it["mis_value"], variance_pct=it["variance_pct"], assessment=it["assessment"], demo=bool(yes(conn.get("demo"))))
        if old: store.update("facts", old, by=by, **{k: v for k, v in kw.items() if k != "company_id"})
        else: store.add("facts", fact_id=it["fact_id"], updated_by=by, **kw)
        src = f"{conn['name']}{', ' + r['ref'] if r.get('ref') else ''}"
        if r["kind"] in ("commitment", "milestone") and r.get("due"):
            c = next((x for x in store.rows("commitments", company_id=cid) if x["source_fact"] == it["fact_id"]), None); v = dict(commitment=r.get("title") or r["text"], made_on=r.get("date"), source=src, metric_id=None if r["customer_specific"] else r.get("metric"), op=">=", target_value=it.get("value"), due=r["due"], evidence=r.get("text"), customer_specific=r["customer_specific"])
            if c and str(c["due"]) != r["due"]: store.update("commitments", c, by=by, revisions=__import__("json").dumps(__import__("json").loads(c["revisions"] or "[]") + [dict(from_target=c["target_value"], from_due=c["due"], from_status=c["status"], to_target=v["target_value"], to_due=r["due"], on=r.get("date"), text=v["commitment"])], ensure_ascii=False), due=r["due"], target_value=v["target_value"], status="Revised")
            elif not c: store.add("commitments", commitment_id=f"{cid}-CM-{len(store.rows('commitments', company_id=cid)) + 1}", company_id=cid, status="Open", revisions="[]", source_fact=it["fact_id"], updated_by=by, **v)
        if r["kind"] == "underwriting" and not store.one("thesis", thesis_id=it["fact_id"]): store.add("thesis", thesis_id=it["fact_id"], company_id=cid, pillar=r.get("title") or r["text"][:120], expectation=r.get("text"), metric_id=r.get("metric"), op=">=", target_value=it.get("value"), assessment="Insufficient evidence", evidence="", updated_by=by)
        if r["kind"] == "alias" and r.get("title"):
            al = [x for x in str(comp["aliases"] or "").split(";") if x]
            if plain(r["title"]) not in {plain(x) for x in al}: store.update("companies", comp, by=by, aliases=";".join(al + [r["title"]]))
        cids.add(cid)
    n = lambda k: sum(i["action"] == k for i in everything or items); done = {i["fact_id"] for i in items}; add, chg = (sum(i["action"] == k for i in items) for k in ("add", "change"))
    store.update("connections", conn, by=by, last_attempt=now(), last_success=now(), last_error="", records_in=int(conn.get("records_in") or 0) + add + chg)
    store.t["exchange_log"].append(dict(exchange_id=f"X-{len(store.t['exchange_log']) + 1}", connection_id=conn["connection_id"], at=now(), direction="In", method=conn.get("method"), result="Completed", added=add, changed=chg, skipped=n("skip"), disputed=n("dispute"), detail=f"{len(done)} accepted", by=by)); return cids
