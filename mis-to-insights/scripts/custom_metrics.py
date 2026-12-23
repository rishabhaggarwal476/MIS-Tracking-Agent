"""Custom metrics written by managers. Formulas are validated before they are saved and recalculated every period."""
from core import DEFS, INPUTS, FormulaError, names_in, slug

MONEY_SCALES = {"thousand": 1e3, "lakh": 1e5, "crore": 1e7, "million": 1e6, "billion": 1e9, "unit": 1, "₹": 1, "₹ thousand": 1e3, "₹ lakh": 1e5, "₹ crore": 1e7}


def company_defs(store, cid):
    d = dict(DEFS)
    for r in store.rows("definitions", company_id=cid):
        if r["origin"] == "Custom" and r["active"] not in (False, "FALSE"):
            d[r["metric_id"]] = dict(name=r["name"], cat=r["category"] or "Custom", unit=r["unit"], dir=r["direction"] or "up", formula=str(r["formula"]).strip(), desc=r["description"] or "", note=r["note"] or "", custom=True)
    return d


def check(engine, formula, periods):
    """Validate a formula and return its history, or say what is missing."""
    unknown = [n for n in names_in(formula) if n not in engine.defs and n not in engine.inputs and n not in INPUTS]
    if unknown: raise FormulaError("Unknown metric: " + ", ".join(sorted(unknown)))
    need = sorted({m for n in names_in(formula) for m in (engine.missing(n, periods[-1]) if engine.val(n, periods[-1]) is None else ())}) if periods else []
    return {p: engine.expr(formula, p) for p in periods}, need


def create(store, engine, cid, name, formula, unit, direction="up", description="", periods=(), by="agent"):
    mid = "c_" + slug(name)
    if formula and mid in names_in(formula): raise FormulaError("A metric cannot refer to itself")
    hist, need = check(engine, formula, list(periods))
    row = store.one("definitions", company_id=cid, metric_id=mid)
    kw = dict(name=name, category="Custom", unit=unit, direction=direction, formula=formula, description=description or name, note="", origin="Custom", active=True)
    if row: store.update("definitions", row, by=by, **kw)
    else: store.add("definitions", definition_id=f"{cid}|{mid}", company_id=cid, metric_id=mid, updated_by=by, **kw)
    return mid, hist, need
