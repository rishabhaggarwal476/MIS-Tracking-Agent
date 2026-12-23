"""Folder structure, dated filenames, duplicate detection and backups."""
import re, shutil, datetime as dt
from pathlib import Path
from core import fingerprint, fy, fy_folder, fq, now

SUB = ["Company Profile", "Investment Thesis", "Original MIS", "Processed Financials", "Monthly Portfolio Reviews", "Quarterly Updates", "Budgets and Forecasts", "Management Commitments", "Meeting Notes", "Supporting Documents", "Historical Versions"]


class Archive:
    def __init__(self, out):
        self.root = Path(out) / "Portfolio Intelligence"
        for d in ("Portfolio Tracker", "Portfolio Dashboard", "Quarterly Investor Updates", "Companies"): (self.root / d).mkdir(parents=True, exist_ok=True)

    def company(self, name, sub=None):
        n = re.sub(r"[^\w .\-]", "", name).strip()
        for s in SUB: (self.root / "Companies" / n / s).mkdir(parents=True, exist_ok=True)
        return self.root / "Companies" / n / sub if sub else self.root / "Companies" / n

    def adopt(self, comp):
        """After a rename, carry the existing company folder over to the new name."""
        new = self.root / "Companies" / re.sub(r"[^\w .\-]", "", comp["name"]).strip()
        for a in str(comp.get("aliases") or "").split(";"):
            old = self.root / "Companies" / re.sub(r"[^\w .\-]", "", a).strip()
            if a.strip() and old != new and old.exists():
                if not new.exists(): shutil.move(old, new)
                else: shutil.copytree(old, new, dirs_exist_ok=True); shutil.rmtree(old)

    @staticmethod
    def stem(name): return re.sub(r"[^\w\-]", "", name.replace(" ", ""))

    def put(self, src, folder, name):
        folder.mkdir(parents=True, exist_ok=True); dst = folder / name
        if dst.exists() and fingerprint(dst) != fingerprint(src):
            old = next((p for p in folder.parents if p.parent.name == "Companies"), folder) / "Historical Versions"; old.mkdir(parents=True, exist_ok=True)
            shutil.move(dst, old / f"{dst.stem}_replaced_{dt.datetime.now():%Y%m%d%H%M%S%f}{dst.suffix}")
        if Path(src).resolve() != dst.resolve(): shutil.copy2(src, dst)
        return dst

    def original(self, comp, src, p):
        return self.put(src, self.company(comp["name"], "Original MIS") / fy_folder(p, int(comp["fiscal_start"] or 4)), f"{self.stem(comp['name'])}_MIS_{p}{Path(src).suffix}")

    def backup(self, tracker):
        d = self.root / "Portfolio Tracker" / "Backups"; d.mkdir(exist_ok=True); return shutil.copy2(tracker, d / f"Portfolio_Tracker_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")


def record(store, comp, period, kind, dst, root):
    rel = str(Path(dst).relative_to(root).parent); fp = fingerprint(dst); name = Path(dst).name
    r = next((x for x in store.t["documents"] if x["file_name"] == name and x["company_id"] == comp["company_id"]), None)
    if r and r["fingerprint"] == fp: return r
    if r and kind != "Original MIS": r.update(fingerprint=fp, uploaded_at=now()); return r
    if r: r["file_name"] = r["file_name"] + f" (superseded {now()[:10]})"
    x = dict(file_id=f"{comp['company_id']}-F-{len(store.rows('documents', company_id=comp['company_id'])) + 1}", company_id=comp["company_id"], period=period, doc_type=kind, file_name=name, folder=rel, link="", fingerprint=fp, uploaded_at=now(), saved_to_drive="No")
    store.t["documents"].append(x); return x
