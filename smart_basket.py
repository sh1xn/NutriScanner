"""
NutriScan Smart Basket - Flask blueprint.

Plugs into the existing NutriScan app with ONE call (see the bottom of appupdate8.py):

    import smart_basket
    smart_basket.register(app, scanner=sys.modules[__name__])

`scanner` is the existing app module.  Its run_ocr(), analyze_with_groq() and the point tables
are REUSED - nothing OCR-related is duplicated here.

Routes
------
GET  /basket, /basket.html        the Smart Basket page
GET  /api/basket/products         alias for paginated OFF-only catalogue
GET  /api/basket/off/products     paginated Open Food Facts catalogue
GET  /api/basket/off/product/<id> remote product lookup
GET  /api/basket/status           engine status (AI key present? Tesseract present?)
POST /api/basket/analyse-product  analyse ONE product's nutrition-label photo   {"product_id": "...", "force": false}
POST /api/basket/analyse          analyse the whole basket + score + review     {"items": [{"product_id": "...", "quantity": 2}]}

Safety rules
------------
* The browser sends product IDs and quantities. IDs and digital nutrition data are resolved
  from Open Food Facts on the server. Remote nutrition photos are fetched only from approved
  Open Food Facts image hosts and passed to OCR via a temporary file.
* Only the dedicated nutrition-label photograph is ever OCR'd (never the front or back photo).
"""
import hashlib
import json
import os
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import cv2
import numpy as np
from flask import Blueprint, jsonify, render_template, request

import basket_scoring as bs
import food_api as off

bp = Blueprint("smart_basket", __name__)

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")
ROLES = ("front", "back", "nutrition")
MAX_ITEMS = 40            # distinct products per request
MAX_QUANTITY = 20         # units of one product
OCR_MAX_SIDE = 1400       # label photos are downscaled to this long edge before OCR / AI
WORKERS = 2               # products analysed in parallel

_S = {"scanner": None, "root": None, "static": None, "alt": None, "cache_dir": None}
_alt_memo = {"mtime": None, "rules": []}
_cache_lock = threading.Lock()
_cache_memo = {"data": None}
_product_locks, _locks_guard = {}, threading.Lock()
_recent = {}                 # product_id -> (timestamp, result) for results that are NOT cached on disk
RECENT_TTL = 120             # seconds; stops the basket call repeating a slow OCR the per-product call just did


# ----------------------------------------------------------------------------
# Registration
# ----------------------------------------------------------------------------
def register(app, scanner):
    """Attach the Smart Basket to the existing Flask app."""
    root = app.root_path
    _S.update(scanner=scanner, root=root, static=os.path.realpath(app.static_folder or os.path.join(root, "static")),
              alt=os.path.join(root, "alternatives.json"),
              cache_dir=os.getenv("BASKET_CACHE_DIR", os.path.join(root, "basket_cache")))
    os.makedirs(_S["cache_dir"], exist_ok=True)
    bs.use_scanner_tables(scanner)          # same point tables as the single-label scanner
    app.register_blueprint(bp)


# ----------------------------------------------------------------------------
# Recommendation rules (not product data)
# ----------------------------------------------------------------------------
def _alt_rules():
    path = _S["alt"]
    try:
        mtime = os.path.getmtime(path)
        if _alt_memo["mtime"] != mtime:
            with open(path, encoding="utf-8") as fh:
                _alt_memo.update(mtime=mtime, rules=json.load(fh).get("rules", []))
    except (OSError, ValueError) as exc:
        print("alternatives.json unavailable:", exc)
        return []
    return _alt_memo["rules"]


# ----------------------------------------------------------------------------
# Cache (basket_cache/analysis_cache.json)
# ----------------------------------------------------------------------------
def _ai_configured():
    return bool(os.environ.get("GROQ_API_KEY", "").strip())


def _fingerprint(product):
    """Invalidate when OFF nutrition, selected photo revision, engine mode or version changes."""
    h = hashlib.sha256()
    h.update(bs.ANALYSIS_VERSION.encode())
    h.update(b"off-dual-v2")
    h.update(json.dumps(product["_raw"], sort_keys=True, default=str).encode())
    h.update(b"ai" if _ai_configured() else b"ocr")
    try:
        with open(product["_nutrition_path"], "rb") as fh:
            h.update(hashlib.sha256(fh.read()).digest())
    except (OSError, TypeError):
        h.update(b"no-image")
    return h.hexdigest()


def _cache_load():
    if _cache_memo["data"] is None:
        path = os.path.join(_S["cache_dir"], "analysis_cache.json")
        try:
            with open(path, encoding="utf-8") as fh:
                _cache_memo["data"] = json.load(fh)
        except (OSError, ValueError):
            _cache_memo["data"] = {}
    return _cache_memo["data"]


def cache_get(product):
    with _cache_lock:
        entry = _cache_load().get(product["id"])
    if entry and entry.get("fingerprint") == _fingerprint(product):
        return entry["result"]
    return None


def cache_put(product, result):
    with _cache_lock:
        data = _cache_load()
        data[product["id"]] = {"fingerprint": _fingerprint(product), "result": result}
        path = os.path.join(_S["cache_dir"], "analysis_cache.json")
        try:
            fd, tmp = tempfile.mkstemp(dir=_S["cache_dir"], suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False)
            os.replace(tmp, path)
        except OSError as exc:
            print("Could not write the basket cache:", exc)


def _lock_for(pid):
    with _locks_guard:
        return _product_locks.setdefault(pid, threading.Lock())


# ----------------------------------------------------------------------------
# Analysis of one nutrition-label photograph
# ----------------------------------------------------------------------------
def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _failed(product, message, retryable=True):
    return {
        "product_id": product["id"], "name": product["name"], "brand": product["brand"],
        "category": product["category"], "status": "failed", "error": message, "retryable": retryable,
        "warnings": [], "nutrients": [], "per100": {}, "serving": {"text": "", "grams": None, "assumed": True},
        "score": {"available": False, "reason": message},
        "classification": {"label": "Unable to classify", "key": "unknown", "tags": [], "reason": ""},
        "source": None, "verification": None, "needs_verification": False, "cached": False,
        "analysis_version": bs.ANALYSIS_VERSION, "analysed_at": _now(),
    }


def _read_label_image(path):
    data = np.fromfile(path, dtype=np.uint8)                # works for any path encoding
    frame = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if frame is None or frame.size == 0:
        return None
    h, w = frame.shape[:2]
    if max(h, w) > OCR_MAX_SIDE:                            # keeps Tesseract fast and the Groq upload small
        k = OCR_MAX_SIDE / float(max(h, w))
        frame = cv2.resize(frame, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    return frame


def _analyse_uncached(product):
    scanner = _S["scanner"]
    t0 = time.time()
    path = product.get("_nutrition_path")
    if not path:
        return _failed(product, "The nutrition-label photograph for this product is missing.", retryable=False)
    try:
        frame = _read_label_image(path)
    except OSError as exc:
        return _failed(product, f"The nutrition-label photograph could not be opened ({exc}).", retryable=False)
    if frame is None:
        return _failed(product, "The nutrition-label photograph is not a readable image.", retryable=False)

    # Tesseract (existing run_ocr) and Groq (existing analyze_with_groq) run side by side.
    # ONLY this label frame is ever passed in - never the front or back photographs.
    ai_on = _ai_configured()
    ai_result, ai_error, ocr_text = None, None, ""
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_ocr = pool.submit(scanner.run_ocr, frame)
        f_ai = pool.submit(scanner.analyze_with_groq, frame) if ai_on else None
        try:
            ocr_text = f_ocr.result() or ""
        except Exception as exc:                            # OCR must never crash the basket
            print(f"OCR failed for {product['id']}:", exc)
        if f_ai is not None:
            try:
                ai_result = f_ai.result()
            except Exception as exc:
                ai_error = str(exc)[:200]
                print(f"Groq analysis failed for {product['id']}:", exc)

    transient = False
    if ai_result and ai_result.get("rows"):
        result = bs.build_product_analysis(
            product, ai_result["rows"], ai_result.get("serving_size", ""),
            ai_result.get("recognized_text") or ocr_text, source="groq+ocr")
        if ai_result.get("notes"):
            result["warnings"].append("AI note: " + ai_result["notes"])
        result["crosscheck"] = bs.ocr_crosscheck(result["nutrients"], ocr_text)
        result["ocr_text_found"] = bool(ocr_text.strip())
    else:
        if not ocr_text.strip() and not ai_result:
            msg = ("Tesseract returned no text from the label photograph. Check that Tesseract is installed and on your PATH."
                   if not ai_on else f"The label could not be read (AI error: {ai_error or 'no rows returned'}; OCR found no text).")
            return _failed(product, msg)
        if not ai_on:
            note = "AI reader not configured (GROQ_API_KEY is not set); used Tesseract OCR only."
        elif ai_error:
            note, transient = f"AI reading failed ({ai_error}); used Tesseract OCR only.", True
        else:
            note, transient = "The AI reader found no table rows; used Tesseract OCR only.", True
        rows = scanner.extract_dynamic_rows(ocr_text)
        result = bs.build_product_analysis(product, rows, "", ocr_text, source="ocr_only", engine_note=note)
        result["ocr_text_found"] = bool(ocr_text.strip())

    result.update(cached=False, analysed_at=_now(), elapsed_s=round(time.time() - t0, 1),
                  retryable=result["status"] != "ok", transient=transient)
    return result


def _digital_analysis(product):
    d = product.get("digital_nutrition")
    if not d:
        return None
    # Explicit basis in each value avoids interpreting API values as a serving.
    # Format as plain decimals, never scientific notation (the original parser reads text rows).
    rows = [{"label": r["label"], "value": f"{r['per100']:.8f} {r['unit']} per 100 g"}
            for r in d["rows"]]
    serving = d.get("serving_quantity")
    serving_text = f"{serving:.8f} {'ml' if d.get('volume') else 'g'}" if serving else ""
    result = bs.build_product_analysis(product, rows, serving_text, "per 100 g", source="off_digital")
    result["warnings"].append("Digital nutrition values supplied by Open Food Facts contributors; compare with the actual package.")
    if d.get("sodium_from_salt") and "sodium" in result["per100"]:
        result["warnings"].append("Sodium was estimated from salt (1 g salt = approximately 400 mg sodium).")
    if d.get("volume"):
        result["warnings"].append("Values are treated as per 100 ml. The existing scoring engine approximates 1 ml as 1 g; actual density may differ.")
    result["nutrition_volume"] = bool(d.get("volume"))
    result["nutrition_basis"] = d["basis"]
    if d.get("serving_size") and serving:
        result["serving"]["text"] = d["serving_size"]
    return result


def _photo_analysis(product):
    if not product.get("_remote_label"):
        return _failed(product, "No nutrition-label photograph is available on Open Food Facts.", retryable=False)
    try:
        image = off.label_bytes(product)
        with tempfile.TemporaryDirectory(prefix="nutriscan-off-") as directory:
            path = os.path.join(directory, "nutrition.jpg")
            with open(path, "wb") as fh:
                fh.write(image)
            result = _analyse_uncached({**product, "_nutrition_path": path})
        result["warnings"].append("Nutrition photo supplied by Open Food Facts contributors; check against the actual package.")
        return result
    except (off.FoodAPIError, OSError) as exc:
        return _failed(product, str(exc))


def _complete(result, require_consistent=True):
    if not result or result.get("status") != "ok" or (require_consistent and result.get("needs_verification")):
        return False
    p = result["per100"]
    return all(k in p for k in ("energy", "sugar", "satfat", "sodium"))


def analyse_product(product, force=False):
    """Use reliable structured data first; try original photo OCR when incomplete."""
    with _lock_for(product["id"]):
        if not force:
            hit = cache_get(product)
            if hit:
                return {**hit, "cached": True}
            recent = _recent.get(product["id"])
            if recent and time.time() - recent[0] < RECENT_TTL and recent[2] == _fingerprint(product):
                return recent[1]
        t0 = time.time()
        try:
            digital = _digital_analysis(product)
            if _complete(digital):
                result = digital
            elif product.get("_remote_label"):
                photo = _photo_analysis(product)
                # Keep the valid digital result if OCR failed or is no more complete.
                if photo.get("status") == "ok" and (not digital or digital.get("status") != "ok" or _complete(photo, require_consistent=False)):
                    result = photo
                    if digital:
                        result["warnings"].append("Digital nutrition was incomplete or inconsistent; the label photo was used instead.")
                elif digital and (digital.get("status") == "ok" or photo.get("status") != "ok"):
                    result = digital
                    result["warnings"].append("The label photo did not provide a more reliable complete result; available digital values were retained.")
                    result["transient"] = True
                else:
                    result = photo
            elif digital:
                result = digital
            else:
                result = _failed(product, "Open Food Facts has neither usable digital nutrition data nor a nutrition-label photo for this product.", retryable=False)
        except Exception as exc:
            print(f"Unexpected analysis error for {product['id']}:", exc)
            result = _failed(product, f"Unexpected error while analysing nutrition: {str(exc)[:160]}")
        result.update(cached=False, analysed_at=_now(), elapsed_s=round(time.time() - t0, 1))
        result.setdefault("retryable", result["status"] != "ok")
        if result["status"] == "ok" and not result.get("transient"):
            cache_put(product, result)
            _recent.pop(product["id"], None)
        else:
            _recent[product["id"]] = (time.time(), result, _fingerprint(product))
        return result


def _resolve_product(pid):
    return off.get_product(pid) if isinstance(pid, str) else None


@bp.route("/api/basket/off/products")
def api_off_products():
    page = request.args.get("page", 1, type=int)
    query = request.args.get("q", "").strip()[:100]
    category = request.args.get("category", "All")
    country = request.args.get("country", "india")
    if not 1 <= page <= 10000 or country not in ("india", "world") or category not in ("All", *off.CATEGORIES):
        return _bad("Invalid catalogue filters.")
    try:
        result = off.search(page, query, category, country,
                            prefer_cached=request.args.get("prefer_cached") == "1",
                            prefetch=request.args.get("prefetch") == "1")
        if request.args.get("warm") == "1" and page == 1:
            result = {**result, "cached_categories": off.cached_categories(country)}
        return jsonify(result)
    except off.FoodAPIError as exc:
        # Retry timing remains machine-readable; the catalogue UI handles recovery.
        response = jsonify({"error": str(exc), "retry_after": exc.retry_after})
        if exc.retry_after:
            response.headers["Retry-After"] = str(exc.retry_after)
        return response, 503


@bp.route("/api/basket/off/product/<pid>")
def api_off_product(pid):
    try:
        product = off.get_product(pid)
        return jsonify(off.public(product)) if product else _bad("Product not found.", 404)
    except off.FoodAPIError as exc:
        return _bad(str(exc), 503)


def _decorate(result, product, quantity=None):
    out = {**result, "image": product["images"]["front"]}
    if product.get("source") == "Open Food Facts":
        out["catalogue_source"] = "Open Food Facts"
        out["product_url"] = product["product_url"]
    if quantity is not None:
        out["quantity"] = quantity
    return out


# ----------------------------------------------------------------------------
# Verified alternatives (only products NutriScan has already analysed from their own label)
# ----------------------------------------------------------------------------
def verified_alternatives(entries):
    selected = {e["product_id"] for e in entries}
    out = []
    for e in entries:
        a = e["analysis"]
        if a.get("status") != "ok" or not a["score"].get("available"):
            continue
        cands = []
        for p in off.cached_products():
            pid = p["id"]
            if pid in selected or p["category"] != a["category"]:
                continue
            hit = cache_get(p)
            if hit and hit.get("status") == "ok" and hit["score"].get("available") \
                    and hit["score"]["value"] >= a["score"]["value"] + 10:
                cands.append((hit["score"]["value"], p, hit))
        for _, p, hit in sorted(cands, key=lambda c: -c[0])[:2]:
            out.append({"for": a["name"], "id": p["id"], "name": p["name"], "brand": p["brand"],
                        "image": p["images"]["front"], "score": hit["score"]["value"],
                        "classification": hit["classification"]["label"]})
    return out


# ----------------------------------------------------------------------------
# Routes
# ----------------------------------------------------------------------------
@bp.route("/basket")
@bp.route("/basket.html")
def basket_page():
    return render_template("basket.html")


@bp.route("/api/basket/products")
def api_products():
    return api_off_products()


@bp.route("/api/basket/status")
def api_status():
    tesseract = None
    try:
        import pytesseract
        tesseract = str(pytesseract.get_tesseract_version())
    except Exception:
        pass
    return jsonify({"ai_configured": _ai_configured(), "tesseract": tesseract,
                    "analysis_version": bs.ANALYSIS_VERSION})


def _bad(message, code=400, **extra):
    return jsonify({"error": message, **extra}), code


@bp.route("/api/basket/analyse-product", methods=["POST"])
def api_analyse_product():
    data = request.get_json(silent=True) or {}
    pid = data.get("product_id")
    try:
        product = _resolve_product(pid)
    except off.FoodAPIError as exc:
        return _bad(str(exc), 503)
    if not product:
        return _bad("Unknown product.", 404)
    result = analyse_product(product, force=bool(data.get("force")))
    out = _decorate(result, product)
    if result.get("status") == "ok":
        # Explicit individual analysis requests only; aggregate report does not save duplicates.
        from nutri_accounts import save_scan
        saved = {**out, "product_name": out.get("name"), "category": out.get("classification"),
                 "nutrition": {"size": (out.get("serving") or {}).get("grams"),
                     "unit": "ml" if out.get("nutrition_volume") else "g",
                     "items": [n for n in out.get("nutrients", []) if n.get("found")],
                     "warnings": out.get("warnings", [])}}
        out["history_id"] = save_scan(saved)
    return jsonify(out)


@bp.route("/api/basket/analyse", methods=["POST"])
def api_analyse_basket():
    data = request.get_json(silent=True) or {}
    items = data.get("items")
    if not isinstance(items, list) or not items:
        return _bad("Your basket is empty.")
    # Request-scoped OFF product map, no local catalogue.
    ds = {"products": {}}

    merged, unknown = {}, []
    if len(items) > MAX_ITEMS * 2:
        return _bad("Too many basket entries.")
    for it in items:
        pid = it.get("product_id") if isinstance(it, dict) else None
        try:
            qty = int(it.get("quantity", 1)) if isinstance(it, dict) else 0
        except (TypeError, ValueError):
            qty = 0
        try:
            product = ds["products"].get(pid) or _resolve_product(pid) if isinstance(pid, str) else None
        except off.FoodAPIError as exc:
            return _bad(str(exc), 503)
        if not product:
            unknown.append(str(pid)[:40])
            continue
        ds["products"][pid] = product
        if qty < 1:
            return _bad(f"Invalid quantity for '{pid}'.")
        merged[pid] = min(MAX_QUANTITY, merged.get(pid, 0) + qty)        # one entry per product
    if unknown:
        return _bad("Some products are not in the catalogue.", 400, unknown=unknown)
    if len(merged) > MAX_ITEMS:
        return _bad(f"Too many different products (maximum {MAX_ITEMS}).")

    force = bool(data.get("force"))
    order = list(merged)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        analyses = list(pool.map(lambda pid: analyse_product(ds["products"][pid], force=force), order))

    entries = [{"product_id": pid, "name": ds["products"][pid]["name"], "quantity": merged[pid], "analysis": a}
               for pid, a in zip(order, analyses)]
    basket = bs.score_basket(entries)
    review = bs.build_review(basket, entries, _alt_rules())
    review["verified_alternatives"] = verified_alternatives(entries) if basket.get("available") else []

    failed = [e["product_id"] for e in entries if e["analysis"]["status"] != "ok"]
    return jsonify({
        "products": [_decorate(e["analysis"], ds["products"][e["product_id"]], e["quantity"]) for e in entries],
        "basket": basket, "review": review,
        "summary": {"selected": len(entries), "analysed": len(entries) - len(failed), "failed_ids": failed,
                    "ai_configured": _ai_configured(), "analysis_version": bs.ANALYSIS_VERSION,
                    "generated_at": _now()},
    })
