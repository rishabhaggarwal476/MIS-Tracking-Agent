"""Targets against actuals, including required run rate and defensible achievement dates."""
import datetime as dt
from core import INPUTS, fy, gap, label, quarter_months, shift
from evaluate_alerts import f, yes


def direction(e, mid, t):
    if t.get("direction") in ("higher", "lower", "range", "milestone"): return t["direction"]
    return "lower" if (e.defs.get(mid) or INPUTS.get(mid) or {}).get("dir") == "down" else "higher"


def track(store, comp, e, p):
    out = []; start = int(comp.get("fiscal_start") or 4)
    for t in store.rows("targets", company_id=comp["company_id"]):
        if not yes(t.get("active", True)): continue
        mid, pt, tp, v = t["metric_id"], t["period_type"] or "standing", str(t["period"] or "")[:7], f(t["value"])
        if v is None: continue
        flow = INPUTS.get(mid, {}).get("kind") == "flow" or mid in ("collections", "ebitda", "gross_profit", "contribution")
        d, left, rr, months = direction(e, mid, t), None, None, [p]
        if pt == "month":
            if tp != p: continue
        elif pt == "quarter": months = [m for m in quarter_months(tp, start)]
        elif pt == "year": months = [m for i in range(-11, 12) if fy(m := shift(tp, i), start) == fy(tp, start)]
        if pt in ("quarter", "year") and not (months[0] <= p <= months[-1]): continue
        if flow and pt in ("quarter", "year"):
            vals = [e.val(mid, m) for m in months if m <= p]; vals = [x for x in vals if x is not None]; act = sum(vals) if vals else None
            left = gap(p, months[-1]); rr = (v - act) / left if act is not None and left else None
        else: act = e.val(mid, p)
        if act is None:
            out.append(dict(t, actual=None, variance=None, variance_pct=None, achievement=None, status="No data", required_run_rate=None, expected=None, dir=d)); continue
        var = act - v; hit = act >= v if d in ("higher", "milestone") else act <= v if d == "lower" else v <= act <= (f(t["value_high"]) or v)
        due = tp if pt == "by_date" else months[-1] if pt in ("quarter", "year") else p
        status = "Achieved" if hit and (pt in ("month", "by_date") or left == 0) else "On target" if hit else "Missed" if due <= p and pt != "standing" else "In progress" if pt != "standing" else "Below target" if d != "lower" else "Above limit"
        exp = None; hist = [e.val(mid, shift(p, -i)) for i in range(4)]   # straight-line trend over the last four readings
        if not hit and None not in hist and not (flow and pt in ("quarter", "year")):
            slope = (hist[0] - hist[3]) / 3
            if slope * (v - act) > 0 and (v - act) / slope <= 24: exp = shift(p, int(-(-((v - act) / slope) // 1)))
        likely = None if hit or pt == "standing" else ("On the current trend this is reached in " + label(exp) + (", before the deadline" if exp <= due else ", after the deadline")) if exp else "The current trend does not reach this target"
        if rr is not None and hist[0]: likely = f"The remaining months must average {rr / hist[0]:.2f}x the latest month"
        out.append(dict(t, actual=act, variance=var, variance_pct=None if v == 0 else var / abs(v) * 100, achievement=act / v * 100 if v > 0 and act >= 0 and d == "higher" else None, required_run_rate=rr, months_left=left, expected=exp, outlook=likely, status=status, dir=d, due=due))
    return out
