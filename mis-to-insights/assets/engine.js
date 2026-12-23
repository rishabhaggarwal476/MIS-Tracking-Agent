// Browser copy of the calculation engine. Mirrors core.py, evaluate_alerts.py and forecast_runway.py; tests/parity.js checks they agree.
const MTI = (() => {
  const FN = new Set("prev avg sum prevavg growth cagr first or0 pos min max abs days months".split(" ")), WIN = new Set(["prev", "avg", "sum", "prevavg", "growth", "cagr"]);
  const shift = (p, n) => { const [y, m] = p.split("-").map(Number), i = y * 12 + m - 1 + n; return String(Math.floor(i / 12)).padStart(4, "0") + "-" + String((i % 12 + 12) % 12 + 1).padStart(2, "0"); };
  const mdays = p => { const [y, m] = p.split("-").map(Number); return new Date(Date.UTC(y, m, 0)).getUTCDate(); };
  const MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" "), label = p => p ? MON[+p.slice(5, 7) - 1] + "-" + p.slice(2, 4) : "";
  function parse(src) {
    const t = String(src).match(/\s*(\d+\.?\d*|\.\d+|[A-Za-z_]\w*|[-+*\/(),]|\S)/g)?.map(x => x.trim()) || []; let i = 0;
    const eat = x => { if (t[i] !== x) throw Error(t[i] ? `Unexpected "${t[i]}"` : "The formula is incomplete"); i++; };
    const add = () => { let a = mul(); while (t[i] === "+" || t[i] === "-") { const o = t[i++]; a = { o, a, b: mul() }; } return a; };
    const mul = () => { let a = un(); while (t[i] === "*" || t[i] === "/") { const o = t[i++]; a = { o, a, b: un() }; } return a; };
    const un = () => { if (t[i] === "-") { i++; return { o: "neg", a: un() }; } return prim(); };
    const prim = () => {
      const x = t[i]; if (x === undefined) throw Error("The formula is incomplete");
      if (x === "(") { i++; const a = add(); eat(")"); return a; }
      if (/^[\d.]/.test(x)) { i++; return { n: +x }; }
      if (/^[A-Za-z_]/.test(x)) {
        i++; if (t[i] !== "(") return { v: x };
        if (!FN.has(x)) throw Error(`"${x}" is not an approved function`); i++; const args = [];
        if (t[i] !== ")") { args.push(add()); while (t[i] === ",") { i++; args.push(add()); } } eat(")");
        if (WIN.has(x) && args.length > 1 && !(Number.isInteger(args[1].n) && args[1].n > 0 && args[1].n <= 60)) throw Error("The number of periods must be a whole number from 1 to 60");
        if (!args.length && x !== "months" && x !== "days") throw Error(`${x} needs a metric`);
        return { f: x, args };
      }
      throw Error(`"${x}" is not allowed in a formula`);
    };
    const r = add(); if (i < t.length) throw Error(`Unexpected "${t[i]}"`); return r;
  }
  const names = (n, s = new Set()) => { if (n.v && n.v !== "cu") s.add(n.v); [n.a, n.b, ...(n.args || [])].forEach(x => x && names(x, s)); return s; };
  // values holds every stored result; custom formulas are evaluated on top of them
  function engine(values, defs, cu, step = 1) {
    const memo = {}, trees = {}, stack = new Set();
    const val = (m, p) => {
      const k = m + "|" + p; if (k in memo) return memo[k]; const s = values[m]?.[p]; if (s !== undefined) return memo[k] = s;
      const d = defs[m]; if (!d?.custom || !d.formula || (step === 3 && d.monthly)) return memo[k] = null; if (stack.has(k)) throw Error("A metric cannot refer to itself");
      stack.add(k); try { return memo[k] = ev(trees[m] ||= parse(d.formula), p); } finally { stack.delete(k); }
    };
    const ev = (n, p) => {
      if (n.n !== undefined) return n.n; if (n.v) return n.v === "cu" ? cu : val(n.v, p);
      if (n.o === "neg") { const a = ev(n.a, p); return a === null ? null : -a; }
      if (n.o) { const a = ev(n.a, p), b = ev(n.b, p); if (a === null || b === null) return null; return n.o === "+" ? a + b : n.o === "-" ? a - b : n.o === "*" ? a * b : b === 0 ? null : a / b; }
      const f = n.f, a = n.args, k = WIN.has(f) && a[1] ? a[1].n : 1, at = i => ev(a[0], shift(p, -i * step));
      if (f === "prev") return at(k);
      if (f === "avg" || f === "sum" || f === "prevavg") { const o = f === "prevavg" ? 1 : 0, v = []; for (let i = 0; i < k; i++) { const x = at(i + o); if (x === null) { if (f !== "avg") return null; break; } v.push(x); } const s = v.reduce((x, y) => x + y, 0); return v.length ? f === "sum" ? s : s / v.length : null; }
      if (f === "growth") { const x = at(0), y = at(k); return x === null || y === null || y <= 0 ? null : (x - y) / y * 100; }
      if (f === "cagr") { const x = at(0), y = at(k); return x === null || y === null || y <= 0 || x <= 0 ? null : ((x / y) ** (1 / k) - 1) * 100; }
      if (f === "days") { let s = 0; for (let i = 0; i < (a[0]?.n ?? 1) * step; i++) s += mdays(shift(p, -i)); return s; }
      if (f === "months") return step;
      const v = a.map(x => ev(x, p));
      if (f === "first") return v.find(x => x !== null) ?? null; if (f === "or0") return v[0] ?? 0; if (f === "pos") return v[0] > 0 ? v[0] : null;
      return v.includes(null) ? null : f === "abs" ? Math.abs(v[0]) : Math[f](...v);
    };
    const missing = (m, p, seen = new Set()) => { if (seen.has(m)) return new Set(); seen.add(m); if (!defs[m]?.formula) return val(m, p) !== null ? new Set() : new Set([m]); const out = new Set(); for (const n of names(parse(defs[m].formula))) if (val(n, p) === null) missing(n, p, seen).forEach(x => out.add(x)); return out; };
    return { val, ev, defs, values, cu, step, missing };
  }
  const r6 = x => Math.round(x * 1e6) / 1e6, OPS = { "<": (a, b) => r6(a) < r6(b), ">": (a, b) => r6(a) > r6(b), "<=": (a, b) => r6(a) <= r6(b), ">=": (a, b) => r6(a) >= r6(b) };
  const nul = v => v === null || v === undefined || v === "", on = v => v === true || v === "TRUE" || v === undefined || v === null;
  function baseline(e, m, p, b, T, custom) {
    if (!b || b === "none") return null; const v = n => e.val(m, shift(p, -n)); if (b === "prev") return v(1); if (b === "prev_quarter") return v(3); if (b === "yoy") return v(12);
    if (b === "avg3" || b === "avg6") { let s = 0; for (let i = 1; i <= +b[3]; i++) { const x = v(i); if (x === null) return null; s += x; } return s / +b[3]; }
    if (b === "peak") { let x = null; for (let i = 1; i <= 60; i++) { const y = v(i); if (y !== null && (x === null || y > x)) x = y; } return x; } if (b === "custom") return nul(custom) ? null : +custom;
    const src = { budget: ["budget", "aop"], aop: ["aop", "budget"] }[b] || [b], ok = T.filter(t => t.metric_id === m && src.includes(t.source) && on(t.active));
    const t = ok.find(t => t.period_type === "month" && t.period === p) || ok.find(t => t.period_type === "standing"); return t ? +t.value : null;
  }
  const FAC = { unit: 1, thousand: 1e3, lakh: 1e5, million: 1e6, crore: 1e7, billion: 1e9 };
  const thr = (v, u, mu, scale) => nul(v) ? null : mu === "money" && FAC[u] ? +v * FAC[u] / FAC[scale] : +v;
  function measure(e, c, p, T) {
    const m = c.metric_id, how = c.method || "value", v = e.val(m, p); if (v === null) return null; if (how === "value") return v;
    if (how === "streak_worse") { const d = e.defs[m]?.dir || "up"; let n = 0; while (n < 60) { const a = e.val(m, shift(p, -n)), b = e.val(m, shift(p, -n - 1)); if (a === null || b === null || !(d === "down" ? a > b : a < b)) break; n++; } return n; }
    const b = baseline(e, m, p, c.basis, T, c.custom_base); if (b === null) return null; return how === "pct_change" ? b === 0 ? null : (v - b) / Math.abs(b) * 100 : (v - b) * (how === "bps_change" ? 100 : 1);
  }
  function level(e, r, p, T, scale) {
    if (r.method === "combined") { const cs = typeof r.conditions === "string" ? JSON.parse(r.conditions || "[]") : r.conditions || [], ms = cs.map(c => measure(e, c, p, T)), h = cs.map((c, i) => ms[i] !== null && OPS[c.op](ms[i], thr(c.value, c.unit, e.defs[c.metric_id]?.unit, scale))); const hit = h.length && (r.logic === "OR" ? h.some(Boolean) : h.every(Boolean)); return [hit ? r.level === "Critical" ? "Critical" : "Warning" : null, ms[0] ?? null]; }
    const n = +(r.streak || 1), ms = []; for (let i = 0; i < n; i++) ms.push(measure(e, r, shift(p, -i), T));
    for (const s of ["critical", "warning"]) { const t = thr(r[s], r.unit, e.defs[r.metric_id]?.unit, scale); if (t !== null && ms.every(m => m !== null && OPS[r.op || "<"](m, t))) return [s[0].toUpperCase() + s.slice(1), ms[0]]; }
    return [null, ms[0]];
  }
  function simulate(e, r, ps, T, scale) {
    const rows = ps.map(p => [p, ...level(e, r, p, T, scale)]), w = rows.filter(x => x[1] === "Warning").map(x => label(x[0])), c = rows.filter(x => x[1] === "Critical").map(x => label(x[0])), b = rows.filter(x => x[2] === null).length;
    return { rows, text: `This rule would have triggered ${w.length} warning${w.length === 1 ? "" : "s"}${w.length ? ` (${w.join(", ")})` : ""} and ${c.length} critical alert${c.length === 1 ? "" : "s"}${c.length ? ` (${c.join(", ")})` : ""} in the last ${rows.length} months.` + (b ? ` ${b} month${b === 1 ? "" : "s"} could not be tested because the data is not available.` : "") };
  }
  function runway(s, a, p, H) {
    const run = kind => {
      let cash = s.cash + (a.fund_committed_financing || 0), path = [], def = [];
      for (let i = 1; i <= H; i++) {
        let col = null, exp = null, out;
        if (s.method === "burn") out = s.avg_burn * (kind === "base" ? 1 : 1.2);
        else {
          const rev = s.revenue * (1 + a.revenue_growth_pct / 100) ** i, m = s.margin + a.margin_change_pp / 100, op = s.opex * (1 + a.opex_growth_pct / 100) ** i; let cg = rev * (1 - m); col = rev * s.rate;
          if (kind === "delay") { const due = col * s.top, k = Math.trunc(a.delay_months); def.push(due); col += (i > k ? def[i - 1 - k] : 0) - due; }
          if (kind === "churn") { const l = rev * s.top; cg -= l * (1 - m) * a.avoidable_cogs_pct / 100; col = (rev - l) * s.rate; }
          if (kind === "shock") { const r = rev * (1 - a.revenue_shock_pct / 100); cg = r * (1 - m + a.margin_shock_pp / 100); col = r * s.rate; }
          exp = cg + op + a.capex_monthly - s.other; out = exp - col;
        }
        path.push({ i, open: cash, collections: col, expenditure: exp, burn: out, close: cash - out }); cash -= out;
      }
      const h = path.find(r => r.close < 0 && r.burn > 0); return [path, h ? h.i - 1 + h.open / h.burn : null];
    };
    const kinds = s.method === "burn" ? { base: "Base case", shock: "Downside: burn 20% higher" } : s.top * 100 >= a.concentration_trigger_pct ? { base: "Base case", delay: `Downside: largest customer pays ${Math.round(a.delay_months * 30)} days late`, churn: "Downside: largest customer leaves" } : { base: "Base case", shock: `Downside: revenue ${Math.round(a.revenue_shock_pct)}% lower and margin ${Math.round(a.margin_shock_pp)} points lower` };
    const avg = (x, k) => x.slice(0, 3).reduce((t, r) => t + r[k], 0) / 3, at = x => shift(p, Math.floor(x) + 1), out = {}; const [bp] = run("base"), buf = Math.max(avg(bp, "burn"), 0) * a.fund_buffer_months;
    for (const k in kinds) {
      const [path, r] = run(k), x = { kind: k, name: kinds[k], opening: path[0].open, collections: path[0].collections === null ? null : avg(path, "collections"), expenditure: path[0].expenditure === null ? null : avg(path, "expenditure"), burn: avg(path, "burn"), runway: r, cash_out: r === null ? null : at(r), buffer: buf, path: path.map(z => z.close) };
      const br = path.find(z => z.close < buf); x.buffer_breach = buf > 0 ? path[0].open < buf ? p : br ? shift(p, br.i) : null : null;
      if (r !== null) { x.recommended = at(r - a.fund_duration_months - a.fund_buffer_months); x.latest = at(r - a.fund_duration_months - a.fund_contingency_months); }
      for (const h of [18, 24]) x["capital_" + h] = Math.max(path.slice(0, h).reduce((t, z) => t + z.burn, 0) + buf - path[0].open, 0); out[k] = x;
    }
    const down = Object.values(out).filter(x => x.kind !== "base").reduce((m, x) => (x.runway ?? 999) < (m.runway ?? 999) ? x : m), b = out.base;
    const advice = b.runway === null ? "No fundraising is needed to fund operations on the base case." : b.latest <= p ? `Start fundraising now. On current figures the recommended start was ${label(b.recommended)} and the latest sensible start was ${label(b.latest)}.` : b.recommended <= p ? `Start fundraising now. The recommended date (${label(b.recommended)}) has passed; the latest sensible start is ${label(b.latest)}.` : `Start fundraising by ${label(b.recommended)}, and no later than ${label(b.latest)}.`;
    return { scenarios: out, downside: down.kind, advice };
  }
  const num = (v, d = 1) => { let s = (Math.round((Math.abs(v) + 1e-9) * 10 ** d) / 10 ** d).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }); if (d && /\.0+$/.test(s)) s = s.replace(/\.0+$/, ""); return (v < 0 && s !== "0" ? "-" : "") + s; };
  function fmt(v, u, sym = "₹", scale = "lakh") {
    if (v === null || v === undefined || Number.isNaN(v)) return "n/a"; const neg = (s, t) => (v < 0 && s !== "0" ? "-" : "") + sym + s + t;
    if (u === "money") return neg(num(Math.abs(v)), scale === "unit" ? "" : " " + scale); if (u === "unit_money") return neg(num(Math.abs(v), Math.abs(v) >= 20 ? 0 : 1), "");
    return u === "pct" ? num(v) + "%" : u === "pp" ? num(v) + " pp" : u === "bps" ? num(v, 0) + " bps" : u === "days" ? num(v, 0) + " days" : u === "months" ? num(v) + " months" : u === "x" ? num(v, 2) + "x" : num(v, Math.abs(v) >= 100 ? 0 : 1);
  }
  return { parse, names, engine, measure, level, simulate, runway, shift, label, fmt, num, on, thr, mdays };
})();
if (typeof module !== "undefined") module.exports = MTI;
