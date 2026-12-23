#!/usr/bin/env python3
"""Builds assets/demo.json: the isolated NeuroLens demonstration, its test file and its walkthrough.
The walkthrough's expected results are worked out here from the workbook's cells with plain arithmetic. This file does not use the calculation engine.
Usage: python build_demo.py DEMO_SNAPSHOT.json"""
import base64, json, sys
from pathlib import Path
import openpyxl
ROOT = Path(__file__).resolve().parent.parent; IN = ROOT / "tests" / "sample_inputs"


def rows(path):
    """{label start: (row number, values)} and the opening balances."""
    ws = openpyxl.load_workbook(path, data_only=True).active; out = {}
    for r in ws.iter_rows():
        if isinstance(r[0].value, str): out[r[0].value] = (r[0].row, [c.value for c in r[1:]])
    return lambda s: next(v for k, v in out.items() if k.lower().startswith(s.lower()))


def cash_out(path, delay):
    """Months until cash is gone. path = (cash, collections, outflow, largest customer's share). delay moves that customer's receipts later."""
    cash, col, outflow, top = path; held = []; m = 0
    while m < 60:
        m += 1; inflow = col
        if delay: held.append(col * top); inflow = col * (1 - top) + (held[m - 1 - delay] if m > delay else 0)
        burn = outflow - inflow
        if cash < burn: return m - 1 + cash / burn
        cash -= burn


def verify():
    g = rows(IN / "NeuroLens_MIS.xlsx"); (rr, rev), (mr, gm), (_, opex), (ar, rec), (cr, cash), (_, top) = (g(x) for x in ("Revenue", "Gross margin", "Operating expenses", "Receivables", "Cash balance", "Largest customer")); D, N = 5, 4; col = "BCDEFG"
    burn, coll = cash[N] - cash[D], rec[N] + rev[D] - rec[D]; c3 = [rec[i - 1] + rev[i] - rec[i] for i in (3, 4, 5)]; rate = sum(c3) / sum(rev[3:6]); start = (cash[D], rev[D] * rate, rev[D] * (1 - gm[D] / 100) + opex[D], top[D] / 100); base, late = cash_out(start, 0), cash_out(start, 2)
    c = lambda r, i: f"{col[i]}{r}"; warn = [i for i in range(6) if gm[i] < 55]; crit50, crit45 = [i for i in warn if gm[i] < 50], [i for i in warn if gm[i] < 45]; assert crit50 == [5] and crit45 == [] and warn == [4, 5]
    X = lambda label, value, metric=None, period="2026-12", unit="money", scenario=None: dict(label=label, value=round(value, 6), metric=metric, period=period, unit=unit, scenario=scenario)
    return [dict(title="Trace December cash burn", go="metric:net_burn", do="Open December and expand Net cash burn in All Metrics.", why=f"November closing cash of {cash[N]} (cell {c(cr, N)}) less December closing cash of {cash[D]} (cell {c(cr, D)}).", expect=[X("Net cash burn", burn, "net_burn")]),
            dict(title="Trace estimated collections", go="metric:collections", do="Expand Collections in All Metrics.", why=f"Opening receivables {rec[N]} ({c(ar, N)}) plus revenue {rev[D]} ({c(rr, D)}) less closing receivables {rec[D]} ({c(ar, D)}). The MIS does not report credit sales, so all revenue is treated as credit sales.", expect=[X("Collections", coll, "collections"), X("Collections to revenue", coll / rev[D] * 100, "collection_rate", unit="pct")]),
            dict(title="Change a threshold", go="rule:gross_margin", do="Set the critical threshold to 45, and Applies from to December 2026, then save.", why=f"Gross margin was {gm[N]}% in November and {gm[D]}% in December. At 50, December is critical. At 45, it becomes a warning, because {gm[D]} is still below the 55 warning level. The separate rule on margin movement over three months stays critical: margin fell {(gm[2] - gm[5]) * 100} basis points since September, and that rule has its own limits.", expect=[X("November gross margin", gm[N], "gross_margin", "2026-11", "pct"), X("December gross margin", gm[D], "gross_margin", unit="pct"), X("Change over three months", (gm[5] - gm[2]) * 100, "gross_margin_3m_bps", unit="bps")]),
            dict(title="Compare cash runway with a 60-day payment delay", go="overview", do="Look at Runway and fundraising on the company Overview.", why=f"Both cases start from {cash[D]} of cash, December revenue, margin and costs, and collections at {rate * 100:.1f}% of revenue, the October to December average. The delay moves {top[D]}% of receipts two months later and loses none. It assumes the largest customer pays at the average rate and is one customer throughout; the MIS confirms neither.", expect=[X("Base runway", base, unit="months", scenario="base"), X("With the delay", late, unit="months", scenario="delay")]),
            dict(title="Upload the next month, twice", go="january", do="Process the January test file. Check that December is still under Reviews & History. Then process the same file again.", why="The first upload adds January 2027 once. The second is recognised as already imported. January is synthetic test data.", expect=[]),
            dict(title="See a meeting note become a question", go="evidence", do="Open Linked evidence on the Overview, then read Questions for management.", why="The sample board note says one customer would pay ₹20 lakh by December. The MIS gives only total receivables, so the commitment is marked Pending verification and the question asks for the customer ledger. The note is invented, and shipped with the demo; no live exchange takes place.", expect=[])]


if __name__ == "__main__":
    s = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")); s["demo"] = True; s["title"] = "NeuroLens demonstration"; s["verify"] = verify(); b = lambda n: base64.b64encode((IN / n).read_bytes()).decode()
    s["files"] = {"NeuroLens_MIS.xlsx": b("NeuroLens_MIS.xlsx"), "SYNTHETIC_NeuroLens_MIS_2027-01.xlsx": b("SYNTHETIC_NeuroLens_MIS_2027-01.xlsx")}; (ROOT / "assets" / "demo.json").write_text(json.dumps(s, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"); [print(v["title"], [(e["label"], e["value"]) for e in v["expect"]]) for v in s["verify"]]
