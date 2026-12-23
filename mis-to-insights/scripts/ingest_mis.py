"""Reads Excel, CSV, PDF and pasted tables into standard records. Never alters the source file."""
import csv, datetime as dt, io, re
from pathlib import Path
import openpyxl
from core import INPUTS, SETTINGS, fy, shift
import map_metrics as mm

MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MRE = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
START = SETTINGS["fiscal_year_start_month"]
yr = lambda s: int(s) + 2000 if len(s) == 2 else int(s)
SCOPES = [("budget", r"\b(budget|budgeted|plan|aop|target)\b"), ("forecast", r"\b(forecast|projected|projection|estimate)\b"), ("actual", r"\b(actuals?|act)\b")]


def parse_period(v):
    """(frequency, period, leftover text) or None."""
    if isinstance(v, (dt.datetime, dt.date)): return "M", f"{v.year}-{v.month:02d}", ""
    if not isinstance(v, str) or not 3 < len(v.strip()) < 45: return None
    s = v.strip().lower()
    tests = [(rf"\b(\d{{1,2}})[-/ ]{MRE}[-/ ,']*(\d{{4}}|\d{{2}})\b", lambda m: ("M", yr(m[3]), MONTHS[m[2]])),
             (rf"\b{MRE}[\s\-'/.,]*(\d{{4}}|\d{{2}})\b", lambda m: ("M", yr(m[2]), MONTHS[m[1]])),
             (r"\b(20\d\d)-(\d\d)(-\d\d)?\b", lambda m: ("M", int(m[1]), int(m[2]))),
             (r"\b\d{1,2}[/.](\d{1,2})[/.](20\d\d)\b", lambda m: ("M", int(m[2]), int(m[1])))]
    for rx, f in tests:
        m = re.search(rx, s)
        if m:
            q, y, mo = f(m)
            if 1 <= mo <= 12: return q, f"{y}-{mo:02d}", (s[:m.start()] + " " + s[m.end():]).strip(" -|:()")
    m = re.search(r"\bq([1-4])[\s\-]*(?:fy)?\s*'?(20\d\d-)?(\d{4}|\d{2})\b", s)
    if m:
        e = yr(m[3]); sm = START + (int(m[1]) - 1) * 3 + 2
        base = f"{e - 1 if START > 1 else e}-01"
        return "Q", shift(base, sm - 1), (s[:m.start()] + " " + s[m.end():]).strip(" -|:()")
    m = re.fullmatch(r"fy\s*'?(20\d\d-)?(\d{4}|\d{2})(.*)", s)
    if m: return "A", shift(f"{yr(m[2])}-01", START - 2), m[3].strip(" -|:()")
    return None


def parse_num(v):
    if isinstance(v, bool) or v is None: return None
    if isinstance(v, (int, float)): return v
    s = str(v).strip().replace(",", "").replace("₹", "").replace("$", "").replace("%", "").strip()
    neg = s.startswith("(") and s.endswith(")")
    try: x = float(s.strip("()"))
    except ValueError: return None
    return -x if neg else x


def unit_of(text):
    t = str(text).lower()
    cur = "INR" if re.search(r"₹|\binr\b|\brs\.?\b|rupee", t) else "USD" if re.search(r"\$|\busd\b", t) else "EUR" if re.search(r"€|\beur\b", t) else "GBP" if re.search(r"£|\bgbp\b", t) else None
    sc = "crore" if re.search(r"\bcrores?\b|\bcr\b", t) else "lakh" if re.search(r"\blakhs?\b|\blacs?\b", t) else "million" if re.search(r"\bmillions?\b|\bmn\b", t) else "billion" if re.search(r"\bbillions?\b|\bbn\b", t) else "thousand" if re.search(r"'000|\bthousands?\b|\b000s\b", t) else None
    return cur, sc


def scope_of(text, default="actual"):
    return next((s for s, rx in SCOPES if re.search(rx, str(text).lower())), default)


def grids(path=None, text=None):
    """Yield (sheet name, rows, number formats, note) for every table-bearing sheet."""
    if text is not None:
        rows = [re.split(r"\t|\s*\|\s*|,(?!\d{3}\b)|\s{2,}", l.strip().strip("|").strip()) for l in text.splitlines() if l.strip() and not re.fullmatch(r"[\s|:\-]+", l)]
        yield "Pasted table", rows, {}, []; return
    p = Path(path); ext = p.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        wv, wf = openpyxl.load_workbook(p, data_only=True), openpyxl.load_workbook(p)
        for ws in wv:
            rows = [[c.value for c in r] for r in ws.iter_rows()]
            fm = {(c.row - 1, c.column - 1): c.number_format for r in ws.iter_rows() for c in r if c.value is not None and "%" in str(c.number_format)}
            notes = [f"{ws.title}!{c.coordinate}" for r in wf[ws.title].iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith("=") and ws[c.coordinate].value is None]
            for mr in ws.merged_cells.ranges:  # carry merged headings across their columns
                v = rows[mr.min_row - 1][mr.min_col - 1]
                for c in range(mr.min_col - 1, mr.max_col):
                    if c < len(rows[mr.min_row - 1]) and mr.min_col > 1: rows[mr.min_row - 1][c] = v
            yield ws.title, rows, fm, notes
    elif ext in (".csv", ".tsv", ".txt"):
        raw = p.read_text(encoding="utf-8-sig")
        try: d = csv.Sniffer().sniff(raw[:4000], ",\t;|")
        except csv.Error: d = csv.excel
        yield p.stem, list(csv.reader(io.StringIO(raw), d)), {}, []
    elif ext == ".pdf":
        import pdfplumber
        with pdfplumber.open(p) as pdf:
            for i, pg in enumerate(pdf.pages, 1):
                head = (pg.extract_text() or "").splitlines()[:3]
                for t in pg.extract_tables():
                    yield f"Page {i}", [[h] for h in head] + [[c or "" for c in r] for r in t], {}, []
    else:
        raise ValueError(f"{ext} files are not read by the table engine. Ask Claude to extract the tables, then paste them.")


def company_from(rows, name, filename, known):
    head = [str(v) for r in rows[:6] for v in r if isinstance(v, str)]
    for k, cid in known.items():
        if any(re.search(rf"\b{re.escape(k)}\b", h.lower()) for h in head + [re.sub(r"[_\-]", " ", str(filename).lower())]): return k
    for h in head[:3]:
        m = re.match(r"\s*(.+?)\s*(\(|:|\||–| - |\bMIS\b|monthly|management)", h, re.I)
        if m and 2 < len(m[1]) < 60 and not parse_period(m[1]) and not re.fullmatch(r"(metric|particulars|month|summary|p&l).*", m[1], re.I): return m[1].strip()
    s = re.split(r"[_\- ]*(MIS|monthly|financials|report)\b|_?\d{4}", Path(filename).stem.replace("_", " "), flags=re.I)[0].strip()
    return s or name


def col(c):
    s = ""; c += 1
    while c: c, r = divmod(c - 1, 26); s = chr(65 + r) + s
    return s


def parse_mis(path=None, text=None, filename=None, known=None, company=None):
    """Parse one upload. Returns {company name: {records, openings, issues, currency, scale, labels}}."""
    filename = filename or (Path(path).name if path else "Pasted table"); out = {}
    for sheet, rows, fm, uncached in grids(path, text):
        rows = [list(r) for r in rows]
        width = max((len(r) for r in rows), default=0)
        for r in rows: r += [None] * (width - len(r))
        cname = company or company_from(rows, sheet, filename, known or {})
        b = out.setdefault(cname, dict(records=[], openings=[], issues=[], currency=None, scale=None, labels=[]))
        top = " ".join(str(v) for r in rows[:6] for v in r if isinstance(v, str))
        scur, sscale = unit_of(re.sub(r"\n", " ", " ".join(str(v) for r in rows[:4] for v in r if isinstance(v, str) and not parse_period(v))))
        b["currency"], b["scale"] = b["currency"] or scur, b["scale"] or sscale
        ytd_sheet = bool(re.search(r"\bytd\b|cumulative|year to date", (top + " " + sheet).lower()))
        ent = "standalone" if "standalone" in (sheet + top).lower() else "division: " + sheet if re.search(r"\b(division|segment|business unit)\b", sheet.lower()) else "company"
        if uncached: b["issues"].append(dict(check="Formula without a saved value", severity="fail", detail=f"{len(uncached)} formula cells have no stored result: {', '.join(uncached[:5])}", needed="Open the file in Excel or Sheets, save it and upload again"))
        taken = set()

        def emit(lab, v, per, tag, r, c, scol):
            cell = f"{col(c)}{r + 1}" if path and not str(filename).endswith(".pdf") else f"row {r + 1}"
            if isinstance(v, str) and v.strip().startswith("#"):
                b["issues"].append(dict(check="Formula error", severity="fail", period=per[1], detail=f"{lab} shows {v.strip()} at {sheet}!{cell}", needed=f"Corrected {lab}")); return
            x = parse_num(v)
            if x is None:
                b["issues"].append(dict(check="Missing value", severity="warn", period=per[1], detail=f"{lab} is blank or not numeric at {sheet}!{cell}", needed=f"{lab} for {per[1]}")); return
            cur, sc = unit_of(lab)
            b["records"].append(dict(label=lab, value=x, raw=v, period=per[1], freq=per[0], scope=scope_of(tag, scol), ytd=ytd_sheet or bool(re.search(r"\bytd\b|cumulative", tag + " " + lab.lower())),
                                     entity=ent, sheet=sheet, cell=cell, currency=cur or scur, scale=sc, sheet_scale=sscale, pct_fmt=(r, c) in fm))
            if lab not in b["labels"]: b["labels"].append(lab)

        # horizontal tables: a row of period headings
        heads = []
        for r, row in enumerate(rows):
            ps = {c: parse_period(v) for c, v in enumerate(row) if c > 0 and parse_period(v)}
            if ps and sum(parse_num(rows[q][c]) is not None for c in ps for q in range(r + 1, min(r + 12, len(rows)))) >= 2 and not any(parse_num(row[c]) is not None and not isinstance(row[c], (dt.date, dt.datetime)) for c in range(1, width) if c not in ps):
                heads.append((r, ps))
        scol = scope_of(sheet)
        for i, (r0, ps) in enumerate(heads):
            end = heads[i + 1][0] if i + 1 < len(heads) else len(rows); first = min(ps)
            band = {c: " ".join(str(rows[q][c]) for q in (r0 - 1, r0 + 1) if 0 <= q < len(rows) and isinstance(rows[q][c], str) and not re.search(r"\d", str(rows[q][c])) and scope_of(rows[q][c], "")) for c in ps}
            for r in range(r0 + 1, end):
                taken.add(r)
                lab = next((str(v).strip() for v in rows[r][:first] if isinstance(v, str) and v.strip()), None)
                if not lab: continue
                if re.match(r"opening\b", lab.lower()):
                    v = next((parse_num(x) for x in rows[r][first:] if parse_num(x) is not None), None)
                    if v is not None: b["openings"].append(dict(label=re.sub(r"(?i)^opening\s*", "", lab), value=v, first=min(x[1] for x in ps.values()), sheet=sheet, cell=f"{col(first)}{r + 1}", scale=unit_of(lab)[1], sheet_scale=sscale))
                    continue
                if all(v in (None, "") for v in rows[r][first:]): continue
                for c, per in ps.items(): emit(lab, rows[r][c], per, (per[2] + " " + band[c]).strip(), r, c, scol)
        # vertical tables: a column of periods
        if not heads:
            for c in range(width):
                rs = [r for r in range(len(rows)) if parse_period(rows[r][c])]
                if len(rs) >= 2 or (len(rs) == 1 and rs[0] > 0 and sum(parse_num(v) is not None for v in rows[rs[0]]) >= 2):
                    h = rows[rs[0] - 1]
                    for r in rs:
                        per = parse_period(rows[r][c])
                        for k in range(width):
                            if k != c and isinstance(h[k], str) and h[k].strip(): emit(h[k].strip(), rows[r][k], per, per[2], r, k, scol)
                    break
    return {k: v for k, v in out.items() if v["records"]}


def standardise(b, comp, saved=None):
    """Map labels, convert units into the company's reporting unit and unwind year-to-date figures."""
    S = SETTINGS["scales"]; issues, maps, recs = list(b["issues"]), {}, []
    comp.setdefault("currency", None)
    if not comp.get("currency"): comp["currency"] = b["currency"] or SETTINGS["default_currency"]
    if not comp.get("scale"): comp["scale"] = b["scale"] or next((r["scale"] for r in b["records"] if r["scale"] and r["currency"]), None) or "unit"
    base = S[comp["scale"]]

    def conv(mid, x, r):
        u = INPUTS.get(mid, {}).get("unit")
        if u is None: u = "pct" if "%" in r["label"] else "money" if unit_of(r["label"])[0] else "count"
        if u == "pct": return x * 100 if r.get("pct_fmt") else x
        s = r["scale"] or (r["sheet_scale"] if u == "money" else None)
        if u == "money": return x * S[s] / base if s else x
        return x * S[s] if s else x

    for r in b["records"]:
        mid, conf, note = mm.match(r["label"], saved)
        unit = INPUTS.get(mid, {}).get("unit", "count")
        if unit == "money" and r["currency"] and r["currency"] != comp["currency"]:
            issues.append(dict(check="Currency mismatch", severity="fail", period=r["period"], detail=f"{r['label']} is in {r['currency']} but this company reports in {comp['currency']}. The value was not imported.", needed="Figures in the reporting currency, or an approved exchange rate")); continue
        if unit == "money" and not (r["scale"] or r["sheet_scale"]) and base != 1 and not any(i["check"] == "Unit not stated" for i in issues):
            issues.append(dict(check="Unit not stated", severity="warn", detail=f"No unit is stated on {r['sheet']}. Values were read in {comp['scale']}.", needed="Confirmation of the reporting unit"))
        maps[r["label"]] = (mid, conf, note, f"{r['sheet']}!{r['cell']}")
        recs.append({**r, "metric": mid, "value": conv(mid, r["value"], r)})
    pct = {}
    for r in recs:
        if INPUTS.get(r["metric"], {}).get("unit") == "pct" and not r.get("pct_fmt"): pct.setdefault(r["label"], []).append(r)
    for lab, rs in pct.items():
        if rs[0]["metric"] in ("gross_margin_rep", "top_customer_pct", "utilisation_rep") and all(0 <= abs(r["value"]) <= 1 for r in rs):
            for r in rs: r["value"] *= 100
            issues.append(dict(check="Percentage scale", severity="info", detail=f"{lab} was supplied as a fraction and read as a percentage.", needed=""))
    # unwind YTD flows
    ytd = {}
    for r in recs:
        if r["ytd"] and INPUTS.get(r["metric"], {}).get("kind", "flow") == "flow" and r["freq"] == "M": ytd.setdefault((r["metric"], r["scope"], r["entity"]), []).append(r)
    drop = []
    for k, rs in ytd.items():
        cum = {r["period"]: r["value"] for r in rs}
        for r in rs:
            if int(r["period"][5:]) == START: continue
            p0 = shift(r["period"], -1)
            if p0 in cum and fy(p0, START) == fy(r["period"], START): r["value"] -= cum[p0]
            else: r["needs_history"] = True
    if ytd: issues.append(dict(check="Cumulative figures", severity="info", detail=f"{len(ytd)} metrics were reported year to date and converted to single months.", needed=""))
    ops = []
    for o in b["openings"]:
        mid, conf, note = mm.match(o["label"], saved)
        ops.append({**o, "metric": mid, "value": conv(mid, o["value"], o), "period": shift(o["first"], -1)})
    comp["sector"] = comp.get("sector") or mm.detect_sector(b["labels"])
    for lab, (mid, *_x) in maps.items():
        if mid == "volume" and not comp.get("volume_noun"): comp["volume_noun"], comp["volume_label"] = mm.noun(lab), re.sub(r"\s*\(.*?\)", "", lab)
        if mid == "sites" and not comp.get("sites_noun"): comp["sites_noun"], comp["sites_label"] = mm.noun(lab), re.sub(r"\s*\(.*?\)", "", lab)
    return recs, ops, maps, issues
