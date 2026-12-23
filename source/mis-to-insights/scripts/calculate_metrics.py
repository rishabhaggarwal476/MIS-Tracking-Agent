"""Builds the engine from stored records and writes calculated metrics with their formula inputs."""
from core import DEFS, INPUTS, SETTINGS, Engine, metric_name, names_in, now, quarter_months, shift, fy
from custom_metrics import company_defs


def reported(store, cid, scope="actual"):
    d = {}
    for r in store.t["metrics"]:
        if r["company_id"] == cid and r["scope"] == scope and r["is_current"] in (True, "TRUE") and r["kind"] in ("Reported", "Opening", "Adjusted"): d.setdefault(r["metric_id"], {})[r["period"]] = float(r["value"])
    return d


def engine(store, comp, scope="actual"):
    return Engine(reported(store, comp["company_id"], scope), company_defs(store, comp["company_id"]), SETTINGS["scales"][comp["scale"]])


def periods(store, cid):
    return sorted({r["period"] for r in store.t["metrics"] if r["company_id"] == cid and r["scope"] == "actual" and r["kind"] == "Reported"})


def quarterly(e, end, start=4):
    """Re-base inputs to quarters: flows summed, balances closing, ratios weighted by revenue. Margins then recompute from totals."""
    q = {}
    for mid, vals in e.inputs.items():
        k = INPUTS.get(mid, {}).get("kind", "flow")
        for off in (0, -3, -6, -12, -15):
            ms = quarter_months(shift(end, off), start); xs = [vals.get(m) for m in ms]
            if k == "stock": v = xs[-1]
            elif None in xs: v = None
            elif k == "flow": v = sum(xs)
            else:
                rv = [e.inputs.get("revenue", {}).get(m) for m in ms]
                v = None if None in rv or not sum(rv) else sum(a * b for a, b in zip(xs, rv)) / sum(rv)
            if v is not None: q.setdefault(mid, {})[ms[-1]] = v
        if k == "stock":                                             # opening balance of the first reported quarter
            o = shift(quarter_months(end, start)[0], -1)
            if o in vals: q.setdefault(mid, {})[o] = vals[o]
    return Engine(q, e.defs, e.cu, step=3)


def write(store, comp, e, ps):
    """Store every metric the data supports. A changed result creates a new revision; the old one is kept."""
    cid, idx, n = comp["company_id"], {}, 0
    for r in store.t["metrics"]:
        if r["company_id"] == cid and r["kind"] == "Calculated" and r["is_current"] in (True, "TRUE"): idx[(r["period"], r["metric_id"])] = r
    for p in ps:
        for mid, d in e.defs.items():
            v = e.val(mid, p); old = idx.get((p, mid))
            if v is None and old is None: continue
            if old and v is not None and abs(float(old["value"]) - v) < 1e-9: continue
            if old: retire(old)
            if v is None: continue
            src = "; ".join(f"{k}={e.val(k, p):g}" for k in sorted(names_in(d["formula"])) if e.val(k, p) is not None)
            store.t["metrics"].append(dict(key=f"{cid}|{p}|{mid}|actual", company_id=cid, period=p, metric_id=mid, scope="actual", revision=int(old["revision"]) + 1 if old else 1, is_current=True, kind="Calculated", value=v, unit=d["unit"], source=f"Formula: {d['formula']}", inputs=src, created_at=now())); n += 1
    have = {r["metric_id"] for r in store.rows("definitions", company_id=cid)}
    for mid, d in e.defs.items():
        if mid not in have and any(e.val(mid, p) is not None for p in ps):
            store.add("definitions", definition_id=f"{cid}|{mid}", company_id=cid, metric_id=mid, name=metric_name(mid, comp, e.defs), category=d["cat"], unit=d["unit"], direction=d["dir"], formula=" " + d["formula"], description=d["desc"], note=d.get("note", ""), origin="Standard", active=True)
    for mid in e.inputs:
        if mid not in have:
            d = INPUTS.get(mid, {}); store.add("definitions", definition_id=f"{cid}|{mid}", company_id=cid, metric_id=mid, name=metric_name(mid, comp), category="Reported", unit=d.get("unit", "count"), direction=d.get("dir", "neutral"), formula="Reported by the company", description="As reported in the MIS", note="", origin="Reported", active=True)
    return n


def retire(r):
    r["is_current"] = False; r["key"] += f"|r{r['revision']}"


def discover(store, comp, e, ps):
    """Suggest metrics for variables outside the dictionary. Only ratios with an economic meaning are proposed."""
    out = []; have = {str(r["formula"]).strip() for r in store.rows("definitions", company_id=comp["company_id"])}
    for mid in sorted(m for m in e.inputs if m.startswith("x_")):
        n = metric_name(mid); vs = [e.val(mid, p) for p in ps]; vs = [v for v in vs if v is not None]
        if not vs or min(vs) <= 0: continue
        t = [(f"Revenue per {n.lower()}", f"revenue*cu/{mid}", "unit_money")] if e.val("revenue", ps[-1]) is not None else []
        if e.val("volume", ps[-1]) is not None: t.append((f"Output per {n.lower()}", f"volume/{mid}", "count"))
        out += [dict(name=a, formula=b, unit=u, why=f"{n} is reported but not covered by the standard dictionary") for a, b, u in t if b not in have]
    return out[:8]
