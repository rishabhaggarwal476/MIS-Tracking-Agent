#!/usr/bin/env python3
"""MIS-to-Insights command line, run by Claude. Start with:  python run.py review FILE... --tracker TRACKER.xlsx --out OUTDIR"""
import argparse, base64, gzip, json, re, shutil, sys, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import build_snapshot as snap, calculate_metrics as cm, compare_documents as cd, compare_periods as cp, custom_metrics as xm, detect_anomalies as da, evaluate_alerts as ea, forecast_runway as fr, generate_reports as gr
import ingest_mis as im, manage_storage as ms, map_metrics as mm, monitor_targets as mt, track_commitments as tc, update_tracker as ut, validate_data as vd
from core import DEFS, INPUTS, SETTINGS, FormulaError, fingerprint, fmt, fq, fy, label, metric_name, now, quarter_months, shift, slug

ALIAS = lambda s: re.sub(r"\b(private|limited|pvt|ltd|inc|llp)\b\.?", "", str(s).lower()).strip()


def find_company(store, name):
    for c in store.t["companies"]:
        if ALIAS(name) in {ALIAS(x) for x in [c["name"], c["company_id"], *str(c["aliases"] or "").split(";")] if x}: return c


def rename(store, c, name, by="agent"):
    """The ID stays; the old name becomes an alias so earlier and later files both match."""
    old = c["name"]
    if not name or name == old: return
    other = find_company(store, name)
    if other and other is not c: raise ValueError(f"{name} is already used by {other['name']} ({other['company_id']})")
    al = [x for x in str(c["aliases"] or "").split(";") if x.strip()]
    for x in (old, name):
        if ALIAS(x) not in {ALIAS(y) for y in al}: al.append(x)
    store.update("companies", c, by=by, name=name, aliases=";".join(al))
    for d in store.rows("documents", company_id=c["company_id"]): d["folder"] = re.sub(rf"^Companies/{re.escape(old)}(?=/|$)", lambda _: f"Companies/{name}", str(d["folder"] or ""))
    store.log("Company renamed", c["company_id"], "", f"{old} is now {name}")


def company_id(store, name):
    base = re.sub(r"[^A-Z0-9]", "", name.upper())[:12] or "CO"; cid, n = base, 2
    while store.one("companies", company_id=cid): cid = f"{base}{n}"; n += 1
    return cid


def import_records(store, comp, recs, ops, maps, issues, fname):
    """Add observations. Same value: skipped. Different value: new revision, old one kept and flagged as a restatement."""
    cid = comp["company_id"]; idx = {}; touched, res, seen = set(), dict(new=0, same=0, restated=0), {}
    for r in store.t["metrics"]:
        if r["company_id"] == cid and r["is_current"] in (True, "TRUE") and r["kind"] in ("Reported", "Opening"): idx[(r["metric_id"], r["period"], r["scope"])] = r
    for lab, (mid, conf, note, ref) in maps.items():
        m = store.one("mappings", company_id=cid, label=lab)
        if m: m["source_ref"] = ref
        else:
            old = [x["label"] for x in store.rows("mappings", company_id=cid, metric_id=mid)]
            store.t["mappings"].append(dict(company_id=cid, label=lab, metric_id=mid, confidence=conf, treatment=note + (f" (previously labelled {old[-1]})" if old else ""), source_ref=ref, first_seen=now()[:10]))
            if conf == "review": issues.append(dict(check="Mapping to confirm", severity="warn", detail=f"'{lab}' was read as {metric_name(mid)}.", needed=f"Confirmation that '{lab}' means {metric_name(mid)}"))
    rows = [(r["metric"], r["period"], r["scope"] if r["entity"] == "company" else f"{r['entity']} ({r['scope']})", r["value"], r, "Reported") for r in sorted(recs, key=lambda x: x["period"])] + [(o["metric"], o["period"], "actual", o["value"], o, "Opening") for o in ops]
    for mid, p, scope, v, r, kind in rows:
        if r.get("freq", "M") != "M": scope = f"{scope} {'quarterly' if r['freq'] == 'Q' else 'annual'}"
        if r.get("needs_history"):      # a single year-to-date column: subtract the months already stored
            ms_ = [shift(p, -i) for i in range(1, 12) if fy(shift(p, -i)) == fy(p)]; hv = [idx.get((mid, m, scope)) for m in ms_]
            if None in hv: issues.append(dict(check="Year-to-date figure not converted", severity="fail", period=p, detail=f"{r['label']} is cumulative and {len([h for h in hv if h is None])} earlier months of the year are not stored.", needed="Single-month figures, or the missing months")); continue
            v -= sum(float(h["value"]) for h in hv)
        src = f"{fname} | {r['sheet']}!{r['cell']} | {r['label']}"; k = (mid, p, scope)
        if k in seen and kind == "Reported":
            if abs(seen[k] - v) > 1e-6: issues.append(dict(check="Conflicting values in one file", severity="fail", period=p, diff=v - seen[k], detail=f"{metric_name(mid)} appears twice with different values ({seen[k]:g} and {v:g}, the second at {r['sheet']}!{r['cell']}). The first was used.", implication="A summary and a detailed sheet disagree.", needed="Which figure is correct"))
            continue
        old = idx.get(k)
        if kind == "Opening" and old:
            if abs(float(old["value"]) - v) > 1e-6: store.t["quality"].append(dict(company_id=cid, period=shift(p, 1), check="Opening balance", status="Review", difference=v - float(old["value"]), detail=f"Opening {metric_name(mid).lower()} of {v:g} does not match the previous close of {float(old['value']):g}. The stored close was kept.", implication="A balance may have been restated.", needed="Reconciliation of opening to previous closing balance", created_at=now()))
            continue
        seen[k] = v
        if old and abs(float(old["value"]) - v) <= 1e-9 * max(1, abs(v)): res["same"] += 1; continue
        if old:
            o = float(old["value"]); res["restated"] += 1; cm.retire(old)
            store.t["quality"].append(dict(company_id=cid, period=p, check="Restated figure", status="Review", difference=v - o, detail=f"{metric_name(mid)} for {label(p)} changed from {o:g} to {v:g}.", implication="Later periods were recalculated. The review as first issued is kept.", needed=f"Reason for the change in {metric_name(mid).lower()}", created_at=now()))
        else: res["new"] += 1
        n = dict(key=f"{cid}|{p}|{mid}|{scope}", company_id=cid, period=p, metric_id=mid, scope=scope, revision=int(old["revision"]) + 1 if old else 1, is_current=True, kind=kind, value=v, unit=INPUTS.get(mid, {}).get("unit") or ("pct" if "%" in r["label"] else "money" if im.unit_of(r["label"])[0] else "count"), source=src, inputs=f"as supplied: {r.get('raw', r['value'])}", created_at=now())
        store.t["metrics"].append(n); store.changed.append(("metrics", "added", n)); idx[k] = n
        if scope == "actual": touched.add(shift(p, 1) if kind == "Opening" else p)
        if scope == "budget" and r.get("freq", "M") == "M":
            tid = f"{cid}|{mid}|budget|{p}"; t = store.one("targets", target_id=tid); cmid = {"gross_margin_rep": "gross_margin", "ebitda_rep": "ebitda", "opex_rep": "opex", "gross_profit_rep": "gross_profit", "collections_rep": "collections"}.get(mid, mid)
            if t: store.update("targets", t, value=v)
            else: store.add("targets", target_id=tid, company_id=cid, metric_id=cmid, source="budget", period_type="month", period=p, value=v, direction="lower" if INPUTS.get(mid, {}).get("dir") == "down" else "higher", note=src, active=True)
    return touched, res


def recompute(store, comp, first, issues=(), as_of=None, reissue=True):
    """Recalculate from the earliest affected month forward, one month at a time, so each month uses only what was known then."""
    cid = comp["company_id"]; e = cm.engine(store, comp); ps = cm.periods(store, cid)
    if not ps: return None
    todo = [p for p in ps if p >= first]; latest = ps[-1]; cm.write(store, comp, e, todo); last = None
    replay = store.rows("alert_log", company_id=cid) and any(a["period"] in todo for a in store.rows("alert_log", company_id=cid))
    for i, p in enumerate(todo):
        q = vd.run(store, comp, e, p, [x for x in issues if x.get("period", latest) == p]); tc.assess(store, comp, e, p)
        rw = fr.build(store, comp, e, p); prw = fr.build(store, comp, e, shift(p, -1)) if shift(p, -1) in ps else None
        if rw: fr.save_rows(store, comp, rw)
        tr, ptr = mt.track(store, comp, e, p), mt.track(store, comp, e, shift(p, -1)) if shift(p, -1) in ps else []
        for t in tr + ptr: t["name"] = metric_name(t["metric_id"], comp, e.defs)
        done = {a["rule_id"] for a in store.rows("alert_log", company_id=cid) if a["period"] == p}
        if not done or p == latest: ea.evaluate(store, comp, e, p, done)     # earlier months are never rewritten; the latest one picks up new or changed rules
        found = da.concerns(da.Ctx(store, comp, e, p, rw, tr))
        stored = any(json.loads(r["timeline"] or "[]") and any(x["period"] == p for x in json.loads(r["timeline"])) for r in store.rows("issues", company_id=cid)) and p < latest
        if stored:
            for c in found: r = store.one("issues", issue_id=f"{cid}|{c['type']}"); c.update(status=next((x["status"] for x in json.loads(r["timeline"]) if x["period"] == p), "New") if r else "New", issue_id=f"{cid}|{c['type']}", first=r["first_period"] if r else p, owner=cp.owner(store, cid))
            prevc = store.one("reviews", review_id=f"{cid}|{p}|current"); changed = json.loads(prevc["content"])["changed"] if prevc else []
        else:
            ch = cp.update_issues(store, comp, e, p, found); th = [f"{t['pillar']}: {t['assessment']}" for t in store.rows("thesis", company_id=cid) if t["assessment"] in ("Under pressure", "Impaired")]
            changed = cp.what_changed(ch, None, tr, ptr, rw, prw, th)
        retro = f"Prepared retrospectively, using only figures to {label(p)}" if p < latest and (as_of is None or p < as_of) else ""
        rv = gr.review(store, comp, e, p, found, None, changed, rw, tr, q, retro); per = store.one("periods", company_id=cid, period=p); old = store.one("reviews", review_id=f"{cid}|{p}|current"); rev = 1
        strip = lambda d: {k: v for k, v in d.items() if k not in ("generated_at", "retro")}
        if old and strip(json.loads(old["content"])) == strip(rv): last = (e, rw, found, rv); continue
        if old: rev = int(old["revision"]) + 1; old["is_current"] = False; old["review_id"] = f"{cid}|{p}|r{old['revision']}"
        n = store.add("reviews", review_id=f"{cid}|{p}|current", company_id=cid, period=p, revision=rev, is_current=True, status=rv["status_text"], quality=q, headline=rv["headline"], assessment=" ".join(rv["assessment"]), changes="\n".join(f"{k}: {'; '.join(v)}" for k, v in changed), concerns_text="\n".join(f"{x['headline']}. {x['evidence']}" for x in rv["concerns"]), questions_text="\n".join(rv["questions"]), label=retro or "Issued with the monthly update", content=json.dumps(rv, ensure_ascii=False))
        if per: per.update(quality=q, reviewed_at=now(), revision=rev)
        else: store.t["periods"].append(dict(company_id=cid, period=p, quality=q, file_id="", reviewed_at=now(), revision=1))
        last = (e, rw, found, rv)
    return last


def outputs(store, comp, last, arc, todo_periods, reports="latest"):
    """Word, PDF and calculation files for the company."""
    arc.adopt(comp)
    e, rw, found, rv = last; cid = comp["company_id"]; st = ms.Archive.stem(comp["name"]); ps = cm.periods(store, cid); info = {}; p = ps[-1]; start = int(comp["fiscal_start"] or 4)
    f = arc.company(comp["name"], "Processed Financials") / f"{st}_Calculated_Metrics_{p}.xlsx"; info["calculation_check"] = gr.calc_workbook(store, comp, e, ps, rw, f); ms.record(store, comp, p, "Calculation workbook", f, arc.root)
    for q in (todo_periods if reports == "all" else [p]):
        r = json.loads(store.one("reviews", review_id=f"{cid}|{q}|current")["content"]); d = arc.company(comp["name"], "Monthly Portfolio Reviews") / f"{st}_Portfolio_Review_{q}.docx"
        if d.exists(): arc.put_old = arc.put(d, d.parent.parent / "Historical Versions", f"{d.stem}_before_{now()[:19].replace(':', '')}.docx")
        info[f"review_{q}"] = {k: str(v) if isinstance(v, Path) else v for k, v in gr.one_page(gr.monthly_docx, r, d).items()}; ms.record(store, comp, q, "Monthly review (Word)", d, arc.root)
        if d.with_suffix(".pdf").exists(): ms.record(store, comp, q, "Monthly review (PDF)", d.with_suffix(".pdf"), arc.root)
    qm = quarter_months(p, start)
    if p == qm[-1]: info["quarterly"] = quarter(store, comp, p, arc)
    return info


def quarter(store, comp, p, arc):
    start = int(comp["fiscal_start"] or 4); e = cm.engine(store, comp); qe = cm.quarterly(e, p, start); rw = fr.build(store, comp, e, p); tr = mt.track(store, comp, e, p); found = da.concerns(da.Ctx(store, comp, e, p, rw, tr)); q = gr.quarter_content(store, comp, e, qe, p, rw, found, start)
    f = arc.company(comp["name"], "Quarterly Updates") / f"{ms.Archive.stem(comp['name'])}_Investor_Update_FY{str(fy(p, start))[2:]}_Q{fq(p, start)}.docx"; r = gr.one_page(gr.quarterly_docx, q, f); ms.record(store, comp, p, "Quarterly update (Word)", f, arc.root)
    if r["pdf"]: ms.record(store, comp, p, "Quarterly update (PDF)", r["pdf"], arc.root); shutil.copy2(r["pdf"], arc.root / "Quarterly Investor Updates")
    return {**r, "pdf": str(r["pdf"]), "content": q}


def ensure_company(store, name, b):
    c = find_company(store, name)
    if c: return c, False
    cid = company_id(store, name); c = store.add("companies", company_id=cid, name=name, aliases=name, stage="", fiscal_start=SETTINGS["fiscal_year_start_month"], fundraising_started=False, record_status="Active", reporting_frequency="Monthly", expected_day=10, updated_by="agent"); return c, True


def finish(store, out, args, changed_only=True):
    arc = ms.Archive(out)
    for c in store.t["companies"]: arc.adopt(c); arc.company(c["name"])
    t = arc.root / "Portfolio Tracker" / "Portfolio_Tracker.xlsx"
    if t.exists(): arc.backup(t)
    store.save(t); ut.changed_rows_file(store, arc.root / "Portfolio Tracker" / "Changed_Rows.xlsx"); portfolio_csv(store, arc.root / "Portfolio Tracker" / "Portfolio_Tracker.csv")
    snap.write(snap.snapshot(store, title=getattr(args, "title", None) or "Portfolio", demo=getattr(args, "demo", False)), arc.root / "Portfolio Dashboard")
    chk = ut.Store.load(t); same = all(len(chk.t[k]) == len(store.t[k]) for k in ut.TABLES); return dict(tracker=str(t), verified_after_save=same)


def portfolio_csv(store, path):
    import csv
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh); w.writerow(["Company", "Manager", "Latest MIS", "Unit", "Revenue", "Revenue MoM %", "Gross margin %", "Burn", "Runway months", "Status", "Data quality", "Key observation"])
        for c in store.t["companies"]:
            ps = cm.periods(store, c["company_id"])
            if not ps or c.get("record_status") == "Archived": continue
            e, r = cm.engine(store, c), store.one("reviews", review_id=f"{c['company_id']}|{ps[-1]}|current"); g = lambda m: "" if e.val(m, ps[-1]) is None else round(e.val(m, ps[-1]), 2)
            w.writerow([c["name"], cp.owner(store, c["company_id"]) or "Unassigned", ps[-1], f"{c['currency']} {c['scale']}", g("revenue"), g("revenue_growth"), g("gross_margin"), g("burn_ex_financing"), g("runway"), r["status"], r["quality"], r["headline"]])


def cmd_review(a):
    store = ut.Store.load(a.tracker); arc = ms.Archive(a.out); report = []
    known = {ALIAS(x): c["name"] for c in store.t["companies"] for x in [c["name"], *str(c["aliases"] or "").split(";")] if x}
    for fpath in a.files:
        p = Path(fpath); name = a.name or re.sub(r"^[0-9a-f]{8}-", "", p.name); fp = fingerprint(p); dup = next((d for d in store.t["documents"] if d["fingerprint"] == fp), None)
        if dup: report.append(dict(file=name, result="Already imported. Nothing was changed.", company=dup["company_id"], period=dup["period"])); store.log("Duplicate upload skipped", dup["company_id"], dup["period"], name); continue
        try: parsed = im.parse_mis(p, filename=name, known=known, company=a.company)
        except Exception as ex: report.append(dict(file=name, result=f"Could not be read: {ex}")); store.log("Upload failed", detail=name, result=str(ex)); continue
        if not parsed: report.append(dict(file=name, result="No table with reporting periods was found. If this is a scan or a report, Claude should read it and pass the figures with the paste command.")); continue
        for cname, b in parsed.items():
            cname = known.get(ALIAS(cname), cname); comp, new = ensure_company(store, cname, b)
            if comp.get("record_status") == "Archived": report.append(dict(file=name, company=cname, result="This company is archived. Restore it first, then upload again.")); continue
            first_mis = not cm.periods(store, comp["company_id"])
            if first_mis and not new and b["currency"] and not store.rows("metrics", company_id=comp["company_id"]): comp["currency"], comp["scale"] = b["currency"], b["scale"] or comp["scale"]
            for k in ("description", "stage", "sector"):
                if new and getattr(a, k, None): comp[k] = getattr(a, k)
            saved = {m["label"]: m["metric_id"] for m in store.rows("mappings", company_id=comp["company_id"])}
            before = set(saved); recs, ops, maps, issues = im.standardise(b, comp, saved)
            if before and maps:
                gone = [m for m in {saved[l] for l in before} - {x[0] for x in maps.values()} if m in INPUTS]
                if gone: issues.append(dict(check="Reporting scope changed", severity="warn", detail="No longer reported: " + ", ".join(metric_name(m, comp) for m in sorted(gone)) + ".", needed="Whether these figures will be reported again"))
            touched, res = import_records(store, comp, recs, ops, maps, issues, name); cid = comp["company_id"]; ps = cm.periods(store, cid)
            if new:
                ea.default_rules(store, cid, min(ps) if ps else "2000-01"); m = a.manager or (store.t["managers"][0]["manager_id"] if store.t["managers"] else None)
                if m: store.add("assignments", assignment_id=f"{cid}-AS-{len(store.rows('assignments', company_id=cid)) + 1}", company_id=cid, manager_id=m, role="Primary", **{"from": min(ps) if ps else now()[:7]})
            if first_mis and ps:
                for r in store.rows("rules", company_id=cid, origin="Default"): r["effective_from"] = min(str(r["effective_from"])[:7], min(ps))
            if not touched: report.append(dict(file=name, company=cname, result="The file contains no new or changed actual figures.", records=res)); store.log("No change", cid, "", name); continue
            pmax = max(r["period"] for r in recs if r["scope"] == "actual"); last = recompute(store, comp, min(touched), issues, a.as_of)
            if first_mis and not store.rows("priorities", company_id=cid):
                for i, k in enumerate(gr.recommend(store, comp, last[0], ps[-1], last[2])[:7], 1): store.add("priorities", priority_id=f"{cid}|{k['metric_id']}", company_id=cid, metric_id=k["metric_id"], level="Standard", order=i, unit=(last[0].defs.get(k["metric_id"]) or INPUTS.get(k["metric_id"]) or {}).get("unit"), instructions=k["why"], source="Agent recommended", active=True)
            o = arc.original(comp, p, pmax); d = ms.record(store, comp, pmax, "Original MIS", o, arc.root); d["fingerprint"] = fp
            per = store.one("periods", company_id=cid, period=pmax)
            if per: per["file_id"] = d["file_id"]
            info = outputs(store, comp, last, arc, sorted(q for q in ps if q >= min(touched)), a.reports); rv = last[3]
            store.log("MIS processed", cid, pmax, name, f"{res['new']} new, {res['restated']} restated, {res['same']} unchanged")
            report.append(dict(file=name, company=cname, new_company=new, periods=sorted(touched), records=res, status=rv["status_text"], quality=rv["quality"], headline=rv["headline"], assessment=rv["assessment"], what_changed=rv["changed"], concerns=[f"[{x['severity']}, {x['status']}] {x['headline']}" for x in rv["concerns"]], questions=rv["questions"], information_needed=rv["info"], fundraising=rv["advice"],
                               mappings_to_confirm=[l for l, m in maps.items() if m[1] in ("review", "custom")], data_issues=[i["detail"] for i in issues], calculation_check={k: (len(v) if k == "mismatches" else v) for k, v in info["calculation_check"].items()}, files={k: v for k, v in info.items() if k.startswith("review_")}))
            known[ALIAS(cname)] = cname
    done = finish(store, a.out, a); print(json.dumps(dict(results=report, **done), ensure_ascii=False, indent=1, default=str)); return store


def cmd_paste(a):
    t = Path(a.files[0]).read_text(encoding="utf-8"); import csv, tempfile
    rows = next(im.grids(text=t))[1]; f = Path(tempfile.mkdtemp()) / f"{a.company or 'Pasted'}_pasted.csv"
    with open(f, "w", newline="", encoding="utf-8") as fh: csv.writer(fh).writerows(rows)
    a.files = [str(f)]; return cmd_review(a)


# entity -> (table, whether a new record may be created)
ENT = {"manager": "managers", "assignment": "assignments", "priority": "priorities", "rule": "rules", "target": "targets", "issue": "issues", "alert": "alerts", "commitment": "commitments", "company": "companies", "thesis": "thesis", "scenario": "scenarios", "metric": "definitions"}


def merge_edits(store, doc):
    """Apply dashboard edits. A record someone else changed since the snapshot is reported as a conflict and left alone."""
    out = dict(applied=[], conflicts=[], rejected=[], skipped=[]); done = {r["detail"] for r in store.t["run_log"] if r["action"] == "Dashboard edit"}; cids, own = set(), {}
    for ed in sorted(doc["edits"], key=lambda x: x["at"]):
        if ed["id"] in done: out["skipped"].append(ed["id"]); continue
        t = ENT.get(ed["entity"]); key = ut.KEYS.get(t); v = {k: x for k, x in ed["values"].items() if t and k in ut.COLS[t]}; by = ed.get("by") or "dashboard"
        if not t: out["rejected"].append(dict(edit=ed["id"], why="Unknown record type")); continue
        if t == "scenarios": r = store.one("scenarios", company_id=ed["company_id"], key=ed["key"])
        else: r = store.one(t, **{key: ed["key"]})
        if r and ed.get("base_rev") is not None and int(r.get("rev") or 1) != int(ed["base_rev"]) and not any(x["edit_key"] == (t, ed["key"]) for x in out["applied"]):
            theirs = {k: r.get(k) for k in v if r.get(k) != v[k]}
            if theirs: out["conflicts"].append(dict(edit=ed["id"], record=ed["key"], table=ut.TABLES[t][0], yours=v, current=theirs, changed_by=r.get("updated_by"), changed_at=r.get("updated_at"))); store.log("Edit conflict", ed.get("company_id"), "", ed["id"], json.dumps(dict(yours=v, kept=theirs), ensure_ascii=False, default=str)[:2000]); continue
        try:
            if t == "definitions":
                c = store.one("companies", company_id=ed["company_id"]); xm.create(store, cm.engine(store, c), c["company_id"], v["name"], v["formula"], v.get("unit") or "count", v.get("direction") or "up", v.get("description") or "", cm.periods(store, c["company_id"]), by)
            elif t == "companies" and r:
                rename(store, r, v.pop("name", None), by)
                if v.get("record_status") == "Archived": v.setdefault("archived_on", now()[:10])
                if v: store.update(t, r, by=by, **v)
            elif t == "companies":
                x = find_company(store, v["name"])
                if x: raise ValueError(f"{v['name']} already exists as {x['company_id']}")
                store.add(t, **{**dict(aliases=v["name"], fiscal_start=SETTINGS["fiscal_year_start_month"], fundraising_started=False, record_status="Active", reporting_frequency="Monthly", expected_day=10, currency=SETTINGS["default_currency"], scale=SETTINGS["default_scale"]), **v, "company_id": ed["key"], "updated_by": by}); ea.default_rules(store, ed["key"], v.get("start") or now()[:7])
            elif t == "assignments":
                own.setdefault(ed["company_id"], cp.owner(store, ed["company_id"]))
                if r: store.update(t, r, by=by, **v)
                else: store.add(t, **{**v, "company_id": ed["company_id"], key: ed["key"], "updated_by": by})
            elif r: store.update(t, r, by=by, **v)
            else: store.add(t, **{**v, "company_id": ed.get("company_id"), **({"key": ed["key"]} if t == "scenarios" else {key: ed["key"]}), "updated_by": by})
            if t == "rules": retire_default(store, store.one("rules", rule_id=ed["key"]))
        except (FormulaError, KeyError, ValueError) as x: out["rejected"].append(dict(edit=ed["id"], why=str(x))); continue
        store.log("Dashboard edit", ed.get("company_id"), "", ed["id"], f"{t}: {ed['key']}"); out["applied"].append(dict(edit=ed["id"], record=ed["key"], edit_key=(t, ed["key"]), values=v))
        if ed.get("company_id") and (t not in ("companies", "assignments", "issues", "alerts") or t == "companies" and "fiscal_start" in v): cids.add(ed["company_id"])
    for cid, was in own.items():        # open concerns follow the company to its new manager
        for i in store.rows("issues", company_id=cid):
            if i["workflow"] != "Resolved" and i["owner"] in (was, None): i["owner"] = cp.owner(store, cid)
    return out, cids


def retire_default(store, r):
    """A manager's rule replaces the default on the same measure, from its effective date. History under the default is kept."""
    if not r or r["origin"] == "Default": return
    for d in store.rows("rules", company_id=r["company_id"], metric_id=r["metric_id"], origin="Default", method=r["method"], enabled=True): store.update("rules", d, enabled=False, effective_to=shift((r["effective_from"] or now())[:7], -1))


def cmd_merge(a):
    store = ut.Store.load(a.tracker); arc = ms.Archive(a.out); res, cids = merge_edits(store, json.loads(Path(a.files[0]).read_text(encoding="utf-8")))
    for cid in cids:
        c = store.one("companies", company_id=cid); ps = cm.periods(store, cid)
        if ps: cm.write(store, c, cm.engine(store, c), ps); last = recompute(store, c, ps[-1]); outputs(store, c, last, arc, [ps[-1]])
    done = finish(store, a.out, a); [x.pop("edit_key") for x in res["applied"]]; print(json.dumps(dict(**res, **done), ensure_ascii=False, indent=1, default=str)); return store


def cmd_apply(a):
    """Structured updates from Claude: {"companies":[..],"managers":[..],"targets":[..],"rules":[..],"priorities":[..],"commitments":[..],"thesis":[..],"claims":[..],"metrics":[..]}"""
    store = ut.Store.load(a.tracker); arc = ms.Archive(a.out); d = json.loads(Path(a.files[0]).read_text(encoding="utf-8")); out = {}
    for t in ("managers", "companies", "assignments", "priorities", "targets", "rules", "thesis", "scenarios", "settings", "connections", "facts", "exchange_log"):
        for x in d.get(t, []):
            bad = set(x) - set(ut.COLS[t])
            if bad: raise SystemExit(f"Unknown fields in {t}: {bad}")
            k = ut.KEYS.get(t)
            if t == "scenarios": r = store.one(t, company_id=x["company_id"], key=x["key"])
            elif t == "exchange_log": store.t[t].append(x); continue
            else:
                x.setdefault(k, f"{x.get('company_id')}|{x.get('metric_id') or slug(x.get('pillar') or '')}|{slug(x.get('source') or x.get('origin') or t)}" + (f"|{x['period']}" if x.get("period") else "")); r = store.one(t, **{k: x[k]})
            if t == "companies" and r and x.get("name"): rename(store, r, x["name"], a.by)
            if t == "companies" and not r:
                if find_company(store, x["name"]): raise SystemExit(f"{x['name']} already exists as {find_company(store, x['name'])['company_id']}. Nothing was changed.")
                x.update({k: v for k, v in dict(aliases=x["name"], fiscal_start=SETTINGS["fiscal_year_start_month"], fundraising_started=False, record_status="Active", reporting_frequency="Monthly", expected_day=10, currency=SETTINGS["default_currency"], scale=SETTINGS["default_scale"]).items() if k not in x}); ea.default_rules(store, x["company_id"], now()[:7])
            store.update(t, r, by=a.by, **x) if r else store.add(t, **{**x, "updated_by": a.by, **({"active": x.get("active", True)} if "active" in ut.COLS[t] else {}), **({"enabled": x.get("enabled", True)} if t == "rules" else {})})
            if t == "rules": retire_default(store, store.one("rules", rule_id=x[k]))
        out[t] = len(d.get(t, []))
    cid = d.get("company_id")
    if d.get("commitments"): out["commitments"] = tc.add(store, cid, d["commitments"], a.by)
    comp = store.one("companies", company_id=cid) if cid else None
    for m in d.get("metrics", []): mid, h, need = xm.create(store, cm.engine(store, comp), cid, m["name"], m["formula"], m["unit"], m.get("direction", "up"), m.get("description", ""), cm.periods(store, cid), a.by); out[mid] = dict(history=h, missing=need)
    if d.get("claims"): out["claims"] = cd.compare(store, comp, d["claims"])
    for c in ([comp] if comp else store.t["companies"]):
        ps = cm.periods(store, c["company_id"])
        if ps:
            cm.write(store, c, cm.engine(store, c), ps); first = ps[0] if a.rebuild else ps[-1]
            if a.rebuild:       # first-time setup only: monitoring history is generated from the first month
                for t in ("alerts", "alert_log", "issues", "reviews", "periods"): store.t[t] = [r for r in store.t[t] if r["company_id"] != c["company_id"]]
            last = recompute(store, c, first); outputs(store, c, last, arc, [p for p in ps if p >= first], a.reports)
    store.log("Records applied", cid or "", "", json.dumps({k: v for k, v in out.items() if isinstance(v, int)})); done = finish(store, a.out, a); print(json.dumps(dict(applied=out, **done), ensure_ascii=False, indent=1, default=str)); return store


def cmd_query(a):
    """Read-only questions. --find accepts conditions such as 'gross_margin streak_worse >= 3 AND revenue pct_change prev > 0'."""
    store = ut.Store.load(a.tracker); out = []
    for c in store.t["companies"]:
        cid = c["company_id"]
        if c.get("record_status") == "Archived" and not a.company: continue
        if a.company and find_company(store, a.company) is not c: continue
        if a.manager and not any(x["company_id"] == cid and x["manager_id"] == a.manager and not x["to"] for x in store.t["assignments"]): continue
        if a.sector and c["sector"] != a.sector: continue
        ps = cm.periods(store, cid)
        if not ps: continue
        e, p = cm.engine(store, c), a.period or ps[-1]; r = store.one("reviews", review_id=f"{cid}|{p}|current"); rv = json.loads(r["content"]) if r else {}
        if a.find:
            conds = []
            for s in re.split(r"\s+AND\s+", a.find):
                m = re.fullmatch(r"(\w+)(?:\s+(value|pct_change|abs_change|bps_change|streak_worse))?(?:\s+(\w+))?\s*(<=|>=|<|>)\s*(-?[\d.]+)", s.strip())
                if not m: raise SystemExit(f"Cannot read condition: {s}")
                conds.append(dict(metric_id=m[1], method=m[2] or "value", basis=m[3] or ("prev" if m[2] and "change" in m[2] else "none"), op=m[4], value=float(m[5])))
            ms_ = [ea.measure(e, x, p, store.rows("targets", company_id=cid)) for x in conds]
            if not all(v is not None and ea.OPS[x["op"]](v, x["value"]) for v, x in zip(ms_, conds)): continue
            out.append(dict(company=c["name"], period=p, manager=cp.owner(store, cid), values=dict(zip([f"{x['metric_id']} {x['method']}" for x in conds], ms_)), headline=rv.get("headline")))
        else: out.append(dict(company=c["name"], period=p, manager=cp.owner(store, cid), status=rv.get("status_text"), headline=rv.get("headline"), what_changed=rv.get("changed"), concerns=[(x["severity"], x["headline"], x["evidence"]) for x in rv.get("concerns", [])], fundraising=rv.get("advice"), questions=rv.get("questions"), commitments=[{k: x[k] for k in ("commitment", "made_on", "due", "actual", "status", "revisions")} for x in store.rows("commitments", company_id=cid)], open_alerts=[(x["severity"], x["message"], x["workflow"]) for x in store.rows("alerts", company_id=cid) if x["status"] != "Resolved" and x["workflow"] != "Resolved"], values={m: e.val(m, p) for m in (a.metrics or "").split(",") if m}, documents=[x["file_name"] for x in store.rows("documents", company_id=cid)]))
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str)); return out


def cmd_simulate(a):
    store = ut.Store.load(a.tracker); d = json.loads(Path(a.files[0]).read_text()); c = store.one("companies", company_id=d["company_id"]); r = ea.simulate(cm.engine(store, c), d, cm.periods(store, c["company_id"])[-12:], store.rows("targets", company_id=c["company_id"]), c["scale"]); print(r["text"]); return r


def cmd_brief(a):
    store = ut.Store.load(a.tracker); c = find_company(store, a.company); ps = cm.periods(store, c["company_id"]); arc = ms.Archive(a.out); r = json.loads(store.one("reviews", review_id=f"{c['company_id']}|{ps[-1]}|current")["content"]); f = arc.company(c["name"], "Meeting Notes") / f"{ms.Archive.stem(c['name'])}_Meeting_Brief_{ps[-1]}.docx"; gr.brief_docx(r, None, f); gr.to_pdf(f); print(f); return f


def cmd_snapshot(a):
    store = ut.Store.load(a.tracker); out = Path(a.out); out.mkdir(parents=True, exist_ok=True); print(snap.write(snap.snapshot(store, a.title or "Portfolio", a.manager, [find_company(store, x)["company_id"] for x in a.company.split(",")] if a.company else None, a.demo), out))


def cmd_pull(a):
    """Bring companies saved in the dashboard page into the tracker, then rebuild their files. FILES are saved listings of the page's records."""
    store = ut.Store.load(a.tracker); arc = ms.Archive(a.out); docs = {}
    def walk(x, coll=""):
        if isinstance(x, dict):
            if "id" in x and isinstance(x.get("data"), dict): docs[x["id"]] = x["data"]
            else: [walk(v) for v in x.values()]
        elif isinstance(x, list): [walk(v) for v in x]
    for f in a.files:
        t = Path(f).read_text(encoding="utf-8")
        try: walk(json.loads(t))
        except json.JSONDecodeError:
            for l in t.splitlines():
                l = l.strip().rstrip(",")
                if l.startswith("{"):
                    try: walk(json.loads(l))
                    except json.JSONDecodeError: pass
    out = []
    for cid, d in docs.items():
        if not {"v", "n", "saved_at"} <= set(d): continue
        parts = [docs.get(f"{d['v']}-{i}", {}).get("z") for i in range(int(d["n"]))]
        if None in parts: out.append(dict(company=cid, result="Incomplete: some parts of this record were not supplied")); continue
        tabs = json.loads(gzip.decompress(base64.b64decode("".join(parts)))); mine = lambda r, t: (r.get("company_id") or "") == cid if cid != "_shared" else (t in ut.SHARED or t == "run_log" and not r.get("company_id"))
        for t in ut.TABLES:
            if cid == "_shared" and t not in (*ut.SHARED, "run_log"): continue
            if t in ut.SHARED and cid != "_shared": continue
            store.t[t] = [r for r in store.t[t] if not mine(r, t)] + [{**{c: None for c in ut.COLS[t] if not (t == "priorities" and c in ("metric", "current_value"))}, **r} for r in tabs.get(t, [])]
        store.log("Page records included", "" if cid == "_shared" else cid, "", d["saved_at"]); out.append(dict(company=cid, result="Brought in", saved_at=d["saved_at"]))
    for k, d in docs.items():       # original files uploaded on the page
        if not {"name", "size", "n"} <= set(d) or "v" in d: continue
        parts = [docs.get(f"{k}-{i}", {}).get("z") for i in range(int(d["n"]))]
        if None in parts: out.append(dict(file=d["name"], result="Incomplete: some parts of this file were not supplied", company="")); continue
        f = Path(a.out) / "From dashboard" / re.sub(r"[^\w .()\-]", "_", Path(d["name"]).name); f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(base64.b64decode("".join(parts))); c = store.one("companies", company_id=d.get("company_id")); fp = fingerprint(f)
        rec = next((x for x in store.t["documents"] if x["fingerprint"] == fp and x["doc_type"] == "Original MIS"), None)
        if rec and c: arc.adopt(c); arc.put(f, arc.root / rec["folder"], rec["file_name"])
        out.append(dict(file=str(f), result="Original saved in the company folder" if rec else "Waiting to be reviewed", company=d.get("company_id") or ""))
    rebuild_files(store, arc, [x["company"] for x in out if x["result"] == "Brought in"], a.reports); store.log("Page records brought into the tracker", detail=", ".join(x["company"] for x in out))
    done = finish(store, a.out, a); print(json.dumps(dict(results=out, **done), ensure_ascii=False, indent=1)); return store


def rebuild_files(store, arc, cids, reports="latest"):
    for cid in cids:
        c = store.one("companies", company_id=cid); ps = cm.periods(store, cid) if c else []
        if not ps: continue
        e = cm.engine(store, c); rw = fr.build(store, c, e, ps[-1]); outputs(store, c, (e, rw, None, None), arc, ps, reports)


def cmd_exchange(a):
    """Preview records from a connected Artifact, or accept some of them. FILE: {"connection_id": "...", "records": [...]}. Nothing is saved without --accept all or a list of record IDs."""
    import connect_artifacts as ca
    store = ut.Store.load(a.tracker); arc = ms.Archive(a.out); d = json.loads(Path(a.files[0]).read_text(encoding="utf-8")); conn = store.one("connections", connection_id=d["connection_id"])
    if not conn: raise SystemExit("Unknown connection. Add it first.")
    if conn["status"] in ("Paused", "Disconnected"): raise SystemExit(f"This connection is {conn['status'].lower()}. Nothing was exchanged.")
    items = ca.reconcile(store, conn, d["records"], lambda c: cm.engine(store, c)); want = {x.strip() for x in a.accept.split(",") if x.strip()}
    if not want: print(json.dumps(dict(preview=items), ensure_ascii=False, indent=1, default=str)); return items
    take = [i for i in items if i["action"] in ("add", "change", "dispute") and ("all" in want and i["action"] != "dispute" or i["record"]["id"] in want)]
    if not str(conn.get("method") or "").startswith("Direct"): store.update("connections", conn, by=a.by, status="Manual sync", method="Through Claude")
    cids = ca.accept(store, conn, take, a.by, items)
    for cid in cids:
        c = store.one("companies", company_id=cid); ps = cm.periods(store, cid)
        if ps: last = recompute(store, c, ps[-1]); outputs(store, c, last, arc, [ps[-1]])
    done = finish(store, a.out, a); print(json.dumps(dict(accepted=[i["record"]["id"] for i in take], left=[(i["record"]["id"], i["action"], i["why"]) for i in items if i not in take], **done), ensure_ascii=False, indent=1, default=str)); return store


def cmd_dashboard(a):
    """Build the folder to publish as the dashboard Artifact: index.html, data.json (the portfolio, or a blank one) and demo.json."""
    store = ut.Store.load(a.tracker) if a.tracker else ut.Store(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True); root = Path(__file__).resolve().parent.parent / "assets"
    (out / "index.html").write_text(snap.page(), encoding="utf-8"); (out / "data.json").write_text(json.dumps(snap.snapshot(store, a.title or "My portfolio", demo=a.demo), ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8"); shutil.copy2(root / "demo.json", out / "demo.json")
    if a.companion:  # a sample Artifact that answers only the dashboard named here, to try a direct connection
        (out / "companion").mkdir(exist_ok=True); (out / "companion/index.html").write_text((root / "connected_artifact_template.html").read_text(encoding="utf-8").replace("/*CONNECT*/", (root / "connect.js").read_text(encoding="utf-8")).replace("/*ALLOW*/", json.dumps(a.companion)), encoding="utf-8")
    print(json.dumps(dict(publish=[str(out / f) for f in ("index.html", "data.json", "demo.json")], capabilities={"db": {}, "downloads": {}}))); return out


def cmd_files(a):
    """Rebuild Word, PDF and calculation files from the tracker without changing any record."""
    store = ut.Store.load(a.tracker); arc = ms.Archive(a.out); cids = [find_company(store, a.company)["company_id"]] if a.company else [c["company_id"] for c in store.t["companies"]]; rebuild_files(store, arc, cids, a.reports); done = finish(store, a.out, a); print(json.dumps(done, indent=1)); return store


def cmd_blank(a):
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); s = ut.Store()
    for i, n in enumerate(SETTINGS["demo_managers"] if a.sample_managers else []): s.add("managers", manager_id="PM-" + "ABC"[i], name=n, role="Portfolio manager", notify_mode="Dashboard only", active=True, updated_by="setup")
    s.save(out / "Portfolio_Tracker_Blank.xlsx"); snap.write(snap.snapshot(s, "New portfolio"), out)
    import openpyxl, datetime as dt
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Calculator"; ps = [shift(a.start or "2026-03", i) for i in range(25)]; comp = dict(currency="INR", scale="lakh"); ids = [m for m in INPUTS]; gr.calc_sheet(ws, comp, DEFS, ids, {}, ps, 100000, "Core calculations without Claude (Google Sheets or Excel)", True)
    ws["A2"] = "Fill the yellow cells. The first month column is for opening balances (cash and receivables only). Percentages in points: 48 means 48%."; wb.save(out / "Core_Calculator.xlsx"); ut.cache_values(out / "Core_Calculator.xlsx"); print(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__); sp = ap.add_subparsers(dest="cmd", required=True)
    for n, fn in dict(review=cmd_review, paste=cmd_paste, merge=cmd_merge, apply=cmd_apply, query=cmd_query, simulate=cmd_simulate, brief=cmd_brief, snapshot=cmd_snapshot, blank=cmd_blank, pull=cmd_pull, files=cmd_files, exchange=cmd_exchange, dashboard=cmd_dashboard).items():
        s = sp.add_parser(n); s.set_defaults(fn=fn)
        if n in ("review", "paste", "merge", "apply", "simulate", "pull", "exchange"): s.add_argument("files", nargs="+")
        for o in ("tracker", "out", "company", "manager", "name", "as-of", "title", "by", "period", "find", "sector", "metrics", "description", "stage", "start"): s.add_argument("--" + o, default={"out": "output", "by": "Claude"}.get(o))
        s.add_argument("--reports", default="latest", choices=["latest", "all"]); s.add_argument("--demo", action="store_true"); s.add_argument("--rebuild", action="store_true"); s.add_argument("--sample-managers", action="store_true"); s.add_argument("--accept", default=""); s.add_argument("--companion", default="", help="dashboard link or ID")
    a = ap.parse_args(argv); return a.fn(a)


if __name__ == "__main__": main()
