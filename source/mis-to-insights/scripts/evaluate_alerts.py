"""Monitoring rules: threshold tests, historical simulation, and the alert register."""
import json
from core import DEFS, INPUTS, SETTINGS, THRESHOLDS, fmt, label, metric_name, shift, parse
from custom_metrics import MONEY_SCALES

# Rounded so that a value exactly on a threshold (55% against "below 55%") is never tipped over by binary arithmetic.
R6 = lambda x: round(float(x), 6)
OPS = {"<": lambda a, b: R6(a) < R6(b), ">": lambda a, b: R6(a) > R6(b), "<=": lambda a, b: R6(a) <= R6(b), ">=": lambda a, b: R6(a) >= R6(b)}
RANK = {None: 0, "": 0, "Warning": 1, "Critical": 2}


def yes(v): return v in (True, "TRUE", "true", 1, "Yes")
def f(v): return None if v in (None, "") else float(v)


def baseline(e, mid, p, basis, targets, custom=None):
    if basis in (None, "", "none"): return None
    if basis in ("prev", "previous month"): return e.val(mid, shift(p, -1))
    if basis == "prev_quarter": return e.val(mid, shift(p, -3))
    if basis == "yoy": return e.val(mid, shift(p, -12))
    if basis in ("avg3", "avg6"):
        vs = [e.val(mid, shift(p, -i)) for i in range(1, int(basis[3]) + 1)]
        return None if None in vs else sum(vs) / len(vs)
    if basis == "peak":
        vs = [v for i in range(1, 61) if (v := e.val(mid, shift(p, -i))) is not None]
        return max(vs) if vs else None
    if basis == "custom": return f(custom)
    src = {"budget": ("budget", "aop"), "aop": ("aop", "budget")}.get(basis, (basis,))
    for t in targets:
        if t["metric_id"] == mid and t["source"] in src and yes(t.get("active", True)) and t["period_type"] == "month" and t["period"] == p: return f(t["value"])
    for t in targets:
        if t["metric_id"] == mid and t["source"] in src and yes(t.get("active", True)) and t["period_type"] == "standing": return f(t["value"])
    return None


def threshold(v, unit, metric_unit, scale):
    """Convert a threshold such as 2 crore into the company's reporting unit."""
    v = f(v)
    if v is None or metric_unit != "money" or unit not in MONEY_SCALES: return v
    return v * MONEY_SCALES[unit] / SETTINGS["scales"][scale]


def measure(e, c, p, targets):
    """The number a condition compares with its threshold."""
    mid, method = c["metric_id"], c.get("method") or "value"
    v = e.val(mid, p)
    if v is None: return None
    if method == "value": return v
    if method == "streak_worse":
        d = (e.defs.get(mid) or INPUTS.get(mid) or {}).get("dir", "up"); n = 0
        while n < 60:
            a, b = e.val(mid, shift(p, -n)), e.val(mid, shift(p, -n - 1))
            if a is None or b is None or not (a > b if d == "down" else a < b): break
            n += 1
        return n
    b = baseline(e, mid, p, c.get("basis"), targets, c.get("custom_base"))
    if b is None: return None
    if method == "pct_change": return None if b == 0 else (v - b) / abs(b) * 100
    return (v - b) * (100 if method == "bps_change" else 1)


def level_at(e, r, p, targets, scale="lakh"):
    """(severity, measured value, threshold crossed) for one rule in one period."""
    if r.get("method") == "combined":
        conds = json.loads(r["conditions"]) if isinstance(r["conditions"], str) else r["conditions"]; res, first = [], None
        for c in conds:
            m = measure(e, c, p, targets); u = (e.defs.get(c["metric_id"]) or INPUTS.get(c["metric_id"]) or {}).get("unit")
            first = m if first is None else first
            res.append(m is not None and OPS[c["op"]](m, threshold(c["value"], c.get("unit"), u, scale)))
        hit = bool(res) and (all(res) if (r.get("logic") or "AND") == "AND" else any(res))
        return ("Critical" if hit and r.get("level") == "Critical" else "Warning" if hit else None), first, None
    u = (e.defs.get(r["metric_id"]) or INPUTS.get(r["metric_id"]) or {}).get("unit"); n = int(f(r.get("streak")) or 1); out = (None, measure(e, r, p, targets), None)
    for sev in ("critical", "warning"):
        t = threshold(r.get(sev), r.get("unit"), u, scale)
        if t is None: continue
        ms = [measure(e, r, shift(p, -i), targets) for i in range(n)]
        if all(m is not None and OPS[r.get("op") or "<"](m, t) for m in ms): return sev.capitalize(), ms[0], t
    return out


def simulate(e, r, periods, targets, scale="lakh"):
    """What this rule would have done. Shown before a rule is saved."""
    rows = [(p, *level_at(e, r, p, targets, scale)) for p in periods]
    w, c = [x[0] for x in rows if x[1] == "Warning"], [x[0] for x in rows if x[1] == "Critical"]
    blank = [x[0] for x in rows if x[2] is None]
    txt = f"This rule would have triggered {len(w)} warning{'s' if len(w) != 1 else ''}" + (f" ({', '.join(map(label, w))})" if w else "") + f" and {len(c)} critical alert{'s' if len(c) != 1 else ''}" + (f" ({', '.join(map(label, c))})" if c else "") + f" in the last {len(rows)} months."
    if blank: txt += f" {len(blank)} month{'s' if len(blank) != 1 else ''} could not be tested because the data is not available."
    return dict(rows=rows, text=txt)


def default_rules(store, cid, start):
    for d in THRESHOLDS["defaults"]:
        rid = f"{cid}|{d['metric']}|default"
        if store.one("rules", rule_id=rid): continue
        store.add("rules", rule_id=rid, company_id=cid, metric_id=d["metric"], name=metric_name(d["metric"]), enabled=True, level=d["level"], method=d["method"], basis=d["basis"], op=d["op"], warning=d["warning"], critical=d["critical"], unit=d["unit"], streak=1,
                  frequency="Every upload", notify="Dashboard only", effective_from=start, origin="Default")


def rule_text(e, r, comp, m, t):
    u = (e.defs.get(r["metric_id"]) or INPUTS.get(r["metric_id"]) or {}).get("unit", "count"); s = SETTINGS["symbols"].get(comp["currency"], comp["currency"] + " "); n = metric_name(r["metric_id"], comp, e.defs)
    if r["method"] == "combined": return f"{r.get('name') or 'Combined condition'}: all conditions met" if (r.get("logic") or "AND") == "AND" else f"{r.get('name') or 'Combined condition'}: at least one condition met"
    if r["method"] == "streak_worse": return f"{n} has worsened for {int(m)} consecutive months"
    mu = {"pct_change": "pct", "bps_change": "bps"}.get(r["method"], u)
    if r["method"] == "abs_change" and u == "pct": mu = "pp"
    side = "below" if (r.get("op") or "<").startswith("<") else "above"
    if r["method"] == "value": return f"{n} is {fmt(m, mu, s, comp['scale'])}, {side} the {fmt(t, mu, s, comp['scale'])} threshold"
    base = {"prev": "the previous month", "prev_quarter": "three months earlier", "yoy": "a year earlier", "avg3": "the prior three-month average", "avg6": "the prior six-month average", "peak": "its historical peak", "custom": "the custom baseline"}.get(r["basis"], f"the {r['basis']} target")
    return f"{n} moved {fmt(m, mu, s, comp['scale'])} against {base}, {side} the {fmt(t, mu, s, comp['scale'])} threshold"


def evaluate(store, comp, e, p, done=()):
    """Test every active rule for one period and maintain the alert register without repeating unchanged issues. done: rules already tested for this period."""
    cid = comp["company_id"]; T = store.rows("targets", company_id=cid); fired = []
    for r in store.rows("rules", company_id=cid):
        if r.get("effective_to") and str(r["effective_to"])[:7] < p:
            for a in store.rows("alerts", rule_id=r["rule_id"]):
                if a["status"] != "Resolved": store.update("alerts", a, status="Resolved", notify_reason="Rule replaced")
            continue
        if r["rule_id"] in done or str(r.get("effective_from") or "0")[:7] > p: continue
        if not yes(r["enabled"]) and not r.get("effective_to"): continue
        lvl, m, t = level_at(e, r, p, T, comp["scale"])
        if m is None: continue
        prior = [a for a in store.rows("alerts", rule_id=r["rule_id"])]
        a = prior[-1] if prior else None; live = a and a["status"] != "Resolved"
        if not lvl:
            if live:
                store.update("alerts", a, status="Resolved", last_period=p, value=m, notify_reason="Back within threshold")
                store.t["alert_log"].append(dict(alert_id=a["alert_id"], rule_id=r["rule_id"], company_id=cid, period=p, severity="Cleared", value=m, threshold=None, notified=True, reason="Back within threshold"))
            continue
        msg = rule_text(e, r, comp, m, t); reason, status = "", "Unchanged"
        if not live: reason, status = ("Reappeared after being resolved" if a else "New breach"), "New"
        else:
            old = f(a["value"]) or 0; worse = (m < old) if (r.get("op") or "<").startswith("<") else (m > old)
            if RANK[lvl] > RANK[a["severity"]]: reason, status = "Severity increased", "Worsening"
            elif worse and abs(m - old) > 0.1 * max(abs(old), 1e-9): reason, status = "Materially worse", "Worsening"
            elif worse: status = "Worsening"
            elif m != old: status = "Improving"
        if not live:
            a = store.add("alerts", alert_id=f"{cid}-AL-{len(store.rows('alerts', company_id=cid)) + 1}", rule_id=r["rule_id"], company_id=cid, metric_id=r["metric_id"], severity=lvl, status=status, first_period=p, last_period=p, value=m, threshold=t, message=msg, workflow="Open", notify_reason=reason)
        else:
            store.update("alerts", a, severity=lvl, status=status, last_period=p, value=m, threshold=t, message=msg, notify_reason=reason)
        store.t["alert_log"].append(dict(alert_id=a["alert_id"], rule_id=r["rule_id"], company_id=cid, period=p, severity=lvl, value=m, threshold=t, notified=bool(reason), reason=reason or "No material change; not re-notified"))
        fired.append(a)
    return fired
