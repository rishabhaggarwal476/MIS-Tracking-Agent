// Recalculates every metric, rule and scenario with the browser engine and compares with the Python results in a snapshot.
const fs = require("fs"), M = require("../assets/engine.js"), s = JSON.parse(fs.readFileSync(process.argv[2])); let n = 0, bad = [];
const eq = (a, b, w) => { n++; if ((a === null) !== (b === null) || (typeof a === "number" ? Math.abs(a - b) > 1e-3 * Math.max(1, Math.abs(b)) : a !== b)) bad.push([w, a, b]); };
for (const c of s.companies) {
  const defs = Object.fromEntries(Object.entries(c.defs).map(([k, d]) => [k, { ...d, custom: !!d.formula }])), inp = Object.fromEntries(c.inputs.map(i => [i, c.values[i]])), e = M.engine(inp, defs, s.config.scales[c.company.scale]);
  for (const m in defs) if (defs[m].formula) for (const p of c.periods) eq(e.val(m, p), c.values[m]?.[p] ?? null, m + " " + p);
  for (const l of c.alert_log) if (l.severity !== "Cleared") { const r = c.rules.find(r => r.rule_id === l.rule_id); if (r) { const [v, x] = M.level(e, r, l.period, c.targets, c.company.scale); eq(v, l.severity, l.rule_id + l.period); eq(x, l.value, "value " + l.rule_id); } }
  const a = { ...s.config.assumptions, ...Object.fromEntries(c.scenarios.map(x => [x.key, +x.value])) };
  for (const r of c.runway.filter(r => r.period === c.periods.at(-1))) { const d = JSON.parse(r.detail), x = M.runway(d.start, a, r.period, s.config.horizon), y = x.scenarios[d.kind]; eq(y.runway, r.runway_months, "runway " + d.kind); eq(y.cash_out, r.cash_out, "cash out"); eq(y.capital_18, r.capital_18m, "capital"); eq(y.buffer_breach, r.buffer_breach, "breach"); eq(x.advice, d.advice, "advice"); }
}
console.log(JSON.stringify({ compared: n, mismatches: bad.length, first: bad.slice(0, 5) })); process.exit(bad.length ? 1 : 0);
