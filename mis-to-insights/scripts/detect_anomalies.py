"""Finds material concerns and positive developments by reading metrics together. Numbers come from the engine; causes are framed as questions."""
from core import SETTINGS, fmt, label, metric_name, plural, shift

SEV = {"Critical": 3, "High": 2, "Medium": 1}


class Ctx:
    def __init__(s, store, comp, e, p, runway=None, tracked=()):
        s.store, s.comp, s.e, s.p, s.rw, s.tracked = store, comp, e, p, runway, tracked; s.sym = SETTINGS["symbols"].get(comp["currency"], comp["currency"] + " ")
        s.v, s.vs, s.s = comp.get("volume_noun") or "unit", plural(comp.get("volume_noun") or "unit"), comp.get("sites_noun") or "site"

    def V(s, m, n=0): return s.e.val(m, shift(s.p, -n))
    def F(s, m, n=0): return s.fv(s.V(m, n), m)
    def fv(s, v, m="revenue"):
        from core import INPUTS
        return fmt(v, (s.e.defs.get(m) or INPUTS.get(m) or {}).get("unit", "count"), s.sym, s.comp["scale"])
    def M(s, n=0): return label(shift(s.p, -n))

    def back(s, m, most=5):
        """Oldest available point within the look-back window."""
        n = 0
        if s.V(m) is None: return 0
        for i in range(1, most + 1):
            if s.V(m, i) is None: break
            n = i
        return n


def concerns(c):
    V, F, M, out = c.V, c.F, c.M, []

    def add(t, sev, metric, head, ev, imp, act, q, need, impact=None, related=()):
        out.append(dict(type=t, severity=sev, metric=metric, related=[metric, *related], headline=head, evidence=ev, implication=imp, action=act, question=q, needed=need, impact=impact, value=V(metric)))
    r = V("runway")
    if r is not None and r < 12:
        b = c.rw["scenarios"]["base"] if c.rw else None; d = c.rw["scenarios"][c.rw["downside"]] if c.rw else None
        add("liquidity", "Critical" if r < 6 else "High", "runway", f"Cash covers {r:.1f} months at the current burn",
            f"Cash is {F('cash')}. Average burn over {min(3, c.back('burn_ex_financing') + 1)} month{'s' if c.back('burn_ex_financing') else ''} is {F('avg_burn_3m')} a month." + (f" The base case runs out of cash in {label(b['cash_out'])}" + (f" and the downside in {label(d['cash_out'])}." if d["cash_out"] != b["cash_out"] else "; the downside brings this forward by " + f"{(b['runway'] - d['runway']) * 30:.0f} days.") if b and b["runway"] is not None and d["runway"] is not None else ""),
            f"A raise that takes {c.rw['assumptions']['fund_duration_months']:.0f} months would close after the cash runs out." if b and b["runway"] is not None and b["runway"] < c.rw["assumptions"]["fund_duration_months"] else "The company needs a financing plan before negotiating leverage weakens.",
            c.rw["advice"] if c.rw else "Agree a financing plan.",
            f"Cash moved from {F('cash', 1)} to {F('cash')} in {M()}, which covers about {r:.1f} months at the average burn. What stage has the fundraise reached, and which costs could be deferred if it takes longer than planned?",
            ["Updated 12-month cash flow forecast", "Fundraising status with investor pipeline"], f"{c.fv(b['capital_18'], 'cash')} needed to fund 18 months at the base-case burn, including the liquidity buffer" if b else None, ("cash", "avg_burn_3m", "burn_ex_financing"))
    x, n = V("collection_rate"), c.back("collection_rate")
    if x is not None and x < 85:
        g = V("receivables_to_revenue_growth"); below = V("revenue") - V("collections")
        k = max(c.back("receivables"), 1)
        add("collections", "Critical" if x < 65 else "High", "collection_rate", f"Only {F('collection_rate')} of revenue was collected",
            f"Estimated collections were {F('collections')} against revenue of {F('revenue')}. " + (f"The rate was {F('collection_rate', n)} in {M(n)}. " if n else "") + f"Receivables rose from {F('receivables', k)} to {F('receivables')} since {M(k)}.",
            "Reported growth is adding to receivables rather than cash." + (f" Receivable days are {F('receivable_days')} on one month of sales but {F('receivable_days_3m')} on three months, because fast growth flatters the monthly measure." if (V("receivable_days_3m") or 0) > (V("receivable_days") or 0) * 1.1 else ""),
            "Obtain a customer-level receivables ageing and agree a collection plan.",
            f"Revenue moved from {F('revenue', 1)} to {F('revenue')} in {M()}, while receivables moved from {F('receivables', 1)} to {F('receivables')}. What proportion of receivables relates to the largest customer, and when are these collections expected?" if V("receivables", 1) is not None and V("revenue", 1) is not None else f"Receivables closed at {F('receivables')} against revenue of {F('revenue')}. When are these collections expected?",
            ["Receivables ageing by customer", "Contractual payment terms", "Customer-wise collections for the last three months"], f"{c.fv(below)} of {M()} revenue was not matched by collections", ("receivables", "receivable_days", "collections"))
    x, n = V("top_customer_pct"), c.back("top_customer_pct")
    if x is not None and x > 30:
        g = V("top_share_of_growth"); ex = V("revenue_ex_top")
        add("concentration", "Critical" if x > 50 else "High", "top_customer_pct", f"The largest customer is {F('top_customer_pct')} of revenue",
            (f"The share was {F('top_customer_pct', n)} in {M(n)}. " if n else "") + f"Revenue from all other customers is {F('revenue_ex_top')}" + (f", against {F('revenue_ex_top', n)} in {M(n)}." if n else ".") + (f" The largest customer supplied {g:.0f}% of {M()} revenue growth." if g is not None and g > 0 else ""),
            "One contract now determines most of the revenue and much of the cash position. The MIS does not say whether it is the same customer each month.",
            "Review the largest contract and set a diversification target.",
            f"The largest customer contributed {F('top_customer_pct')} of revenue in {M()}" + (f", compared with {F('top_customer_pct', n)} in {M(n)}" if n else "") + ". Is it the same customer throughout, and what are the contract term, renewal date and payment terms?",
            ["Customer-level revenue by month", "Contract with the largest customer"], f"{F('top_customer_revenue')} of monthly revenue depends on one customer", ("top_customer_revenue", "revenue_ex_top"))
    n = min(c.back("gross_margin"), 5); k = min(n, 3)
    if k and round(V("gross_margin") - V("gross_margin", k), 6) <= -3:
        d3 = (V("gross_margin") - V("gross_margin", k)) * 100; unit = V("cogs_per_volume") is not None and V("cogs_per_volume", n) is not None; gp0 = V("revenue") * V("gross_margin", k) / 100 - V("gross_profit")
        price_up = unit and V("revenue_per_volume") >= V("revenue_per_volume", n)
        add("margin", "Critical" if round(d3, 4) <= -500 else "High", "gross_margin", f"Gross margin fell {abs(d3):.0f} bps in {k} month{'s' if k > 1 else ''} to {F('gross_margin')}",
            (f"Between {M(n)} and {M()}, revenue per {c.v} moved from {F('revenue_per_volume', n)} to {F('revenue_per_volume')} and COGS per {c.v} from {F('cogs_per_volume', n)} to {F('cogs_per_volume')}." if unit else f"Margin was {F('gross_margin', k)} in {M(k)}."),
            ("The decline comes from cost to serve, not from price. " if price_up and V("cogs_per_volume") > V("cogs_per_volume", n) else "") + (f"Break-even revenue has moved to {F('breakeven_revenue')} a month." if V("breakeven_revenue") else ""),
            "Obtain COGS by component and by customer, then test whether new contracts cover their own costs.",
            (f"COGS per {c.v} moved from {F('cogs_per_volume', n)} in {M(n)} to {F('cogs_per_volume')} in {M()}, while revenue per {c.v} moved from {F('revenue_per_volume', n)} to {F('revenue_per_volume')}. Which cost items explain the increase, and which are expected to reverse?" if unit else f"Gross margin moved from {F('gross_margin', k)} to {F('gross_margin')} over {k} months. Which cost or pricing changes explain this, and what margin do you expect next quarter?"),
            ["COGS breakdown by component", "Gross margin by customer and product"], f"{c.fv(gp0)} less gross profit this month than at the {M(k)} margin", ("cogs_per_volume", "gp_per_volume", "gross_profit"))
    k = min(c.back("opex"), c.back("gross_profit"), 3)
    if k and V("opex") - V("opex", k) > max(V("gross_profit") - V("gross_profit", k), 0) and V("ebitda") < 0:
        a, b = V("opex") - V("opex", k), V("gross_profit") - V("gross_profit", k)
        add("operating_leverage", "High", "opex_coverage", "Operating costs are growing faster than gross profit",
            f"Since {M(k)}, monthly operating expenses rose {c.fv(a)} and gross profit {'rose' if b >= 0 else 'fell'} {c.fv(abs(b))}. Gross profit covers {F('opex_coverage')} of operating expenses.",
            "Growth is not yet moving the company towards break-even.", "Agree a hiring and spending plan tied to gross profit milestones.",
            f"Monthly operating expenses rose from {F('opex', k)} to {F('opex')} over {k} month{'s' if k > 1 else ''}, while gross profit moved from {F('gross_profit', k)} to {F('gross_profit')}. Which additions drove the increase, and when should they pay back?",
            ["Operating expense breakdown", "Hiring plan"], f"EBITDA moved from {F('ebitda', k)} to {F('ebitda')} a month", ("opex", "ebitda"))
    x = V("burn_vs_avg")
    if x is not None and x > 15:
        add("burn", "High", "burn_ex_financing", f"Monthly burn is {x:.0f}% above its prior three-month average", f"Burn was {F('burn_ex_financing')} in {M()}, against {F('burn_ex_financing', 1)} in {M(1)} and {F('burn_ex_financing', 3)} in {M(3)}.",
            f"At the latest monthly burn, runway shortens to {F('runway_latest')}.", "Set a monthly burn ceiling until the financing closes.",
            f"Cash burn increased from {F('burn_ex_financing', 3)} in {M(3)} to {F('burn_ex_financing')} in {M()}. What level do you expect over the next three months, and what would reduce it?", ["Monthly budget for the next two quarters"], f"{c.fv(V('burn_ex_financing') - V('burn_ex_financing', 3))} more cash used each month than in {M(3)}", ("avg_burn_3m",))
    n = c.back("revenue_ex_top")
    if n >= 2 and (V("top_share_of_growth") or 0) > 60 and V("revenue") > V("revenue", n):
        inc, oth = V("revenue") - V("revenue", n), V("revenue_ex_top") - V("revenue_ex_top", n)
        add("growth_quality", "High", "revenue_ex_top", "Growth outside the largest customer is modest", f"Of the {c.fv(inc)} revenue added since {M(n)}, {c.fv(oth)} came from other customers.", "Headline growth overstates the breadth of demand.", "Track revenue excluding the largest customer as a priority KPI.",
            f"Revenue excluding the largest customer moved from {F('revenue_ex_top', n)} in {M(n)} to {F('revenue_ex_top')} in {M()}. What is the conversion pipeline outside this customer for the next quarter?", ["Sales pipeline by stage and customer"], None, ("top_share_of_growth",))
    x, y = V("volume_per_site"), V("volume_per_site", 1)
    if x and y and x < y * .95: add("site_productivity", "High" if x < y * .9 else "Medium", "volume_per_site", f"{metric_name('volume_per_site', c.comp)} fell {(1 - x / y) * 100:.0f}%", f"{F('volume_per_site', 1)} in {M(1)}, {F('volume_per_site')} in {M()}.", "New sites may be ramping slowly or existing sites using the product less.", "Review usage by site.", f"{metric_name('volume_per_site', c.comp)} moved from {F('volume_per_site', 1)} to {F('volume_per_site')}. Which sites explain the change?", [f"{c.vs.capitalize()} by {c.s}"])
    x, y = V("revenue"), V("revenue", 1)
    if x is not None and y and x < y * .98: add("revenue_decline", "High" if x < y * .9 else "Medium", "revenue", f"Revenue fell {(1 - x / y) * 100:.0f}% in {M()}", f"{F('revenue', 1)} in {M(1)}, {F('revenue')} in {M()}." + (f" Revenue excluding the largest customer moved from {F('revenue_ex_top', 1)} to {F('revenue_ex_top')}." if V("revenue_ex_top", 1) else ""), "One month does not establish a trend, but costs did not fall with it." if (V("opex") or 0) >= (V("opex", 1) or 0) else "Costs moved with revenue.", "Establish whether the decline is timing, volume or price.", f"Revenue moved from {F('revenue', 1)} to {F('revenue')} in {M()}. Was this timing, volume or price, and has it reversed?", ["Revenue by customer for the last two months"])
    x, y = V("utilisation"), V("utilisation", 1)
    if x is not None and x < 50: add("utilisation", "High", "utilisation", f"Capacity utilisation is {F('utilisation')}", f"{F('utilisation', 1)} in {M(1)}." if y is not None else "First reported month.", "Fixed plant cost is spread over low output.", "Agree a utilisation ramp plan.", f"Utilisation was {F('utilisation')} in {M()}. What are the key constraints, and when do you expect to resolve them?", ["Capacity utilisation by line", "Order book and execution timeline"])
    k = 3 if V("revenue_per_volume", 3) else 1
    a, b, v0, v1 = V("revenue_per_volume"), V("revenue_per_volume", k), V("volume", k), V("volume")
    if a and b and a < b * .95 and v1 > v0: add("realisation", "Medium", "revenue_per_volume", f"Volumes rose while revenue per {c.v} fell", f"Revenue per {c.v} moved from {F('revenue_per_volume', k)} to {F('revenue_per_volume')}.", "Growth may be coming from lower-priced work.", "Review pricing by customer.", f"Revenue per {c.v} moved from {F('revenue_per_volume', k)} to {F('revenue_per_volume')} as volumes grew. Is this mix, discounting or contract terms?", ["Pricing by customer"])
    if (V("payables") or 0) > 0 and V("payables", 1) and V("payables") > V("payables", 1) * 1.15 and V("burn_ex_financing") is not None and V("burn_ex_financing", 1) is not None and V("burn_ex_financing") < V("burn_ex_financing", 1): add("supplier_stretch", "High", "payables", "Lower burn coincides with rising payables", f"Payables moved from {F('payables', 1)} to {F('payables')} while burn moved from {F('burn_ex_financing', 1)} to {F('burn_ex_financing')}.", "Part of the runway improvement may be delayed supplier payments.", "Obtain a payables ageing.", f"Payables rose from {F('payables', 1)} to {F('payables')}. How much is overdue?", ["Payables ageing"])
    if (V("ebitda") or 0) > 0 and (V("ocf_est") if V("ocf_est") is not None else 0) < 0: add("cash_conversion", "High", "ocf_est", "Profitable operations are not generating cash", f"EBITDA is {F('ebitda')} and estimated operating cash flow is {F('ocf_est')}.", "Working capital is absorbing the profit.", "Review working capital by component.", f"EBITDA was {F('ebitda')} in {M()} but operating cash flow was {F('ocf_est')}. What working capital movements explain the difference?", ["Cash flow statement"])
    if (V("other_income_share") or 0) > 40: add("earnings_quality", "Medium", "other_income_share", "Profit depends on other income", f"Other income is {F('other_income_share')} of PAT.", "Underlying profitability is weaker than the headline.", "Report profit excluding other income.", f"Other income was {F('other_income')} in {M()}. What was it, and will it recur?", ["Other income breakdown"])
    x = V("interest_coverage")
    if x is not None and x < 1.5: add("leverage", "High", "interest_coverage", f"Interest cover is {F('interest_coverage')}", f"EBIT {F('ebit')}, interest {F('interest')}.", "Little room to absorb a weak month.", "Review debt terms and covenants.", f"Interest cover was {F('interest_coverage')} in {M()}. Which covenants apply, and how much headroom remains?", ["Loan agreements and covenant tests"])
    if (V("gnpa_pct") or 0) > 5: add("asset_quality", "High", "gnpa_pct", f"Gross NPA is {F('gnpa_pct')}", f"{F('gnpa_pct', 1)} in {M(1)}." if V("gnpa_pct", 1) else "First reported month.", "Credit losses may rise.", "Review the portfolio by vintage.", f"Gross NPA was {F('gnpa_pct')} in {M()}. Which vintages explain it?", ["DPD buckets by vintage"])
    for t in c.tracked:
        if t["status"] in ("Missed", "In progress") and t["variance_pct"] is not None and t["period_type"] == "month" and t["source"] in ("budget", "aop"):
            bad = -t["variance_pct"] if t["dir"] != "lower" else t["variance_pct"]
            if bad > 10: n = metric_name(t["metric_id"], c.comp, c.e.defs); a, g = c.fv(t["actual"], t["metric_id"]), c.fv(float(t["value"]), t["metric_id"]); add("budget:" + t["metric_id"], "High" if bad > 20 else "Medium", t["metric_id"], f"{n} missed budget by {bad:.0f}%", f"Actual {a}, budget {g}.", "The plan behind the current cash forecast may need revision.", "Request a reforecast.", f"{n} was {a} in {M()} against a budget of {g}. What explains the gap, and does the full-year budget still hold?", ["Revised budget"])
    for m in c.store.rows("commitments", company_id=c.comp["company_id"]):
        if m["status"] == "Missed" and str(m["due"])[:7] <= c.p: add("commitment:" + str(m["commitment_id"]), "High", m["metric_id"] or "revenue", f"Commitment missed: {m['commitment']}", f"Due {m['due']}. Actual: {m['actual'] or 'not reported'}.", "Repeated misses reduce confidence in guidance.", "Ask for a revised date and the main constraint.", f"In {m['source'] or 'an earlier discussion'} ({m['made_on']}), management expected to {str(m['commitment'])[0].lower() + str(m['commitment'])[1:]} by {m['due']}. The latest figure is {m['actual'] or 'not reported'}. What are the key constraints, and when do you expect to resolve them?", [])
    prio = {}
    for r in c.store.rows("priorities", company_id=c.comp["company_id"]):
        if r["active"] not in (False, "FALSE"): prio[r["metric_id"]] = {"Critical": 4, "High": 2.5, "Standard": 1}.get(r["level"], 1)
    for x in out: x["score"] = SEV[x["severity"]] * 3 + max([prio.get(m, 0) for m in x["related"]] or [0]) + (3 if x["type"] == "liquidity" else 0)
    return sorted(out, key=lambda x: -x["score"])


def pending_questions(c):
    """Commitments the MIS cannot confirm become questions asking for evidence, not findings."""
    out = []
    for m in c.store.rows("commitments", company_id=c.comp["company_id"]):
        if m["status"] != "Pending verification" or str(m["due"] or "9999")[:7] > c.p or str(m["made_on"] or "")[:7] > c.p: continue
        t = str(m["commitment"]); q = f"In {m['source'] or 'an earlier discussion'} ({m['made_on']}), management expected to {t[0].lower() + t[1:]} by {m['due']}. "
        if m.get("customer_specific") in (True, "TRUE"): q += (f"The MIS shows only total receivables, which moved from {c.F('receivables', 1)} to {c.F('receivables')}, so a payment by one customer cannot be confirmed. " if c.V("receivables") is not None and c.V("receivables", 1) is not None else "The MIS does not show customer-level payments. ") + "Can you share the customer ledger or ageing statement?"
        else: q += "The MIS does not show this. What has happened since, and what evidence can you share?"
        out.append(q)
    return out[:3]


def standard_questions(c, have, types=(), n=5):
    """Fill the list to five with numerically supported questions when few concerns exist."""
    V, F, M = c.V, c.F, c.M; pool = []
    if V("opex") and V("gross_profit") is not None: pool.append(("opex", f"Gross profit of {F('gross_profit')} covers {F('opex_coverage')} of the {F('opex')} monthly operating expenses. What revenue and margin does your plan assume for break-even, and by when?"))
    if V("revenue_per_volume") and V("cogs_per_volume"): pool.append(("volume", f"Revenue per {c.v} was {F('revenue_per_volume')} and COGS per {c.v} was {F('cogs_per_volume')} in {M()}. How do these differ between the largest customer and the rest?"))
    if V("receivables") and V("receivable_days") is not None: pool.append(("receivables", f"Receivables closed at {F('receivables')}, or {F('receivable_days')} of sales. How much is overdue, and from which customers?"))
    if V("sites"): pool.append(("sites", f"There were {F('sites')} {c.comp.get('sites_label', 'sites').lower()} at the end of {M()}. How many additions are contracted for the next quarter?"))
    if V("cash") is not None and V("burn_ex_financing") is not None and V("burn_ex_financing") > 0: pool.append(("cash", f"Cash closed at {F('cash')} after a burn of {F('burn_ex_financing')}. What monthly burn does the current plan assume for the next six months?"))
    if V("revenue"): pool.append(("revenue", f"Revenue was {F('revenue')} in {M()}. What does your forecast show for the next three months, and how much of it is contracted?"))
    out = list(have)
    covered = {{"collections": "receivables", "liquidity": "cash", "margin": "volume", "operating_leverage": "opex"}.get(t) for t in types}
    for k, q in pool:
        if len(out) >= n: break
        if k in covered: continue
        out.append(q)
    return out


def positives(c):
    V, F, M, out = c.V, c.F, c.M, []
    a, b = V("revenue"), V("revenue", 1)
    if a and b and a > b * 1.02:
        n = c.back("revenue"); out.append((5, f"Revenue grew {F('revenue_growth')} to {F('revenue')}" + (f", {a / V('revenue', n):.1f}x the {M(n)} level." if n > 1 else ".")))
    x, n = V("volume_per_site"), c.back("volume_per_site")
    if n and x > V("volume_per_site", 1) * 1.02:
        hi = n > 1 and all(x > V("volume_per_site", i) for i in range(1, n + 1)); out.append((4, f"{metric_name('volume_per_site', c.comp)} reached {F('volume_per_site')}, from {F('volume_per_site', 1)}" + (", the highest in the period reviewed." if hi else ".")))
    if V("sites") and V("sites", 1) and V("sites") > V("sites", 1): out.append((3, f"{metric_name('sites', c.comp)} increased from {F('sites', 1)} to {F('sites')}."))
    n = c.back("revenue_per_volume")
    if n and V("revenue_per_volume") > V("revenue_per_volume", n) * 1.03: out.append((3.5, f"Blended revenue per {c.v} rose from {F('revenue_per_volume', n)} in {M(n)} to {F('revenue_per_volume')}. It may include income not charged per {c.v}."))
    if V("opex_coverage") and V("opex_coverage", 1) and V("opex_coverage") > V("opex_coverage", 1) + 1: out.append((2, f"Gross profit covered {F('opex_coverage')} of operating expenses, up from {F('opex_coverage', 1)}."))
    if V("gross_margin") and V("gross_margin", 1) and V("gross_margin") > V("gross_margin", 1) + 1: out.append((4, f"Gross margin improved from {F('gross_margin', 1)} to {F('gross_margin')}."))
    if V("collection_rate") and V("collection_rate", 1) and V("collection_rate") > V("collection_rate", 1) + 5: out.append((4, f"Collections improved to {F('collection_rate')} of revenue from {F('collection_rate', 1)}."))
    if V("burn_ex_financing") is not None and V("burn_ex_financing") <= 0: out.append((6, f"The company generated {c.fv(-V('burn_ex_financing'))} of cash before financing."))
    if V("equity_inflow"): out.append((6, f"{F('equity_inflow')} of equity was received."))
    if V("runway") and V("runway", 1) and V("runway") > V("runway", 1) * 1.1: out.append((4, f"Runway extended from {F('runway', 1)} to {F('runway')}."))
    if V("top_customer_pct") and V("top_customer_pct", 1) and V("top_customer_pct") < V("top_customer_pct", 1) - 2: out.append((3, f"Largest customer concentration fell from {F('top_customer_pct', 1)} to {F('top_customer_pct')}."))
    if not out and V("opex_growth") is not None and V("opex_growth") <= 0: out.append((1, "Operating expenses did not increase."))
    return [t for _, t in sorted(out, key=lambda z: -z[0])[:3]]
