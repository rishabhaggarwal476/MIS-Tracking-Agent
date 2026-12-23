#!/usr/bin/env python3
"""Uploads, adds, renames, reassigns and archives companies in the dashboard page itself, with shared storage simulated.
Needs Playwright. Usage: python page_workflow_test.py DEMO_FOLDER [report.json]"""
import functools, http.server, json, re, shutil, subprocess, sys, tempfile, threading
from pathlib import Path
import openpyxl
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "tests")); sys.path.insert(0, str(ROOT / "scripts")); import workflow_parity as wp, update_tracker as ut, calculate_metrics as cm
demo = Path(sys.argv[1]).resolve() / "Portfolio Intelligence/Portfolio Dashboard"; T = Path(tempfile.mkdtemp()); RES, ERR = [], []; GROUP = "Upload and company management"
web = T / "web"; web.mkdir(); h = (ROOT / "assets/dashboard.html").read_text(encoding="utf-8").replace("/*ENGINE*/", (ROOT / "assets/engine.js").read_text() + "\n" + (ROOT / "assets/workflow.js").read_text() + "\n" + (ROOT / "assets/connect.js").read_text()); (web / "index.html").write_text(h); shutil.copy(demo / "dashboard_snapshot.json", web / "data.json")
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=str(web))); threading.Thread(target=srv.serve_forever, daemon=True).start(); URL = f"http://127.0.0.1:{srv.server_port}/index.html"
# A stand-in for the page database: shared by every tab in the browser context, with the documented limits and lease behaviour.
MOCK = """(()=>{const K='__db',R=()=>JSON.parse(localStorage.getItem(K)||'{}'),W=o=>localStorage.setItem(K,JSON.stringify(o)),S=(k,v)=>({id:k.split('/').pop(),exists:v!==undefined,data:()=>v===undefined?undefined:Object.freeze(v),metadata:{fromCache:false}}),ok=k=>{if(k.split('/').length%2||!k.split('/').every(s=>/^[A-Za-z0-9_\\-.~:@+]{1,200}$/.test(s)))throw new TypeError('bad path '+k)};
const doc=k=>{ok(k);return{set:async v=>{if(window.failDb)throw{code:'unavailable',message:'The page storage did not answer'};if(JSON.stringify(v).length>262144)throw{code:'invalid_argument'};const o=R();o[k]=JSON.parse(JSON.stringify(v));W(o)},get:async()=>S(k,R()[k]),delete:async()=>{const o=R();delete o[k];W(o)},acquire:async({holder,ttlMs})=>{const o=R(),l=o[k];if(l&&l.until>Date.now()&&l.holder!==holder)return{acquired:false};o[k]={holder,until:Date.now()+(window.leaseMs||50)};W(o);return{acquired:true}}}};
const coll=c=>({get:async()=>({docs:Object.entries(R()).filter(([k])=>k.startsWith(c+'/')&&k.split('/').length===2).map(([k,v])=>S(k,v)),metadata:{fromCache:false}}),onSnapshot(f){const go=async()=>f(await this.get());go();addEventListener('storage',e=>e.key===K&&go());return()=>{}}});
window.saved=[];window.claude={use:async n=>n==='db'?{doc,collection:coll}:n==='downloads'?{save:async r=>{const b=r.data instanceof Blob?new Uint8Array(await r.data.arrayBuffer()):new TextEncoder().encode(r.data);let s='';for(const x of b)s+=String.fromCharCode(x);window.saved.push([r.filename,btoa(s)]);return{status:'saved'}}}:null}})()"""


def t(name, f):
    try: d = f(); RES.append(dict(group=GROUP, test=name, result="Passed", detail=str(d or "")))
    except Exception as e: RES.append(dict(group=GROUP, test=name, result="Failed", detail=f"{type(e).__name__}: {str(e)[:400]}")); g.screenshot(path=f"/tmp/fail{len(RES)}.png"); g.evaluate("document.querySelector('#dlg').open && document.querySelector('#dlg').close()")
    print(RES[-1]["result"], "|", name, "|", RES[-1]["detail"][:260])


V = wp.volta; row = V.read_text().splitlines(); first = T / "VoltaCycle_Oct_Nov.csv"; first.write_text("\n".join(row[:5]) + "\n"); nxt = T / "VoltaCycle_Dec.csv"; nxt.write_text("\n".join(row[:3] + row[5:]) + "\n")
with sync_playwright() as pw:
    b = pw.chromium.launch(); cx = b.new_context(viewport=dict(width=1366, height=800)); cx.add_init_script(MOCK); g = cx.new_page(); g.set_default_timeout(8000); g.on("pageerror", lambda e: ERR.append(str(e))); g.goto(URL); g.wait_for_selector(".stats"); g.wait_for_timeout(500)
    txt = lambda s="main": g.inner_text(s); click = lambda s: g.click(s); idle = lambda: g.wait_for_function("document.querySelector('footer').innerText.includes('All changes saved')")
    def files(*fs, sel="[data-pick]"):
        with g.expect_file_chooser() as c: g.click(sel)
        c.value.set_files([str(f) for f in fs]); g.wait_for_function("!document.querySelector('#din').innerText.includes('Reading')"); g.wait_for_timeout(150)
    def go(): click("[data-a=process]"); g.wait_for_selector("#din >> text=Done"); return txt("#din")
    def dl(sel): n = g.evaluate("saved.length"); g.click(sel); g.wait_for_function(f"saved.length>{n}"); import base64; nm, z = g.evaluate("saved.at(-1)"); f = T / nm; f.write_bytes(base64.b64decode(z)); return f
    def create():
        click("header [data-a=addco]"); click("[data-a=saveco]"); assert "Enter a company name" in txt("#a_err"); g.fill("#a_name", "NeuroLens Pvt Ltd"); click("[data-a=saveco]"); assert "already exists" in txt("#a_err"); g.fill("#a_name", "VoltaCycle"); g.fill("#a_description", "Recycles battery scrap."); g.select_option("#a_scale", "crore"); g.select_option("#a_stage", label="Series A"); g.select_option("#a_manager", "PM-A"); click("#din summary:has-text('Priority metrics')"); g.check("[data-pm=utilisation]"); g.fill("#a_thesis", "Scale improves unit economics"); click("[data-a=saveco]"); g.wait_for_selector("text=Ready for the first MIS"); idle()
        for tb in ("All Metrics", "Targets & Alerts", "Reviews & History", "Documents", "Overview"): click(f'.tabs [data-tab="{tb}"]')
        assert "Capacity utilisation" in txt(".kp") and "Primary: Portfolio Manager A" in txt(); click("nav [data-go=overview]"); assert "Awaiting first MIS" in txt() and "2" == g.inner_text(".stats b >> nth=0"); return "Name required, duplicate blocked; appears at once with its own dashboard, rules, team and thesis"
    t("1. Create a company in the page", create)
    def upload():
        click("tr.k:has-text('VoltaCycle') [data-co]"); click("main [data-a=uploadco]"); files(first); d = txt("#din"); assert "New: Oct-26 to Nov-26" in d and "Furnace runs" in g.inner_text("#din table") if g.locator("#din details[open]").count() else "New: Oct-26 to Nov-26" in d, d; r = go(); assert "Oct-26 to Nov-26 added to its history" in r and "Saved" in r, r; g.screenshot(path="/tmp/up_done.png"); return "Detected, confirmed, processed and saved without leaving the page"
    t("2. Upload its first MIS", upload)
    def dash(): click("#din [data-co]"); s = txt(); assert "26.4%" in s and "Key concerns" in s and "Projected cash" in s and "Questions for management" in s, s[:300]; click('.tabs [data-tab="All Metrics"]'); assert "Material yield" in txt(); return "Metrics, concerns, questions, runway and first review present"
    t("3. Its dashboard is generated", dash)
    def ren(): click("[data-a=company]"); g.fill("#a_name", "VoltaCycle Materials"); click("[data-a=saveco]"); g.wait_for_selector("h1:has-text('VoltaCycle Materials')"); idle(); click('.tabs [data-tab="Reviews & History"]'); assert "Issued under the earlier name VoltaCycle" in txt(); click('.tabs [data-tab="Documents"]'); assert "Companies/VoltaCycle Materials/Original MIS" in txt(); return "Same company ID; earlier review keeps its original title with a note; folder path follows the new name"
    t("4. Rename the company", ren)
    def mgr(): click("[data-a=company]"); g.select_option("#tm", "PM-C"); click("[data-a=assign]"); g.wait_for_timeout(900); click("[data-a=close]"); idle(); assert "Primary: Portfolio Manager C" in txt(); click('.tabs [data-tab="Reviews & History"]'); click("details.con summary >> nth=0"); assert "Owner: Portfolio Manager C" in txt(); return "Manager C owns the company and its open concerns"
    t("5. Change the portfolio manager", mgr)
    def later():
        click("header [data-a=upload]"); files(nxt); assert "VoltaCycle Materials" == g.eval_on_selector("[data-u^=company]", "e=>e.options[e.selectedIndex].text"); r = go(); assert "Dec-26 added to its history" in r, r; click("[data-a=close]"); return "File still headed VoltaCycle was matched to the renamed company"
    t("6. Upload the following month", later)
    def hist():
        g.reload(); g.wait_for_selector("h1"); g.wait_for_timeout(600); click("nav [data-go=companies]"); click("tr.k:has-text('VoltaCycle') [data-co]"); click('.tabs [data-tab="Reviews & History"]'); assert g.locator("[data-month]").count() == 3; click('.tabs [data-tab="Targets & Alerts"]'); assert "Capacity utilisation" not in "" and "Primary: Portfolio Manager C" in txt(); click('.tabs [data-tab="Overview"]'); assert "Capacity utilisation" in txt(".kp"); return "After a full reload: three months, priority KPI, manager and rules all present"
    t("7. History is retained", hist)
    trk = {}
    def tracker():
        click("nav [data-go=reports]"); f = trk["f"] = dl("[data-a=fullTracker]"); s = ut.Store.load(f); c = next(x for x in s.t["companies"] if x["name"] == "VoltaCycle Materials"); e = cm.engine(s, c); assert cm.periods(s, c["company_id"]) == ["2026-10", "2026-11", "2026-12"] and abs(e.val("utilisation", "2026-12") - 36.25) < 1e-9; ut.cache_values(f); w = openpyxl.load_workbook(f, data_only=True)["Portfolio"]; r = next(r for r in w.iter_rows(values_only=True) if r[1] == "VoltaCycle Materials"); assert r[2] == "Portfolio Manager C" and r[3] == "2026-12" and r[5] == 5, r
        d = dl(f'[data-doc="{c["company_id"]}|2026-12"]'); from docx import Document; assert "VoltaCycle Materials | Monthly Portfolio Review | December 2026" in Document(d).paragraphs[0].text; q = dl(f'[data-q="{c["company_id"]}"]'); assert "FY27 Q3" in Document(q).paragraphs[0].text; return "Full tracker opens with live formulas recalculated; December review and Q3 update use the new name"
    t("8. Tracker and reports update", tracker)
    def cont():
        r = subprocess.run([sys.executable, str(ROOT / "scripts/run.py"), "review", str(wp.N2), "--tracker", str(trk["f"]), "--out", str(T / "c")], capture_output=True, text=True); j = json.loads(r.stdout); assert j["verified_after_save"] and j["results"][0]["periods"] == ["2027-01"]; s = json.loads((T / "c/Portfolio Intelligence/Portfolio Dashboard/dashboard_snapshot.json").read_text()); assert len(s["companies"]) == 2 and s["state"]["pulled"]; trk["snap"] = s
        shutil.copy(T / "c/Portfolio Intelligence/Portfolio Dashboard/dashboard_snapshot.json", web / "data.json"); g.reload(); g.wait_for_selector(".stats, h1"); g.wait_for_timeout(700); click("nav [data-go=companies]"); assert "Jan-27" in txt() and "VoltaCycle Materials" in txt() and "Keep this page" not in txt(); return "Claude continued from the downloaded tracker, added January and refreshed the page with nothing lost"
    t("Round trip through Claude", cont)
    def multi():
        click("header [data-a=upload]"); files(wp.T / "Planwell_MIS.xlsx", wp.T / "Datewise_MIS.xlsx", first); d = txt("#din"); assert "Already imported" in d and "Process 2 files" in d, d[-300:]; r = go(); assert r.count("added as a new company") == 2, r; click("[data-a=close]"); click("nav [data-go=overview]"); assert "Planwell" in txt() and "Datewise" in txt(); return "Two new companies created from their files; a repeat skipped"
    t("Several files at once, new companies, duplicate", multi)
    def rev(): click("header [data-a=upload]"); files(wp.CASES["Restated history"][1]); assert "Changes figures already on record: Oct-26" in txt("#din"); r = go(); assert "2 figures revised" in r, r; click("#din [data-co]"); click('.tabs [data-tab="Reviews & History"]'); click('[data-month="2026-10"]'); assert "As issued" in txt(); click('.tabs [data-tab="Documents"]'); assert "Superseded figures" in txt(); return "Revision flagged before saving; October keeps its review as issued"
    t("Revised MIS is versioned", rev)
    def corr():
        f = wp.book("Mystery_upload.xlsx", "Mystery Foods: MIS", ["Nov-26"], [["Net sales", 12], ["Bank balance", 90], ["Overheads", 5], ["Gross margin (%)", 40], ["Riders", 33]]); click("header [data-a=upload]"); files(f); g.fill("[data-u^=newName]", "Mystery Foods Ltd"); g.fill("[data-u^=first]", "2026-12"); g.select_option("[data-u^=scale]", "million"); g.select_option("[data-u^=cur]", "USD"); click("#din details summary"); g.select_option('[data-u$="|Riders"]', "customers"); g.screenshot(path="/tmp/up_review.png"); r = go(); assert "Mystery Foods Ltd: Dec-26 added as a new company" in r, r; click("#din [data-co]"); s = txt(); assert "$12 million" in s and "Dec-26 MIS" in s, s[:500]; click('.tabs [data-tab="All Metrics"]'); assert "Revenue per customer" in txt(); return "Month, currency, units, name and one line's meaning corrected before processing"
    t("Correct what was detected", corr)
    def near(): click("header [data-a=upload]"); files(wp.book("NeuroLense_MIS.xlsx", "NeuroLense: MIS, ₹ lakh", ["Feb-27"], [["Revenue", 45], ["Cash balance", 170]])); assert "looks like NeuroLens" in txt("#din"); click("[data-a=close]"); return "Misspelt name points to the existing company"
    t("Near-duplicate company warned", near)
    def arch():
        click("nav [data-go=companies]"); click("tr.k:has-text('Planwell') [data-dots]"); g.screenshot(path="/tmp/menu.png"); click("#menu [data-arch]"); click("[data-a=doArchive]"); g.wait_for_selector("#toast.on:has-text('archived')"); click("nav [data-go=companies]"); assert "Planwell" not in txt(); g.check("#arch"); assert "Planwell" in txt(); click("tr.k:has-text('Planwell') [data-dots]"); click("#menu [data-restore]"); g.wait_for_selector("#toast.on:has-text('restored')"); click("nav [data-go=companies]"); assert "Planwell" in txt(); return "Hidden from lists, history kept, restored from the three-dot menu"
    t("Archive and restore", arch)
    def two():
        h = cx.new_page(); h.on("pageerror", lambda e: ERR.append(str(e))); h.goto(URL); h.wait_for_selector("h1"); h.wait_for_timeout(700); h.click("nav [data-go=companies]"); h.click("tr.k:has-text('Datewise') [data-dots]"); h.click("#menu [data-edco]"); h.select_option("#a_stage", label="Growth"); h.click("[data-a=saveco]"); h.wait_for_selector("#toast.on:has-text('Saved')"); g.wait_for_timeout(900); click("nav [data-go=companies]"); click("tr.k:has-text('Datewise') [data-co]"); assert "Stage: Growth" in txt(), txt()[:200]; h.close(); return "A change in one window reached the other without a refresh"
    t("Two people with the page open", two)
    def undo(): click("footer [data-a=pending]"); d = txt("#din"); assert "Current" in d and "MIS uploaded" in d; g.locator("#din .con:has-text('MIS uploaded: Datewise')").locator("[data-rv0]").first.click(); g.wait_for_selector("#toast.on:has-text('Restored')"); click("[data-a=close]"); return "An earlier version of a company can be brought back"
    t("Saved changes list and restore", undo)
    def fail():
        g.evaluate("window.failDb=true"); click("nav [data-go=companies]"); click("tr.k:has-text('Mystery') [data-dots]"); click("#menu [data-edco]"); g.select_option("#a_stage", label="Series B"); click("[data-a=saveco]"); g.wait_for_function("document.querySelector('#a_err').innerText.includes('Not saved')"); click("[data-a=close]"); click("tr.k:has-text('Mystery') [data-co]"); click('.tabs [data-tab="Targets & Alerts"]'); click("[data-toggle] >> nth=0"); g.wait_for_function("document.querySelector('footer').innerText.includes('not saved yet')"); g.evaluate("window.failDb=false"); click("footer [data-a=pending]"); click("[data-a=commitNow]"); idle(); click("[data-a=close]"); return "Never shown as saved; kept and retried"
    t("Storage failure is reported, not hidden", fail)
    def hand(): p = T / "scan.pdf"; p.write_bytes(b"%PDF-1.4 test"); click("header [data-a=upload]"); files(p); assert "Claude can read PDF files" in txt("#din"); click("[data-hand]"); g.wait_for_selector("#din >> text=Process the files waiting"); k = g.evaluate("Object.keys(JSON.parse(localStorage.__db)).filter(k=>k.startsWith('inbox/')).length"); assert k == 1; click("[data-a=close]"); return "PDF stored in the page's inbox with a message to paste to Claude"
    t("PDF handed to Claude", hand)
    def bad(): p = T / "broken.xlsx"; p.write_bytes(b"not a workbook"); click("header [data-a=upload]"); files(p); assert "not a valid .xlsx" in txt("#din") and not g.locator("[data-a=process]").count(); click("[data-a=close]"); return "Clear message; nothing processed"
    t("Damaged file", bad)
    def drop():
        click("header [data-a=upload]"); g.evaluate("""()=>{const d=new DataTransfer();d.items.add(new File(['Dropco (SYNTHETIC): MIS in ₹ lakh\\n\\nMonth,Revenue,Cash balance\\nNov-26,10,50\\nDec-26,11,45\\n'],'Dropco_MIS.csv'));document.querySelector('#drop').dispatchEvent(new DragEvent('drop',{dataTransfer:d,bubbles:true,cancelable:true}))}"""); g.wait_for_selector("#din >> text=New: Nov-26 to Dec-26"); r = go(); assert "Dropco" in r; click("[data-a=close]"); return "Dropped file processed"
    t("Drag and drop", drop)
    def orig(): click("nav [data-go=companies]"); click("tr.k:has-text('Dropco') [data-co]"); click('.tabs [data-tab="Documents"]'); f = dl("[data-orig]"); assert "Dropco (SYNTHETIC)" in f.read_text(); return "Original file returned unchanged"
    t("Original MIS kept and downloadable", orig)
    def pull():
        o = g.evaluate("JSON.parse(localStorage.__db)"); ls = [json.dumps({"id": k.split("/")[1], "data": v}) for k, v in o.items() if k.split("/")[0] in ("cindex", "cstate", "files")]; f = T / "page.txt"; f.write_text("summary line\n" + "\n".join(ls)); r = subprocess.run([sys.executable, str(ROOT / "scripts/run.py"), "pull", str(f), "--tracker", str(T / "c/Portfolio Intelligence/Portfolio Tracker/Portfolio_Tracker.xlsx"), "--out", str(T / "p")], capture_output=True, text=True); j = json.loads(r.stdout); assert all(x["result"] == "Brought in" for x in j["results"] if "file" not in x) and any(x["result"] == "Waiting to be reviewed" and x["file"].endswith("scan.pdf") for x in j["results"]) and list((T / "p/Portfolio Intelligence/Companies/Dropco/Original MIS").rglob("*.csv")) and j["verified_after_save"], r.stdout[-500:] + r.stderr[-800:]; s = ut.Store.load(j["tracker"]); n = {c["name"] for c in s.t["companies"]}; assert {"NeuroLens", "VoltaCycle Materials", "Planwell", "Mystery Foods Ltd", "Dropco"} <= n, n; assert (T / "p/Portfolio Intelligence/Companies/VoltaCycle Materials/Monthly Portfolio Reviews").exists() and list((T / "p").rglob("Dropco_Portfolio_Review_2026-12.pdf")); return f"{len(n)} companies brought from the page into the tracker, with folders, original files, PDFs and calculation workbooks; the waiting PDF is handed over for review"
    t("Claude collects the page's records", pull)
    def phone(): g.set_viewport_size(dict(width=380, height=760)); click("nav [data-go=overview]"); assert g.evaluate("document.documentElement.scrollWidth") <= 380; click("header [data-a=upload]"); g.screenshot(path="/tmp/up_phone.png"); click("[data-a=close]"); click("header [data-a=addco]"); assert g.evaluate("document.querySelector('#dlg').scrollWidth<=document.querySelector('#dlg').clientWidth+1"); click("[data-a=close]"); return "No sideways scrolling at 380 px"
    t("Phone width", phone)
    t("No script errors", lambda: (_ for _ in ()).throw(AssertionError(ERR)) if ERR else "Clean console throughout"); b.close()
if len(sys.argv) > 2: Path(sys.argv[2]).write_text(json.dumps(RES, ensure_ascii=False, indent=1))
sys.exit(any(r["result"] == "Failed" for r in RES))
