"""Read-only Open Food Facts adapter. No browser-supplied URLs are downloaded."""
import os
import math
import logging
import re
import time
import threading
import json
import sqlite3
from concurrent.futures import Future
from email.utils import parsedate_to_datetime
from collections import OrderedDict, deque
from urllib.parse import urlsplit
import requests

BASE = 'https://world.openfoodfacts.org'
_log = logging.getLogger(__name__)
FIELDS = ('code,product_name,product_name_en,generic_name,brands,lc,categories_tags,'
          'image_url,image_front_url,image_back_url,image_nutrition_url,image_ingredients_url,selected_images,'
          'nutriments,nutrition_data_per,no_nutrition_data,serving_size,serving_quantity,serving_quantity_unit,product_quantity_unit')
PAGE_SIZE = 24
ID_RE = re.compile(r'off-([0-9]{4,24})\Z')
# Existing NutriScan category names are preserved for the recommendation rules.
CATEGORIES = {'Bakery': 'en:breads', 'Sweeteners': 'en:sweeteners', 'Ghee & Oils': 'en:fats',
              'Dairy': 'en:dairies', 'Spreads': 'en:spreads', 'Snacks': 'en:snacks',
              'Biscuits': 'en:biscuits', 'Noodles': 'en:noodles', 'Namkeen': 'en:namkeens',
              'Cereals': 'en:breakfast-cereals', 'Beverages': 'en:beverages',
              'Chocolate': 'en:chocolates', 'Frozen Foods': 'en:frozen-foods',
              'Pasta': 'en:pastas', 'Sauces': 'en:sauces'}
_PRIORITY = ['Namkeen','Biscuits','Noodles','Chocolate','Cereals','Spreads','Sweeteners',
             'Ghee & Oils','Dairy','Bakery','Beverages','Pasta','Sauces','Frozen Foods','Snacks']
_lock = threading.RLock()
_pages, _products, _images = OrderedDict(), OrderedDict(), OrderedDict()
_calls = {'search': deque(), 'product': deque()}
_blocked = {'search': 0.0, 'product': 0.0}
_inflight = {}
_db_lock = threading.Lock()
PAGE_TTL, PRODUCT_TTL, STALE_TTL = 3600, 3600, 30 * 86400
# Set OFF_CACHE_PATH to a writable persistent volume in production. No dependency needed.
_CACHE_PATH = os.getenv('OFF_CACHE_PATH', os.path.join(os.path.dirname(__file__), 'basket_cache', 'off_catalogue_v1.sqlite3'))

class FoodAPIError(Exception):
    def __init__(self, message, retry_after=0):
        super().__init__(message)
        self.retry_after = max(0, math.ceil(retry_after))


def _disk(kind, key=None, value=None, listing=False, batch=None):
    """Bounded best-effort SQLite cache; read-only deployments still use RAM."""
    if not _CACHE_PATH:
        return [] if listing else None
    try:
        with _db_lock:
            os.makedirs(os.path.dirname(os.path.abspath(_CACHE_PATH)), exist_ok=True)
            db = sqlite3.connect(_CACHE_PATH, timeout=0.5)
            try:
                with db:
                    db.execute('CREATE TABLE IF NOT EXISTS cache (kind TEXT, key TEXT, ts REAL, value TEXT, PRIMARY KEY(kind,key))')
                    if listing:
                        return [(json.loads(k), ts, json.loads(v)) for k, ts, v in db.execute(
                            'SELECT key,ts,value FROM cache WHERE kind=? AND ts>=? ORDER BY ts DESC LIMIT 256',
                            (kind, time.time()-STALE_TTL))]
                    k = json.dumps(key, ensure_ascii=False, separators=(',', ':'))
                    if batch is not None:
                        db.executemany('INSERT OR REPLACE INTO cache VALUES (?,?,?,?)',
                                       [(kind,json.dumps(k0,ensure_ascii=False,separators=(',', ':')),time.time(),json.dumps(v0,ensure_ascii=False)) for k0,v0 in batch])
                    elif value is None:
                        row = db.execute('SELECT ts,value FROM cache WHERE kind=? AND key=?', (kind,k)).fetchone()
                        return (row[0], json.loads(row[1])) if row else None
                    else:
                        db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?,?)', (kind,k,time.time(),json.dumps(value, ensure_ascii=False)))
                    db.execute('DELETE FROM cache WHERE kind=? AND (ts<? OR key IN (SELECT key FROM cache WHERE kind=? ORDER BY ts DESC LIMIT -1 OFFSET ?))',
                               (kind,time.time()-STALE_TTL,kind,256 if kind=='page' else 3000))
            finally:
                db.close()
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return [] if listing else None


def _catalogue_hit(kind, cache, key, ttl):
    hit = _cached(cache, key, ttl, keep_stale=True)
    if hit is not None:
        return hit
    saved = _disk(kind,key)
    if saved and 0 <= time.time()-saved[0] < ttl:
        with _lock:
            # Preserve original age; do not turn stale data into fresh data.
            cache[key] = (time.monotonic() - (time.time()-saved[0]), saved[1])
            cache.move_to_end(key)
            while len(cache) > (256 if kind=='page' else 3000):
                cache.popitem(last=False)
        return saved[1]
    return None


def _catalogue_put(kind, cache, key, value):
    _put(cache,key,value,256 if kind=='page' else 3000)
    _disk(kind,key,value)


def _singleflight(key, work):
    with _lock:
        f = _inflight.get(key)
        leader = f is None
        if leader:
            f = _inflight[key] = Future()
    if not leader:
        return f.result()
    try:
        result = work()
        f.set_result(result)
        return result
    except BaseException as exc:
        f.set_exception(exc)
        raise
    finally:
        with _lock:
            _inflight.pop(key, None)


def _headers():
    return {'User-Agent': 'NutriScan/1.0 (Open Food Facts integration; ' +
            os.getenv('OFF_CONTACT', 'contact not configured') + ')'}


def _cached(cache, key, ttl, keep_stale=False):
    with _lock:
        hit = cache.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            cache.move_to_end(key)
            return hit[1]
        if hit and not keep_stale:
            del cache[key]
    return None


def _put(cache, key, value, limit):
    with _lock:
        cache[key] = (time.monotonic(), value)
        cache.move_to_end(key)
        while len(cache) > limit:
            cache.popitem(last=False)


def _retry_seconds(value, default):
    try:
        return max(1, float(value))
    except (TypeError, ValueError):
        try:
            return max(1, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            return default


def _reserve(kind, prefetch=False):
    with _lock:
        now = time.monotonic()
        calls = _calls[kind]
        while calls and now - calls[0] >= 60:
            calls.popleft()
        wait = max(0, _blocked[kind] - now)
        if len(calls) >= (9 if kind == 'search' else 14):
            wait = max(wait, 60 - (now - calls[0]))
        if prefetch and kind == 'search' and len(calls) >= 6:
            wait = max(wait, 60 - (now - calls[0]))
        if wait > 0:
            _log.info('OFF %s request deferred locally for %.1fs (prefetch=%s)', kind, wait, prefetch)
            raise FoodAPIError('Open Food Facts is temporarily busy.', wait)
        calls.append(now)


def _get_json(path, params, kind, prefetch=False):
    # Catalogue retries belong to the browser, which knows whether the selection
    # is still active. Preserve the existing product-detail retry behavior.
    attempts = 1 if kind == "search" else 2
    for attempt in range(attempts):
        _reserve(kind, prefetch)
        try:
            r = requests.get(BASE + path, params=params, headers=_headers(), timeout=(3, 7))
            if r.status_code == 404 and kind == 'product':
                return {}
            if r.status_code in (429, 503):
                _log.warning("OFF %s returned HTTP %s", kind, r.status_code)
                wait = _retry_seconds(r.headers.get('Retry-After'), 60 if r.status_code == 429 else 5)
                with _lock:
                    _blocked[kind] = max(_blocked[kind], time.monotonic() + wait)
                if wait <= 2 and attempt + 1 < attempts:
                    time.sleep(wait + 0.05)
                    continue
                raise FoodAPIError('Open Food Facts is temporarily busy.', wait)
            if r.status_code in (500, 502, 504):
                _log.warning("OFF %s returned HTTP %s", kind, r.status_code)
                if attempt + 1 < attempts:
                    time.sleep(0.35)
                    continue
                raise FoodAPIError('Open Food Facts is temporarily unavailable.', 5)
            r.raise_for_status()
            data = r.json()
            if not isinstance(data, dict):
                raise ValueError('Invalid response')
            return data
        except (requests.Timeout, requests.ConnectionError) as exc:
            _log.warning("OFF %s connection/timeout: %s", kind, type(exc).__name__)
            if attempt + 1 < attempts:
                time.sleep(0.35)
                continue
            raise FoodAPIError('Open Food Facts is temporarily unavailable.', 5) from exc
        except (requests.RequestException, ValueError) as exc:
            _log.warning("OFF %s failed: %s", kind, type(exc).__name__)
            raise FoodAPIError('Open Food Facts is temporarily unavailable.', 5) from exc


def safe_image(url):
    if not isinstance(url, str):
        return None
    try:
        p = urlsplit(url)
        if (p.scheme == 'https' and p.netloc in {'images.openfoodfacts.org','static.openfoodfacts.org'}
                and p.path.startswith('/images/products/') and p.path.endswith('.jpg')
                and re.fullmatch(r'/images/products/[a-zA-Z0-9_./-]+\.jpg', p.path)
                and '..' not in p.path and not p.query and not p.fragment):
            return url
    except ValueError:
        pass
    return None


def _selected(raw, role):
    section = (raw.get('selected_images') or {}).get(role) or {}
    for size in ('display', 'small', 'thumb'):
        urls = section.get(size) or {}
        if not isinstance(urls, dict):
            continue
        for lang in dict.fromkeys(['en', raw.get('lc'), *urls.keys()]):
            url = safe_image(urls.get(lang))
            if url:
                return url
    return safe_image(raw.get('image_' + role + '_url'))


def _full_label(url):
    # Selected images have a documented revision and size suffix.
    if url:
        return re.sub(r'(/nutrition(?:_[a-zA-Z0-9_-]+)?\.\d+)\.(?:100|200|400)\.jpg$', r'\1.full.jpg', url)
    return None


# OFF's normalized *_100g values are already in g (sodium included), kcal or kJ.
# Do not use raw *_value or *_unit: those describe the contributor's original entry.
_NUTRIENTS = (
    ('energy', 'Calories', 'kcal', 'energy-kcal'),
    ('fat', 'Total fat', 'g', 'fat'),
    ('satfat', 'Saturated fat', 'g', 'saturated-fat'),
    ('protein', 'Protein', 'g', 'proteins'),
    ('carbs', 'Carbohydrates', 'g', 'carbohydrates'),
    ('sugar', 'Total sugar', 'g', 'sugars'),
    ('added_sugar', 'Added sugar', 'g', 'added-sugars'),
    ('sodium', 'Sodium', 'mg', 'sodium'),
    ('fibre', 'Fibre', 'g', 'fiber'),
)


def _number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def digital_nutrition(raw):
    """Read only as-sold, normalized OFF values. Missing is not zero."""
    n = raw.get('nutriments')
    if not isinstance(n, dict) or str(raw.get('no_nutrition_data') or '').lower() in ('on', 'yes', 'true', '1'):
        return None
    def val(key):
        return _number(n.get(key + '_100g'))
    rows = []
    for key, label, unit, field in _NUTRIENTS:
        v = val(field)
        if key == 'energy' and v is None:
            kj = val('energy-kj')
            if kj is None:
                kj = val('energy')
            v = kj / 4.184 if kj is not None else None
        if key == 'sodium':
            if v is not None:
                v *= 1000  # OFF grams -> NutriScan mg
            else:
                salt = val('salt')
                v = salt * 400 if salt is not None else None
        if key == 'added_sugar' and v is None:
            v = val('added-sugar')
        if v is None or v > (950 if key == 'energy' else 40000 if key == 'sodium' else 100.5):
            continue
        rows.append({'key': key, 'label': label, 'unit': unit, 'per100': round(v, 8)})
    if not rows:
        return None
    serving_text = str(raw.get('serving_size') or '')[:160]
    serving_unit = str(raw.get('serving_quantity_unit') or '').lower()
    product_unit = str(raw.get('product_quantity_unit') or '').lower()
    volume = (serving_unit == 'ml' or product_unit in ('ml','cl','dl','l') or
              bool(re.search(r'\d\s*ml\b', serving_text, re.I)))
    serving = _number(raw.get('serving_quantity'))
    # Only use a serving quantity with a documented mass/volume unit, or an explicit label.
    if not (0 < (serving or 0) <= 1000 and serving_unit in ('g','ml')):
        m = re.search(r'(\d+(?:[.,]\d+)?)\s*(g|ml)\b', serving_text, re.I)
        serving = _number(m.group(1).replace(',', '.')) if m else None
        if not (0 < (serving or 0) <= 1000):
            serving = None
    return {'rows': rows, 'basis': '100 ml' if volume else '100 g/ml',
            'volume': volume, 'serving_quantity': serving,
            'serving_size': serving_text, 'sodium_from_salt': val('sodium') is None and val('salt') is not None}


def normalise(raw):
    code = str(raw.get('code') or '')
    if not ID_RE.fullmatch('off-' + code):
        return None
    name = str(raw.get('product_name_en') or raw.get('product_name') or raw.get('generic_name') or ('Product ' + code)).strip()
    tags = raw.get('categories_tags') or []
    category = next((c for c in _PRIORITY if CATEGORIES[c] in tags), 'Uncategorised')
    front = _selected(raw, 'front') or safe_image(raw.get('image_url'))
    back = _selected(raw, 'back')
    ingredients = _selected(raw, 'ingredients')
    label = _selected(raw, 'nutrition')
    digital = digital_nutrition(raw)
    # Ingredients photos often show the back, but are NOT a verified back photo.
    images = {'front': front, 'back': back or ingredients, 'nutrition': label}
    return {'id': 'off-' + code, 'name': name, 'brand': str(raw.get('brands') or '').strip(),
            'category': category, 'images': images, 'missing_images': [k for k,v in images.items() if not v],
            'analysable': bool(label or digital), 'digital_nutrition': digital, 'source': 'Open Food Facts', 'barcode': code,
            'back_kind': 'back' if back else ('ingredients' if ingredients else 'missing'),
            'product_url': BASE + '/product/' + code, 'nutrition_full': _full_label(label),
            '_nutrition_path': None, '_remote_label': _full_label(label), '_remote_preview': label,
            '_raw': {'code': code, 'name': name, 'brand': str(raw.get('brands') or ''),
                     'category': category, 'images': images, 'label': _full_label(label),
                     'digital_nutrition': digital}}


def public(product):
    return {k:v for k,v in product.items() if not k.startswith('_')}


def _local_page(query, category, country):
    """Partial, scope-safe fallback from real OFF pages, never invented records."""
    if not query and category == "All":
        return []
    words = re.findall(r'\w+', query.casefold())
    if query and not words:
        return []
    with _lock:
        pages = [(k, time.time()-(time.monotonic()-ts), v) for k,(ts,v) in _pages.items()]
    pages += _disk('page', listing=True)
    found = {}
    for key, ts, data in pages:
        if time.time()-ts > STALE_TTL or key[3] != country:
            continue
        if category != 'All' and key[2] not in ('All',category):
            continue
        for p in data['products']:
            if category != 'All' and key[2] != category and p['category'] != category:
                continue
            hay = ' '.join((p['name'],p['brand'],p['category'])).casefold()
            if all(w in hay for w in words):
                found.setdefault(p['id'],p)
    return list(found.values())[:PAGE_SIZE]


def _page_hit(key, ttl):
    hit = _catalogue_hit('page', _pages, key, ttl)
    if hit is None:
        return None
    with _lock:
        entry = _pages.get(key)
        age = max(0, time.monotonic() - entry[0]) if entry else ttl
    return {**hit, 'cache_age': age}


def cached_categories(country):
    """Return existing first pages, including stale pages, without using OFF quota."""
    out = {}
    for category in CATEGORIES:
        hit = _page_hit((1, '', category, country), STALE_TTL)
        if hit is not None:
            out[category] = hit
    return out


def search(page=1, query='', category='All', country='india', prefer_cached=False, prefetch=False):
    query = ' '.join(query.split())
    key = (page, query.casefold(), category, country)
    hit = _page_hit(key, PAGE_TTL)
    if hit is not None:
        return hit
    if prefer_cached:
        stale = _page_hit(key, STALE_TTL)
        if stale is not None:
            # The active browser issues one refresh; no server background worker is
            # required (important on serverless hosting).
            return {**stale, 'revalidate': True}
    def work():
        hit = _page_hit(key, PAGE_TTL)
        if hit is not None:
            return hit
        try:
            return _fetch_page(key,page,query,category,country,prefetch=prefetch)
        except FoodAPIError as exc:
            stale = _page_hit(key, STALE_TTL)
            if stale is not None:
                return {**stale,'cached_fallback': True,'retry_after': exc.retry_after}
            local = _local_page(query,category,country) if page == 1 else []
            if local:
                return {'products':local,'page':1,'count':None,'has_more':False,
                        'cached_fallback':True,'partial':True,'retry_after':exc.retry_after}
            raise
    return _singleflight(('page',key),work)


def _fetch_page(key,page,query,category,country,prefetch=False):
    params = {'page': page, 'page_size': PAGE_SIZE, 'fields': FIELDS, 'lc': 'en', 'sort_by': 'unique_scans_n'}
    tag = CATEGORIES.get(category)
    if query:
        # Product Opener v2 has structured filters only; legacy search supports keywords.
        params.update(search_terms=query, search_simple=1, action='process', json=1)
        filters = ([('countries','en:india')] if country == 'india' else []) + ([('categories',tag)] if tag else [])
        for i,(kind,value) in enumerate(filters):
            params.update({f'tagtype_{i}': kind, f'tag_contains_{i}': 'contains', f'tag_{i}': value})
        data = _get_json('/cgi/search.pl', params, 'search', prefetch=prefetch)
    else:
        if country == 'india':
            params['countries_tags'] = 'en:india'
        if tag:
            params['categories_tags'] = tag
        data = _get_json('/api/v2/search', params, 'search', prefetch=prefetch)
    raw = data.get('products')
    if not isinstance(raw, list):
        raise FoodAPIError('Open Food Facts returned an unexpected catalogue response.')
    products = []
    records = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        p = normalise(item)
        if p:
            _put(_products,p['id'],p,3000)
            records.append((p['id'],p))
            products.append(public(p))
    if raw and not products:
        raise FoodAPIError('Open Food Facts returned unusable catalogue records.', 5)
    if records:
        _disk('product',batch=records)
    try:
        count = int(data['count'])
    except (KeyError, ValueError, TypeError):
        count = None
    result = {'products': products, 'page': page, 'count': count,
              'has_more': bool(raw) and (page * PAGE_SIZE < count if count is not None else len(raw) >= PAGE_SIZE)}
    _catalogue_put('page', _pages, key, result)
    return result



def get_product(pid):
    m = ID_RE.fullmatch(pid) if isinstance(pid,str) else None
    if not m:
        return None
    def usable(p):
        return p is not None and (p.get('analysable') or p.get('_lookup_complete'))
    hit = _catalogue_hit('product',_products,pid,PRODUCT_TTL)
    if usable(hit):
        return hit
    def work():
        hit = _catalogue_hit('product',_products,pid,PRODUCT_TTL)
        if usable(hit):
            return hit
        try:
            raw = _get_json('/api/v2/product/' + m.group(1) + '.json', {'fields':FIELDS,'lc':'en'},'product').get('product')
        except FoodAPIError:
            stale = _catalogue_hit('product',_products,pid,STALE_TTL)
            if stale is not None:
                return stale
            raise
        if not isinstance(raw,dict):
            return None
        p = normalise(raw)
        if p and p['id'] == pid:
            p['_lookup_complete'] = True
            _catalogue_put('product',_products,pid,p)
            return p
        return None
    return _singleflight(('product',pid),work)


def label_bytes(product):
    """Download only the official selected nutrition image; prefer its full-resolution crop."""
    for url in dict.fromkeys([product.get('_remote_label'), product.get('_remote_preview')]):
        url = safe_image(url)
        if not url:
            continue
        cached = _cached(_images, url, 600)
        if cached is not None:
            return cached
        try:
            with requests.get(url, headers=_headers(), stream=True, timeout=(5, 15), allow_redirects=False) as r:
                if r.status_code != 200:
                    continue
                if not r.headers.get('Content-Type','').lower().startswith('image/'):
                    continue
                buf = bytearray()
                start = time.monotonic()
                for chunk in r.iter_content(65536):
                    buf.extend(chunk)
                    if len(buf) > 8 * 1024 * 1024 or time.monotonic() - start > 25:
                        raise FoodAPIError('Nutrition photo exceeds the download safety limit.')
                if not buf.startswith(b'\xff\xd8'):
                    continue
                result = bytes(buf)
                _put(_images, url, result, 8)
                return result
        except requests.RequestException:
            continue
    raise FoodAPIError('The Open Food Facts nutrition-label image could not be downloaded.')


def cached_products():
    with _lock:
        now = time.monotonic()
        return [p for t, p in _products.values() if now - t < 900]
