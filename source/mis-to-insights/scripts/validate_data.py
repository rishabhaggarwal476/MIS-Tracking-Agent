"""Data checks and reconciliations. Reported figures are never corrected; differences are recorded."""
from core import SETTINGS, THRESHOLDS, fmt, label, metric_name, now, shift

M = THRESHOLDS["materiality"]


def run(store, comp, e, p, extra=()):
    cid = comp["company_id"]; s = SETTINGS["symbols"].get(comp["currency"], ""); F = lambda v, u="money": fmt(v, u, s, comp["scale"]); V = lambda m, q=p: e.val(m, q); out = []

    def add(check, status, diff, detail, implication="", needed=""):
        out.append(dict(company_id=cid, period=p, check=check, status=status, difference=diff, detail=detail, implication=implication, needed=needed, created_at=now()))
    for i in extra:
        if i.get("period", p) == p: add(i["check"], {"fail": "Review", "warn": "Review", "info": "Note"}[i["severity"]], i.get("diff"), i["detail"], i.get("implication", "The affected value is excluded; everything else was processed." if i["severity"] != "info" else ""), i.get("needed", ""))
    for m in ("revenue", "cash"):
        if V(m) is None: add("Core figure missing", "Insufficient", None, f"{metric_name(m)} is not available for {label(p)}.", "Growth, burn or runway cannot be calculated.", metric_name(m))
    pairs = [("gross_profit_rep", "gross_profit", "Gross profit"), ("ebitda_rep", "ebitda", "EBITDA"), ("ebit_rep", "ebit", "EBIT")]
    tested = 0
    for rep, calc, n in pairs:
        a, b = V(rep), V(calc)
        if a is None or b is None: continue
        if calc == "gross_profit" and V("cogs") is None and V("gross_margin_rep") is None or calc == "ebitda" and (V("opex") is None or V("gross_profit") is None): continue
        tested += 1; d = a - b
        if abs(d) > max(abs(a) * M["reconciliation_pct"] / 100, 0.01): add(f"{n}: reported against calculated", "Review", d, f"Reported {F(a)}; calculated {F(b)} from its components.", "Margins and profitability may rest on a different definition or an error.", f"Breakdown of {n} as reported")
        else: add(f"{n}: reported against calculated", "Pass", d, f"Reported {F(a)} agrees with the calculated figure.")
    a, b = V("gross_margin_rep"), V("gross_margin")
    if a is not None and V("cogs") is not None and b is not None:
        add("Gross margin: reported against calculated", "Review" if abs(a - b) > 1 else "Pass", a - b, f"Reported {F(a, 'pct')}; calculated {F(b, 'pct')}.", "The company may define COGS differently." if abs(a - b) > 1 else "", "COGS definition" if abs(a - b) > 1 else "")
    elif a is not None: add("Gross margin source", "Note", None, "Gross margin is as reported. COGS was not supplied, so it cannot be recalculated independently.", "Gross profit depends on the reported margin.", "Cost of goods sold by component")
    a, b = V("collections_rep"), V("receivables")
    if a is not None and b is not None and V("receivables", shift(p, -1)) is not None and V("revenue") is not None:
        c = V("receivables", shift(p, -1)) + V("revenue") - b; d = a - c
        add("Collections: reported against receivables movement", "Review" if abs(d) > V("revenue") * .05 else "Pass", d, f"Reported {F(a)}; receivables movement implies {F(c)}.", "Write-offs, advances or taxes may sit in receivables." if abs(d) > V("revenue") * .05 else "", "Receivables roll-forward" if abs(d) > V("revenue") * .05 else "")
    g, burn = V("cash_bridge_gap"), V("burn_ex_financing")
    if g is not None and burn is not None:
        bad = abs(g) > max(abs(burn) * M["reconciliation_pct"] / 100, 0.5 if comp["scale"] == "lakh" else abs(V("revenue") or 0) * .02)
        if bad and V("equity_inflow") is None and g > 0 and g > 3 * abs(V("revenue") or 0): imp, need = "This looks like a financing inflow that the MIS does not label. Burn and runway are unreliable until it is confirmed.", "Bank statement and details of equity or debt received"
        else: imp, need = ("Cash moved for reasons the operating figures do not explain." if bad else ""), ("Cash flow statement showing capex, tax, deposits, debt and supplier payments" if bad else "")
        add("Operating result against cash movement", "Review" if bad else "Pass", g, f"Operating result adjusted for working capital explains the cash movement to within {F(abs(g))}." if not bad else f"{F(abs(g))} of cash movement is unexplained (burn {F(burn)}).", imp, need)
    a, l, q = V("total_assets"), V("total_liabilities"), V("equity")
    if None not in (a, l, q): add("Balance sheet", "Review" if abs(a - l - q) > abs(a) * .005 else "Pass", a - l - q, f"Assets {F(a)}; liabilities plus equity {F(l + q)}.", "The balance sheet does not balance." if abs(a - l - q) > abs(a) * .005 else "", "Corrected balance sheet" if abs(a - l - q) > abs(a) * .005 else "")
    for m in ("revenue", "cash", "opex_rep", "receivables"):
        x, y = V(m), V(m, shift(p, -1))
        if x and y and x > 0 and y > 0 and m != "receivables" and (x / y > M["unit_jump_multiple"] or y / x > M["unit_jump_multiple"]): add("Possible unit change", "Review", x - y, f"{metric_name(m)} moved from {F(y)} to {F(x)}.", "The upload may use a different unit from earlier months.", "Confirmation of the reporting unit")
        if x is not None and y is not None and x * y < 0: add("Sign change", "Review", x - y, f"{metric_name(m)} changed sign from {F(y)} to {F(x)}.", "The company may have changed its sign convention.", "Sign convention")
    prev = [r["period"] for r in store.rows("periods", company_id=cid) if r["period"] < p]
    if prev and shift(max(prev), 1) != p: add("Missing month", "Review", None, f"No MIS is stored between {label(max(prev))} and {label(p)}.", "Month-on-month figures are blank for this period.", "MIS for the missing months")
    st = "Insufficient data" if any(x["status"] == "Insufficient" for x in out) else "Review required" if any(x["status"] == "Review" for x in out) else "Verified"
    keep = {"Restated figure", "Opening balance"}
    store.t["quality"] = [x for x in store.t["quality"] if not (x["company_id"] == cid and x["period"] == p and x["check"] not in keep)] + out
    if st == "Verified" and any(x["company_id"] == cid and x["period"] == p and x["status"] == "Review" for x in store.t["quality"]): st = "Review required"
    return st
