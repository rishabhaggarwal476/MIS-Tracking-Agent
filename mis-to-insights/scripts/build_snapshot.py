"""Dashboard snapshot: a portable JSON of one authorised tracker, and the single-file dashboard."""
import base64, gzip, json
import update_tracker as ut
from core import DEFS, INPUTS, METRICS_CFG, ROOT, SCENARIO, SETTINGS, SECTORS, THRESHOLDS, now, shift, metric_name
from calculate_metrics import engine, periods, discover
from forecast_runway import DEFAULTS
from evaluate_alerts import yes
from monitor_targets import track


def pack(tables):
    return base64.b64encode(gzip.compress(json.dumps(tables, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8"), 9, mtime=0)).decode()


def state(store, ids, scoped=False):
    """Every record of each company, compressed, so the dashboard page can process a new MIS by itself."""
    per = {cid: {t: rows for t in ut.TABLES if t not in ut.SHARED and (rows := [{k: v for k, v in r.items() if v is not None} for r in store.rows(t, company_id=cid)])} for cid in ids}
    return dict(shared=pack(dict({t: ([] if scoped and t != "managers" else store.t[t][-500:]) for t in ut.SHARED}, run_log=[r for r in store.t["run_log"] if not r["company_id"]][-200:])), companies={c: pack(t) for c, t in per.items()}, pulled={r["company_id"] or "_shared": r["detail"] for r in store.t["run_log"] if r["action"] == "Page records included"})


def full_config():
    return dict(settings=SETTINGS, inputs=INPUTS, metrics=DEFS, sectors=SECTORS["sectors"], core_priority=SECTORS["core_priority"], thresholds=THRESHOLDS, scenario=SCENARIO, defaults=DEFAULTS, tables={t: [v[0], v[1]] for t, v in ut.TABLES.items()}, choices=ut.CHOICES, setup=ut.SETUP)


def snapshot(store, title="Portfolio", manager=None, companies=None, demo=False):
    """Scope with manager or companies to give each reader only what they may see."""
    cur = {a["company_id"] for a in store.t["assignments"] if a["manager_id"] == manager and not a["to"]} if manager else None
    cos = [c for c in store.t["companies"] if (cur is None or c["company_id"] in cur) and (not companies or c["company_id"] in companies)]; ids = {c["company_id"] for c in cos}; out = []
    keep = lambda t, cid, drop=(): [{k: v for k, v in r.items() if k not in drop} for r in store.rows(t, company_id=cid)]
    for c in cos:
        cid = c["company_id"]; e = engine(store, c); ps = periods(store, cid); allp = sorted({p for m in e.inputs.values() for p in m}); vals, src = {}, {}
        for m in list(e.inputs) + list(e.defs):
            xs = {p: round(v, 6) for p in allp if (v := e.val(m, p)) is not None and (m in e.inputs or p in ps)}
            if xs: vals[m] = xs
        for r in store.rows("metrics", company_id=cid):
            if r["kind"] in ("Reported", "Opening") and yes(r["is_current"]) and r["scope"] == "actual": src.setdefault(r["metric_id"], {})[r["period"]] = r["source"]
        defs = {m: {**{k: d.get(k) for k in ("cat", "unit", "dir", "formula", "desc", "note", "custom", "monthly") if d.get(k)}, "name": metric_name(m, c, e.defs)} for m, d in e.defs.items() if m in vals or d.get("custom")}
        defs.update({m: dict(cat="Reported", unit=INPUTS.get(m, {}).get("unit", "count"), dir=INPUTS.get(m, {}).get("dir", "neutral"), desc="As reported in the MIS", name=metric_name(m, c)) for m in e.inputs if m in vals})
        rest = [r for r in store.rows("metrics", company_id=cid) if not yes(r["is_current"]) and r["kind"] == "Reported"]
        out.append(dict(company=c, periods=ps, values=vals, inputs=sorted(m for m in e.inputs), sources=src, defs=defs, reviews=[{**{k: r[k] for k in ("review_id", "period", "revision", "is_current", "label", "created_at")}, "content": json.loads(r["content"])} for r in store.rows("reviews", company_id=cid)],
                        priorities=keep("priorities", cid), issues=keep("issues", cid), targets=keep("targets", cid), tracked=[{k: v for k, v in t.items() if k not in ("rev", "updated_by")} for t in track(store, c, e, ps[-1])] if ps else [], rules=keep("rules", cid), alerts=keep("alerts", cid), alert_log=keep("alert_log", cid), commitments=keep("commitments", cid), scenarios=keep("scenarios", cid),
                        runway=keep("runway", cid), thesis=keep("thesis", cid), facts=keep("facts", cid), outgoing=keep("outgoing", cid), claims=keep("claims", cid), quality=keep("quality", cid), documents=keep("documents", cid), mappings=keep("mappings", cid), restated=[dict(metric_id=r["metric_id"], period=r["period"], value=r["value"], revision=r["revision"], source=r["source"]) for r in rest], suggestions=discover(store, c, e, ps) if ps else []))
    return dict(app="MIS-to-Insights", schema=1, title=title, demo=demo, generated_at=now(), scope=manager or "All companies", managers=store.t["managers"], applied_edits=[r["detail"] for r in store.t["run_log"] if r["action"] == "Dashboard edit"], assignments=[a for a in store.t["assignments"] if a["company_id"] in ids], companies=out, state=state(store, [c["company_id"] for c in cos], bool(cur is not None or companies)), **{t: ([] if cur is not None or companies else store.t[t]) for t in ("connections", "exchange_log", "settings")},
                config=dict(scales=SETTINGS["scales"], symbols=SETTINGS["symbols"], assumptions=DEFAULTS, horizon=SCENARIO["horizon_months"], default_rules=THRESHOLDS["defaults"], sectors={k: v["name"] for k, v in SECTORS["sectors"].items()}, full=full_config()))


def page():
    """The dashboard page with its engines in place and no data."""
    A = ROOT / "assets"; return (A / "dashboard.html").read_text(encoding="utf-8").replace("/*ENGINE*/", "\n".join((A / f).read_text(encoding="utf-8") for f in ("engine.js", "workflow.js", "connect.js")))


def write(snap, folder):
    """Writes the snapshot, plus a dashboard page with the snapshot inside it."""
    js = json.dumps(snap, ensure_ascii=False, separators=(",", ":"), default=str); (folder / "dashboard_snapshot.json").write_text(js, encoding="utf-8")
    demo = ROOT / "assets" / "demo.json"
    if (ROOT / "assets" / "dashboard.html").exists():
        h = page().replace('<script type="application/json" id="demo">null</script>', '<script type="application/json" id="demo">' + (demo.read_text(encoding="utf-8").replace("<", "\\u003c") if demo.exists() else "null") + "</script>").replace('<script type="application/json" id="snapshot">null</script>', '<script type="application/json" id="snapshot">' + js.replace("<", "\\u003c") + "</script>")
        (folder / "MIS-to-Insights_Dashboard.html").write_text(h, encoding="utf-8")
    return folder / "dashboard_snapshot.json"
