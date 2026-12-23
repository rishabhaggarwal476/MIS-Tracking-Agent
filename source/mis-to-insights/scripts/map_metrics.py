"""Company-specific mapping of MIS labels to standard metrics."""
import difflib, re
from core import INPUTS, SECTORS, slug, singular

UNIT_WORDS = r"₹|\brs\.?\b|\binr\b|\busd\b|\$|€|£|\beur\b|\bgbp\b|\blakhs?\b|\blacs?\b|\bcrores?\b|\bcr\b|\bmillions?\b|\bmn\b|\bthousands?\b|'000|\b000s?\b|\bin\b|\bnos?\b|\bbillions?\b"
FILL = r"\b(performed|processed|produced|sold|completed|delivered|treated|total|number of|paying|active|installed|volume|month end|closing|monthly)\b"


def norm(s):
    s = str(s).lower().replace("’", "'").replace("–", "-")
    pct = "%" in s
    s = re.sub(r"\((.*?)\)", lambda m: " " if re.fullmatch(rf"(\s|%|,|/|-|{UNIT_WORDS}|tonnes?|kgs?|units?|mt)*", m[1]) else " " + m[1] + " ", s)
    s = re.sub(UNIT_WORDS, " ", s)
    s = re.sub(r"[^a-z0-9&% ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s, pct


LOOKUP = {}
for mid, d in INPUTS.items():
    for a in d["aliases"]:
        LOOKUP[a] = mid
        LOOKUP[a.replace("%", "").replace("  ", " ").strip()] = mid


def match(label, saved=None):
    """Return (metric_id, confidence, treatment). Saved company mappings always win."""
    if saved and label in saved: return saved[label], "saved", ""
    s, pct = norm(label)
    for k in (s, s.replace("%", "").replace("  ", " ").strip(), re.sub(r"\b(month end|closing|monthly|total)\b", "", s).strip()):
        if k in LOOKUP:
            mid = LOOKUP[k]
            # A percentage row named like an amount is a different metric, and the reverse.
            swap = {"gross_profit_rep": "gross_margin_rep"}
            if pct and INPUTS[mid]["unit"] == "money": mid = swap.get(mid)
            if mid: return mid, "high", ""
    if pct and "growth" in s: return "x_" + slug(s), "custom", "kept as reported"
    c = difflib.get_close_matches(s, LOOKUP, 1, 0.88)
    if c and (INPUTS[LOOKUP[c[0]]]["unit"] == "pct") == pct: return LOOKUP[c[0]], "review", f"closest known term: {c[0]}"
    return "x_" + slug(s or label), "custom", "not in the standard dictionary; stored under its own name"


def noun(label):
    m = re.search(r"\((tonnes?|kgs?|units?|mt|devices?)\)", label.lower())
    if m: return singular(m[1])
    s = re.sub(FILL, " ", norm(label)[0]).split()
    return singular(s[-1]) if s else "unit"


def detect_sector(labels):
    text = " ".join(labels).lower()
    best = max(SECTORS["sectors"].items(), key=lambda kv: sum(k in text for k in kv[1]["keywords"]))
    return best[0] if any(k in text for k in best[1]["keywords"]) else "general"
