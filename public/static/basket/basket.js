/* NutriScan Smart Basket - front-end.
   Talks to the Flask API only with product IDs and quantities (never file paths). */
(function () {
    'use strict';

    var API = {
        status: '/api/basket/status',
        one: '/api/basket/analyse-product', all: '/api/basket/analyse'
    };
    var scope = document.querySelector('meta[name="ns-account-scope"]');
    var suffix = scope && scope.content ? '.' + scope.content : '';
    var KEY = 'nutriscan.basket.v1' + suffix;
    var OFF_KEY = 'nutriscan.basket.off-products.v1' + suffix;
    var OFF_CATS = ['Bakery','Sweeteners','Ghee & Oils','Dairy','Spreads','Snacks','Biscuits','Noodles','Namkeen','Cereals','Beverages','Chocolate','Frozen Foods','Pasta','Sauces'];
    var remote = { products: [], page: 0, more: false, loading: false, token: 0, country: 'india', retry: false, controller: null, timer: null, key: null, retryTimer: null };
    var MAXQ = 20;
    var ROLES = ['front', 'back', 'nutrition'];                      // fixed order: Front -> Back -> Nutrition label
    var LABELS = ['Front of pack', 'Back of pack', 'Nutrition label'];
    var TAB_LABELS = ['Front', 'Back', 'Nutrition label'];
    var PALETTE = ['#2e4eae', '#a3410f', '#7d97e6', '#e0a820', '#2e8b3d', '#8795b6', '#d4433a', '#243f94'];

    var state = {
        byId: {}, categories: [], basket: {}, category: 'All', query: '',
        status: null, analysis: null, run: null, loadingCount: 0, view: 'shop',
        viewerId: null, lastFocus: null
    };

    /* ---------- helpers ---------- */
    var $ = function (s, r) { return (r || document).querySelector(s); };
    var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }
    function fmt(n, d) {
        if (n == null || isNaN(n)) return '\u2013';
        return String(Number(Number(n).toFixed(d == null ? 1 : d)));
    }
    function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }
    function setLoading(on) {
        state.loadingCount = Math.max(0, state.loadingCount + (on ? 1 : -1));
        $('#loadingBar').classList.toggle('active', state.loadingCount > 0);
    }
    var toastTimer;
    function toast(msg) {
        var t = $('#toast'); t.textContent = msg; t.classList.add('show');
        clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.classList.remove('show'); }, 2200);
    }
    function api(url, opts, timeoutMs) {
        var ctl = new AbortController();
        var external = opts && opts.signal;
        var cancel = function () { ctl.abort(); };
        if (external) { if (external.aborted) cancel(); else external.addEventListener('abort', cancel, {once:true}); }
        var timer = setTimeout(cancel, timeoutMs || 30000);
        var init = Object.assign({ headers: { 'Content-Type': 'application/json' } }, opts || {}, {signal:ctl.signal});
        function cleanup() { clearTimeout(timer); if (external) external.removeEventListener('abort', cancel); }
        return fetch(url, init).then(function (res) {
            return res.json().catch(function () { return null; }).then(function (data) {
                if (!res.ok) { var error = new Error((data && data.error) || ('Server error (' + res.status + ')')); var retryHeader = res.headers.get('Retry-After'); error.retryAfter = Number(data && data.retry_after) || (retryHeader ? (Number(retryHeader) || Math.max(0, (Date.parse(retryHeader)-Date.now())/1000)) : 0) || 0; error.status = res.status; throw error; }
                return data;
            });
        }).catch(function (e) {
            if (e.name === 'AbortError') throw new Error('The request took too long and was cancelled.');
            if (e instanceof TypeError) throw new Error('Could not reach the NutriScan server. Check that it is still running.');
            throw e;
        }).then(function (d) { cleanup(); return d; }, function (e) { cleanup(); throw e; });
    }
    document.addEventListener('error', function (e) {          // missing image -> tidy placeholder instead of a broken icon
        var img = e.target;
        if (!img || img.tagName !== 'IMG' || img.dataset.failed) return;
        if (img.classList.contains('category-photo') || img.classList.contains('basket-empty-photo') || img.closest('.basket-food, .brand-footer')) { img.hidden = true; return; }
        if (img.dataset.preview && img.getAttribute('src') !== img.dataset.preview) {
            img.src = img.dataset.preview; delete img.dataset.preview; return;
        }
        img.dataset.failed = '1';
        var ph = document.createElement('div');
        ph.className = 'ph'; ph.innerHTML = '<span>\uD83D\uDED2<small>Image missing</small></span>';
        img.replaceWith(ph);
    }, true);

    /* ---------- basket (localStorage) ---------- */
    function restoreRemoteCart() {
        try {
            var saved = JSON.parse(localStorage.getItem(OFF_KEY) || '{}');
            var basket = JSON.parse(localStorage.getItem(KEY) || '{}');
            Object.keys(basket || {}).forEach(function (id) {
                var p = saved[id];
                if (!state.byId[id] && /^off-[0-9]{4,24}$/.test(id) && p && p.id === id && p.images && Array.isArray(p.missing_images)) {
                    state.byId[id] = p;
                }
            });
        } catch (e) { /* a corrupted snapshot does not affect the catalogue */ }
    }
    function loadBasket() {
        restoreRemoteCart();
        var out = {};
        try {
            var raw = JSON.parse(localStorage.getItem(KEY) || '{}');
            Object.keys(raw || {}).forEach(function (id) {
                var q = parseInt(raw[id], 10);
                if (/^off-[0-9]{4,24}$/.test(id) && state.byId[id] && q > 0) out[id] = Math.min(MAXQ, q);     // drops unknown ids, clamps quantities
            });
        } catch (e) { /* private mode or corrupt value: start empty */ }
        return out;
    }
    function saveBasket() {
        try {
            var snapshot = {};
            Object.keys(state.basket).forEach(function (id) {
                if (/^off-[0-9]{4,24}$/.test(id) && state.byId[id]) snapshot[id] = state.byId[id];
            });
            localStorage.setItem(OFF_KEY, JSON.stringify(snapshot));
            localStorage.setItem(KEY, JSON.stringify(state.basket));
        }
        catch (e) { showNotice('storage', 'Your browser is blocking storage, so the basket will be lost when you leave this page.'); }
    }
    function qty(id) { return state.basket[id] || 0; }
    function lineCount() { return Object.keys(state.basket).length; }
    function unitCount() { return Object.keys(state.basket).reduce(function (s, id) { return s + state.basket[id]; }, 0); }
    function setQty(id, q, silent) {
        if (!state.byId[id]) return;
        q = Math.max(0, Math.min(MAXQ, q));
        var before = qty(id);
        if (!before && q > 0 && lineCount() >= 40) { toast('Maximum 40 different products per basket'); return; }
        if (q === 0) delete state.basket[id]; else state.basket[id] = q;      // one entry per product, never duplicates
        saveBasket(); onBasketChanged();
        if (!silent && q > before && before === 0) { toast('Added ' + state.byId[id].name + ' to your basket'); bump(); }
    }
    function bump() {
        var b = $('#openBasket'); b.classList.remove('bump'); void b.offsetWidth; b.classList.add('bump');
    }

    /* ---------- notices ---------- */
    var notices = {};
    function showNotice(key, html, kind, actionLabel, action) {
        notices[key] = { html: html, kind: kind, actionLabel: actionLabel, action: action }; renderNotices();
    }
    function hideNotice(key) { delete notices[key]; renderNotices(); }
    function renderNotices() {
        var box = $('#notice'); box.innerHTML = '';
        Object.keys(notices).forEach(function (k) {
            var n = notices[k], d = document.createElement('div');
            d.className = 'notice' + (n.kind === 'error' ? ' error' : '');
            d.innerHTML = '<span>' + n.html + '</span>';
            if (n.actionLabel) {
                var b = document.createElement('button'); b.type = 'button'; b.textContent = n.actionLabel;
                b.addEventListener('click', n.action); d.appendChild(b);
            }
            box.appendChild(d);
        });
    }

    /* ---------- catalogue ---------- */
    function thumb(p) {
        return p.images.front
            ? '<img src="' + esc(p.images.front) + '" alt="' + esc(p.brand + ' ' + p.name) + ', front of pack" loading="lazy" decoding="async">'
            : '<div class="ph"><span>\uD83D\uDED2<small>No photo</small></span></div>';
    }
    function ctlHtml(p) {
        var q = qty(p.id);
        if (!p.analysable && !q) return '<button class="add" type="button" disabled>Nutrition unavailable</button>';
        if (!q) return '<button class="add" type="button" data-act="add">Add to Basket</button>';
        return '<div class="stepper" role="group" aria-label="Quantity of ' + esc(p.name) + '">' +
            '<button type="button" data-act="dec" aria-label="Remove one ' + esc(p.name) + '">\u2212</button>' +
            '<output aria-live="polite">' + q + '</output>' +
            '<button type="button" data-act="inc" aria-label="Add one more ' + esc(p.name) + '"' + (q >= MAXQ ? ' disabled' : '') + '>+</button></div>';
    }
    function renderChips() {
        var cats = ['All'].concat(state.categories);
        // Reuse the original NutriScanner photographic assets; no API requests for category art.
        var categoryArt = {'All':'basket','Bakery':'bakery','Sweeteners':'fruit','Ghee & Oils':'dairy',
            'Dairy':'dairy','Spreads':'nuts','Snacks':'chips','Biscuits':'snack','Noodles':'basket',
            'Namkeen':'snack','Cereals':'cereal','Beverages':'beverage','Chocolate':'chocolate',
            'Frozen Foods':'vegetables','Pasta':'basket','Sauces':'vegetables'};
        var chips = $('#chips'), scroll = chips.scrollLeft;
        chips.innerHTML = cats.map(function (c) {
            return '<button class="chip" type="button" data-cat="' + esc(c) + '" aria-pressed="' + (c === state.category) + '">' +
                '<img class="category-photo" src="/static/assets/images/' + (categoryArt[c] || 'basket') + '.webp" alt="" width="55" height="43" decoding="async">' +
                '<span>' + esc(c) + '</span></button>';
        }).join('');
        chips.scrollLeft = scroll;
    }
    function renderGrid() {
        var list = remote.products, grid = $('#grid'), empty = $('#emptyState');
        grid.innerHTML = (!list.length && remote.loading) ? Array.from({length: 8}, function () { return '<article class="card catalogue-skeleton" aria-hidden="true"><div class="skeleton-photo"></div><div class="skeleton-line"></div><div class="skeleton-line short"></div><div class="skeleton-button"></div></article>'; }).join('') : list.map(function (p) {
            var n = p.missing_images.length;
            return '<article class="card" data-id="' + esc(p.id) + '">' +
                '<button class="card-img" type="button" data-act="view" aria-label="View photos of ' + esc(p.brand + ' ' + p.name) + '">' + thumb(p) +
                '<span class="photos">' + (3 - n) + ' photos</span></button>' +
                '<div class="card-body"><h2 class="card-name">' + esc(p.name) + '</h2><p class="card-brand">' + esc(p.brand) + '</p>' +
                '<span class="tag">' + esc(p.category) + '</span>' + (p.digital_nutrition ? '<span class="tag">Digital nutrition</span>' : '') + '<span class="tag">Open Food Facts</span>' + '</div>' +
                '<div class="card-foot"><div class="ctl" data-ctl="' + esc(p.id) + '">' + ctlHtml(p) + '</div></div></article>';
        }).join('');
        empty.hidden = list.length > 0 || remote.loading;
        if (!list.length && !remote.loading) {
            empty.textContent = remote.unavailable ? 'Products aren’t available right now. Try again or explore another category.' : 'No products found. Try searching for a brand or choosing Worldwide.';
        }
    }
    function remoteControls(message) {
        $('#offStatus').textContent = message;
        var more = $('#offMore');
        more.hidden = !(remote.more || remote.retry);
        more.disabled = remote.loading;
        more.textContent = remote.retry ? 'Try again' : 'Load more products';
    }
    // Country/category/query/page are part of every key, including persisted pages.
    var PAGE_KEY = 'nutriscan.off.pages.v2', pageCache = new Map(), PAGE_FRESH = 60 * 60 * 1000, PAGE_STALE = 30 * 86400000;
    function queryText(q) { return String(q || '').trim().replace(/\s+/g, ' '); }
    function cacheKey(country, category, query, page) { return JSON.stringify([country,category,queryText(query).toLowerCase(),page]); }
    function currentKey(page) { return cacheKey(remote.country,state.category,state.query,page); }
    function restorePages() {
        try {
            var records = JSON.parse(localStorage.getItem(PAGE_KEY) || '[]');
            records.slice(-36).forEach(function (pair) {
                if (Array.isArray(pair) && pair[1] && Date.now()-pair[1].at < PAGE_STALE && Array.isArray(pair[1].data.products)) pageCache.set(pair[0],pair[1]);
            });
        } catch (_) { /* browser storage is optional */ }
    }
    function persistPages() {
        try {
            var entries = Array.from(pageCache.entries()).slice(-36), json = JSON.stringify(entries);
            while (json.length > 1500000 && entries.length > 1) { entries.shift(); json = JSON.stringify(entries); }
            if (json.length <= 1500000) localStorage.setItem(PAGE_KEY,json);
        } catch (_) { /* keep in-memory results if quota/private mode blocks persistence */ }
    }
    function putPage(key,data) {
        if (data.cached_fallback || !Array.isArray(data.products)) return;
        var at = Date.now() - Math.max(0, Number(data.cache_age) || 0) * 1000;
        var old = pageCache.get(key);
        if (old && old.at > at) return;
        // Warm-category metadata is not stored recursively.
        pageCache.delete(key);
        pageCache.set(key,{at:at,data:{products:data.products,page:data.page,count:data.count,has_more:data.has_more}});
        while (pageCache.size > 36) pageCache.delete(pageCache.keys().next().value);
    }
    function readPage(key) {
        var entry = pageCache.get(key);
        if (!entry || Date.now()-entry.at >= PAGE_STALE) return null;
        pageCache.delete(key); pageCache.set(key,entry);
        return entry;
    }
    function localMatches() {
        var q=normTerm(state.query), words=q.split(' '), matches=new Map();
        if(!q && state.category==='All') return [];
        pageCache.forEach(function(entry,key){
            var scope=JSON.parse(key);
            if(Date.now()-entry.at>=PAGE_STALE || scope[0]!==remote.country || (state.category!=='All' && scope[1]!=='All' && scope[1]!==state.category)) return;
            entry.data.products.forEach(function(p){
                if(state.category!=='All' && scope[1]!==state.category && p.category!==state.category)return;
                var hay=normTerm(p.name+' '+p.brand+' '+p.category);
                if(words.every(function(w){return hay.indexOf(w)>=0;}))matches.set(p.id,p);
            });
        });
        return Array.from(matches.values()).slice(0,24);
    }
    // Catalogue state is scoped to the active country/category/query token.
    // Only this browser orchestrates catalogue retries; OFF enforces its quota.
    var RETRY_BUDGET = 75000, MAX_RETRIES = 2;
    var prefetchTimer = null, prefetchController = null, prefetchCount = 0;
    var prefetchBlockedUntil = 0;
    var popularCategories = ['Snacks','Chocolate','Cereals','Frozen Foods','Noodles','Dairy'];
    function cancelPrefetch() {
        clearTimeout(prefetchTimer); prefetchTimer = null;
        if (prefetchController) prefetchController.abort();
        prefetchController = null;
    }
    function schedulePrefetch() {
        if (prefetchTimer || prefetchController || prefetchCount >= 3 || remote.loading || state.view !== 'shop' || state.query || document.hidden || (navigator.connection && navigator.connection.saveData)) return;
        prefetchTimer = setTimeout(function () {
            prefetchTimer = null;
            if (remote.loading || state.view !== 'shop' || state.query || document.hidden || prefetchCount >= 3) return;
            var country = remote.country;
            var category = popularCategories.find(function (c) { return c !== state.category && !readPage(cacheKey(country,c,'',1)); });
            if (!category) return;
            var controller = new AbortController(); prefetchController = controller; prefetchCount++;
            var params = new URLSearchParams({page:1,q:'',category:category,country:country,prefetch:1,prefer_cached:1});
            api('/api/basket/off/products?' + params.toString(), {signal:controller.signal}, 15000).then(function (data) {
                if (controller.signal.aborted || !data || !Array.isArray(data.products)) return;
                if (data.cached_fallback) { prefetchBlockedUntil = Date.now()+Math.max(60, data.retry_after || 0)*1000; return; }
                putPage(cacheKey(country,category,'',1),data); persistPages();
            }).catch(function (err) {
                if (!controller.signal.aborted) prefetchBlockedUntil = Date.now()+Math.max(60,err.retryAfter || 0)*1000;
            }).then(function () {
                if (prefetchController === controller) { prefetchController = null; schedulePrefetch(); }
            });
        }, Math.max(15000, prefetchBlockedUntil-Date.now()));
    }
    function cancelRemote() {
        remote.token++;
        clearTimeout(remote.timer); clearTimeout(remote.retryTimer);
        cancelPrefetch();
        if (remote.controller) remote.controller.abort();
        remote.controller = null; remote.loading = false;
    }
    function catalogueMessage() {
        return remote.products.length ? remote.products.length + ' Open Food Facts products loaded.' : (remote.loading ? 'Loading products…' : '');
    }
    function applyPage(data,page,replace,pending) {
        var before = JSON.stringify(remote.products);
        if (replace || page === 1) remote.products = [];
        var seen = new Set(remote.products.map(function (p) {return p.id;}));
        data.products.forEach(function (p) {
            state.byId[p.id] = p;
            if (!seen.has(p.id)) {remote.products.push(p); seen.add(p.id);}
        });
        remote.page = page; remote.more = !!data.has_more; remote.loading = !!pending; remote.retry = false; remote.unavailable = false;
        remoteControls(!pending && !data.cached_fallback && !data.revalidate && data.count != null && remote.products.length ? remote.products.length + ' Open Food Facts products loaded (approximately ' + Number(data.count).toLocaleString() + ' results).' : catalogueMessage());
        if (before !== JSON.stringify(remote.products) || !remote.products.length) { renderGrid(); onBasketChanged(); saveBasket(); }
    }
    function resetRemote(delay) {
        var key = currentKey(1);
        if (remote.key === key && remote.loading) return;
        cancelRemote(); remote.key = key; remote.retryPage = null;
        remote.products = []; remote.page = 0; remote.more = false; remote.retry = false; remote.unavailable = false;
        var entry = readPage(key);
        if (entry && Date.now()-entry.at < PAGE_FRESH) { applyPage(entry.data,1,true,false); schedulePrefetch(); return; }
        if (entry) applyPage(entry.data,1,true,true);
        else {
            var local = localMatches();
            if (local.length) applyPage({products:local,has_more:false,count:null,cached_fallback:true,partial:true},1,true,true);
            else { remote.loading = true; remoteControls(catalogueMessage()); renderGrid(); }
        }
        var token = remote.token;
        remote.timer = setTimeout(function () { if (token === remote.token) {remote.loading=false; loadRemote(1);}}, delay || 0);
    }
    function loadRemote(pageOverride) {
        if (remote.loading) return Promise.resolve();
        var page = typeof pageOverride === 'number' ? pageOverride : (remote.retryPage || remote.page+1);
        var token = remote.token, key = currentKey(page), entry = readPage(key);
        if (entry && Date.now()-entry.at < PAGE_FRESH) { applyPage(entry.data,page,page===1,false); remote.retryPage=null; schedulePrefetch(); return Promise.resolve(); }
        if (state.category !== 'All' && OFF_CATS.indexOf(state.category) < 0) return Promise.resolve();
        clearTimeout(remote.retryTimer); cancelPrefetch();
        remote.loading = true; remote.retry = false; remote.unavailable = false;
        // Keep actual cards in place during a refresh; only empty grids need skeletons.
        remoteControls(catalogueMessage()); if (!remote.products.length) renderGrid();
        var country = remote.country, category = state.category, query = queryText(state.query);
        var started = Date.now(), retries = 0, refreshStarted = false;
        var previousPages = page > 1 ? remote.products.slice() : [];
        function display(data,pending) {
            if (page > 1) remote.products = previousPages.slice();
            applyPage(data,page,page===1,pending);
        }
        if (entry && page > 1) display(entry.data,true);
        function active() { return token === remote.token && state.view === 'shop'; }
        function settle() {
            if (!active()) return;
            remote.loading = false;
            remote.retry = !remote.products.length || (page > 1 && remote.page < page);
            remote.retryPage = remote.retry ? page : null;
            remote.unavailable = !remote.products.length;
            // A cached page is still useful, even if its refresh never succeeds.
            remoteControls(remote.products.length ? catalogueMessage() : ''); if (!remote.products.length) renderGrid();
        }
        function queueRetry(seconds) {
            if (!active()) return;
            var backoff = Math.min(8, 2 * Math.pow(2,retries));
            var wait = Math.max(backoff, Number(seconds) || 0) * 1000 + 250;
            if (retries >= MAX_RETRIES || Date.now()-started+wait+1000 >= RETRY_BUDGET) { settle(); return; }
            retries++;
            remote.loading = true; remote.retry = false;
            remoteControls(catalogueMessage());
            remote.retryTimer = setTimeout(function () { if (active()) run(false); },wait);
        }
        function run(preferCached) {
            if (!active()) return Promise.resolve();
            var remaining = RETRY_BUDGET - (Date.now()-started);
            if (remaining <= 1000) { settle(); return Promise.resolve(); }
            var controller = new AbortController(); remote.controller = controller;
            var params = new URLSearchParams({page:page,q:query,category:category,country:country});
            if (preferCached) params.set('prefer_cached','1');
            if (page===1 && category==='All' && !query && preferCached) params.set('warm','1');
            setLoading(true);
            return api('/api/basket/off/products?' + params.toString(), {signal:controller.signal}, Math.min(18000,remaining)).then(function (data) {
                if (!active() || controller.signal.aborted) return;
                if (!data || !Array.isArray(data.products)) throw new Error('Invalid catalogue response.');
                putPage(key,data);
                Object.keys(data.cached_categories || {}).forEach(function (cat) { if (OFF_CATS.indexOf(cat)>=0) putPage(cacheKey(country,cat,'',1),data.cached_categories[cat]); });
                persistPages();
                if (data.revalidate && !refreshStarted) {
                    // A server-side stale hit is usable now; refresh via a separate call.
                    if (data.products.length || !remote.products.length) display(data,true);
                    refreshStarted = true;
                    remote.retryTimer = setTimeout(function () { if (active()) run(false); },0);
                } else if (data.cached_fallback || data.revalidate) {
                    // Do not replace a complete cached page with a partial fallback.
                    if ((!data.partial || !remote.products.length) && (data.products.length || !remote.products.length)) display(data,true);
                    queueRetry(data.retry_after || 0);
                } else {
                    display(data,false); remote.retryPage=null; schedulePrefetch();
                }
            }).catch(function (err) {
                if (!active() || controller.signal.aborted) return;
                if (!err.status || [408,429,500,502,503,504].indexOf(err.status)>=0) queueRetry(err.retryAfter || 0);
                else settle();
            }).then(function () { if (remote.controller===controller) remote.controller=null; setLoading(false); });
        }
        // If the browser already has stale data, go directly to refreshing it.
        return run(!entry);
    }

    // Search terms (not fabricated catalogue records). OFF supplies every real product.
    var SEED_TERMS = ('Ice Cream|Ice Cream Sandwich|Iced Tea|Instant Noodles|Maggi|Maggi Masala Noodles|Chocolate|Chocolate Biscuits|Chocolate Milk|Amul|Amul Milk|Amul Butter|Amul Cheese|Britannia|Britannia Biscuits|Britannia Good Day|Britannia Marie Gold|Lay’s|Lay’s Classic|Lay’s Magic Masala|Oreo|Oreo Chocolate Biscuits|Parle-G|Parle|Hide & Seek|Bourbon|Munch|KitKat|Dairy Milk|Cadbury|Nestlé|Kurkure|Haldiram’s|Bikaji|Bingo|Too Yumm|Aashirvaad|Tata Salt|Tata Tea|Red Label|Nescafé|Bru Coffee|Horlicks|Bournvita|Complan|MTR|Sunfeast|ITC|Yippee Noodles|Top Ramen|Knorr|Kissan|Kissan Ketchup|Nutella|Saffola|Fortune Oil|Mother Dairy|Milky Mist|Epigamia|Yakult|Paper Boat|Real Juice|Tropicana|Frooti|Maaza|Limca|Thums Up|Coca Cola|Pepsi|Sprite|Bisleri|Kellogg’s|Corn Flakes|Oats|Quaker Oats|Bagrry’s|Muesli|Poha|Rice|Atta|Bread|Brown Bread|Whole Wheat Bread|Butter|Cheese|Paneer|Curd|Yogurt|Milk|Ghee|Honey|Jaggery|Peanut Butter|Jam|Chips|Potato Chips|Namkeen|Bhujia|Makhana|Roasted Chana|Frozen Peas|Frozen Fries|French Fries|Frozen Momos|Momos|McCain|Pasta|Macaroni|Spaghetti|Tomato Sauce|Mayonnaise|Pickle|Chutney|Cookies|Crackers|Wafer|Wafers|Dark Chocolate|White Chocolate|Protein Bar|Energy Bar|Orange Juice|Mango Juice|Coconut Water|Lassi|Buttermilk|Soya Milk|Almond Milk|Green Tea|Coffee|Popcorn|Cup Noodles|Hakka Noodles|Dates|Dry Fruits|Cashews|Almonds|Raisins|Milo|Sundrop|Patanjali|Dabur|B Natural|Vadilal|Kwality Wall’s|Naturals Ice Cream|Havmor|Baskin Robbins|Unibic|Open Secret|Yoga Bar|The Whole Truth|Tata Sampann|24 Mantra|Organic Tattva|Suhana|Everest|MDH|Catch|Weikfield|Veeba|Wingreens|Dr Oetker|FunFoods|Bambino|Del Monte|Hershey’s|Snickers|Mars|Milkybar|Perk|5 Star|Gems|Ferrero Rocher|Rasna|Tang|Rooh Afza|Appy Fizz|Sting|Red Bull').split('|');
    function normTerm(v) { return String(v || '').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[’']/g,'').replace(/[^a-z0-9]+/g,' ').trim(); }
    function nearWord(a,b) {
        if (Math.abs(a.length-b.length)>1) return false;
        if (a.length===b.length) {
            var dif=[]; for(var i=0;i<a.length;i++) if(a[i]!==b[i]) dif.push(i);
            return dif.length<=1 || (dif.length===2 && dif[1]===dif[0]+1 && a[dif[0]]===b[dif[1]] && a[dif[1]]===b[dif[0]]);
        }
        if(a.length>b.length) {var t=a;a=b;b=t;}
        var j=0,k=0,miss=0; while(j<a.length && k<b.length){if(a[j]===b[k]){j++;k++;}else{miss++;k++;if(miss>1)return false;}} return true;
    }
    function suggestions(value) {
        var q=normTerm(value); if(!q) return [];
        var index=new Map();
        function add(label,weight) { var n=normTerm(label); if(n && n.length<=100 && (!index.has(n)||index.get(n).weight<weight)) index.set(n,{label:String(label).trim(),n:n,weight:weight}); }
        SEED_TERMS.forEach(function(t){add(t,12);}); OFF_CATS.forEach(function(t){add(t,3);});
        function addProduct(p,weight) { add(p.name,weight); String(p.brand||'').split(',').forEach(function(b){add(b,weight);}); if(p.brand && p.name && normTerm(p.name).indexOf(normTerm(p.brand))!==0) add(p.brand+' '+p.name,weight); }
        pageCache.forEach(function(entry,key){ if(Date.now()-entry.at<PAGE_STALE && JSON.parse(key)[0]===remote.country) entry.data.products.forEach(function(p){addProduct(p,remote.country==='india'?16:10);}); });
        remote.products.forEach(function(p){addProduct(p,16);});
        return Array.from(index.values()).map(function(t){
            var words=t.n.split(' '), score=t.n===q?100:t.n.indexOf(q)===0?85:words.some(function(w){return w.indexOf(q)===0;})?65:t.n.indexOf(q)>=0&&q.length>=2?45:0;
            if(!score&&q.length>=3&&q.indexOf(' ')<0&&words.some(function(w){return nearWord(q,w)||nearWord(q,w.slice(0,q.length));}))score=25;
            return {label:t.label,score:score?score+t.weight:0};
        }).filter(function(t){return t.score>0;}).sort(function(a,b){return b.score-a.score||a.label.length-b.label.length||a.label.localeCompare(b.label);}).slice(0,8).map(function(t){return t.label;});
    }
    var suggested=[], activeSuggestion=-1;
    function closeSuggestions(){ $('#suggestions').hidden=true; $('#searchInput').setAttribute('aria-expanded','false'); $('#searchInput').removeAttribute('aria-activedescendant'); activeSuggestion=-1; }
    function updateSuggestions(){
        suggested=suggestions($('#searchInput').value); activeSuggestion=-1;
        $('#suggestions').innerHTML=suggested.map(function(t,i){return '<li id="suggestion-'+i+'" role="option" aria-selected="false" data-suggestion="'+i+'">'+esc(t)+'</li>';}).join('');
        $('#suggestions').hidden=!suggested.length; $('#searchInput').setAttribute('aria-expanded',String(!!suggested.length)); $('#searchInput').removeAttribute('aria-activedescendant');
    }
    function focusSuggestion(i){
        activeSuggestion=(i+suggested.length)%suggested.length;
        $$('#suggestions [role="option"]').forEach(function(el,k){el.setAttribute('aria-selected',String(k===activeSuggestion));});
        $('#searchInput').setAttribute('aria-activedescendant','suggestion-'+activeSuggestion);
        $('#suggestion-'+activeSuggestion).scrollIntoView({block:'nearest'});
    }
    function submitSearch(value){ $('#searchInput').value=value; state.query=queryText(value); closeSuggestions(); resetRemote(0); }
    function refreshControls() {
        $$('[data-ctl]').forEach(function (el) {
            var p = state.byId[el.getAttribute('data-ctl')]; if (p) el.innerHTML = ctlHtml(p);
        });
        if (state.viewerId) $('#viewerCtl').innerHTML = ctlHtml(state.byId[state.viewerId]);
    }

    /* ---------- basket drawer ---------- */
    function renderDrawer() {
        var ids = Object.keys(state.basket), body = $('#drawerBody');
        if (!ids.length) {
            body.innerHTML = '<div class="drawer-empty"><img class="basket-empty-photo" src="/static/assets/images/basket.webp" alt="" loading="lazy" decoding="async"><strong>Your basket is empty</strong>Add a few products and NutriScan will read their nutrition labels.</div>';
        } else {
            body.innerHTML = ids.map(function (id) {
                var p = state.byId[id];
                return '<div class="line" data-id="' + esc(id) + '">' +
                    '<button class="line-img" type="button" data-act="view" aria-label="View photos of ' + esc(p.name) + '">' + thumb(p) + '</button>' +
                    '<div><p class="line-name">' + esc(p.name) + '</p><p class="line-brand">' + esc(p.brand) + '</p></div>' +
                    '<div class="line-side"><div class="ctl" style="width:112px">' + ctlHtml(p) + '</div>' +
                    '<button class="line-remove" type="button" data-act="remove">Remove</button></div></div>';
            }).join('');
        }
        var n = lineCount(), u = unitCount();
        $('#drawerSummary').textContent = n ? plural(n, 'product', 'products') + ' selected (' + plural(u, 'item', 'items') + ' in total)' : 'Nothing selected yet.';
        $('#analyseBtn').disabled = !n;
        $('#clearBtn').disabled = !n;
    }
    function onBasketChanged() {
        var u = unitCount(), n = lineCount();
        $('#basketCount').textContent = u;
        $('#openBasket').setAttribute('aria-label', 'Open basket, ' + plural(u, 'item', 'items'));
        refreshControls(); renderDrawer(); updateMobileBar();
    }
    function updateMobileBar() {
        var show = lineCount() > 0 && state.view === 'shop' && !isOpen('#drawer') && !state.viewerId;
        $('#mobileBar').hidden = !show;
        if (show) $('#mobileBarText').textContent = plural(lineCount(), 'product', 'products') + ', ' + plural(unitCount(), 'item', 'items');
    }
    function isOpen(sel) { return $(sel).classList.contains('open'); }
    function openDrawer() {
        state.lastFocus = document.activeElement;
        var d = $('#drawer'), s = $('#scrim');
        s.hidden = false; requestAnimationFrame(function () { s.classList.add('show'); d.classList.add('open'); });
        d.setAttribute('aria-hidden', 'false'); document.body.classList.add('locked'); updateMobileBar();
        setTimeout(function () { d.focus(); }, 60);
    }
    function closeDrawer() {
        var d = $('#drawer'), s = $('#scrim');
        d.classList.remove('open'); s.classList.remove('show'); d.setAttribute('aria-hidden', 'true');
        setTimeout(function () { s.hidden = true; }, 260);
        if (!state.viewerId) document.body.classList.remove('locked');
        updateMobileBar();
        if (state.lastFocus && state.lastFocus.focus) state.lastFocus.focus();
    }

    /* ---------- product viewer: swipeable Front -> Back -> Nutrition label ---------- */
    function viewerIndex() { var s = $('#slides'); return Math.max(0, Math.min(2, Math.round(s.scrollLeft / (s.clientWidth || 1)))); }
    function syncViewer() {
        var i = viewerIndex();
        $$('#vTabs .vtab').forEach(function (t, k) { t.setAttribute('aria-selected', k === i ? 'true' : 'false'); });
        $('#vPrev').disabled = i === 0; $('#vNext').disabled = i === 2;
        if (i === 2 && !$('#viewerDigital').hidden) $('#viewerDigital').open = true;
    }
    function goTo(i, instant) {
        var s = $('#slides'); i = Math.max(0, Math.min(2, i));
        s.scrollTo({ left: i * s.clientWidth, behavior: instant ? 'auto' : 'smooth' });
    }
    function openViewer(id, start, checked) {
        var p = state.byId[id]; if (!p) return;
        state.lastFocus = document.activeElement; state.viewerId = id;
        var d = p.digital_nutrition, panel = $('#viewerDigital');
        panel.hidden = !d; panel.open = !!(d && !p.images.nutrition);
        $('#viewerDigitalTable').innerHTML = d ? '<p>Values per ' + esc(d.basis) + ' (as sold). Missing values are not zero.</p>' +
            '<div class="ntable-wrap"><table class="ntable"><thead><tr><th>Nutrient</th><th>Per ' + esc(d.basis) + '</th></tr></thead><tbody>' +
            d.rows.map(function (r) { return '<tr><td>' + esc(r.label) + '</td><td>' + esc(r.per100) + ' ' + esc(r.unit) + '</td></tr>'; }).join('') +
            '</tbody></table></div>' + (d.serving_size ? '<p>Serving size: ' + esc(d.serving_size) + '</p>' : '') +
            (d.sodium_from_salt ? '<p>Sodium estimated from salt.</p>' : '') : '';
        if (d && window.NutriServing) {
            var original = $('#viewerDigitalTable'); var details = document.createElement('details'); details.className='ns-disclosure';
            var summary = document.createElement('summary'); summary.textContent='Original nutrition table'; details.append(summary);
            while(original.firstChild) details.append(original.firstChild); original.append(details);
            var holder=document.createElement('div'); original.prepend(holder);
            NutriServing.render(holder,{size:d.serving_quantity,unit:d.volume?'ml':'g',items:d.rows.map(function(r){return Object.assign({},r,{per_serving:d.serving_quantity?r.per100*d.serving_quantity/100:null});}),warnings:[]});
        }
        $('#slides').innerHTML = ROLES.map(function (role, i) {
            var preview = p.images[role];
            var src = role === 'nutrition' && p.nutrition_full ? p.nutrition_full : preview;
            var fallback = src && preview && src !== preview ? ' data-preview="' + esc(preview) + '"' : '';
            var photoLabel = role === 'back' && p.back_kind === 'ingredients' ? 'Ingredients photo (back not confirmed)' : (role === 'nutrition' && !src && d ? 'Digital nutrition facts' : LABELS[i]);
            var img = src ? '<img src="' + esc(src) + '" alt="' + esc(p.brand + ' ' + p.name + ', ' + photoLabel.toLowerCase()) + '" decoding="async"' + fallback + '>'
                          : '<div class="ph"><span>\uD83D\uDCF7<small>' + esc(photoLabel) + ' photo is missing</small></span></div>';
            if (role === 'nutrition' && !src && d) img = '<div class="ph"><span>Digital nutrition available<small>See the nutrition facts table below. No photo is required.</small></span></div>';
            return '<figure class="slide' + (role === 'nutrition' ? ' is-label' : '') + '" aria-label="' + (i + 1) + ' of 3: ' + esc(photoLabel) + '">' +
                '<span class="slide-tag">' + esc(photoLabel) + '</span>' + img + '</figure>';
        }).join('');
        $('#vTabs').innerHTML = ROLES.map(function (role, i) {
            return '<button class="vtab' + (role === 'nutrition' ? ' label' : '') + '" type="button" role="tab" data-i="' + i + '" aria-selected="false"><i></i>' + (role === 'back' && p.back_kind === 'ingredients' ? 'Ingredients' : (role === 'nutrition' && !p.images.nutrition && d ? 'Digital nutrition' : TAB_LABELS[i])) + '</button>';
        }).join('');
        $('#viewerTitle').textContent = p.name;
        $('#viewerMeta').textContent = p.brand + ', ' + p.category;
        $('#viewerSource').hidden = p.source !== 'Open Food Facts';
        if (p.source === 'Open Food Facts') $('#viewerSourceLink').href = 'https://world.openfoodfacts.org/product/' + p.id.slice(4);
        $('#viewerCtl').innerHTML = ctlHtml(p);
        var v = $('#viewer'); v.hidden = false; v.setAttribute('aria-hidden', 'false');
        document.body.classList.add('locked'); updateMobileBar();
        goTo(start || 0, true); syncViewer();
        setTimeout(function () { $('#viewerClose').focus(); }, 50);
        // A search response can omit nutrition fields present on the full product record.
        if (!checked && !p.analysable) {
            api('/api/basket/off/product/' + encodeURIComponent(id)).then(function (fresh) {
                state.byId[id] = fresh;
                remote.products = remote.products.map(function (item) { return item.id === id ? fresh : item; });
                renderGrid(); refreshControls(); saveBasket();
                if (state.viewerId === id) openViewer(id, viewerIndex(), true);
            }).catch(function (e) { if (state.viewerId === id) toast(e.message); });
        }
    }
    function closeViewer() {
        var v = $('#viewer'); v.hidden = true; v.setAttribute('aria-hidden', 'true');
        state.viewerId = null;
        if (!isOpen('#drawer')) document.body.classList.remove('locked');
        updateMobileBar();
        if (state.lastFocus && state.lastFocus.focus) state.lastFocus.focus();
    }

    /* ---------- views ---------- */
    function showView(v) {
        state.view = v;
        document.body.classList.toggle('ns-analysis-mode', v === 'analysis');
        $('#shopView').hidden = v !== 'shop'; $('#analysisView').hidden = v !== 'analysis';
        $('#chips').hidden = v !== 'shop';
        document.querySelector('.search-wrap').style.visibility = v === 'shop' ? 'visible' : 'hidden'; if (v !== 'shop') { closeSuggestions(); cancelRemote(); }
        else if (remote.key && (remote.page===0 || remote.loading || remote.retryPage)) resetRemote(0);
        else schedulePrefetch();
        updateMobileBar(); window.scrollTo({ top: 0, behavior: 'auto' });
    }

    /* ---------- analysis ---------- */
    function startAnalysis(force) {
        var ids = Object.keys(state.basket); if (!ids.length) return;
        closeDrawer(); showView('analysis');
        state.analysis = null;
        state.run = { jobs: {}, order: ids, done: 0 };
        ids.forEach(function (id) { state.run.jobs[id] = { status: 'queued', note: '' }; });
        $('#report').hidden = true; $('#progress').hidden = false; renderProgress();
        setLoading(true);
        var queue = ids.slice();
        function worker() {
            if (!queue.length) return Promise.resolve();
            return analyseOne(queue.shift(), force).then(worker);
        }
        Promise.all([worker(), worker()]).then(function () { return buildReport(false); })
            .catch(function (e) { fatalAnalysisError(e); })
            .then(function () { setLoading(false); });
    }
    function analyseOne(id, force) {
        var job = state.run.jobs[id]; job.status = 'reading'; renderProgress();
        return api(API.one, { method: 'POST', headers:Object.assign({'Content-Type':'application/json'},window.NutriAccount?NutriAccount.headers():{}), body: JSON.stringify({ product_id: id, force: !!force }) }, 360000).then(function (r) {
            job.status = r.status === 'ok' ? 'done' : 'failed';
            job.note = r.status === 'ok' ? (r.cached ? 'Saved analysis used' : (r.source === 'off_digital' ? 'Digital nutrition read' : 'Label photo read')) : (r.error || 'This label could not be read');
        }).catch(function (e) { job.status = 'failed'; job.note = e.message; })
          .then(function () { state.run.done++; renderProgress(); });
    }
    function renderProgress() {
        var run = state.run; if (!run) return;
        var total = run.order.length, pct = Math.round(run.done / total * 100);
        var STATUS = { queued: ['Waiting', ''], reading: ['Reading label', 'reading'], done: ['Done', 'done'], failed: ['Could not read', 'failed'] };
        $('#progress').innerHTML = '<div class="progress-card"><h2>Reading your nutrition data</h2>' +
            '<p>' + (run.done < total ? 'Using Open Food Facts digital nutrition data or reading the label photo. Photo OCR can take a little while.' : 'Calculating your basket score\u2026') + '</p>' +
            '<div class="meter" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + pct + '"><i style="width:' + pct + '%"></i></div>' +
            '<ul class="jobs">' + run.order.map(function (id) {
                var p = state.byId[id], j = run.jobs[id], s = STATUS[j.status];
                return '<li class="job"><div>' + thumb(p) + '</div><div><b>' + esc(p.name) + '</b><small>' + esc(j.note || p.brand) + '</small></div>' +
                    '<span class="status ' + s[1] + '">' + (j.status === 'reading' ? '<i class="spin"></i>' : '') + s[0] + '</span></li>';
            }).join('') + '</ul></div>';
    }
    function buildReport(keepScroll) {
        var y = window.scrollY;
        var items = Object.keys(state.basket).map(function (id) { return { product_id: id, quantity: state.basket[id] }; });
        if (!items.length) { showView('shop'); return Promise.resolve(); }
        return api(API.all, { method: 'POST', body: JSON.stringify({ items: items }) }, 360000).then(function (data) {
            state.analysis = data;
            $('#progress').hidden = true;
            var rep = $('#report'); rep.hidden = false; rep.innerHTML = reportHtml(data);
            rep.querySelectorAll("[data-ns-nutrition]").forEach(function(node,i){var p=data.products[i]; if(!p||!window.NutriServing)return; NutriServing.render(node,{size:p.serving&&p.serving.grams,unit:p.nutrition_volume?"ml":"g",items:(p.nutrients||[]).filter(function(n){return n.found;}),warnings:[]});});
            animateRings();
            window.scrollTo({ top: keepScroll ? y : 0, behavior: 'auto' });
        });
    }
    function fatalAnalysisError(e) {
        $('#progress').hidden = true;
        var rep = $('#report'); rep.hidden = false;
        rep.innerHTML = '<div class="report"><div class="err-box"><p><b>The basket could not be analysed.</b> ' + esc(e.message) + '</p>' +
            '<button class="btn small" type="button" data-act="rerun">Try again</button></div></div>';
    }
    function retryProduct(id, btn) {
        if (btn) { btn.disabled = true; btn.textContent = 'Retrying\u2026'; }
        setLoading(true);
        api(API.one, { method: 'POST', headers:Object.assign({'Content-Type':'application/json'},window.NutriAccount?NutriAccount.headers():{}), body: JSON.stringify({ product_id: id, force: true }) }, 360000)
            .catch(function () { /* the report below shows the current state */ })
            .then(function () { return buildReport(true); })
            .catch(fatalAnalysisError)
            .then(function () { setLoading(false); });
    }
    function retryFailed() {
        var ids = state.analysis.products.filter(function (p) { return p.status !== 'ok'; }).map(function (p) { return p.product_id; });
        setLoading(true);
        var chain = Promise.resolve();
        ids.forEach(function (id) {
            chain = chain.then(function () { return api(API.one, { method: 'POST', headers:Object.assign({'Content-Type':'application/json'},window.NutriAccount?NutriAccount.headers():{}), body: JSON.stringify({ product_id: id, force: true }) }, 360000).catch(function () {}); });
        });
        chain.then(function () { return buildReport(true); }).catch(fatalAnalysisError).then(function () { setLoading(false); });
    }

    /* ---------- report rendering ---------- */
    var HERO_TONE = [[8, '#7be08a'], [6.5, '#c6e56a'], [5, '#ffd35c'], [3, '#ffa45c'], [0, '#ff8a80']];
    function heroTone(score) { for (var i = 0; i < HERO_TONE.length; i++) if (score >= HERO_TONE[i][0]) return HERO_TONE[i][1]; return '#fff'; }
    function ratioClass(key, pct) { return key === 'protein' || key === 'fibre' ? 'benefit' : ('limit' + (pct > 100 ? ' hot' : pct > 60 ? ' warm' : '')); }

    // Presentation only: use existing backend ratios and review findings.
    function basketInsights(b, review) {
        if (!b.available) return [];
        var ratios=b.classification.ratios || {}, pooled=b.breakdown.pooled_per100 || {}, out=[];
        [['sugar','Sugar','g'],['fat','Fat / sat. fat','g'],['sodium','Sodium','mg']].forEach(function(d){
            var r=ratios[d[0]];
            if (r == null) return;
            var tone=r>=0.6?'warn':r<=0.4?'good':'neutral';
            var label=r>=1?'High':r>=0.6?'Near high':r<=0.4?'Low':'Moderate';
            var value=d[0]==='fat' ? [pooled.fat!=null?fmt(pooled.fat)+' g fat':null,pooled.satfat!=null?fmt(pooled.satfat)+' g sat.':null].filter(Boolean).join(' · ') : fmt(pooled[d[0]])+' '+d[2];
            out.push({name:d[1],status:label,tone:tone,value:value,bar:Math.min(100,r*100),priority:r>=1?0:r>=0.6?1:r<=0.4?3:4,short:label==='High'||label==='Near high'?'Watch '+d[1].toLowerCase():label==='Low'?'Low '+d[1].toLowerCase():'Moderate '+d[1].toLowerCase()});
        });
        var f=(b.totals_covered||{}).fibre ? pooled.fibre : null;
        out.push({name:'Fibre',status:f==null?'Not confirmed':f<3?'Low':'Good',tone:f==null?'neutral':f<3?'warn':'good',value:f==null?'Not confirmed':fmt(f)+' g'+((b.totals_covered.fibre||0)<(b.breakdown.weights||[]).length?' · partial data':''),bar:f==null?null:Math.min(100,f/3*100),priority:f==null?2:f<3?1:3,short:f==null?'Fibre data missing':f<3?'Add fibre':'Good fibre'});
        return out.sort(function(a,b){return a.priority-b.priority;});
    }
    function heroHtml(b, summary, review) {
        if (!b.available) {
            var failed=summary.failed_ids.length;
            return '<section class="hero none" aria-labelledby="heroT"><h2 id="heroT">Basket health score</h2><p class="hero-band">No basket score yet</p><p>'+esc(b.reason)+'</p>'+(failed?'<button class="btn primary small" type="button" data-act="retry-failed">Retry '+plural(failed,'failed item','failed items')+'</button>':'')+'</section>';
        }
        var insights=basketInsights(b,review), good=insights.find(function(i){return i.tone==='good';}), bad=insights.find(function(i){return i.tone==='warn';});
        var line=[good&&good.short,bad&&bad.short].filter(Boolean).join(' · ')||b.classification.reason;
        var tone=heroTone(b.score);
        return '<section class="ns-score-hero" aria-labelledby="heroT"><div class="ns-basket-ring" style="--score-p:'+Math.max(0,Math.min(100,b.score*10))+'%;--score-c:'+tone+'" role="img" aria-label="Basket health score '+fmt(b.score)+' out of 10"><div><strong>'+fmt(b.score)+'</strong><small>/10</small></div></div><div class="ns-score-copy"><h2 id="heroT">Basket health score</h2><h3>'+esc(b.band)+'</h3><p class="ns-score-class">'+esc(b.classification.label)+'</p><p>'+esc(line)+'</p><div class="hero-flags"><span class="flag">'+plural(summary.selected,'product','products')+'</span><span class="flag">Reliability: '+esc(b.reliability)+'</span>'+(b.provisional?'<span class="flag warn">Provisional · '+Math.round(b.coverage*100)+'% analysed</span>':'')+'</div><details class="ns-report-detail"><summary>Score explanation</summary><p>'+esc(b.classification.reason)+'</p></details></div></section>';
    }
    function animateRings() {                      // slides the score marker to its position
        requestAnimationFrame(function () { requestAnimationFrame(function () {
            $$('.scale .marker').forEach(function (m) { m.style.left = m.getAttribute('data-left') + '%'; });
        }); });
    }
    function statsHtml(b, products, review) {
        if (!b.available) return '';
        var n=products.filter(function(p){return p.status==='ok';}).length;
        var defs=[['energy','Calories','kcal',0],['sugar','Sugar','g',1],['satfat','Saturated fat','g',1],['sodium','Sodium','mg',0],['protein','Protein','g',1],['fibre','Fibre','g',1],['carbs','Carbohydrates','g',1],['fat','Total fat','g',1]];
        var cards=defs.map(function(d){var key=d[0],v=b.totals[key],pct=b.reference_percent[key]||0,cov=b.totals_covered[key]||0;
            return '<div class="stat"><p class="stat-k">'+d[1]+'</p><p class="stat-v">'+(cov?fmt(v,d[3]):'—')+'<small>'+d[2]+'</small></p><div class="pbar '+ratioClass(key,pct)+'"><i style="width:'+Math.min(100,pct)+'%"></i></div><p class="stat-n">'+(cov?fmt(pct,0)+'% of a daily reference':'Not listed')+(cov&&cov<n?' · Partial data':'')+'</p></div>';
        }).join('');
        var insights=basketInsights(b,review).map(function(i){return '<article class="ns-insight '+i.tone+'"><span class="ns-insight-icon" aria-hidden="true">'+(i.tone==='good'?'✓':i.tone==='warn'?'!':'·')+'</span><span class="ns-insight-name">'+esc(i.name)+'</span><strong>'+esc(i.status)+'</strong><small>'+esc(i.value)+'</small>'+(i.bar==null?'':'<div class="ns-insight-bar" aria-hidden="true"><i style="width:'+i.bar+'%"></i></div>')+'</article>';}).join('');
        var idx=Object.create(null);products.forEach(function(p,i){idx[p.name]=PALETTE[i%PALETTE.length];});
        var src=[['sugar','Sugar'],['satfat','Saturated fat'],['sodium','Sodium']].map(function(s){
            var all=(b.contributions[s[0]]||[]).slice().sort(function(a,b){return b.share-a.share;}), list=all.filter(function(c){return c.amount>0;});
            var top=list.slice(0,3).map(function(c){return {name:c.name,share:c.share,color:idx[c.name]||'#8795b6'};});
            if(list.length>3)top.push({name:'Others',share:list.slice(3).reduce(function(t,c){return t+c.share;},0),color:'#b59c7b'});
            function rows(items){return '<ul class="ns-contrib-list">'+items.map(function(c){return '<li><i style="background:'+(c.color||idx[c.name]||'#8795b6')+'"></i><span>'+esc(c.name)+'</span><b>'+fmt(c.share,1)+'%</b></li>';}).join('')+'</ul>';}
            return '<article class="ns-contrib"><h3>'+s[1]+'</h3>'+(list.length?'<div class="stack" aria-hidden="true">'+top.map(function(c){return '<i style="width:'+Math.max(0,c.share)+'%;background:'+c.color+'"></i>';}).join('')+'</div>'+rows(top):'<p class="legend-note">No positive measured contribution.</p>')+(all.length?'<details class="ns-report-detail"><summary>All contributors ('+all.length+')</summary>'+rows(all)+'</details>':'')+'</article>';
        }).join('');
        return '<section class="section ns-insights-section" aria-labelledby="sumT"><h2 class="s-title" id="sumT">Key insights</h2><p class="s-sub">Combined basket · per 100 g (see basis limitations below)</p><div class="ns-insights">'+insights+'</div><details class="ns-report-detail ns-report-panel"><summary>View detailed nutrition</summary><p class="s-sub">Estimated intake for selected servings, not whole packs. Bars use a general 2,000 kcal day.</p><div class="stats">'+cards+'</div></details></section><section class="section" aria-labelledby="srcT"><h2 class="s-title" id="srcT">Main contributors</h2><div class="ns-contrib-grid">'+src+'</div></section>';
    }
    function nutrientTable(p) {
        var sg = p.serving && p.serving.grams;
        var basis = p.nutrition_basis || '100 g', unit = p.nutrition_volume ? 'ml' : 'g';
        var head = '<thead><tr><th scope="col">Nutrient</th><th scope="col">Per ' + esc(basis) + '</th><th scope="col">' + (sg ? 'Per serving (' + fmt(sg, 0) + ' ' + unit + ')' : 'Per serving') + '</th></tr></thead>';
        var rows = p.nutrients.map(function (n) {
            if (!n.found) return '<tr><th scope="row" style="font-weight:600;text-align:left">' + esc(n.label) + '</th><td class="na" colspan="2">Not available</td></tr>';
            var lt = n.upper_bound ? '&lt;' : '';
            var per = n.per_serving == null ? '<td class="na">' + (sg ? '' : 'serving size not on label') + '</td>'
                : '<td class="' + (n.serving_source === 'calculated' ? 'calc' : '') + '">' + (n.serving_source === 'calculated' ? '\u2248 ' : '') + lt + fmt(n.per_serving, 2) + ' ' + n.unit + '</td>';
            return '<tr><th scope="row" style="font-weight:600;text-align:left">' + esc(n.label) + '</th><td>' + lt + fmt(n.per100, 2) + ' ' + n.unit + '</td>' + per + '</tr>';
        }).join('');
        return '<div class="ntable-wrap"><table class="ntable">' + head + '<tbody>' + rows + '</tbody></table></div>' +
            '<p class="legend-note">Values per 100 g/ml are the common basis used for scoring. Values marked \u2248 are calculated using the serving size.</p>';
    }
    function resultHtml(p) {
        var ok = p.status === 'ok', sc = p.score || {}, head, info = [], table = '';
        var dial = sc.available ? '<div class="dial" style="--p:' + sc.value + ';--c:' + sc.color + '" role="img" aria-label="Health score ' + sc.value + ' out of 100"><span><b>' + sc.value + '</b><small>/100</small></span></div>' : '';
        head = '<div class="res-head"><div class="res-img">' + (p.image ? '<img src="' + esc(p.image) + '" alt="' + esc(p.brand + ' ' + p.name) + '" loading="lazy">' : '<div class="ph">\uD83D\uDED2</div>') + '</div>' +
            '<div><h3 class="res-name">' + esc(p.name) + (p.quantity > 1 ? ' \u00D7 ' + p.quantity : '') + '</h3><p class="res-meta">' + esc(p.brand) + ', ' + esc(p.category) + '</p></div>' + dial + '</div>';
        var pills = [];
        if (p.classification && p.classification.key !== 'unknown') {
            pills.push('<span class="pill-c' + (p.classification.key === 'balanced' || p.classification.key === 'protein' ? ' good' : '') + '">' + esc(p.classification.label) + '</span>');
            var names = { sugar: 'High sugar', fat: 'High fat', sodium: 'High sodium', calorie: 'High calorie', protein: 'Protein-rich' };
            (p.classification.tags || []).forEach(function (t) { if (names[t]) pills.push('<span class="pill-c soft">Also: ' + names[t] + '</span>'); });
        }
        if (sc.available) pills.push('<span class="pill-c soft">Grade ' + esc(sc.grade) + ': ' + esc(sc.verdict) + '</span>');
        if (p.source === 'off_digital') pills.push('<span class="pill-c soft">Open Food Facts digital nutrition</span>');
        if (p.verification === 'ai') pills.push('<span class="pill-c good">Read by AI</span>');
        if (p.verification === 'unverified') pills.push('<span class="pill-c warn">OCR only: please verify</span>');
        if (p.crosscheck) pills.push('<span class="pill-c soft">' + (p.crosscheck.matched ? 'OCR also found ' + p.crosscheck.matched + ' of ' + p.crosscheck.checked + ' values' : 'OCR could not confirm the values') + '</span>');
        if (p.catalogue_source === 'Open Food Facts' && /^off-[0-9]{4,24}$/.test(p.product_id)) pills.push('<a class="pill-c soft" href="https://world.openfoodfacts.org/product/' + esc(p.product_id.slice(4)) + '" target="_blank" rel="noopener noreferrer">Open Food Facts source &amp; credits</a>');
        if (p.cached) pills.push('<span class="pill-c soft">Saved analysis</span>');
        if (pills.length) info.push('<div class="pills">' + pills.join('') + '</div>');
        if (p.classification && p.classification.reason) info.push('<p class="res-note">' + esc(p.classification.reason) + '</p>');
        var serving = p.serving && p.serving.grams ? 'One serving is ' + fmt(p.serving.grams, 0) + (p.nutrition_volume ? ' ml' : ' g') + (p.serving.text ? ' (' + esc(p.serving.text) + ')' : '') + '.' : 'No usable serving size was found.';
        info.push('<p class="res-note">' + serving + '</p>');
        if (!ok) {
            info.push('<div class="err-box"><p><b>' + (p.status === 'failed' ? 'This label could not be analysed.' : 'This label is incomplete.') + '</b> ' + esc(p.error || '') + '</p>' +
                (p.retryable !== false ? '<button class="btn small" type="button" data-act="retry" data-id="' + esc(p.product_id) + '">Retry this product</button>' : '') + '</div>');
        }
        if (sc.available) {
            info.push('<details class="how" style="padding:0 14px"><summary style="font-size:15px;padding:10px 0">How this score was reached</summary><div class="inner"><div class="comps">' +
                sc.components.map(function (c) {
                    var cls = c.kind === 'limit' ? 'limit' : 'benefit';
                    return '<div class="comp"><span>' + esc(c.label) + '</span><div class="pbar ' + cls + '"><i style="width:' + (c.found ? c.sub_score : 0) + '%"></i></div><span>' + (c.found ? fmt(c.value, 1) + ' ' + c.unit : 'not listed') + '</span></div>';
                }).join('') + '</div><p>Longer bars are better. Sugar, saturated fat, sodium and energy lower the score; fibre and protein raise it.</p></div></details>');
        }
        var notes = (sc.notes || []).concat(p.warnings || []);
        var warnings = notes.length ? '<details class="ns-report-detail ns-product-warnings"><summary>'+plural(notes.length,'label / scoring note','label / scoring notes')+' · check details</summary><ul class="warn-list">'+notes.map(function(w){return '<li>'+esc(w)+'</li>';}).join('')+'</ul></details>' : '';
        if (p.nutrients && p.nutrients.some(function (n) { return n.found; })) table = '<details class="ns-disclosure"><summary>Full nutrition table</summary>' + nutrientTable(p) + '</details>';
        table = '<div data-ns-nutrition></div>' + table;
        var tags=p.classification&&p.classification.key!=='unknown' ? [p.classification.label].concat((p.classification.tags||[]).map(function(t){return ({sugar:'High sugar',fat:'High fat',sodium:'High sodium',calorie:'High calorie',protein:'Protein-rich'})[t];}).filter(Boolean)).slice(0,2) : [];
        return '<article class="res ns-compact-product'+(ok?'':' bad')+'">'+head+(tags.length?'<div class="ns-product-tags">'+tags.map(function(t){return '<span>'+esc(t)+'</span>';}).join('')+'</div>':'')+(!ok?'<p class="ns-product-alert">Label incomplete or unavailable. Open details to retry.</p>':'')+(p.verification==='unverified'?'<p class="ns-product-alert">OCR only · verify against the label.</p>':'')+warnings+'<details class="ns-report-detail"'+(!ok?' open':'')+'><summary>View nutrition &amp; analysis</summary><div class="ns-product-details"><div class="res-col" style="display:grid;gap:10px;align-content:start">'+info.join('')+'</div><div class="res-col">'+table+'</div></div></details></article>';
    }
    function recHtml(review,b) {
        var out='<section class="section rec" aria-labelledby="recT"><h2 class="s-title" id="recT">Healthier alternatives</h2>';
        if(!b.available)return out+'<p>'+esc(review.summary||b.reason)+'</p></section>';
        var general=review.alternatives||[], verified=review.verified_alternatives||[];
        function gen(a){var suggestions=a.suggestions||[];return '<article class="alt ns-swap"><span class="badge-general">General idea · not scanned</span><h3>'+esc(a.headline)+'</h3>'+(suggestions.length?'<p class="ns-swap-tip">'+esc(suggestions[0])+'</p>':'')+'<details class="ns-report-detail"><summary>Why this suggestion?</summary><ul>'+suggestions.map(function(s){return '<li>'+esc(s)+'</li>';}).join('')+'</ul><p class="basis">'+esc(a.basis)+'</p></details></article>';}
        function ver(v){return '<article class="vcard ns-verified-swap">'+(v.image?'<img src="'+esc(v.image)+'" alt="" loading="lazy">':'')+'<div><span class="badge-ver">Previously analysed</span><small>Instead of '+esc(v['for'])+'</small><b>'+esc(v.name)+'</b><small>'+esc(v.brand)+' · '+esc(v.classification)+'</small></div><span class="pill-c good">'+fmt(v.score)+'/100</span></article>';}
        var combined=verified.map(ver).concat(general.map(gen));
        if(!combined.length)out+='<p class="s-sub">No alternative suggested for the available data.</p>';
        else out+='<div class="ns-swap-grid">'+combined.slice(0,3).join('')+'</div>'+(combined.length>3?'<details class="ns-report-detail ns-report-panel"><summary>View more alternatives ('+(combined.length-3)+')</summary><div class="ns-swap-grid">'+combined.slice(3).join('')+'</div></details>':'');
        function findings(title,items){return '<h4>'+title+'</h4><ul>'+((items||[]).map(function(x){return '<li>'+esc(x)+'</li>';}).join('')||'<li>No additional findings.</li>')+'</ul>';}
        return out+'<details class="ns-report-detail ns-report-panel"><summary>Complete basket review</summary><p>'+esc(review.summary)+'</p>'+findings('What is good',review.good)+findings('What to improve',review.improve)+findings('Reasonably balanced',review.balanced)+(!verified.length?'<p class="legend-note">Verified swaps appear when other products in the same category have been analysed.</p>':'')+'</details></section>';
    }
    function howHtml(b) {
        if (!b.available) return '';
        var bd = b.breakdown, pts = bd.points, pooled = bd.pooled_per100;
        var names = { energy: 'Energy (kcal)', sugar: 'Sugar (g)', satfat: 'Saturated fat (g)', sodium: 'Sodium (mg)', fibre: 'Fibre (g)', protein: 'Protein (g)' };
        var rows = ['energy', 'sugar', 'satfat', 'sodium', 'fibre', 'protein'].map(function (k) {
            var kind = k === 'fibre' || k === 'protein' ? 'credit' : 'penalty';
            var note = k === 'protein' && !pts.protein_counted ? ' (not credited: penalty points are high)' : '';
            return '<tr><th scope="row" style="text-align:left;font-weight:600">' + names[k] + '</th><td>' + fmt(pooled[k], 1) + '</td><td>' + pts[k] + ' ' + kind + ' points' + note + '</td></tr>';
        }).join('');
        var weights = bd.weights.map(function (w) {
            return '<tr><th scope="row" style="text-align:left;font-weight:600">' + esc(w.name) + '</th><td>' + w.quantity + ' \u00D7 ' + fmt(w.serving_g, 0) + ' g = ' + fmt(w.grams, 0) + ' g</td><td>' + fmt(w.share, 0) + '% of the basket</td></tr>';
        }).join('');
        var lim = b.limitations.length ? '<div><h4>Limitations of this score</h4><ul>' + b.limitations.map(function (l) { return '<li>' + esc(l) + '</li>'; }).join('') + '</ul></div>' : '';
        return '<details class="how"><summary>How your basket score is calculated</summary><div class="inner">' +
            '<p>NutriScan converts every product to a common <b>per 100 g</b> basis, then weights each product by <b>quantity \u00D7 the serving size on its label</b>. The combined basket is scored with the same Nutri-Score style points used for a single label (penalties for energy, sugar, saturated fat and sodium; credit for fibre and protein), mapped to 0\u2013100 and divided by 10. The calculation is done in Python and is not an average of the product scores, and the AI never produces the number.</p>' +
            '<div><h4>How much of each product is in the basket</h4><div class="ntable-wrap"><table class="ntable"><tbody>' + weights + '</tbody></table></div></div>' +
            '<div><h4>Combined basket, per 100 g, and the points it earned</h4><div class="ntable-wrap"><table class="ntable"><tbody>' + rows + '</tbody></table></div>' +
            '<p class="legend-note">Penalty points ' + pts.limit_total + ' minus credit points ' + pts.benefit_total + ' = ' + pts.raw + '.</p></div>' + lim + '</div></details>';
    }
    function reportHtml(d) {
        var b = d.basket, s = d.summary, failed = s.failed_ids.length;
        var banner = failed && b.available ? '<div class="notice"><span><b>' + plural(failed, 'product', 'products') + ' could not be analysed</b> and ' + (failed === 1 ? 'is' : 'are') + ' not in the score. Retry below.</span><button type="button" data-act="retry-failed">Retry</button></div>' : '';
        return '<div class="report">' + heroHtml(b, s, d.review) + banner + ((b.limitations||[]).length ? '<aside class="ns-report-warnings"><strong>Data limitations · check labels</strong><p>'+esc(b.limitations[0])+'</p>'+(b.limitations.length>1?'<details class="ns-report-detail"><summary>View all '+b.limitations.length+' limitations</summary><ul>'+b.limitations.map(function(l){return '<li>'+esc(l)+'</li>';}).join('')+'</ul></details>':'')+'</aside>' : '') + statsHtml(b, d.products, d.review) +
            '<section class="section" aria-labelledby="resT"><h2 class="s-title" id="resT">Individual product analysis</h2><p class="s-sub">' + plural(s.analysed, 'product', 'products') + ' analysed of ' + s.selected + '. Each score is out of 100.</p>' +
            '<div class="results">' + d.products.map(resultHtml).join('') + '</div></section>' +
            recHtml(d.review, b) + howHtml(b) +
            '<p class="disclaimer">NutriScan gives an informational estimate based on the Nutri-Score method for general foods. It is not medical advice, and values should be checked against the pack. Generated ' + esc(new Date(s.generated_at).toLocaleString()) + '.</p>' +
            '<div style="display:flex;flex-wrap:wrap;gap:8px;padding-bottom:30px"><button class="btn ghost" type="button" data-act="continue">Continue shopping</button>' +
            '<button class="btn ghost" type="button" data-act="rerun-force">Re-read all labels</button></div></div>';
    }

    /* ---------- events ---------- */
    function idFrom(el) { var h = el.closest('[data-id]'); return h ? h.getAttribute('data-id') : null; }
    function handleAct(e) {
        var el = e.target.closest('[data-act]'); if (!el) return false;
        var act = el.getAttribute('data-act'), id = idFrom(el) || state.viewerId;
        if (el.closest('#viewerCtl')) id = state.viewerId;
        if (act === 'view' && id) { openViewer(id, el.closest('.line') ? 0 : 0); return true; }
        if (act === 'add') { setQty(id, 1); return true; }
        if (act === 'inc') { setQty(id, qty(id) + 1); return true; }
        if (act === 'dec') { setQty(id, qty(id) - 1); return true; }
        if (act === 'remove') { setQty(id, 0); return true; }
        if (act === 'retry') { retryProduct(el.getAttribute('data-id'), el); return true; }
        if (act === 'retry-failed') { retryFailed(); return true; }
        if (act === 'continue') { showView('shop'); return true; }
        if (act === 'rerun') { startAnalysis(false); return true; }
        if (act === 'rerun-force') { startAnalysis(true); return true; }
        return false;
    }
    function bind() {
        document.addEventListener('click', function (e) {
            if (e.target.closest('#drawer') || e.target.closest('#viewer') || e.target.closest('#grid') || e.target.closest('#report')) {
                var handled = handleAct(e);
                if (!handled && e.target.closest('#grid .card[data-id]') && !e.target.closest('button')) openViewer(e.target.closest('#grid .card[data-id]').getAttribute('data-id'), 0);
            }
        });
        var timer;
        $('#chips').addEventListener('click', function (e) {
            var b=e.target.closest('[data-cat]'); if(!b)return;
            clearTimeout(timer); closeSuggestions(); state.query=queryText($('#searchInput').value);
            state.category=b.getAttribute('data-cat'); renderChips(); resetRemote(0);
        });
        $('#searchInput').addEventListener('input', function (e) {
            clearTimeout(timer); updateSuggestions();
            // Only a deliberate search (Enter/button/suggestion) calls OFF, not a keystroke.
            if (!queryText(e.target.value) && state.query) timer=setTimeout(function(){submitSearch('');},180);
        });
        $('#searchInput').addEventListener('focus',updateSuggestions);
        $('#searchInput').addEventListener('keydown', function (e) {
            if(e.isComposing) return;
            if(e.key==='Escape'){closeSuggestions();return;}
            if((e.key==='ArrowDown'||e.key==='ArrowUp') && suggested.length){
                e.preventDefault(); if($('#suggestions').hidden) updateSuggestions();
                if(suggested.length) focusSuggestion(activeSuggestion<0?(e.key==='ArrowDown'?0:suggested.length-1):activeSuggestion+(e.key==='ArrowDown'?1:-1)); return;
            }
            if(e.key==='Enter'){e.preventDefault();clearTimeout(timer);submitSearch(activeSuggestion>=0&&!$('#suggestions').hidden?suggested[activeSuggestion]:e.target.value);}
        });
        $('#searchSubmit').addEventListener('click',function(){clearTimeout(timer);submitSearch($('#searchInput').value);});
        $('#suggestions').addEventListener('pointerdown',function(e){if(e.target.closest('[data-suggestion]'))e.preventDefault();});
        $('#suggestions').addEventListener('click',function(e){var el=e.target.closest('[data-suggestion]');if(el){clearTimeout(timer);submitSearch(suggested[Number(el.dataset.suggestion)]);}});
        document.addEventListener('click',function(e){if(!e.target.closest('.search-wrap'))closeSuggestions();});
        $('.search-wrap').addEventListener('focusout',function(e){if(!e.relatedTarget||!$('.search-wrap').contains(e.relatedTarget))closeSuggestions();});
        $('#offCountry').addEventListener('change',function(e){clearTimeout(timer);closeSuggestions();remote.country=e.target.value;state.query=queryText($('#searchInput').value);resetRemote(0);});
        $('#offMore').addEventListener('click', loadRemote);
        $('#openBasket').addEventListener('click', openDrawer);
        $('#mobileBarBtn').addEventListener('click', openDrawer);
        $('#closeDrawer').addEventListener('click', closeDrawer);
        $('#continueBtn').addEventListener('click', function () { closeDrawer(); showView('shop'); });
        $('#scrim').addEventListener('click', closeDrawer);
        $('#clearBtn').addEventListener('click', function () {
            if (!lineCount()) return;
            if (window.confirm('Remove everything from your basket?')) { state.basket = {}; saveBasket(); onBasketChanged(); toast('Basket cleared'); }
        });
        $('#analyseBtn').addEventListener('click', function () { startAnalysis(false); });
        $('#backToShop').addEventListener('click', function () { showView('shop'); });
        $('#viewerClose').addEventListener('click', closeViewer);
        $('#viewer').addEventListener('click', function (e) { if (e.target.id === 'viewer') closeViewer(); });
        $('#vPrev').addEventListener('click', function () { goTo(viewerIndex() - 1); });
        $('#vNext').addEventListener('click', function () { goTo(viewerIndex() + 1); });
        $('#vTabs').addEventListener('click', function (e) { var t = e.target.closest('.vtab'); if (t) goTo(parseInt(t.getAttribute('data-i'), 10)); });
        var raf; $('#slides').addEventListener('scroll', function () { cancelAnimationFrame(raf); raf = requestAnimationFrame(syncViewer); }, { passive: true });
        window.addEventListener('resize', function () { if (state.viewerId) { goTo(viewerIndex(), true); syncViewer(); } });
        document.addEventListener('keydown', function (e) {
            if (state.viewerId) {
                if (e.key === 'Escape') closeViewer();
                else if (e.key === 'ArrowLeft') { e.preventDefault(); goTo(viewerIndex() - 1); }
                else if (e.key === 'ArrowRight') { e.preventDefault(); goTo(viewerIndex() + 1); }
            } else if (e.key === 'Escape' && isOpen('#drawer')) closeDrawer();
        });
        window.addEventListener('storage', function (e) { if (e.key === KEY) { state.basket = loadBasket(); onBasketChanged(); } });
    }

    /* ---------- start-up ---------- */
    var bound = false;
    function init() {
        if (!bound) { bind(); bound = true; }
        state.categories=OFF_CATS.slice().sort(); restorePages();
        state.basket=loadBasket(); saveBasket(); renderChips(); onBasketChanged(); resetRemote(0);
        var addId=new URLSearchParams(location.search).get('add');
        if(/^off-[0-9]{4,24}$/.test(addId||'')){
            var clean=new URL(location.href); clean.searchParams.delete('add'); history.replaceState(null,'',clean);
            api('/api/basket/off/product/'+encodeURIComponent(addId)).then(function(p){state.byId[p.id]=p;setQty(p.id,qty(p.id)+1);}).catch(function(){toast('Could not load this product. Search for it in the catalogue.');});
        }
        // Catalogue, basket and controls are independent of OCR engine status.
        api(API.status).catch(function(){return null;}).then(function(st){
            state.status=st;
            if(st&&!st.ai_configured) showNotice('ai','<b>AI photo reader is off.</b> Digital nutrition facts still work. For difficult label photos, configure <code>GROQ_API_KEY</code> or use Tesseract OCR.');
            // if(st&&!st.tesseract) showNotice('tess','<b>Tesseract was not found.</b> Digital nutrition facts still work; install Tesseract for photo OCR.','error');
        });
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
