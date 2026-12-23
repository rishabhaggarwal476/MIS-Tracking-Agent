"""The portfolio tracker: a Google Sheets-compatible workbook that is the single authoritative record."""
import json, os, re, shutil, subprocess, tempfile, zipfile
from pathlib import Path
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.datavalidation import DataValidation
from core import now

# table: (tab name, columns). '*' marks a column people may edit; '=' marks a live formula that is never read back.
TABLES = {
    "priorities": ("Priority KPIs", "priority_id company_id metric_id =metric =current_value unit *level *order *target *direction *owner *deadline *instructions source active* updated_at updated_by rev"),
    "issues": ("Actions", "issue_id company_id issue_type severity status headline evidence implication impact action *owner *due_date *workflow *management_response first_period last_period next_review resolved_on original_observation timeline question info_needed measure value updated_at updated_by rev"),
    "reviews": ("Reviews", "review_id company_id period revision is_current status quality headline assessment changes concerns_text questions_text label content created_at"),
    "managers": ("Managers", "manager_id *name *email *role *notify_mode *active updated_at updated_by rev"),
    "assignments": ("Assignments", "assignment_id company_id manager_id *role *from *to updated_at updated_by rev"),
    "companies": ("Companies", "company_id *name *aliases *sector *subsector *business_model *stage *description *investment_date *investment_notes *thesis_source *management *status_note currency scale fiscal_start sites_noun sites_label volume_noun volume_label *expected_day *reporting_frequency *fundraising_started *record_status archived_on created_at updated_at updated_by rev"),
    "periods": ("Periods", "company_id period quality file_id reviewed_at revision"),
    "metrics": ("Metrics", "key company_id period metric_id scope revision is_current kind value unit source inputs created_at"),
    "definitions": ("Definitions", "definition_id company_id metric_id name category unit direction formula description note origin *active updated_at updated_by rev"),
    "mappings": ("Mappings", "company_id label *metric_id confidence treatment source_ref first_seen"),
    "targets": ("Targets", "target_id company_id metric_id *source *period_type *period *value *direction *value_high *note *active updated_at updated_by rev"),
    "rules": ("Rules", "rule_id company_id metric_id *name *enabled *level *method *basis *op *warning *critical *unit *streak *conditions *logic *frequency *notify *manager_id *escalation *effective_from *effective_to origin updated_at updated_by rev"),
    "alerts": ("Alerts", "alert_id rule_id company_id metric_id severity status first_period last_period value threshold message *workflow *assigned_to *snooze_until notify_reason updated_at updated_by rev"),
    "alert_log": ("Alert Log", "alert_id rule_id company_id period severity value threshold notified reason"),
    "commitments": ("Commitments", "commitment_id company_id *commitment *made_on *source *metric_id *op *target_value *due actual *status *evidence *customer_specific source_fact revisions updated_at updated_by rev"),
    "scenarios": ("Scenario Inputs", "company_id *key *value updated_at updated_by rev"),
    "runway": ("Runway", "company_id period scenario headline opening_cash collections expenditure avg_burn runway_months cash_out buffer_breach recommended_start latest_start capital_18m capital_24m detail"),
    "thesis": ("Thesis", "thesis_id company_id *pillar *expectation *metric_id *op *target_value *assessment *evidence updated_at updated_by rev"),
    "claims": ("Claims", "claim_id company_id document page claim metric_id period claimed_value unit mis_value variance variance_pct assessment note created_at"),
    "quality": ("Data Quality", "company_id period check status difference detail implication needed created_at"),
    "documents": ("Documents", "file_id company_id period doc_type file_name folder link fingerprint uploaded_at saved_to_drive"),
    "settings": ("Settings", "key *value updated_at updated_by rev"),
    "connections": ("Connections", "connection_id *name *link artifact_id *type *purpose *description *companies *periods *fields *access method *schedule *data_source status can_read can_write tested_at last_attempt last_success last_error records_in records_out demo updated_at updated_by rev"),
    "facts": ("Linked Evidence", "fact_id company_id connection_id record_id revision hash kind title text metric_id value original_value unit currency basis reporting_scope period as_of due customer_specific source_ref source_url author status *decision decided_by mis_value variance_pct assessment demo created_at updated_at updated_by rev"),
    "outgoing": ("Outgoing", "outgoing_id company_id connection_id kind period title text hash status approved_by approved_at sent_at result updated_at updated_by rev"),
    "exchange_log": ("Exchange Log", "exchange_id connection_id at direction method result added changed skipped disputed detail by"),
    "run_log": ("Run Log", "run_at action company_id period detail result"),
}
COLS = {t: [c.strip("*=") for c in v[1].split()] for t, v in TABLES.items()}
EDIT = {t: [c.strip("*") for c in v[1].split() if "*" in c] for t, v in TABLES.items()}
KEYS = {"priorities": "priority_id", "issues": "issue_id", "managers": "manager_id", "assignments": "assignment_id", "companies": "company_id", "definitions": "definition_id", "targets": "target_id",
        "rules": "rule_id", "alerts": "alert_id", "commitments": "commitment_id", "thesis": "thesis_id", "reviews": "review_id", "settings": "key", "connections": "connection_id", "facts": "fact_id", "outgoing": "outgoing_id"}
SHARED = ("managers", "settings", "connections", "exchange_log")      # belong to the portfolio, not to one company
CHOICES = {"level": "Critical,High,Standard", "status:commitments": "Open,On track,Achieved,Partially achieved,Missed,Revised,Pending verification", "workflow": "Open,Acknowledged,Assigned,Snoozed,Deferred,Resolved",
           "notify": "Immediate,Consolidated,Dashboard only", "notify_mode": "Immediate,Consolidated,Dashboard only", "frequency": "Every upload,Daily,Weekly,Fortnightly,Monthly,Quarterly,Annually,Specified date,On breach", "enabled": "TRUE,FALSE", "active": "TRUE,FALSE",
           "role:assignments": "Primary,Secondary", "record_status": "Active,Archived", "reporting_frequency": "Monthly,Quarterly,Annually", "method": "value,pct_change,abs_change,bps_change,streak_worse,combined", "basis": "none,prev,prev_quarter,yoy,budget,aop,management,investment_case,manager,avg3,avg6,peak,custom",
           "source:targets": "budget,aop,management,board,investment_case,manager,fundraising,minimum", "period_type": "month,quarter,year,by_date,standing", "direction:targets": "higher,lower,range,milestone",
           "assessment:thesis": "Strengthening,Intact,Under pressure,Impaired,Insufficient evidence"}
NAVY, GREY, LINE, EDITC = "1F3A5F", "F3F5F7", "D5DAE0", "FFFBE6"
HEAD = Font(name="Arial", size=10, bold=True, color="FFFFFF"); BODY = Font(name="Arial", size=10); BLUE = Font(name="Arial", size=10, color="0000FF")
FILL = PatternFill("solid", fgColor=NAVY); YEL = PatternFill("solid", fgColor=EDITC); THIN = Border(bottom=Side(style="thin", color=LINE))


def alike(a, b):
    """Equal for our purposes: blanks match, and a number that lost its last digit in a spreadsheet still matches."""
    a, b = (None if x == "" else x for x in (a, b)); fl = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    return abs(a - b) <= 1e-12 * max(1, abs(a)) if fl(a) and fl(b) else a == b


class Store:
    def __init__(self):
        self.t = {k: [] for k in TABLES}; self.changed = []

    def rows(self, t, **kw):
        return [r for r in self.t[t] if all(r.get(k) == v for k, v in kw.items())]

    def one(self, t, **kw):
        return next(iter(self.rows(t, **kw)), None)

    def add(self, t, **row):
        r = {c: row.get(c) for c in COLS[t] if c not in ("metric", "current_value") or t != "priorities"}
        if "rev" in COLS[t]: r["rev"] = r.get("rev") or 1
        for c in ("updated_at", "created_at"):
            if c in COLS[t] and not r.get(c): r[c] = now()
        self.t[t].append(r); self.changed.append((t, "added", r)); return r

    def update(self, t, r, by="agent", **kw):
        if all(alike(r.get(k), v) for k, v in kw.items()): return False
        r.update(kw)
        if "rev" in COLS[t]: r["rev"] = int(r.get("rev") or 0) + 1
        if "updated_at" in COLS[t]: r["updated_at"], r["updated_by"] = now(), by
        self.changed.append((t, "updated", r)); return True

    def log(self, action, company="", period="", detail="", result="ok"):
        self.t["run_log"].append(dict(run_at=now(), action=action, company_id=company, period=period, detail=detail, result=result))

    # ---- load ----
    @classmethod
    def load(cls, path):
        s = cls(); s.source = str(path)
        if not path or not Path(path).exists(): return s
        wb = openpyxl.load_workbook(path, data_only=True)
        for t, (tab, _) in TABLES.items():
            if tab not in wb.sheetnames: continue
            it = wb[tab].iter_rows(values_only=True); head = None
            for row in it:
                if head is None:
                    if row and row[0] in COLS[t]: head = list(row)
                    continue
                if all(v is None for v in row): continue
                r = {h: clean(h, v) for h, v in zip(head, row) if h}
                if t == "priorities": r.pop("metric", None); r.pop("current_value", None)
                s.t[t].append({**{c: None for c in COLS[t] if c not in (("metric", "current_value") if t == "priorities" else ())}, **r})
        return s

    # ---- save ----
    def save(self, path, compute=True):
        path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
        known = {v[0] for v in TABLES.values()} | {"Setup", "Portfolio"}
        extra = getattr(self, "source", None)
        if extra and Path(extra).exists() and extra.endswith("xlsx"):
            wb = openpyxl.load_workbook(extra)          # keep any tabs the team added
            for n in list(wb.sheetnames):
                if n in known: del wb[n]
        else:
            wb = openpyxl.Workbook(); del wb["Sheet"]
        n0 = len(wb.sheetnames)
        setup_tab(wb); portfolio_tab(wb, self)
        for t in TABLES: table_tab(wb, t, self)
        if n0: wb._sheets = wb._sheets[n0:] + wb._sheets[:n0]
        wb.active = 1
        for ws in wb: ws.sheet_view.tabSelected = ws.title == "Portfolio"
        tmp = path.with_suffix(".tmp.xlsx"); wb.save(tmp); tmp.replace(path)
        if compute: cache_values(path)
        return path


def clean(h, v):
    if hasattr(v, "strftime"): return v.strftime("%Y-%m-%d")
    if isinstance(v, str) and v in ("TRUE", "FALSE"): return v == "TRUE"
    return v


def style_head(ws, row, n):
    for c in range(1, n + 1):
        x = ws.cell(row, c); x.font, x.fill, x.alignment = HEAD, FILL, Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = f"{'C' if n > 4 else 'A'}{row + 1}"


WIDE = {"headline": 46, "evidence": 60, "implication": 50, "action": 50, "assessment": 70, "message": 60, "detail": 60, "description": 50, "formula": 46, "name": 30, "content": 20, "timeline": 40, "question": 60, "changes": 60, "concerns_text": 60, "questions_text": 60,
        "commitment": 46, "note": 36, "inputs": 46, "source": 30, "label": 36, "file_name": 40, "folder": 44, "original_observation": 46, "info_needed": 44, "key": 38, "issue_id": 30, "rule_id": 30, "metric_id": 24, "company_id": 16, "implication ": 50}


def table_tab(wb, t, s):
    tab, spec = TABLES[t]; ws = wb.create_sheet(tab); cols = COLS[t]
    ws.append(cols); style_head(ws, 1, len(cols))
    for i, c in enumerate(cols, 1): ws.column_dimensions[L(i)].width = WIDE.get(c, 15)
    big = len(s.t[t]) > 4000
    for n, r in enumerate(s.t[t], 2):
        vals = []
        for c in cols:
            v = r.get(c)
            if t == "priorities" and c == "metric": v = f'=IFERROR(INDEX(Definitions!$D:$D,MATCH(B{n}&"|"&C{n},Definitions!$A:$A,0)),C{n})'
            if t == "priorities" and c == "current_value":
                v = f'=IFERROR(INDEX(Metrics!$I:$I,MATCH(B{n}&"|"&INDEX(Portfolio!$D:$D,MATCH(B{n},Portfolio!$A:$A,0))&"|"&C{n}&"|actual",Metrics!$A:$A,0)),"")'
            if isinstance(v, (dict, list)): v = json.dumps(v, ensure_ascii=False)
            if isinstance(v, str) and len(v) > 32000: raise ValueError(f"{t}.{c} is too long for one cell")
            if isinstance(v, str) and v and v[0] in "=+@" and c not in ("metric", "current_value"): v = "'" + v if v[:1] != "=" else " " + v
            vals.append(v)
        ws.append(vals)
        if big: continue
        for i, c in enumerate(cols, 1):
            x = ws.cell(n, i); x.font, x.border = BLUE if c in EDIT[t] else BODY, THIN
            x.alignment = Alignment(vertical="top", wrap_text=WIDE.get(c, 0) >= 46 and c != "content")
            if c in EDIT[t]: x.fill, x.protection = YEL, Protection(locked=False)
            if isinstance(vals[i - 1], float): x.number_format = "#,##0.00"
            if c == "current_value": x.number_format = "#,##0.0"
    last = max(len(s.t[t]) + 1, 2) + 300
    for i, c in enumerate(cols, 1):
        ch = CHOICES.get(f"{c}:{t}") or (CHOICES.get(c) if c in EDIT[t] else None)
        if ch: dv = DataValidation(type="list", formula1=f'"{ch}"', allow_blank=True)
        elif c == "manager_id" and t in ("assignments", "rules"): dv = DataValidation(type="list", formula1="Managers!$A$2:$A$100", allow_blank=True)
        elif c == "company_id" and t in ("assignments", "targets", "commitments", "thesis"): dv = DataValidation(type="list", formula1="Companies!$A$2:$A$200", allow_blank=True)
        else: continue
        ws.add_data_validation(dv); dv.add(f"{L(i)}2:{L(i)}{last}")
    ws.auto_filter.ref = f"A1:{L(len(cols))}{max(len(s.t[t]) + 1, 1)}"
    if t in ("settings", "exchange_log", "outgoing", "definitions", "mappings", "quality", "claims", "runway", "alert_log", "periods", "run_log", "documents"): ws.sheet_properties.tabColor = "9AA5B1"


def portfolio_tab(wb, s):
    """Every figure here is a live lookup into the Metrics tab, so it stays right when rows are pasted in."""
    ws = wb.create_sheet("Portfolio")
    H = ["Company ID", "Company", "Manager", "Latest MIS", "Unit", "Revenue", "MoM %", "Gross margin %", "Cash burn", "Runway (months)", "Receivable days", "Status", "Data quality", "Key observation", "Open actions"]
    ws.append(H); style_head(ws, 1, len(H))
    for i, w in enumerate([14, 22, 24, 12, 12, 12, 10, 12, 12, 12, 12, 20, 18, 80, 10], 1): ws.column_dimensions[L(i)].width = w
    for n, c in enumerate([c for c in s.t["companies"] if c.get("record_status") != "Archived"], 2):
        cid = c["company_id"]; m = lambda mid: f'=IFERROR(INDEX(Metrics!$I:$I,MATCH($A{n}&"|"&$D{n}&"|{mid}|actual",Metrics!$A:$A,0)),"")'
        rv = f'MATCH($A{n}&"|"&$D{n}&"|current",Reviews!$A:$A,0)'
        a = next((x for x in reversed(s.t["assignments"]) if x["company_id"] == cid and x["role"] == "Primary" and not x["to"]), None)
        pr = [p["period"] for p in s.rows("periods", company_id=cid)]
        ws.append([cid, f'=IFERROR(INDEX(Companies!$B:$B,MATCH($A{n},Companies!$A:$A,0)),"")', f'=IFERROR(INDEX(Managers!$B:$B,MATCH("{a["manager_id"] if a else ""}",Managers!$A:$A,0)),"Unassigned")', max(pr, default=""), f'{c["currency"]} {c["scale"]}',
                   m("revenue"), m("revenue_growth"), m("gross_margin"), m("burn_ex_financing"), m("runway"), m("receivable_days"),
                   f'=IFERROR(INDEX(Reviews!$F:$F,{rv}),"")', f'=IFERROR(INDEX(Reviews!$G:$G,{rv}),"")', f'=IFERROR(INDEX(Reviews!$H:$H,{rv}),"")',
                   f'=COUNTIFS(Actions!$B:$B,$A{n},Actions!$M:$M,"<>Resolved")'])
        for i in range(1, len(H) + 1):
            x = ws.cell(n, i); x.font, x.border, x.alignment = BODY, THIN, Alignment(vertical="top", wrap_text=i == 14)
            if 6 <= i <= 11: x.number_format = '#,##0.0;(#,##0.0);0.0'
    ws.auto_filter.ref = f"A1:{L(len(H))}{max(len(s.t['companies']) + 1, 1)}"


SETUP = [("MIS-to-Insights", "Portfolio Intelligence & Performance Monitoring"), ("", ""),
         ("What this file is", "The authoritative record for the portfolio. Claude reads it, updates it and hands it back. Upload it to your team's restricted Google Drive folder and open it with Google Sheets."),
         ("Everyday tabs", "Portfolio, Priority KPIs, Actions and Reviews. The other tabs hold the supporting records."),
         ("What you can edit", "Yellow cells with blue text. Everything else is written by the calculation engine. Portfolio and the metric columns in Priority KPIs are live formulas; do not type over them."),
         ("Monthly update", "In Claude, attach the new MIS and the latest copy of this file and say: Review this month's MIS. You receive an updated copy of this file, a changed-rows file and a dashboard snapshot."),
         ("Bringing results back", "Simplest: in Google Sheets use File > Import > Upload > Replace spreadsheet with the updated copy. If colleagues edited Sheets in the meantime, download the latest copy and give it to Claude first, so their changes are kept."),
         ("Adding or renaming a company", "Use + Add Company or Edit Company in the dashboard, or tell Claude. The company ID never changes, so a new name keeps all history. Earlier names go to aliases, which lets later files be recognised under either name. Archived companies stay here with record_status set to Archived."),
         ("Adding a manager", "Add a row in Managers with a new ID such as PM-D, then add a row in Assignments. To reassign, enter an end date in 'to' on the old row and add a new row. Never delete the old row: it is the history."),
         ("Changing a threshold", "Edit warning or critical in Rules and set effective_from. Past alerts are kept."),
         ("Setting a target", "Add a row in Targets. A metric can have several targets from different sources."),
         ("Privacy", "Keep one tracker per investment team. A manager filter changes what is shown, not who has access; use Google file permissions for access.")]


def setup_tab(wb):
    ws = wb.create_sheet("Setup"); ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 26, 110; ws.sheet_view.showGridLines = False
    for i, (a, b) in enumerate(SETUP, 1):
        ws.cell(i, 1, a).font = Font(name="Arial", size=16 if i == 1 else 10, bold=True, color=NAVY); ws.cell(i, 2, b).font = BODY
        for c in (1, 2): ws.cell(i, c).alignment = Alignment(wrap_text=True, vertical="top")


def cache_values(path):
    """Compute formulas with LibreOffice when present and store the results, so previews show numbers. Formulas are untouched."""
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe: return False
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([exe, f"-env:UserInstallation=file://{d}/p", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", d + "/o", str(path)], capture_output=True, timeout=240)
        out = Path(d) / "o" / Path(path).name
        if not out.exists(): return False
        vals, src = openpyxl.load_workbook(out, data_only=True), openpyxl.load_workbook(path)
        zi = zipfile.ZipFile(path); tmp = Path(d) / "x.xlsx"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
            for it in zi.infolist():
                data = zi.read(it.filename); m = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", it.filename)
                if m and b"<f>" in data:
                    ws = vals[src.sheetnames[int(m[1]) - 1]]

                    def rep(k):
                        v = ws[k[2]].value; attrs = re.sub(r'\st="\w+"', "", k[1] + k[3])
                        if v is None: v = ""
                        esc = str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                        typ = "" if isinstance(v, (int, float)) and not isinstance(v, bool) else ' t="str"'
                        return f'<c{attrs}{typ}>{k[4]}<v>{esc}</v></c>'
                    data = re.sub(r'<c((?: r="(\w+)"))((?:\s\w+="[^"]*")*)>(<f>.*?</f>)<v\s*/?>(?:</v>)?</c>', rep, data.decode("utf-8"), flags=re.S).encode("utf-8")
                zo.writestr(it, data)
        zi.close(); shutil.move(tmp, path)
    return True


def changed_rows_file(s, path):
    """A small workbook holding only rows added or changed in this run, one tab per table."""
    seen, wb = {}, openpyxl.Workbook(); ws = wb.active; ws.title = "Read me"
    for t, act, r in s.changed: seen.setdefault(t, {})[id(r)] = (act, r)
    ws.append(["Tab", "Rows added", "Rows updated", "How to apply"])
    for t, d in seen.items():
        ws.append([TABLES[t][0], sum(a == "added" for a, _ in d.values()), sum(a == "updated" for a, _ in d.values()), "Paste added rows below the last row. For updated rows, match on the first column and replace that row. Skip columns with formulas."])
        w = wb.create_sheet(TABLES[t][0]); w.append(["change"] + COLS[t]); style_head(w, 1, len(COLS[t]) + 1)
        for a, r in d.values(): w.append([a] + [json.dumps(r.get(c), ensure_ascii=False) if isinstance(r.get(c), (dict, list)) else r.get(c) for c in COLS[t]])
    style_head(ws, 1, 4); ws.column_dimensions["D"].width = 90; ws.column_dimensions["A"].width = 18
    wb.save(path); return path
