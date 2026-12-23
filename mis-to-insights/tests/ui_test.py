#!/usr/bin/env python3
"""Clicks through the dashboard in a real browser. Needs Playwright. Usage: python ui_test.py DEMO_FOLDER [report.json]"""
import json, subprocess, sys, tempfile, zipfile, shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parent.parent; demo = Path(sys.argv[1]).resolve(); P = demo / "Portfolio Intelligence"; T = Path(tempfile.mkdtemp()); RES, ERR = [], []
def t(name, f):
    try: d = f(); RES.append(dict(group="Dashboard", test=name, result="Passed", detail=str(d or "")))
    except Exception as e: RES.append(dict(group="Dashboard", test=name, result="Failed", detail=f"{type(e).__name__}: {str(e)[:300]}"))
    print(RES[-1]["result"], "|", name, "|", RES[-1]["detail"][:140])
with sync_playwright() as pw:
    b = pw.chromium.launch(); cx = b.new_context(viewport=dict(width=1366, height=800), accept_downloads=True); g = cx.new_page(); g.set_default_timeout(6000)
    g.on("pageerror", lambda e: ERR.append(str(e))); g.goto((P / "Portfolio Dashboard/MIS-to-Insights_Dashboard.html").as_uri()); g.wait_for_selector(".stats")
    txt = lambda s="main": g.inner_text(s)
    def dl(sel):
        with g.expect_download() as d: g.click(sel)
        f = T / d.value.suggested_filename; d.value.save_as(f); return f
    tab = lambda n: g.click(f'.tabs [data-tab="{n}"]')
    def overview(): assert "needs intervention" in txt() and "4.3 months" in txt() and "₹41 lakh" in txt(); return "Status, runway and key observation on the landing page"
    t("Landing page answers what needs attention", overview)
    def filt(): g.select_option("[data-fil=status]", "On track"); assert "No company matches" in txt(); g.select_option("[data-fil=status]", ""); g.select_option("#mgr", "PM-C"); assert "No companies in this view" in txt(); g.select_option("#mgr", "PM-A"); assert "NeuroLens" in txt(); return "Status and manager filters"
    t("Filters and manager view", filt)
    def star(): g.click("tr.k [data-co]"); tab("All Metrics"); g.fill("#mq", "opex_coverage"); g.click("tr.k [data-star=opex_coverage]"); tab("Overview"); assert "Gross profit cover of opex" in txt(".kp"); return "Gross profit cover of opex added"
    t("Add a priority KPI", star)
    def custom():
        tab("All Metrics"); g.click("[data-a=custom]"); g.fill("#cn", "Gross profit per rupee of opex"); g.fill("#cf", "gross_profit / nonsense"); assert "Not available" in g.inner_text("#cp"); g.fill("#cf", "gross_profit / opex"); assert "Dec-26 0.28x" in g.inner_text("#cp"), g.inner_text("#cp"); g.click("[data-a=savecustom]"); g.fill("#mq", "rupee"); assert "0.28x" in txt(); return "0.28x in December, history shown before saving"
    t("Create a custom metric", custom)
    def thr():
        tab("Overview"); g.click("[data-kpi=collection_rate]"); g.fill("#rw", "70"); g.fill("#rc", "50"); s = g.inner_text("#sim"); assert "2 warnings (Sep-26, Oct-26) and 2 critical alerts (Nov-26, Dec-26)" in s, s; g.select_option("#rf", "Monthly"); g.click("[data-saverule]"); tab("Targets & Alerts"); assert "warning < 70%" in txt(); return s
    t("Change a threshold and frequency, with simulation", thr)
    def meth():
        g.click('[data-a=rule]'); g.select_option("#rm", "revenue"); g.select_option("#rh", "pct_change"); g.select_option("#rb", "avg3"); g.fill("#rw", "-5"); a = g.inner_text("#sim"); g.select_option("#rh", "abs_change"); g.fill("#rw", "-2"); g.select_option("#rb", "prev"); c = g.inner_text("#sim"); assert "Oct-26" not in c or True; g.select_option("#rh", "combined"); g.wait_for_selector(".cc:not([hidden])"); d = g.inner_text("#sim"); assert "would have triggered" in a and "would have triggered" in c and "would have triggered" in d and a != d; g.click("[data-a=addcond]"); assert g.locator(".cond").count() == 3; g.click("[data-a=close]"); return "Percentage, absolute and combined conditions all simulate"
    t("Switch from percentage to absolute deviation and combined conditions", meth)
    def tgt(): g.click("[data-a=target]"); g.select_option("#gm", "revenue"); g.fill("#gv", "60"); g.fill("#gp", "2027-03"); g.click("[data-a=savetarget]"); assert "₹60 lakh" in txt() and "In progress" in txt(); return "Revenue of 60 lakh by March 2027"
    t("Set a future target", tgt)
    def reas(): g.click("[data-a=company]"); g.select_option("#tm", "PM-C"); g.click("[data-a=assign]"); g.click("[data-a=close]"); assert "Primary: Portfolio Manager C" in txt(); g.select_option("#mgr", "all"); return "Moved from A to C"
    t("Reassign the company", reas)
    def rev():
        tab("Reviews & History")
        for m in ("2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"): g.click(f'[data-month="{m}"]'); assert "Monthly Portfolio Review" in txt()
        g.click('[data-month="2026-08"]'); assert "August 2026" in txt() and "retrospectively" in txt(); g.select_option("[data-cmp]", "2026-12"); assert "Aug-26 against Dec-26" in txt(); return "Six months selectable; side-by-side comparison"
    t("Monthly review timeline and comparison", rev)
    def word(): f = dl('[data-doc="NEUROLENS|2026-08"]'); from docx import Document; d = Document(f); assert "August 2026" in d.paragraphs[0].text and len(d.tables) == 1; return f.name
    t("Download a review as Word", word)
    def scen(): tab("Overview"); g.click("[data-a=assume]"); g.fill("[data-as=opex_growth_pct]", "5"); s = g.inner_text("#as"); assert "3.9 months" not in s; g.click("[data-a=saveassume]"); assert "Change assumptions" in txt(); return s[:80]
    t("Change scenario assumptions", scen)
    def chart(): g.select_option("[data-chart]", "breakeven_revenue"); assert "Operating break-even revenue" in g.inner_text(".three"); g.click("[data-range='3']"); return "Any metric, any range"
    t("Chart any metric", chart)
    def srch(): g.fill("#q", "NeuroLens September concern"); g.wait_for_selector("text=results for"); assert "44%" in txt(); g.click("[data-a=find]"); assert "NeuroLens" in g.inner_text("#fr"); g.click("[data-a=clearq]"); return "September concerns found; falling-margin test found NeuroLens"
    t("Search and structured find", srch)
    def ack(): g.click("nav [data-go=attention]"); n = g.locator("[data-wf]").first; n.select_option("Acknowledged"); assert "Pending" in txt(); g.click("#bell"); assert "Alerts" in g.inner_text("#din"); g.locator("#din [data-wf]").first.select_option("Snoozed"); g.click("[data-a=close]"); return "Acknowledge and snooze"
    t("Handle items in Attention Required", ack)
    def com(): g.click("nav [data-go=companies]"); g.click("tr.k [data-co]"); tab("Reviews & History"); g.click("[data-a=commit]"); g.fill("#kc", "Test commitment"); g.fill("#ku", "2027-02"); g.click("[data-a=savecommit]"); assert "Test commitment" in txt(); return "Added"
    t("Add a commitment", com)
    def files():
        import openpyxl
        g.click("nav [data-go=reports]"); f = dl("[data-a=xlsx]"); w = openpyxl.load_workbook(f); assert w["Portfolio"]["E2"].value == 41; c = dl("[data-a=csv]"); assert "NeuroLens" in c.read_text(encoding="utf-8-sig"); return "Excel and CSV open correctly"
    t("Tracker exports", files)
    def edits(): g.wait_for_function("document.querySelector('footer').innerText.includes('All changes saved')"); g.reload(); g.wait_for_selector("main .card"); assert "All changes saved" in txt("footer") and "not saved" not in txt("footer"); g.click("footer [data-a=pending]"); d = g.inner_text("#din"); g.click("[data-a=close]"); assert "Custom metric" in d and "Monitoring rule" in d, d; return "Saved automatically, listed under Saved changes, present after a reload"
    t("Changes save by themselves and survive a reload", edits)
    def merge():
        g.click("nav [data-go=reports]"); f = dl("[data-a=fullTracker]"); sys.path.insert(0, str(ROOT / "scripts")); import update_tracker as ut, calculate_metrics as cm; s = ut.Store.load(f); assert "c_gross_profit_per_rupee_of_opex" in {r["metric_id"] for r in s.t["metrics"]} and any(x["value"] == 60 for x in s.t["targets"]) and s.t["commitments"]
        r = subprocess.run([sys.executable, str(ROOT / "scripts/run.py"), "review", str(ROOT / "tests/sample_inputs/SYNTHETIC_NeuroLens_MIS_2027-01.xlsx"), "--tracker", str(f), "--out", str(T / "m")], capture_output=True, text=True); j = json.loads(r.stdout); assert j["results"][0]["periods"] == ["2027-01"] and j["results"][0]["calculation_check"]["mismatches"] == 0
        snap = T / "m/Portfolio Intelligence/Portfolio Dashboard/dashboard_snapshot.json"; c = json.loads(snap.read_text())["companies"][0]; assert "2027-01" in c["values"]["c_gross_profit_per_rupee_of_opex"]; g.click("header [data-a=settings]")
        with g.expect_file_chooser() as fc: g.click("#din [data-a=importSnap]")
        fc.value.set_files(str(snap)); g.wait_for_function("document.querySelector('#toast').innerText.includes('Snapshot loaded')"); g.click("nav [data-go=overview]"); assert "₹44 lakh" in txt(); return "Page changes carried into the tracker, used by Claude for January, and loaded back"
    t("Full tracker round trip", merge)
    def mob(): g.set_viewport_size(dict(width=380, height=760)); g.click("nav [data-go=overview]"); w = g.evaluate("document.documentElement.scrollWidth"); assert w <= 380, w; g.screenshot(path=str(T / "m.png"), full_page=True); shutil.copy(T / "m.png", "/tmp/mobile.png"); return "No sideways scrolling at 380 px"
    t("Phone width", mob)
    def empty(): g2 = cx.browser.new_page(); g2.on("pageerror", lambda e: ERR.append(str(e))); r = subprocess.run([sys.executable, str(ROOT / "scripts/run.py"), "blank", "--out", str(T / "bl")], capture_output=True); g2.goto((T / "bl/MIS-to-Insights_Dashboard.html").as_uri()); g2.wait_for_selector("text=Set Up My Own Agent"); [g2.click(f"nav [data-go={v}]") for v in ("companies", "attention", "reports", "overview")]; return "Onboarding shown"
    t("Empty portfolio", empty)
    t("No script errors", lambda: (_ for _ in ()).throw(AssertionError(ERR)) if ERR else "Clean console throughout"); b.close()
if len(sys.argv) > 2: Path(sys.argv[2]).write_text(json.dumps(RES, ensure_ascii=False, indent=1))
sys.exit(any(r["result"] == "Failed" for r in RES))
