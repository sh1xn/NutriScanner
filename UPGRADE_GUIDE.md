# NutriScanner • account, serving & history upgrade

## 1. Install the patch (not a new project)
Back up your existing repository or create a Git branch. Extract this ZIP into the folder containing `app.py`. Keep your existing `public/static/assets/images/`, favicon files, deployment configuration, and other folders. Do not delete the existing `public` directory. The uploaded code sets `static_folder="public/static"` and renders `templates/basket.html`; the patch uses exactly these paths.

**Replace** `app.py`, `smart_basket.py`, `basket_scoring.py`, `requirements.txt`, `.gitignore`, `templates/basket.html`, and `public/static/basket/basket.js` with the complete versions in the patch. Merge `.gitignore` and `requirements.txt` rather than overwriting if your local files contain other dependencies or rules that were not included in your upload.

**Add** `nutri_accounts.py`, `nutri_serving.py`, `schema.sql`, `.env.example`, `templates/account.html`, `templates/nutri_nav.html`, `public/static/nutri_upgrade.css`, `public/static/nutri_upgrade.js`, `tests/test_accounts.py`, `tests/test_serving.py`, and this guide.

**Keep** `food_api.py`, `alternatives.json`, `README.md`, `public/static/scanner.css`, `public/static/brand.css`, `public/static/brand.js`, `public/static/basket/basketnew.css`, all existing food images, logo/favicon variants, existing Vercel configuration, and any NutriBudget files on your machine. No imagery is replaced. The provided favicon was WebP, but the existing code references `favicon.png`; retain the actual PNG in your repository rather than renaming assets.

## 2. Quick local setup (Windows / VS Code PowerShell)
Use the same Python environment you already use for NutriScanner.

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

If `.env` already exists, do not overwrite it. Add the settings from `.env.example` to it. Paste the generated secret into `SECRET_KEY`. Preserve your existing `GROQ_API_KEY` and Swiggy variables. For local development only, set `NUTRI_LOCAL_DB=1`, `NUTRI_SECURE_COOKIE=0`, and leave `DATABASE_URL` blank. Then run:

```powershell
python -m flask --app app init-accounts
python app.py
```

Open the URL printed by Flask (normally `http://127.0.0.1:5000`). Create an account from Log in > Create account. Scan a label, check History, log out, then log in again. The local database is created in `instance/nutri_accounts.sqlite3`, excluded from Git. Guest scanning does not require database setup. Do not deploy local SQLite for account storage. Existing SQLite OFF catalogue caching is unrelated to account storage.

## 3. Persistent deployment (Supabase PostgreSQL / Vercel)
1. Create a Supabase project or use your existing PostgreSQL service. In the provider's connection dialog obtain a PostgreSQL connection URI (session pooler if your connection needs IPv4; use TLS with `sslmode=require`). Use the database password, not the public anon API key. Keep the URI private. A table-owner database account is needed for the schema initialization and the application must have the appropriate database privileges. For a hardened deployment, use a dedicated backend role with narrowly scoped privileges rather than the database administrator. The included initialization enables RLS and revokes PUBLIC privileges on the three tables; the owner can access them; there are no public client policies. Do not expose these tables through client APIs.
2. Set `DATABASE_URL` to that URI in your **local** `.env` and set `NUTRI_LOCAL_DB=0`. Initialize once against the remote database: `python -m flask --app app init-accounts`. This creates the tables and index, enables RLS, and is idempotent on this schema. There is no existing user data migration in the upload. Do not delete any existing tables or databases. SQLite local account records are not automatically copied to PostgreSQL.
3. In Vercel project settings, add the same `DATABASE_URL`, a strong stable `SECRET_KEY`, `NUTRI_SECURE_COOKIE=1` and `NUTRI_LOCAL_DB=0` as environment variables. Retain your existing Groq and Swiggy OAuth/Redis variables. Do not commit `.env`. Changing `SECRET_KEY` invalidates existing sessions.
4. Commit the patch to your repository and deploy normally. Keep existing Vercel routing/build configuration; include the new `templates` and `public/static` files in the deployment. Verify register/login/history on the HTTPS deployment. There is no remote service provisioned by this ZIP. Database credentials must be supplied by you.
5. Existing scanner/basket APIs still work for guests even if accounts are not configured. If the account DB is down, login may fail and scans may not save; a scanner result is still returned and displays a save-status message.

## 4. What changed
- New first-party email/password accounts with Werkzeug scrypt password hashes, confirm-password fields, visibility toggle, 14-day signed HttpOnly sessions, SameSite=Lax, secure cookies on HTTPS, CSRF checks, persistent per-email/IP rate counters, profile and password changes that invalidate older sessions. No email verification, reset-by-email or MFA is included; do not advertise those features. Use an upstream rate limiter and monitoring for public production traffic. Email ownership is not verified. Rate limits use server-observed IP; a shared proxy can group requests.
- User-owned history stored in the DB, with timestamps in UTC, pagination, search, date/classification filtering, deletion and clear confirmation, idempotency by `(user_id, request_id)`. Physical scans store a small label thumbnail when available, raw label data, score, classification, notes and normalized nutrient values. Successful individual Smart Basket analysis requests also save snapshots; aggregate report requests do not duplicate them. A new intentional analysis gets a new request ID. Saved OFF items can be added to the basket by product ID, using one catalogue lookup. Camera scans cannot be mapped to an OFF product unless a trusted product ID is known; no barcode guessing or fabricated data. The existing camera AI intentionally ignores barcode/brand outside the label; unknown names remain generic. History details do not re-run OCR or scoring. OFF images may load from their original public URLs. No additional recommendations are fabricated for the scanner; any existing score notes and classification are retained. Browser-local basket storage is isolated by account (guest basket remains unchanged; signing in does not migrate it). Cart contents do not sync across devices.
- Serving-first nutrition for confirmed major nutrients, with a manual size control and per-100 toggle on scanner, digital product viewer, basket result cards and saved results. The original raw readings (including vitamins, minerals and other unsupported rows) remain expandable, but non-standard nutrients are not automatically converted. Manual changes are a view-only consumption estimate; they do not change scores, saved originals or aggregate basket weights. Printed per-serving data is not converted twice. Unknown basis/portion remains unknown. No mass-volume conversion is added. Existing basket engine still approximates volume-based scores as documented in its warnings; this patch does not redesign that methodology. Scanner now withholds standardized scores on unknown basis rather than scoring ambiguous amounts as printed; canonical confirmed values are scored using the existing formula/thresholds. Some prior ambiguous scores may therefore disappear or change. This is intentional to avoid misleading scores for small servings.
- Shared dark brown/cream/orange navigation, account views, rounded nutrition cards, compact headings, and expandable raw data and score details. Existing hero images, footer names/links and original CSS remain. No Swiggy branding copied. The scanner and Smart Basket received incremental UI changes, not an entire visual rebuild. Mobile uses a wrapping top navigation to avoid interfering with existing basket bottom controls and camera overlays.

## 5. Missing from supplied code
The upload contains Swiggy OAuth routes, not a NutriBudget/Open Prices implementation, its four modes, or the corresponding templates/scripts. The patch does not invent a budget page or replace unseen code, and does not add a dead budget link. Keep your real NutriBudget files if they exist. If your actual `app.py` or `smart_basket.py` is newer and contains budget routes, do **not** overwrite it with the uploaded snapshot: merge this patch into that version instead. Budget-specific redesign and regression testing require the actual files. No complete Vercel config or image asset folder was supplied, so deployment/static image verification is outstanding.

## 6. Testing report
Executed in the packaging environment:
- Python syntax compilation for modified/new modules: pass.
- Node.js syntax check for basket.js, nutri_upgrade.js and extracted scanner inline JS: pass.
- Jinja parsing for account, navigation, basket and scanner templates: pass (not a real Flask page render).
- `python -m unittest discover -s tests -v`: 10 pure nutrition/scoring tests passed; 2 Flask integration tests skipped because Flask/Werkzeug are not installed and package downloads were unavailable. No live DB or OCR service was tested.

Run on your machine after installing requirements:

```powershell
python -m unittest discover -s tests -v
```

Manual checks before deployment: register, wrong password, duplicate email, change password and test old session, refresh after login, logout, scan as guest, scan as two separate users, try accessing the other user's history URL, repeat the same scan request ID, delete and clear history, reopen a saved scan offline from external nutrition APIs, check per-serving and per-100 toggles with a 30g label, edit serving size without changing the score, check 100ml and 240ml labels, test manual crop, automatic capture, category changes, autocomplete, offline retries, OFF image viewer, basket quantities, aggregate score, and view on phone and desktop. Test your own real NutriBudget separately once its files are available. Do not treat this patch as production-security-audited or regression-certified until these checks pass.
