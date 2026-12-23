#!/usr/bin/env python3
"""Every dropdown in the Add Company and Edit Company forms, by real mouse, touch and keyboard, with saving, reloads and MIS uploads.
The page runs inside a sandboxed frame. The page database is a stand-in. Needs Playwright. Usage: python company_form_test.py [report.json]"""
import ast, contextlib, functools, http.server, io, json, re, sys, tempfile, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parent.parent; sys.path[:0] = [str(ROOT / "scripts")]
import run
T = Path(tempfile.mkdtemp()); web = T / "web"; IN = ROOT / "tests/sample_inputs"; RES, ERR = [], []
with contextlib.redirect_stdout(io.StringIO()): run.main(["dashboard", "--out", str(web)])
MOCK = ast.literal_eval(re.search(r'MOCK = (""".*?""")', (ROOT / "tests/page_workflow_test.py").read_text(encoding="utf-8"), re.S).group(1))
(web / "frame.html").write_text('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><body style="margin:0"><iframe src="index.html" sandbox="allow-scripts allow-same-origin allow-downloads allow-forms" style="border:0;width:100vw;height:100vh;display:block"></iframe>')
MODELS = ["B2B", "B2C", "B2B2C", "B2G", "D2C", "SaaS", "Marketplace", "Manufacturing", "Product Sales", "Subscription", "Transaction-based", "Licensing / IP Monetisation", "Hardware + Software", "Robotics-as-a-Service", "Contract Manufacturing", "Professional Services", "Hybrid", "Other — specify manually"]
STAGES = ["Pre-Seed", "Seed", "Pre-Series A", "Series A", "Pre-Series B", "Series B", "Series C", "Series D+", "Early Growth", "Growth", "Late Stage", "Pre-IPO", "Other — specify manually"]


class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=str(web))); threading.Thread(target=srv.serve_forever, daemon=True).start(); URL = f"http://127.0.0.1:{srv.server_port}/frame.html"


def t(name, f):
    try: RES.append(dict(group="Company form", test=name, result="Passed", detail=str(f() or "")))
    except Exception as e: RES.append(dict(group="Company form", test=name, result="Failed", detail=f"{type(e).__name__}: {str(e)[:600]}")); page.screenshot(path=str(T / f"failed_{len(RES)}.png"))
    print(RES[-1]["result"], "|", name, "|", RES[-1]["detail"][:600])


def start(p, url=URL):
    p.on("pageerror", lambda e: ERR.append(str(e))); p.set_default_timeout(8000); p.goto(url); f = p.frame_locator("iframe"); f.locator("text=Explore Demo").first.wait_for(); p.wait_for_timeout(700); return f, next(x for x in p.frames if x.url.endswith("index.html") or "index.html#" in x.url)


# Is each option really on top at its own centre once scrolled to, or is something covering or clipping it?
REACH = """()=>{const l=document.querySelector('.msl'),out=[];for(const e of l.querySelectorAll('label')){e.scrollIntoView({block:'nearest'});const r=e.getBoundingClientRect(),h=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);if(!h||!e.contains(h)||r.left<0||r.right>innerWidth||r.bottom>innerHeight)out.push(e.innerText)}l.scrollTop=0;return out}"""
with sync_playwright() as pw:
    b = pw.chromium.launch(); cx = b.new_context(viewport=dict(width=1366, height=800)); cx.add_init_script(MOCK); page = cx.new_page(); F, W = start(page); L = F.locator
    toast = lambda x: L(f"#toast.on:has-text('{x}')").wait_for()
    def edit(name): L("nav [data-go=companies]").click(); L(f"tr.k:has-text('{name}') [data-dots]").click(); L("#menu [data-edco]").click(); L("#a_name").wait_for()
    opened = lambda: L("#a_bm").evaluate("e=>e.open"); shown = lambda: L("#a_bm_t").inner_text(); stage = lambda: L("#a_stage").evaluate("e=>e.selectedOptions[0].text"); shut = lambda: L("#dlg [data-a=close]").first.click()
    tick = lambda x: L(f'.msl label:has(input[data-bm="{x}"])').click()
    L("[data-a=own]").first.click(); L("#pf").wait_for(); L("header [data-a=addco]").click()

    def opens():
        assert not L(".msl").is_visible(); L("#a_bm summary").click(); assert opened() and L(".msl").is_visible(); got = L(".msl label").all_inner_texts(); assert got == MODELS, got; bad = W.evaluate(REACH); assert not bad, bad; assert L(".msl").evaluate("e=>e.scrollHeight>e.clientHeight"); page.screenshot(path=str(T / "models.png")); return f"{len(got)} options, each on top and reachable by scrolling"
    t("Business Model opens on click, and every option is visible and reachable", opens)

    def multi():
        box = L(".msl").bounding_box(); page.mouse.move(box["x"] + 50, box["y"] + 50); page.mouse.wheel(0, 900); page.wait_for_timeout(200); assert L(".msl").evaluate("e=>e.scrollTop") > 0; tick("Hybrid"); tick("B2B"); tick("Licensing / IP Monetisation"); tick("Hybrid"); assert opened(); assert shown() == "B2B, Licensing / IP Monetisation", shown(); L("#a_name").click(); assert not opened(); return "Wheel scrolls the list, choices add and remove, clicking elsewhere closes it"
    t("Several business models can be chosen and unticked", multi)

    def stages():
        got = L("#a_stage option").all_inner_texts(); assert got == ["Not set", *STAGES], got; e = L("#a_stage"); r = e.bounding_box(); assert W.evaluate("([x,y])=>document.elementFromPoint(x,y).id", [r["x"] + r["width"] / 2, r["y"] + r["height"] / 2]) == "a_stage", "covered"; e.focus(); page.keyboard.type("Pre-Series B"); assert stage() == "Pre-Series B", stage()
        for x in STAGES[:-1]: e.select_option(label=x); assert stage() == x and not L("#a_stage_other").is_visible()
        return "Native browser menu, 13 options, each selected in turn"
    t("Investment Stage: every option can be selected", stages)

    def save():
        L("#a_name").fill("RoboCo"); L("#a_stage").select_option(label="Series D+"); L("[data-a=saveco]").click(); toast("RoboCo created"); edit("RoboCo"); assert shown() == "B2B, Licensing / IP Monetisation" and stage() == "Series D+"; shut(); assert "Stage: Series D+" in (L("tr.k:has-text('RoboCo') [data-co]").first.click() or L("main").inner_text()); return "Saved, shown on the company page and in Edit Company"
    t("Saved from Add Company", save)

    def again():
        global F, W, L; page.close(); globals()["page"] = cx.new_page(); F, W = start(page); L = F.locator; edit("RoboCo"); assert shown() == "B2B, Licensing / IP Monetisation" and stage() == "Series D+"; return "Page closed and opened again"
    t("Selections persist in a new session", again)

    def other():
        L("#a_bm summary").click(); tick("*"); assert not opened() and L("#a_bm_other").is_visible(); L("[data-a=saveco]").click(); assert "Specify the business model" in L("#a_err").inner_text(); L("#a_bm_other").fill("Pay per scan; Data access"); L("#a_stage").select_option(label=STAGES[-1]); L("[data-a=saveco]").click(); assert "Specify the investment stage" in L("#a_err").inner_text(); L("#a_stage_other").fill("Bridge round"); L("[data-a=saveco]").click(); toast("Saved"); edit("RoboCo"); assert L("#a_bm_other").input_value() == "Pay per scan; Data access" and L("#a_stage_other").input_value() == "Bridge round" and shown() == "B2B, Licensing / IP Monetisation, Other"; page.screenshot(path=str(T / "other.png")); shut(); return "Manual text required, saved and shown again beside the listed choices"
    t("Other, specify manually, in both fields", other)

    def upload():
        for n in ("NeuroLens_MIS.xlsx", "SYNTHETIC_NeuroLens_MIS_2027-01.xlsx"):
            L("nav [data-go=companies]").click(); L("tr.k:has-text('RoboCo') [data-co]").first.click(); L("main [data-a=uploadco]").first.click()
            with page.expect_file_chooser() as c: L("[data-pick]").click()
            c.value.set_files(str(IN / n)); L("[data-a=process]").wait_for(); L("[data-a=process]").click(); L("#din >> text=Done").first.wait_for(timeout=30000); shut()
        edit("RoboCo"); assert L("#a_bm_other").input_value() == "Pay per scan; Data access" and L("#a_stage_other").input_value() == "Bridge round" and shown().startswith("B2B, Licensing"); return "Unchanged after two monthly uploads"
    t("Selections survive MIS uploads", upload)

    def change():
        L("#a_bm summary").click(); tick("*"); tick("B2B"); tick("Robotics-as-a-Service"); L("#a_name").click(); L("#a_stage").select_option(label="Growth"); L("[data-a=saveco]").click(); toast("Saved"); page.reload(); globals().update(zip(("F", "W"), start(page))); globals()["L"] = F.locator; edit("RoboCo"); assert shown() == "Licensing / IP Monetisation, Robotics-as-a-Service" and stage() == "Growth" and not L("#a_bm_other").is_visible(); L("#a_bm summary").click(); tick("Licensing / IP Monetisation"); tick("Robotics-as-a-Service"); L("#a_name").click(); L("#a_stage").select_option(label="Not set"); L("[data-a=saveco]").click(); toast("Saved"); edit("RoboCo"); assert shown() == "Select one or more" and stage() == "Not set"; shut(); return "Changed, then cleared, through Edit Company"
    t("Selections can be changed and cleared in Edit Company", change)

    def legacy():  # values typed under the earlier version, set directly in the stored records
        for bm, st in (("Device lease and usage fees; product sales", "Pre-seed"), ("Pay per use", "Buyout")):
            edit("RoboCo"); W.evaluate("([m,s])=>{const o=document.querySelector('#a_stage');o.value='*';const i=document.querySelector('#a_stage_other');i.value=s;document.querySelectorAll('[data-bm]').forEach(x=>x.checked=x.dataset.bm==='*');document.querySelector('#a_bm_other').value=m}", [bm, st]); L("[data-a=saveco]").click(); toast("Saved"); page.wait_for_timeout(300); before = stored(); edit("RoboCo"); listed = st == "Pre-seed"; assert (stage() == "Pre-Seed") if listed else (stage() == STAGES[-1] and L("#a_stage_other").input_value() == st); L("[data-a=saveco]").click(); L("#dlg").wait_for(state="hidden"); assert stored() == before; edit("RoboCo"); L("#a_subsector").fill("Sub " + st); L("[data-a=saveco]").click(); toast("Saved"); page.wait_for_timeout(300); a = stored(); assert (a["business_model"], a["stage"]) == (bm, st), a
        return "Older wording is recognised or shown under Other, and stays letter for letter when something else is edited"

    def stored():
        z = W.evaluate("""async()=>{const d=JSON.parse(localStorage.getItem('__db')),k=Object.keys(d).find(k=>k.startsWith('cindex/')&&/ROBOCO/i.test(k)),x=d[k];let s='';for(let i=0;i<x.n;i++)s+=d[`cstate/${x.v}-${i}`].z;const b=Uint8Array.from(atob(s),c=>c.charCodeAt(0));return await new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream('gzip'))).json()}"""); c = z["companies"]; c = c[0] if isinstance(c, list) else c; return dict(business_model=c["business_model"], stage=c["stage"]) if isinstance(c, dict) else z
    t("Existing values from earlier versions are not altered", legacy)

    def rest():
        n = 0
        for form in ("add", "edit"):
            L("header [data-a=addco]").click() if form == "add" else edit("RoboCo")
            for i in L("#din select").evaluate_all("x=>x.map(e=>[e.id,e.disabled,e.options.length])"):
                e = L(f"#{i[0]}"); assert i[2] >= 1 and e.locator("option").first.inner_text().strip(), i
                if i[1]: continue
                e.scroll_into_view_if_needed(); r = e.bounding_box(); assert W.evaluate("([x,y])=>document.elementFromPoint(x,y)?.id", [r["x"] + r["width"] / 2, r["y"] + r["height"] / 2]) == i[0], i
                for k in range(i[2]): e.select_option(index=k); assert e.evaluate("e=>e.selectedIndex") == k; n += 1
            if form == "edit" and not L("#tm").input_value(): L("[data-a=assign]").click(); toast("Add a manager in Settings first")
            assert not L("#din datalist").count() and not L("#din input[list]").count(); shut()
        L("header [data-a=addco]").click(); L("#a_name").fill("SetCo"); pick = dict(a_currency="USD", a_scale="million", a_fiscal_start="1", a_reporting_frequency="Quarterly"); sec = L("#a_sector option").nth(3).get_attribute("value"); L("#a_sector").select_option(sec)
        for k, v in pick.items(): L(f"#{k}").select_option(v)
        L("[data-a=saveco]").click(); toast("SetCo created"); edit("SetCo"); assert L("#a_sector").input_value() == sec and all(L(f"#{k}").input_value() == v for k, v in pick.items()); shut(); return f"{n} options selected across sector, manager, currency, units, year start, frequency, team; saved and read back"
    t("All other dropdowns in both forms", rest)

    def team():  # the form opened from the list, then from the company's own page
        L("header [data-a=settings]").click(); L("#din").wait_for(); shut(); L("nav [data-go=overview]").click(); L("#fm").fill("Asha"); L("[data-a=addFirstMgr]").click(); L("text=step 2 of 5").wait_for()
        for n in ("RoboCo", "SetCo"):
            edit(n); assert L("#tm option").all_inner_texts() == ["Asha"]; L("[data-a=assign]").click(); toast("Assigned"); assert "Asha, Primary" in L("#din").inner_text() and f"Edit {n}" in L("#din").inner_text(); shut()
        L("tr.k:has-text('RoboCo') [data-co]").first.click(); L("main [data-a=company]").first.click(); L("#tr").select_option(label="Secondary"); L("[data-a=assign]").click(); L("#din >> text=Asha, Secondary").wait_for(); L("#din [data-end]").last.click(); page.wait_for_timeout(600); assert "Edit RoboCo" in L("#din").inner_text(); shut(); L("nav [data-go=companies]").click(); assert "Asha" in L("tr.k:has-text('SetCo')").inner_text(); return "Assigned and ended from both places, including a company with no MIS yet"
    t("Team dropdowns and Assign", team)

    def keys():
        L("header [data-a=addco]").click(); L("#a_bm summary").focus(); page.keyboard.press("Enter"); assert opened(); page.keyboard.press("Tab"); page.keyboard.press("Tab") if W.evaluate("document.activeElement.className==='msl'") else None; page.keyboard.press("Space"); assert shown() == "B2B", shown(); page.keyboard.press("Escape"); assert not opened() and L("#dlg").evaluate("e=>e.open"); shut(); return "Enter opens, Space ticks, Escape closes the list and leaves the form open"
    t("Keyboard", keys)

    def small():
        n = []
        for w, h in ((390, 700), (820, 600), (1366, 520)):
            c2 = b.new_context(viewport=dict(width=w, height=h), has_touch=True, is_mobile=w < 500); c2.add_init_script(MOCK); p = c2.new_page(); f, fr = start(p); f.locator("[data-a=own]").first.click(); f.locator("header [data-a=addco]").click(); f.locator("#a_bm summary").tap(); f.locator(".msl").wait_for(); p.wait_for_timeout(200); bad = fr.evaluate(REACH); assert not bad, (w, h, bad); f.locator('.msl label:has(input[data-bm="Hybrid"])').tap(); assert f.locator("#a_bm_t").inner_text() == "Hybrid"; p.screenshot(path=str(T / f"w{w}.png")); f.locator("#a_stage").select_option(label="Pre-IPO"); n.append(f"{w}x{h}"); c2.close()
        return "By touch at " + ", ".join(n) + ": nothing clipped or covered"
    t("Small and short windows", small)
    RES.append(dict(group="Company form", test="No browser errors", result="Failed" if ERR else "Passed", detail="; ".join(ERR[:3]))); print(RES[-1]); b.close()
print(sum(r["result"] == "Passed" for r in RES), "of", len(RES), "passed;", T)
if len(sys.argv) > 1: Path(sys.argv[1]).write_text(json.dumps(RES, ensure_ascii=False, indent=1))
sys.exit(any(r["result"] == "Failed" for r in RES))
