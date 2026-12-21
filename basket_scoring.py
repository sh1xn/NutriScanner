"""
NutriScan Smart Basket - nutrition maths (pure Python, no Flask / OpenCV).

Everything numeric in the Smart Basket happens here, so it is deterministic and
unit-testable.  The Groq LLM is only ever used (in smart_basket.py) to READ a
label; it never produces a score.

Pipeline
--------
rows (label/value pairs from Groq or Tesseract)
    -> extract_label()            normalise every nutrient to a common per-100 g basis
    -> build_product_analysis()   per-product score (0-100) + classification
    -> score_basket()             pooled basket score (0-10) + classification
    -> build_review()             rule-based review and healthier-alternative ideas

The Nutri-Score-style point tables are the same ones used by the single-label
scanner in appupdate8.py (smart_basket.register() copies them across at start-up,
so the two can never drift apart).
"""
import difflib
import math
import re

ANALYSIS_VERSION = "1.0.0"   # bump to invalidate every cached analysis

# --------------------------------------------------------------------------
# Reference tables
# --------------------------------------------------------------------------
TABLES = {
    "energy_kj": [335, 670, 1005, 1340, 1675, 2010, 2345, 2680, 3015, 3350],
    "sugar": [4.5, 9, 13.5, 18, 22.5, 27, 31, 36, 40, 45],
    "satfat": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
    "sodium": [90, 180, 270, 360, 450, 540, 630, 720, 810, 900],
    "fibre": [0.9, 1.9, 2.8, 3.7, 4.7],
    "protein": [1.6, 3.2, 4.8, 6.4, 8.0],
}
_SCANNER_ATTRS = {"energy_kj": "_ENERGY_KJ", "sugar": "_SUGAR_G", "satfat": "_SATFAT_G",
                  "sodium": "_SODIUM_MG", "fibre": "_FIBRE_G", "protein": "_PROTEIN_G"}


def use_scanner_tables(scanner):
    """Share the exact point tables of the existing scanner (single source of truth)."""
    for key, attr in _SCANNER_ATTRS.items():
        values = getattr(scanner, attr, None)
        if values:
            TABLES[key] = list(values)


# "High" levels per 100 g (UK front-of-pack "red" thresholds; energy = very energy-dense food)
HIGH = {"sugar": 22.5, "fat": 17.5, "satfat": 5.0, "sodium": 600.0, "energy": 350.0}
PROTEIN_ENERGY_SHARE = 0.20     # EU "high protein" claim: >=20 % of energy from protein...
PROTEIN_MIN_G = 5.0             # ...but only if there is a meaningful amount (g per 100 g)...
PROTEIN_HIGH_G = 10.0           # ...or protein is simply >= this many g per 100 g

# General reference intakes for a 2,000 kcal adult day (used only for the % bars)
DAILY_REFERENCE = {"energy": 2000, "fat": 70, "satfat": 22, "carbs": 260, "sugar": 50,
                   "protein": 50, "fibre": 30, "sodium": 2000}

NUTRIENT_META = [   # key, label, unit  (display order)
    ("energy", "Calories", "kcal"),
    ("fat", "Total fat", "g"),
    ("satfat", "Saturated fat", "g"),
    ("protein", "Protein", "g"),
    ("carbs", "Carbohydrates", "g"),
    ("sugar", "Total sugar", "g"),
    ("added_sugar", "Added sugar", "g"),
    ("sodium", "Sodium", "mg"),
    ("fibre", "Fibre", "g"),
]
UNIT = {k: u for k, _, u in NUTRIENT_META}
LABEL = {k: l for k, l, _ in NUTRIENT_META}
GRAM_NUTRIENTS = ("fat", "satfat", "protein", "carbs", "sugar", "added_sugar", "fibre")


def _points(value, thresholds):
    return sum(1 for t in thresholds if value > t)


def _interp(x, xs, ys):
    """Piece-wise linear interpolation (same as numpy.interp, without the dependency)."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            f = (x - xs[i - 1]) / float(xs[i] - xs[i - 1])
            return ys[i - 1] + f * (ys[i] - ys[i - 1])
    return ys[-1]


def _raw_to_100(raw):
    return max(0.0, min(100.0, _interp(raw, [-10, -1, 2, 10, 18, 40], [100, 80, 65, 50, 35, 0])))


def grade_for(score):
    if score >= 80:
        return "A", "Excellent", "#2e8b3d"
    if score >= 65:
        return "B", "Good", "#7fae2f"
    if score >= 50:
        return "C", "Average", "#e0a820"
    if score >= 35:
        return "D", "Poor", "#e9822b"
    return "E", "Very poor", "#d4433a"


# --------------------------------------------------------------------------
# Reading label rows
# --------------------------------------------------------------------------
_VOCAB = ["energy", "calories", "calorie", "protein", "carbohydrate", "carbohydrates", "carbs",
          "sugar", "sugars", "saturated", "fibre", "fiber", "sodium", "cholesterol", "unsaturated"]


def _clean_numbers(text):
    text = str(text).replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"(\d),(\d{3})(?!\d)", r"\1\2", text)      # 1,200 -> 1200
    text = re.sub(r"(\d),(\d)", r"\1.\2", text)               # 5,28 -> 5.28
    text = re.sub(r"(?<=\d)[:;](?=\d)", "?", text)            # "5:28" is OCR noise, not a number
    return text


def _fix_token(tok):
    if len(tok) >= 5 and tok not in _VOCAB:
        near = difflib.get_close_matches(tok, _VOCAB, n=1, cutoff=0.82)
        if near:
            return near[0]
    return tok


def map_label(label):
    """Map a printed row label to one of our nutrient keys (or None)."""
    norm = re.sub(r"[^a-z ]", " ", str(label).lower())
    toks = [_fix_token(t) for t in norm.split()]
    s = " ".join(toks)
    if not s:
        return None
    if "from fat" in s or ("energy" in toks and "fat" in toks):
        return None
    if "trans" in toks or "cholesterol" in s or "mono" in s or "poly" in s or "unsat" in s:
        return None
    if "saturat" in s or "saturated" in toks:
        return "satfat"
    if "sugar" in s or "sugars" in s:
        return "added_sugar" if "added" in toks else "sugar"
    if "carbohydrate" in s or "carbs" in toks or "carbohydrates" in toks:
        return "carbs"
    if "fibre" in toks or "fiber" in toks or "dietary fibre" in s:
        return "fibre"
    if "protein" in s:
        return "protein"
    if "sodium" in s:
        return "sodium"
    if "salt" in toks:
        return "salt"
    if "energy" in toks or "calories" in toks or "calorie" in toks or "kcal" in toks:
        return "energy"
    if "fat" in toks and ("total" in toks or len(toks) <= 2):
        return "fat"
    return None


_TOKEN_RE = re.compile(
    r"(?<![A-Za-z.\d?(\[{])(?P<lt>[<\u2264]|less\s+than)?\s*(?P<num>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>kcal|kj|cal|mcg|\u00b5g|\u03bcg|ug|mg|gm|g|ml|%)?(?![A-Za-z\d?])",
    re.IGNORECASE)
_UNIT_HINT_RE = re.compile(r"[(\[]\s*(kcal|kj|mg|mcg|\u00b5g|\u03bcg|ug|gm|g)\s*[)\]}]?", re.IGNORECASE)


def _tokens(value_text):
    """Numeric tokens of a value string: [(number, unit, is_upper_bound)] excluding % values."""
    out = []
    for m in _TOKEN_RE.finditer(_clean_numbers(value_text)):
        unit = (m.group("unit") or "").lower()
        if unit == "%":
            continue
        out.append((float(m.group("num")), unit, bool(m.group("lt"))))
    return out


def _canonical(key, number, unit, hint):
    u = unit or hint or ""
    if key == "energy":
        return number / 4.184 if u == "kj" else number
    if key == "sodium":
        if u in ("g", "gm"):
            return number * 1000.0
        if u in ("mcg", "\u00b5g", "\u03bcg", "ug"):
            return number / 1000.0
        return number
    if key == "salt":
        return number / 1000.0 if u == "mg" else number
    if u == "mg":
        return number / 1000.0
    if u in ("mcg", "\u00b5g", "\u03bcg", "ug"):
        return number / 1_000_000.0
    return number


_PER100_RE = re.compile(r"(?:per|amount\s*per)?\s*\b100\s*(?:g|gm|grams?|ml)\b")
_PERN_RE = re.compile(r"\bper\s*(\d{1,3}(?:\.\d+)?)\s*(?:g|gm|grams?|ml)\b")
_PERSERVE_RE = re.compile(r"\bper\s*(?:serv(?:e|ing|ings)?|portion)\b")


def detect_columns(ctx):
    """Order of the value columns of the table as printed: 'per100', ('perN', n) or 'serving'."""
    found = []
    for m in _PER100_RE.finditer(ctx):
        found.append((m.start(), "per100"))
    for m in _PERN_RE.finditer(ctx):
        n = float(m.group(1))
        if n != 100:
            found.append((m.start(), ("perN", n)))
    for m in _PERSERVE_RE.finditer(ctx):
        found.append((m.start(), "serving"))
    found.sort(key=lambda x: x[0])
    columns = []
    for _, kind in found:
        if kind not in columns:
            columns.append(kind)
    return columns


def parse_serving(serving_size, ctx):
    """(grams, text) of one serving, or (None, text) if the label does not give it in g/ml."""
    gram_re = re.compile(r"(\d+(?:\.\d+)?)\s*(?:g|gm|grams?|ml)\b")
    text = (serving_size or "").strip()
    sources = [_clean_numbers(text.lower())] if text else []
    m = re.search(r"serv(?:e|ing)s?\s*size[^\n]{0,60}", ctx)
    if m:
        sources.append(m.group(0))            # used for the grams only; raw OCR text is not shown to people
    for src in sources:
        gm = gram_re.search(src)
        if gm:
            grams = float(gm.group(1))
            if 0 < grams <= 1000:
                return grams, text
    return None, text


def _row_basis_tag(label_text):
    """A basis printed in the row itself, e.g. 'Energy (per 100 g)' -> 'per100'."""
    t = _clean_numbers(str(label_text).lower())
    if _PER100_RE.search(t):
        return "per100"
    m = _PERN_RE.search(t)
    if m and float(m.group(1)) != 100:
        return ("perN", float(m.group(1)))
    if _PERSERVE_RE.search(t):
        return "serving"
    return None


_PHRASE_RE = re.compile(r"(?:amount\s*)?per\s*(?:100|\d{1,3}(?:\.\d+)?)\s*(?:g|gm|grams?|ml)\b|\bper\s*(?:serv(?:e|ing|ings)?|portion)\b")


def _phrase_kind(text):
    m = re.search(r"per\s*(\d{1,3}(?:\.\d+)?)\s*(?:g|gm|grams?|ml)", text)
    if m:
        n = float(m.group(1))
        return "per100" if n == 100 else ("perN", n)
    return "serving"


def _strip_phrases(text):
    """Remove 'per 100 g' / 'per serving' phrases so their numbers are never mistaken for values."""
    return _PHRASE_RE.sub(" ", text)


def _pick_energy(toks):
    return [t for t in toks if t[1] != "kj"] if any(u == "kcal" for _, u, _ in toks) else toks


def _tagged_values(vtext, key):
    """
    Values that carry their own column tags inside the string, e.g.
      'per 100 g: 235.5 kcal; per serving: 124.8 kcal'   (tag first)
      '235.5 kcal per 100 g | 124.8 kcal per serving'     (tag after)
    Returns [(kind, (number, unit, upper_bound))] or None when the string has no such tags.
    """
    low = vtext.lower()
    marks = list(_PHRASE_RE.finditer(low))
    if not marks:
        return None
    out = []
    postfix = bool(_tokens(vtext[:marks[0].start()]))
    for i, m in enumerate(marks):
        if postfix:
            seg = vtext[(marks[i - 1].end() if i else 0):m.start()]
        else:
            seg = vtext[m.end():(marks[i + 1].start() if i + 1 < len(marks) else len(vtext))]
        toks = _tokens(seg)
        if key == "energy":
            toks = _pick_energy(toks)
        if toks:
            out.append((_phrase_kind(m.group(0)), toks[0]))
    return out or None



def extract_label(rows, serving_size="", context_text="", ocr_mode=False, strict_basis=False):
    """
    Turn label rows into normalised nutrients.

    Returns {"nutrients": {key: {...}}, "serving_g", "serving_text", "columns",
             "basis_confirmed", "warnings", "needs_verification"}
    Every nutrient is stored per 100 g.  Missing values stay None (never zero).
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    ctx = _clean_numbers((serving_size or "") + "\n" + (context_text or "") + "\n" +
                         "\n".join(f"{r.get('label', '')} {r.get('value', '')}" for r in rows)).lower()
    serving_g, serving_text = parse_serving(serving_size, ctx)
    if strict_basis:
        basis_ctx = _clean_numbers((context_text or "") + "\n" + "\n".join(f"{r.get('label','')} {r.get('value','')}" for r in rows)).lower()
        basis_ctx = re.sub(r"(?m)^\s*(?:serving\s*size|1\s+serving\s*=|per\s+serving\s*[:=])[^\n]*", "", basis_ctx)
        columns = detect_columns(basis_ctx)
    else:
        columns = detect_columns(ctx)
    warnings = []

    slots = {}   # key -> {column_kind: (value, upper_bound)}
    for row in rows:
        label, value = str(row.get("label", "")), str(row.get("value", ""))
        key = map_label(label) or map_label(re.split(r"\d", f"{label} {value}", 1)[0])
        if not key:
            continue
        hint_m = _UNIT_HINT_RE.search(label)
        hint = hint_m.group(1).lower() if hint_m else ""
        vtext = _clean_numbers(value)
        tagged = None if _row_basis_tag(label) else _tagged_values(vtext, key)
        if tagged:                                     # the value string names its own columns
            for kind, (num, unit, lt) in tagged:
                slots.setdefault(key, {}).setdefault(kind, (_canonical(key, num, unit, hint), lt))
            continue
        toks = _tokens(_strip_phrases(vtext))
        if ocr_mode and toks and label.rstrip().endswith(("(", "[", "{")):
            toks = toks[1:]          # "PROTEIN (9)": the 9 is a misread unit, not a value
        if key == "energy" and any(u == "kcal" for _, u, _ in toks):
            toks = [t for t in toks if t[1] != "kj"]
        if not toks:
            continue
        tag = _row_basis_tag(label) or _row_basis_tag(value)
        for i, (num, unit, lt) in enumerate(toks[:3]):
            if tag is not None:
                kind = tag if i == 0 else None
            elif i < len(columns):
                kind = columns[i]
            else:
                kind = None
            if kind is None:
                kind = "unknown" if i == 0 and not columns else None
            if kind is None:
                continue
            slots.setdefault(key, {}).setdefault(kind, (_canonical(key, num, unit, hint), lt))

    nutrients, bases = {}, set()
    for key, by_col in slots.items():
        per100 = src = None
        upper = False
        if "per100" in by_col:
            per100, upper = by_col["per100"]; src = "printed"
        else:
            for kind, (v, lt) in by_col.items():
                if isinstance(kind, tuple) and kind[0] == "perN":
                    per100, upper = v * 100.0 / kind[1], lt
                    src = f"converted from per {kind[1]:g} g"
                    break
            if per100 is None and "serving" in by_col and serving_g:
                v, upper = by_col["serving"]
                per100, src = v * 100.0 / serving_g, f"converted from per serving ({serving_g:g} g)"
        if per100 is None:
            continue
        bases.add("per100" if src == "printed" else "converted")
        entry = {"per100": per100, "per_serving": None, "serving_source": None,
                 "basis_source": src, "upper_bound": upper}
        # printed per-serving value, trusted only when it agrees with the per-100 g value
        if "serving" in by_col and serving_g:
            printed = by_col["serving"][0]
            expected = per100 * serving_g / 100.0
            if expected == 0 and printed == 0 or (expected > 0 and abs(printed - expected) <= 0.25 * expected + 0.05):
                entry["per_serving"], entry["serving_source"] = printed, "printed"
            else:
                warnings.append(f"The printed per-serving {LABEL.get(key, key).lower()} did not match the per-100 g "
                                "value, so it was recalculated from the per-100 g figure.")
        if entry["per_serving"] is None and serving_g:
            entry["per_serving"], entry["serving_source"] = per100 * serving_g / 100.0, "calculated"
        nutrients[key] = entry

    unresolved = [k for k in slots if k not in nutrients]

    # salt -> sodium (1 g salt ~ 400 mg sodium)
    if "sodium" not in nutrients and "salt" in nutrients:
        s = nutrients.pop("salt")
        nutrients["sodium"] = {**s, "per100": s["per100"] * 400.0,
                               "per_serving": None if s["per_serving"] is None else s["per_serving"] * 400.0,
                               "basis_source": (s["basis_source"] or "") + "; sodium estimated from salt"}
        warnings.append("Sodium was estimated from the salt value (1 g salt \u2248 400 mg sodium).")
    nutrients.pop("salt", None)

    # ---- plausibility: drop impossible readings rather than keep them ----
    for key in list(nutrients):
        v = nutrients[key]["per100"]
        bad = (key in GRAM_NUTRIENTS and (v > 100.5 or v < 0)) or \
              (key == "energy" and (v > 950 or v < 0)) or (key == "sodium" and (v > 40000 or v < 0))
        if bad:
            warnings.append(f"{LABEL[key]} read as {v:.0f} {UNIT[key]} per 100 g is impossible, so it was ignored "
                            "(most likely an OCR misread).")
            del nutrients[key]

    needs_verification = False
    g = lambda k: nutrients[k]["per100"] if k in nutrients else None
    if g("sugar") is not None and g("carbs") is not None and g("sugar") > g("carbs") + 1.0:
        warnings.append("Sugars are listed as higher than total carbohydrate, so one of the two may be misread.")
        needs_verification = True
    if g("satfat") is not None and g("fat") is not None and g("satfat") > g("fat") + 0.5:
        warnings.append("Saturated fat is listed as higher than total fat, so one of the two may be misread.")
        needs_verification = True
    if all(g(k) is not None for k in ("energy", "protein", "carbs", "fat")):
        est = 4 * g("protein") + 4 * g("carbs") + 9 * g("fat")
        if abs(g("energy") - est) > max(0.30 * g("energy"), 15):
            warnings.append(f"Calories ({g('energy'):.0f} kcal) do not match the macronutrients (\u2248{est:.0f} kcal), "
                            "so some values may be misread.")
            needs_verification = True

    return {
        "nutrients": nutrients, "serving_g": serving_g, "serving_text": serving_text,
        "columns": [c if isinstance(c, str) else f"per {c[1]:g} g" for c in columns],
        "printed_serving": {k: v["serving"] for k, v in slots.items() if "serving" in v},
        "basis_confirmed": bool(nutrients) and bool(bases),
        "warnings": warnings, "needs_verification": needs_verification, "unresolved": unresolved,
    }


# --------------------------------------------------------------------------
# Per-product score and classification
# --------------------------------------------------------------------------
def _limit_values(per100):
    """Values used for the 'limit' points. Saturated fat falls back on 1/3 of total fat (flagged)."""
    vals = {k: per100.get(k) for k in ("energy", "sugar", "satfat", "sodium")}
    proxy = False
    if vals["satfat"] is None and per100.get("fat") is not None:
        fat = per100["fat"]
        vals["satfat"] = 0.0 if fat == 0 else fat / 3.0
        proxy = fat != 0
    return vals, proxy


def score_values(per100):
    """Nutri-Score-style 0-100 score from per-100 g values. Returns dict with available flag."""
    vals, proxy = _limit_values(per100)
    found = [k for k, v in vals.items() if v is not None]
    if len(found) < 3:
        return {"available": False,
                "reason": "Not enough readable nutrients to score this label (energy, sugars, saturated or total fat "
                          "and sodium are needed)."}
    pts = {
        "energy": _points(vals["energy"] * 4.184, TABLES["energy_kj"]) if vals["energy"] is not None else 0,
        "sugar": _points(vals["sugar"], TABLES["sugar"]) if vals["sugar"] is not None else 0,
        "satfat": _points(vals["satfat"], TABLES["satfat"]) if vals["satfat"] is not None else 0,
        "sodium": _points(vals["sodium"], TABLES["sodium"]) if vals["sodium"] is not None else 0,
    }
    fibre_v, protein_v = per100.get("fibre"), per100.get("protein")
    fibre_pts = _points(fibre_v, TABLES["fibre"]) if fibre_v is not None else 0
    protein_pts = _points(protein_v, TABLES["protein"]) if protein_v is not None else 0
    negative = sum(pts.values())
    protein_counted = negative < 11
    positive = fibre_pts + (protein_pts if protein_counted else 0)
    score = int(round(_raw_to_100(negative - positive)))
    grade, verdict, color = grade_for(score)

    notes = []
    missing = [LABEL[k] for k, v in vals.items() if v is None]
    if missing:
        notes.append("Not listed on the label, so no penalty could be applied for: " + ", ".join(missing) + ".")
    if fibre_v is None:
        notes.append("Fibre is not listed, so no fibre credit was given.")
    if protein_v is None:
        notes.append("Protein is not listed, so no protein credit was given.")
    if proxy:
        notes.append("Saturated fat is not listed; about one third of total fat was used as an estimate.")
    if not protein_counted and protein_pts:
        notes.append("Protein is not credited because the 'limit' points are high (as in the Nutri-Score method).")

    def comp(key, label, value, unit, p, mx, kind, counted=True, estimated=False):
        sub = (1 - p / float(mx)) * 100 if kind == "limit" else p / float(mx) * 100
        return {"key": key, "label": label + (" (est.)" if estimated else ""), "kind": kind,
                "value": None if value is None else round(value, 2), "unit": unit,
                "points": p, "max_points": mx, "sub_score": int(round(sub)),
                "found": value is not None, "counted": counted}

    components = [
        comp("energy", "Energy", vals["energy"], "kcal", pts["energy"], 10, "limit"),
        comp("sugar", "Sugars", vals["sugar"], "g", pts["sugar"], 10, "limit"),
        comp("satfat", "Saturated fat", vals["satfat"], "g", pts["satfat"], 10, "limit", estimated=proxy),
        comp("sodium", "Sodium", vals["sodium"], "mg", pts["sodium"], 10, "limit"),
        comp("fibre", "Fibre", fibre_v, "g", fibre_pts, 5, "benefit"),
        comp("protein", "Protein", protein_v, "g", protein_pts, 5, "benefit", counted=protein_counted),
    ]
    return {"available": True, "value": score, "grade": grade, "verdict": verdict, "color": color,
            "limit_points": negative, "benefit_points": positive, "components": components, "notes": notes}


def _protein_rich(per100):
    p, e = per100.get("protein"), per100.get("energy")
    if p is None:
        return False
    if p >= PROTEIN_HIGH_G:
        return True
    return bool(e) and p >= PROTEIN_MIN_G and (p * 4.0 / e) >= PROTEIN_ENERGY_SHARE


def classify_values(per100):
    """Rule-based profile from the actual extracted values. Missing values are never treated as zero."""
    ratios = {}
    sugar, fat, satfat = per100.get("sugar"), per100.get("fat"), per100.get("satfat")
    sodium, energy = per100.get("sodium"), per100.get("energy")
    if sugar is not None and sugar > HIGH["sugar"]:
        ratios["sugar"] = sugar / HIGH["sugar"]
    fat_ratio = max([r for r in (None if fat is None else fat / HIGH["fat"],
                                 None if satfat is None else satfat / HIGH["satfat"]) if r is not None] or [0])
    if fat_ratio > 1:
        ratios["fat"] = fat_ratio
    if sodium is not None and sodium > HIGH["sodium"]:
        ratios["sodium"] = sodium / HIGH["sodium"]
    tags = dict(ratios)
    if energy is not None and energy >= HIGH["energy"]:
        tags["calorie"] = energy / HIGH["energy"]
    if _protein_rich(per100):
        tags["protein"] = 1.0

    known = [per100.get(k) is not None for k in ("energy", "sugar", "sodium")] + [(fat is not None or satfat is not None)]
    if sum(known) < 3:
        return {"label": "Unable to classify", "key": "unknown", "tags": [],
                "reason": "Too few nutrients could be read from the label to classify it."}
    names = {"sugar": "High Sugar Profile", "fat": "High Fat Profile", "sodium": "High Sodium Profile",
             "calorie": "High Calorie Profile", "protein": "High Protein Profile"}
    if ratios:
        key = max(ratios, key=ratios.get)
    elif "calorie" in tags:
        key = "calorie"
    elif "protein" in tags:
        key = "protein"
    else:
        return {"label": "Balanced Nutritional Profile", "key": "balanced", "tags": [],
                "reason": "No nutrient is above the usual 'high' levels per 100 g."}
    def reason(k):
        if k == "sugar":
            return f"Sugar is {sugar:.1f} g per 100 g (above the {HIGH['sugar']:g} g 'high' level)."
        if k == "fat":
            parts = [x for x in (None if fat is None else f"total fat {fat:.1f} g",
                                 None if satfat is None else f"saturated fat {satfat:.1f} g") if x]
            return "Fat is high: " + ", ".join(parts) + " per 100 g."
        if k == "sodium":
            return f"Sodium is {sodium:.0f} mg per 100 g (above the {HIGH['sodium']:g} mg 'high' level)."
        if k == "calorie":
            return f"Energy is {energy:.0f} kcal per 100 g, which is energy-dense."
        share = f"About {per100['protein'] * 4.0 / energy * 100:.0f}% of the calories come from protein " if energy else "Protein-rich "
        return f"{share}({per100['protein']:.1f} g per 100 g)."
    return {"label": names[key], "key": key, "tags": [t for t in tags if t != key], "reason": reason(key)}


def integrity_check(per100):
    """
    Consistency test used to decide whether an OCR-ONLY reading can be trusted.
    Misread digits almost never satisfy the calorie arithmetic, so a reading that passes is very likely right.
    Returns (ok, reason).
    """
    need = ("energy", "protein", "carbs", "fat")
    missing = [LABEL[k].lower() for k in need if k not in per100]
    if missing:
        return False, "could not read " + ", ".join(missing)
    est = 4 * per100["protein"] + 4 * per100["carbs"] + 9 * per100["fat"]
    if abs(per100["energy"] - est) > max(0.20 * per100["energy"], 10):
        return False, f"the calories ({per100['energy']:.0f} kcal) do not match the macronutrients (about {est:.0f} kcal)"
    if per100.get("sugar") is not None and per100["sugar"] > per100["carbs"] + 1.0:
        return False, "sugars are higher than total carbohydrate"
    if per100.get("satfat") is not None and per100["satfat"] > per100["fat"] + 0.5:
        return False, "saturated fat is higher than total fat"
    return True, ""




def ocr_crosscheck(table, ocr_text):
    """
    Independent check of an AI reading: how many of the per-100 g numbers the AI read also appear
    in Tesseract's text?  Informational only - it never changes a value.
    """
    if not (ocr_text or "").strip():
        return None
    seen = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", _clean_numbers(ocr_text))]
    checked = matched = 0
    for row in table:
        v = row.get("per100")
        if not row.get("found") or not v or row.get("basis_source") != "printed":
            continue
        checked += 1
        if any(abs(x - v) <= 0.01 * v + 0.05 for x in seen):
            matched += 1
    return {"checked": checked, "matched": matched} if checked else None


def build_product_analysis(product, rows, serving_size="", context_text="", source="ocr_only", engine_note=""):
    """Assemble the per-product result from label rows. Pure function - no I/O."""
    ocr_only = source not in ("groq+ocr", "off_digital")
    ex = extract_label(rows, serving_size, context_text, ocr_mode=ocr_only)
    per100 = {k: v["per100"] for k, v in ex["nutrients"].items()}
    warnings = list(ex["warnings"])
    gate_error = None
    if ocr_only and per100:
        ok, why = integrity_check(per100)
        if not ok:      # do not show numbers we cannot trust
            gate_error = ("The label could not be read reliably by OCR alone (" + why + "). "
                          "Enable the Groq AI reader (set GROQ_API_KEY) or retake a sharper label photo.")
            ex = {**ex, "nutrients": {}, "warnings": []}
            per100, warnings = {}, []
    if engine_note:
        warnings.insert(0, engine_note)
    verification = "off" if source == "off_digital" else "ai" if source == "groq+ocr" else "unverified"
    if verification == "unverified":
        warnings.append("Read by OCR only (no AI). Values can contain misread digits - please compare with the pack.")

    serving = {"text": ex["serving_text"] or "", "grams": ex["serving_g"], "assumed": ex["serving_g"] is None}
    table = []
    for key, label, unit in NUTRIENT_META:
        n = ex["nutrients"].get(key)
        table.append({"key": key, "label": label, "unit": unit, "found": n is not None,
                      "per100": None if n is None else round(n["per100"], 2),
                      "per_serving": None if (n is None or n["per_serving"] is None) else round(n["per_serving"], 2),
                      "serving_source": None if n is None else n["serving_source"],
                      "basis_source": None if n is None else n["basis_source"],
                      "upper_bound": bool(n and n["upper_bound"])})

    base = {
        "product_id": product["id"], "name": product["name"], "brand": product["brand"],
        "category": product["category"], "serving": serving, "nutrients": table,
        "source": source, "verification": verification, "warnings": warnings,
        "needs_verification": ex["needs_verification"] or verification == "unverified",
        "columns": ex["columns"], "analysis_version": ANALYSIS_VERSION,
        "per100": {k: round(v, 3) for k, v in per100.items()},
    }
    if gate_error:
        return {**base, "status": "incomplete", "score": {"available": False, "reason": gate_error},
                "classification": {"label": "Unable to classify", "key": "unknown", "tags": [], "reason": ""},
                "error": gate_error}
    if not per100 and ex["unresolved"]:
        return {**base, "status": "incomplete", "score": {"available": False, "reason": "Unit basis unclear."},
                "classification": {"label": "Unable to classify", "key": "unknown", "tags": [], "reason": ""},
                "error": "Nutrient values were found, but the label does not make clear whether they are per 100 g or per serving."}
    if not per100:
        return {**base, "status": "failed", "score": {"available": False, "reason": "No nutrition values could be read."},
                "classification": {"label": "Unable to classify", "key": "unknown", "tags": [], "reason": ""},
                "error": "No usable digital nutrition values were found." if source == "off_digital" else "No nutrition values could be read from the label photograph."}
    if not ex["basis_confirmed"]:
        return {**base, "status": "incomplete", "score": {"available": False, "reason": "Unit basis unclear."},
                "classification": classify_values(per100), "error": "Could not confirm whether the values are per 100 g or per serving."}
    score = score_values(per100)
    status = "ok" if score["available"] else "incomplete"
    return {**base, "status": status, "score": score, "classification": classify_values(per100),
            "error": None if status == "ok" else score["reason"]}


# --------------------------------------------------------------------------
# Basket score (0-10)
# --------------------------------------------------------------------------
def basket_band(score):
    if score >= 8.0:
        return "Well Balanced Basket"
    if score >= 6.5:
        return "Moderately Balanced Basket"
    if score >= 5.0:
        return "Average Basket"
    if score >= 3.0:
        return "Needs Improvement"
    return "Nutritionally Poor Basket"


def score_basket(entries):
    """
    entries: [{"product_id", "name", "quantity", "analysis"}]
    Pools the basket on a per-100 g basis, weighting each product by
    quantity x serving size (grams), then scores the pooled composition with the
    same tables as a single product.  This is NOT an average of product scores.
    """
    total_units = sum(e["quantity"] for e in entries) or 1
    scorable = [e for e in entries if e["analysis"].get("status") == "ok" and e["analysis"]["score"].get("available")]
    units_ok = sum(e["quantity"] for e in scorable)
    coverage = units_ok / float(total_units)
    limitations = []

    unscored = [e for e in entries if e not in scorable]
    for e in unscored:
        limitations.append(f"{e['name']} could not be scored ({e['analysis'].get('error') or 'no data'}) and is not in the score.")
    if not scorable:
        return {"available": False, "reason": "None of the selected products could be analysed, so no basket score can be given.",
                "coverage": 0.0, "limitations": limitations}
    if coverage < 0.5:
        return {"available": False, "coverage": round(coverage, 2), "limitations": limitations,
                "reason": "Fewer than half of the items in your basket could be analysed, so a basket score would be misleading. "
                          "Retry the failed items to get a score."}

    # ---- weights: grams of each product = quantity x serving size ----
    items, assumed = [], []
    for e in scorable:
        a = e["analysis"]
        s_g = a["serving"]["grams"]
        if not s_g:
            s_g = 100.0
            assumed.append(e["name"])
        items.append({"id": e["product_id"], "name": e["name"], "quantity": e["quantity"],
                      "serving_g": s_g, "grams": e["quantity"] * s_g, "per100": a["per100"], "analysis": a})
    total_g = sum(i["grams"] for i in items)
    for i in items:
        i["share"] = i["grams"] / total_g

    pooled, missing_notes = {}, []
    for key in ("energy", "sugar", "satfat", "sodium", "fat", "carbs", "protein", "fibre", "added_sugar"):
        have = [i for i in items if i["per100"].get(key) is not None]
        if key == "satfat":     # same fallback as for a single product
            have = []
            for i in items:
                vals, _ = _limit_values(i["per100"])
                if vals["satfat"] is not None:
                    have.append({**i, "per100": {**i["per100"], "satfat": vals["satfat"]}})
        if key in ("fibre", "protein"):      # benefit nutrients: missing = no credit (denominator = whole basket)
            pooled[key] = sum(i["grams"] * i["per100"][key] for i in have) / total_g if have else 0.0
            continue
        if not have:
            continue
        g = sum(i["grams"] for i in have)
        pooled[key] = sum(i["grams"] * i["per100"][key] for i in have) / g
        if len(have) < len(items) and key in ("sugar", "sodium", "energy", "satfat"):
            names = ", ".join(i["name"] for i in items if i["id"] not in {h["id"] for h in have})
            missing_notes.append(f"{LABEL[key]} is not listed for {names}; the pooled {LABEL[key].lower()} covers the other items.")

    pts = {
        "energy": _points(pooled.get("energy", 0) * 4.184, TABLES["energy_kj"]),
        "sugar": _points(pooled.get("sugar", 0), TABLES["sugar"]),
        "satfat": _points(pooled.get("satfat", 0), TABLES["satfat"]),
        "sodium": _points(pooled.get("sodium", 0), TABLES["sodium"]),
    }
    fibre_pts = _points(pooled.get("fibre", 0), TABLES["fibre"])
    protein_pts = _points(pooled.get("protein", 0), TABLES["protein"])
    negative = sum(pts.values())
    protein_counted = negative < 11
    positive = fibre_pts + (protein_pts if protein_counted else 0)
    raw = negative - positive
    score10 = round(_raw_to_100(raw) / 10.0, 1)

    no_fibre = [i["name"] for i in items if i["per100"].get("fibre") is None]
    if no_fibre:
        limitations.append("Fibre is not listed for " + ", ".join(no_fibre) + ", so no fibre credit was given for them.")
    no_prot = [i["name"] for i in items if i["per100"].get("protein") is None]
    if no_prot:
        limitations.append("Protein is not listed for " + ", ".join(no_prot) + ", so no protein credit was given for them.")
    limitations += missing_notes
    if assumed:
        limitations.append("Serving size is not on the label of " + ", ".join(assumed) +
                           "; 100 g per unit was assumed when weighting the basket.")
    unverified = [i["name"] for i in items if i["analysis"].get("verification") == "unverified"]
    if unverified:
        limitations.append("Read by OCR only (not AI-verified): " + ", ".join(unverified) + ".")
    digital = [i["name"] for i in items if i["analysis"].get("source") == "off_digital"]
    if digital:
        limitations.append("Open Food Facts digital nutrition data (contributor supplied, not independently verified): " + ", ".join(digital) + ".")
    volume = [i["name"] for i in items if i["analysis"].get("nutrition_volume")]
    if volume:
        limitations.append("For volume-based nutrition, the original calculator approximates 1 ml as 1 g: " + ", ".join(volume) + ". Actual density may differ.")
    shaky = [i["name"] for i in items if i["analysis"].get("needs_verification") and i["name"] not in unverified]
    if shaky:
        limitations.append("Some values look inconsistent for " + ", ".join(shaky) + " - please check them against the pack.")
    provisional = coverage < 1.0
    if provisional:
        limitations.insert(0, f"Provisional: based on {len(scorable)} of {len(entries)} selected products.")

    reliability = "High"
    if provisional or unverified or shaky:
        reliability = "Low"
    elif assumed or no_fibre or no_prot or missing_notes or digital or volume:
        reliability = "Moderate"

    # ---- totals across the selected servings (compatible basis: per 100 g x grams) ----
    totals, covered = {}, {}
    for key in ("energy", "fat", "satfat", "carbs", "sugar", "protein", "fibre", "sodium"):
        amt, n = 0.0, 0
        for i in items:
            v = i["per100"].get(key)
            if key == "satfat" and v is None:
                v = _limit_values(i["per100"])[0]["satfat"]
            if v is not None:
                amt += v * i["grams"] / 100.0
                n += 1
        totals[key], covered[key] = round(amt, 2), n
    reference = {k: round(totals[k] / DAILY_REFERENCE[k] * 100, 1) for k in DAILY_REFERENCE if k in totals}

    contributions = {}
    for key in ("sugar", "satfat", "sodium", "energy"):
        parts = []
        for i in items:
            v = i["per100"].get(key)
            if key == "satfat" and v is None:
                v = _limit_values(i["per100"])[0]["satfat"]
            if v is not None:
                parts.append((i["name"], v * i["grams"] / 100.0))
        tot = sum(p[1] for p in parts)
        contributions[key] = [{"name": n, "amount": round(a, 2), "share": round(a / tot * 100, 1) if tot else 0.0}
                              for n, a in sorted(parts, key=lambda p: -p[1])]

    # ---- basket classification (derived from the pooled composition) ----
    ratios = {}
    if pooled.get("sugar") is not None:
        ratios["sugar"] = pooled["sugar"] / HIGH["sugar"]
    fr = [r for r in (pooled.get("fat", 0) / HIGH["fat"] if "fat" in pooled else None,
                      pooled.get("satfat", 0) / HIGH["satfat"] if "satfat" in pooled else None) if r is not None]
    if fr:
        ratios["fat"] = max(fr)
    if pooled.get("sodium") is not None:
        ratios["sodium"] = pooled["sodium"] / HIGH["sodium"]
    flagged = {k: r for k, r in ratios.items() if r >= 1.0}
    names = {"sugar": "High Sugar Basket", "fat": "High Fat Basket", "sodium": "High Sodium Basket"}
    protein_rich = _protein_rich(pooled)
    if len(flagged) >= 2 and score10 < 5.0:
        cls_label, cls_key = "Needs Nutritional Improvement", "improve"
        cls_reason = "More than one nutrient (" + ", ".join(LABEL.get(k, k) if k != "fat" else "fat" for k in flagged) + \
                     ") is above the usual 'high' level for the basket as a whole."
    elif flagged:
        cls_key = max(flagged, key=flagged.get)
        cls_label = names[cls_key]
        cls_reason = f"Across the whole basket, {cls_key if cls_key != 'fat' else 'fat'} is the nutrient furthest above its 'high' level."
    elif protein_rich and score10 >= 6.0:
        cls_label, cls_key, cls_reason = "Protein-Rich Basket", "protein", "A good share of the basket's calories come from protein, and nothing is excessive."
    elif score10 >= 6.5:
        cls_label, cls_key, cls_reason = "Balanced Basket", "balanced", "No nutrient is above its 'high' level across the basket."
    else:
        cls_label, cls_key, cls_reason = "Needs Nutritional Improvement", "improve", "The basket's overall nutritional quality is below average."

    return {
        "available": True, "score": score10, "out_of": 10, "band": basket_band(score10),
        "provisional": provisional, "coverage": round(coverage, 2), "reliability": reliability,
        "classification": {"label": cls_label, "key": cls_key, "reason": cls_reason, "ratios": {k: round(v, 4) for k, v in ratios.items()}},
        "limitations": limitations,
        "breakdown": {
            "pooled_per100": {k: round(v, 2) for k, v in pooled.items()},
            "points": {**pts, "fibre": fibre_pts, "protein": protein_pts, "protein_counted": protein_counted,
                       "limit_total": negative, "benefit_total": positive, "raw": raw},
            "weights": [{"id": i["id"], "name": i["name"], "quantity": i["quantity"], "serving_g": i["serving_g"],
                         "grams": round(i["grams"], 1), "share": round(i["share"] * 100, 1)} for i in items],
            "total_grams": round(total_g, 1),
        },
        "totals": totals, "totals_covered": covered, "reference_percent": reference, "contributions": contributions,
    }


# --------------------------------------------------------------------------
# Review and healthier alternatives
# --------------------------------------------------------------------------
def _join(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def build_review(basket, entries, alt_rules):
    """Rule-based review + general alternative ideas (never presented as verified products)."""
    if not basket.get("available"):
        return {"summary": basket.get("reason", ""), "good": [], "improve": [], "balanced": [], "alternatives": []}
    pooled = basket["breakdown"]["pooled_per100"]
    ratios = basket["classification"]["ratios"]
    contrib = basket["contributions"]
    good, improve, balanced = [], [], []

    def top_sources(key, n=2):
        return [c for c in contrib.get(key, []) if c["share"] >= 25][:n]

    for key, label, unit_txt in (("sugar", "sugar", "g"), ("fat", "fat / saturated fat", "g"), ("sodium", "sodium", "mg")):
        r = ratios.get(key)
        if r is None:
            continue
        src_key = {"fat": "satfat"}.get(key, key)
        srcs = top_sources(src_key)
        src_txt = (" Mostly from " + _join(f"{s['name']} ({s['share']:.0f}%)" for s in srcs) + ".") if srcs else ""
        if r >= 1.0:
            improve.append(f"Your basket is high in {label}: about {r:.1f}\u00d7 the usual 'high' level per 100 g.{src_txt}")
        elif r >= 0.6:
            improve.append(f"{label.capitalize()} is approaching the 'high' level (about {min(99, int(r * 100))}% of it per 100 g).{src_txt}")
        elif r <= 0.4:
            balanced.append(f"{label.capitalize()} is comfortably low across the basket.")
            good.append(f"Low in {label}.")
        else:
            balanced.append(f"{label.capitalize()} is within a reasonable range.")

    fibre = pooled.get("fibre")
    if fibre is None or fibre < 3.0:
        improve.append("Fibre is low" + ("" if fibre is None else f" ({fibre:.1f} g per 100 g)") +
                       ". Vegetables, fruit, pulses and whole grains would help.")
    else:
        good.append(f"Good fibre content ({fibre:.1f} g per 100 g).")
    if _protein_rich(pooled):
        good.append("Protein contributes a healthy share of the basket's calories.")
    elif pooled.get("protein", 0) < 3:
        improve.append("Protein is low; consider dal, eggs, paneer, curd or sprouts.")

    best = [e["name"] for e in entries if e["analysis"].get("score", {}).get("available") and e["analysis"]["score"]["value"] >= 65]
    if best:
        good.append(f"Better-scoring picks: {_join(best)}.")
    cls = basket["classification"]["label"]
    summary = (f"Your basket scores {basket['score']:.1f}/10 ({basket['band']}) and is classed as a {cls.lower()}. "
               + (("On the plus side: " + good[0]) if good else "It has few clear nutritional strengths yet.")
               + ((" To improve: " + improve[0]) if improve else ""))

    # ---- general alternative ideas (rule file: alternatives.json) ----
    wanted = []   # (priority, concern, product name, category)
    for e in entries:
        a = e["analysis"]
        if a.get("status") != "ok":
            continue
        cls_a = a["classification"]
        concerns = {"sugar": "sugar", "fat": "fat", "sodium": "sodium", "calorie": "calorie"}
        for tag in [cls_a["key"]] + cls_a.get("tags", []):
            if tag in concerns:
                wanted.append((e["quantity"], concerns[tag], a["name"], a["category"]))
        fib = a["per100"].get("fibre")
        if fib is not None and fib < 3.0 and a["category"] in ("Bakery", "Cereals", "Biscuits"):
            wanted.append((e["quantity"], "low_fibre", a["name"], a["category"]))

    specific = {name for _, concern, name, _ in wanted if concern != "calorie"}
    grouped = {}
    for qty, concern, name, category in wanted:
        if concern == "calorie" and name in specific:
            continue            # already covered by a sugar / fat / sodium suggestion
        rule = None
        for r in alt_rules:
            if r["concern"] == concern and category in r.get("categories", []):
                rule = r; break
        if rule is None:
            for r in alt_rules:
                if r["concern"] == concern and "*" in r.get("categories", []):
                    rule = r; break
        if rule is None:
            continue
        g = grouped.setdefault(rule["id"], {"rule": rule, "products": [], "weight": 0})
        if name not in g["products"]:
            g["products"].append(name)
        g["weight"] += qty
    alternatives = []
    for g in sorted(grouped.values(), key=lambda g: (-len(g["products"]), -g["weight"]))[:4]:
        r = g["rule"]
        alternatives.append({"for_products": g["products"], "headline": r["headline"].replace("{products}", _join(g["products"])),
                             "suggestions": r["suggestions"], "basis": r["basis"], "type": "general"})
    return {"summary": summary, "good": good, "improve": improve, "balanced": balanced, "alternatives": alternatives}
