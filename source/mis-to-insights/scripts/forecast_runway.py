"""Monthly cash scenarios and fundraising dates. Uncommitted financing is never counted."""
import json
from core import SCENARIO, gap, label, shift

DEFAULTS = {**{k: v for k, v in SCENARIO["base"].items()}, **SCENARIO["downside"], **{"fund_" + k: v for k, v in SCENARIO["fundraising"].items()}}


def assumptions(store, cid):
    a = dict(DEFAULTS)
    for r in store.rows("scenarios", company_id=cid):
        if r["value"] not in (None, ""): a[r["key"]] = float(r["value"])
    return a


def starting_point(e, p):
    """Base-case drivers from what is known at period p. Returns None when the data cannot support a forecast."""
    v = lambda m: e.val(m, p)
    cash, rev, gp, opex, avg = v("available_cash"), v("revenue"), v("gross_profit"), v("opex"), v("avg_burn_3m")
    if cash is None or avg is None: return None
    s = dict(cash=cash, avg_burn=avg, top=(v("top_customer_pct") or 0) / 100, method="burn")
    rate, n = 0, 0
    cs = [(e.val("collections", shift(p, -i)), e.val("revenue", shift(p, -i))) for i in range(3)]; cs = [c for c in cs if None not in c]
    if rev and None not in (gp, opex) and cs:
        s.update(method="operating", revenue=rev, margin=gp / rev, opex=opex, rate=sum(c[0] for c in cs) / sum(c[1] for c in cs), rate_months=len(cs))
        gaps = [g for i in range(3) if (g := e.val("cash_bridge_gap", shift(p, -i))) is not None]; g = sum(gaps) / len(gaps) if gaps else 0
        s["other"] = g if abs(g) > 0.05 * abs(avg) else 0          # persistent unexplained cash movement is carried forward
    return s


def simulate(s, a, kind="base"):
    """Project month by month. kind: base, delay (timing only), churn (permanent), shock (revenue and margin)."""
    H = int(SCENARIO["horizon_months"]); cash = s["cash"]; path, deferred = [], []
    committed = a.get("fund_committed_financing", 0); cash += committed
    for i in range(1, H + 1):
        if s["method"] == "burn":
            out, col, exp = s["avg_burn"] * (1.2 if kind != "base" else 1), None, None
        else:
            rev = s["revenue"] * (1 + a["revenue_growth_pct"] / 100) ** i; m = s["margin"] + a["margin_change_pp"] / 100; opex = s["opex"] * (1 + a["opex_growth_pct"] / 100) ** i
            cogs = rev * (1 - m); col = rev * s["rate"]
            if kind == "delay":                                    # the customer's receipts move later; nothing is lost
                due = col * s["top"]; deferred.append(due); k = int(a["delay_months"]); col = col - due + (deferred[i - 1 - k] if i > k else 0)
            if kind == "churn":
                lost = rev * s["top"]; cogs -= lost * (1 - m) * a["avoidable_cogs_pct"] / 100; col = (rev - lost) * s["rate"]
            if kind == "shock":
                r2 = rev * (1 - a["revenue_shock_pct"] / 100); cogs = r2 * (1 - m + a["margin_shock_pp"] / 100); col = r2 * s["rate"]
            exp = cogs + opex + a["capex_monthly"] - s["other"]; out = exp - col
        path.append(dict(i=i, open=cash, collections=col, expenditure=exp, burn=out, close=cash - out)); cash -= out
    run = None
    for r in path:
        if r["close"] < 0 and r["burn"] > 0: run = r["i"] - 1 + r["open"] / r["burn"]; break
    return path, run


def month_at(p, x):
    """Calendar month in which x months after the end of period p falls."""
    return shift(p, int(x // 1) + 1)


def build(store, comp, e, p):
    s = starting_point(e, p)
    if not s: return None
    a = assumptions(store, comp["company_id"]); return summarise(s, a, p)


def summarise(s, a, p):
    if s["method"] == "burn": kinds = {"base": "Base case", "shock": "Downside: burn 20% higher"}
    elif s["top"] * 100 >= a["concentration_trigger_pct"]: kinds = {"base": "Base case", "delay": f"Downside: largest customer pays {a['delay_months'] * 30:.0f} days late", "churn": "Downside: largest customer leaves"}
    else: kinds = {"base": "Base case", "shock": f"Downside: revenue {a['revenue_shock_pct']:.0f}% lower and margin {a['margin_shock_pp']:.0f} points lower"}
    out = {}
    base_path, _ = simulate(s, a, "base"); base_burn = sum(r["burn"] for r in base_path[:3]) / 3; buf = max(base_burn, 0) * a["fund_buffer_months"]
    for k, name in kinds.items():
        path, run = simulate(s, a, k); burn = sum(r["burn"] for r in path[:3]) / 3
        r = dict(kind=k, name=name, opening=path[0]["open"], collections=None if path[0]["collections"] is None else sum(x["collections"] for x in path[:3]) / 3, expenditure=None if path[0]["expenditure"] is None else sum(x["expenditure"] for x in path[:3]) / 3,
                 burn=burn, runway=run, cash_out=month_at(p, run) if run is not None else None, buffer=buf, path=[round(x["close"], 2) for x in path])
        r["buffer_breach"] = next((shift(p, x["i"]) for x in path if x["close"] < buf), None) if buf > 0 else None
        if path[0]["open"] < buf: r["buffer_breach"] = p
        if run is not None:
            r["recommended"] = month_at(p, run - a["fund_duration_months"] - a["fund_buffer_months"]); r["latest"] = month_at(p, run - a["fund_duration_months"] - a["fund_contingency_months"])
            r["months_to_latest"] = gap(p, r["latest"])
        for h in (18, 24):
            need = sum(x["burn"] for x in path[:h]) + buf - path[0]["open"]; r[f"capital_{h}"] = max(need, 0)
        out[k] = r
    down = min((v for k, v in out.items() if k != "base"), key=lambda r: r["runway"] if r["runway"] is not None else 999)
    b = out["base"]
    if b["runway"] is None: adv, urg = "No fundraising is needed to fund operations on the base case.", "None"
    elif b["latest"] <= p: adv, urg = f"Start fundraising now. On current figures the recommended start was {label(b['recommended'])} and the latest sensible start was {label(b['latest'])}.", "Immediate"
    elif b["recommended"] <= p: adv, urg = f"Start fundraising now. The recommended date ({label(b['recommended'])}) has passed; the latest sensible start is {label(b['latest'])}.", "Within 3 months"
    else: adv, urg = f"Start fundraising by {label(b['recommended'])}, and no later than {label(b['latest'])}.", "Within 6 months" if gap(p, b["recommended"]) <= 6 else "Later"
    return dict(period=p, start=s, assumptions=a, scenarios=out, downside=down["kind"], advice=adv, urgency=urg)


def save_rows(store, comp, r):
    cid = comp["company_id"]; store.t["runway"] = [x for x in store.t["runway"] if not (x["company_id"] == cid and x["period"] == r["period"])]
    for k, x in r["scenarios"].items():
        store.t["runway"].append(dict(company_id=cid, period=r["period"], scenario=x["name"], headline=k == r["downside"] or k == "base", opening_cash=x["opening"], collections=x["collections"], expenditure=x["expenditure"], avg_burn=x["burn"], runway_months=x["runway"], cash_out=x["cash_out"],
                                 buffer_breach=x["buffer_breach"], recommended_start=x.get("recommended"), latest_start=x.get("latest"), capital_18m=x["capital_18"], capital_24m=x["capital_24"], detail=json.dumps(dict(path=x["path"], start=r["start"], urgency=r["urgency"], advice=r["advice"], kind=k))))
