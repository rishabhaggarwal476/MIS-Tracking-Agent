"""Shared foundations: configuration, periods, formatting and the validated formula engine."""
import ast, calendar, datetime as dt, hashlib, re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent


def cfg(name):
    return yaml.safe_load((ROOT / "config" / f"{name}.yaml").read_text(encoding="utf-8"))


SETTINGS, METRICS_CFG = cfg("default_settings"), cfg("metric_definitions")
SECTORS, THRESHOLDS, SCENARIO = cfg("sector_kpis"), cfg("risk_thresholds"), cfg("scenario_assumptions")
INPUTS = METRICS_CFG["inputs"]
DEFS = {**METRICS_CFG["metrics"], **SECTORS["metrics"]}
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def fingerprint(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------- periods (months are 'YYYY-MM'; quarters are identified by their last month) ----------
def shift(p, n):
    y, m = map(int, p.split("-"))
    i = y * 12 + m - 1 + n
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def gap(a, b):
    ya, ma = map(int, a.split("-")); yb, mb = map(int, b.split("-"))
    return (yb - ya) * 12 + mb - ma


def mdays(p):
    return calendar.monthrange(*map(int, p.split("-")))[1]


def label(p, long=False):
    y, m = p.split("-")
    return f"{calendar.month_name[int(m)]} {y}" if long else f"{MON[int(m) - 1]}-{y[2:]}"


def fy(p, start=4):
    """Financial year named by its closing year: Dec 2026 is FY27 when the year starts in April."""
    y, m = map(int, p.split("-"))
    return y + 1 if (m >= start and start > 1) else y


def fq(p, start=4):
    return ((int(p.split("-")[1]) - start) % 12) // 3 + 1


def quarter_months(p, start=4):
    end = shift(p, 2 - ((int(p.split("-")[1]) - start) % 12) % 3)
    return [shift(end, -2), shift(end, -1), end]


def fy_folder(p, start=4):
    e = fy(p, start)
    return f"FY{e - 1}-{str(e)[2:]}" if start > 1 else f"FY{e}"


# ---------- formula engine ----------
FUNCS = {"prev", "avg", "sum", "prevavg", "growth", "cagr", "first", "or0", "pos", "min", "max", "abs", "days", "months"}


class FormulaError(ValueError):
    pass


def parse(expr):
    """Parse a formula and reject anything outside the approved arithmetic grammar."""
    try:
        tree = ast.parse(str(expr).strip(), mode="eval").body
    except SyntaxError as e:
        raise FormulaError(f"Cannot read the formula: {e.msg}")

    def check(n):
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            check(n.left); check(n.right)
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            check(n.operand)
        elif isinstance(n, ast.Constant) and type(n.value) in (int, float):
            pass
        elif isinstance(n, ast.Name):
            pass
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and not n.keywords:
            for a in n.args:
                check(a)
            if n.func.id in ("prev", "avg", "sum", "prevavg", "growth", "cagr") and len(n.args) > 1:
                k = n.args[1]
                if not (isinstance(k, ast.Constant) and type(k.value) is int and 0 < k.value <= 60):
                    raise FormulaError("The number of periods must be a whole number from 1 to 60")
        else:
            raise FormulaError("Only numbers, metric names, + - * / ( ) and the approved functions are allowed")
    check(tree)
    return tree


def names_in(expr):
    t = parse(expr)
    calls = {id(n.func) for n in ast.walk(t) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(t) if isinstance(n, ast.Name) and id(n) not in calls} - {"cu"}


class Engine:
    """Evaluates every metric for a period. Looks backwards only, so a past period never sees later data."""

    def __init__(self, inputs, defs=None, cu=100000, step=1):
        self.inputs, self.defs, self.cu, self.step = inputs, defs or DEFS, cu, step
        self.memo, self.trees, self.stack = {}, {}, set()

    def val(self, mid, p):
        k = (mid, p)
        if k in self.memo:
            return self.memo[k]
        d = self.defs.get(mid)
        if d is None:
            v = self.inputs.get(mid, {}).get(p)
        elif self.step == 3 and d.get("monthly"):
            v = None
        else:
            if k in self.stack:
                raise FormulaError(f"{mid} refers to itself")
            self.stack.add(k)
            try:
                if mid not in self.trees:
                    self.trees[mid] = parse(d["formula"])
                v = self.ev(self.trees[mid], p)
            finally:
                self.stack.discard(k)
        self.memo[k] = v
        return v

    def expr(self, text, p):
        return self.ev(parse(text), p)

    def ev(self, n, p):
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            return self.cu if n.id == "cu" else self.val(n.id, p)
        if isinstance(n, ast.UnaryOp):
            v = self.ev(n.operand, p)
            return None if v is None else -v
        if isinstance(n, ast.BinOp):
            a, b = self.ev(n.left, p), self.ev(n.right, p)
            if a is None or b is None:
                return None
            if isinstance(n.op, ast.Add): return a + b
            if isinstance(n.op, ast.Sub): return a - b
            if isinstance(n.op, ast.Mult): return a * b
            return None if b == 0 else a / b
        f, a = n.func.id, n.args
        k = a[1].value if len(a) > 1 and f in ("prev", "avg", "sum", "prevavg", "growth", "cagr") else 1
        at = lambda i: self.ev(a[0], shift(p, -i * self.step))
        if f == "prev": return at(k)
        if f in ("avg", "sum", "prevavg"):
            o = 1 if f == "prevavg" else 0
            vs = []
            for i in range(k):
                v = at(i + o)
                if v is None:
                    if f != "avg": return None
                    break
                vs.append(v)
            return None if not vs else sum(vs) if f == "sum" else sum(vs) / len(vs)
        if f == "growth":
            x, y = at(0), at(k)
            return None if x is None or y is None or y <= 0 else (x - y) / y * 100
        if f == "cagr":
            x, y = at(0), at(k)
            return None if x is None or y is None or y <= 0 or x <= 0 else ((x / y) ** (1 / k) - 1) * 100
        if f == "days":
            m = (a[0].value if a else 1) * self.step
            return sum(mdays(shift(p, -i)) for i in range(m))
        if f == "months": return self.step
        vs = [self.ev(x, p) for x in a]
        if f == "first": return next((v for v in vs if v is not None), None)
        if f == "or0": return 0 if vs[0] is None else vs[0]
        if f == "pos": return vs[0] if vs[0] is not None and vs[0] > 0 else None
        if any(v is None for v in vs): return None
        return {"min": min, "max": max, "abs": lambda *z: abs(z[0])}[f](*vs) if f == "abs" else (min(vs) if f == "min" else max(vs))

    def missing(self, mid, p, seen=None):
        """Inputs that would be needed before this metric can be calculated."""
        seen = seen if seen is not None else set()
        if mid in seen: return set()
        seen.add(mid)
        if mid not in self.defs:
            return set() if self.val(mid, p) is not None else {mid}
        out = set()
        for n in names_in(self.defs[mid]["formula"]):
            if self.val(n, p) is None: out |= self.missing(n, p, seen)
        return out


# ---------- presentation ----------
def num(v, dp=1):
    s = f"{Decimal(repr(round(abs(float(v)), 9))).quantize(Decimal(1).scaleb(-dp), ROUND_HALF_UP):,f}"
    if dp and s.endswith("." + "0" * dp): s = s[:-dp - 1]
    return ("-" if v < 0 and float(s.replace(",", "")) != 0 else "") + s


def fmt(v, unit, sym="₹", scale="lakh", dp=None):
    if v is None: return "n/a"
    if unit == "money":
        s = num(abs(v), 1 if dp is None else dp)
        return ("-" if v < 0 and s != "0" else "") + sym + s + ("" if scale == "unit" else " " + scale)
    if unit == "unit_money":
        s = num(abs(v), 0 if dp is None and abs(v) >= 20 else 1)
        return ("-" if v < 0 and s != "0" else "") + sym + s
    d = 1 if dp is None else dp
    if unit == "pct": return num(v, d) + "%"
    if unit == "pp": return num(v, d) + " pp"
    if unit == "bps": return num(v, 0) + " bps"
    if unit == "days": return num(v, 0 if dp is None else dp) + " days"
    if unit == "months": return num(v, d) + " months"
    if unit == "x": return num(v, 2 if dp is None else dp) + "x"
    return num(v, 0 if dp is None and abs(v) >= 100 else d)


def metric_name(mid, company=None, defs=None):
    d = (defs or DEFS).get(mid) or INPUTS.get(mid)
    if not d: return mid.replace("x_", "", 1).replace("_", " ").capitalize()
    n = d["name"]
    c = company or {}
    if mid == "volume" and c.get("volume_label"): return c["volume_label"]
    if mid == "sites" and c.get("sites_label"): return c["sites_label"]
    v, s = c.get("volume_noun") or "unit", c.get("sites_noun") or "site"
    return n.replace("{Vs}", plural(v).capitalize()).replace("{vs}", plural(v)).replace("{v}", v).replace("{s}", s)


def plural(w):
    return w if w.endswith("s") else w[:-1] + "ies" if w.endswith("y") and w[-2:-1] not in "aeiou" else w + "s"


def singular(w):
    return w[:-3] + "y" if w.endswith("ies") else w[:-1] if w.endswith("s") and not w.endswith("ss") else w
