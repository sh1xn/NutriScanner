# NutriScanner — Avatar and Smart Basket patch

Incremental patch for the uploaded Flask project, not a replacement repository.

## Replace these eight files

- `nutri_accounts.py`
- `schema.sql`
- `templates/account.html`
- `templates/nutri_nav.html`
- `public/static/nutri_upgrade.css`
- `public/static/nutri_upgrade.js`
- `public/static/basket/basket.js`
- `public/static/basket/basketnew.css`

## Add these files

- `public/static/assets/avatars/avatar-01.svg` through `avatar-10.svg` (all ten individually authored vector portraits)
- `tests/test_avatar.py`
- This installation guide (optional).

Keep all other existing files, notably `app.py`, `basket_scoring.py`, `smart_basket.py`, `food_api.py`, `nutri_serving.py`, `alternatives.json`, `templates/basket.html`, food imagery, logos, favicon, existing `.env`, deployment configuration and database. Do not delete the old public/static directory or replace your database with a blank file. No new dependencies are needed.

## Local installation (Windows PowerShell)

1. Stop the running Flask server (Ctrl+C). Back up the project and database. If using SQLite at the existing default path, run from the project root:

```powershell
Copy-Item instance/nutri_accounts.sqlite3 instance/nutri_accounts.backup.sqlite3
```

If the local database is elsewhere, back up that actual file instead. Do not commit database files or backups.

2. Extract the patch ZIP into the project root (the same directory as `app.py`) and approve replacements. Merge folders, do not replace the entire directory. If extracting with PowerShell, substitute your actual ZIP path:

```powershell
Expand-Archive -Path "$HOME\Downloads\NutriScanner_Avatar_Basket_Upgrade.zip" -DestinationPath . -Force
```

3. Use the existing virtual environment and `.env`. Keep the existing database configuration. For local SQLite the previous settings remain `NUTRI_LOCAL_DB=1`, blank `DATABASE_URL`, and `NUTRI_SECURE_COOKIE=0`. Apply the additive migration before starting the updated server:

```powershell
python -m flask --app app init-accounts
python -m unittest discover -s tests -v
python app.py
```

If your dependencies are not already installed, run `python -m pip install -r requirements.txt` first. Hard refresh the browser (Ctrl+F5).

The migration checks whether `ns_users.avatar_id` exists and adds it only if needed. Existing accounts default to `avatar-01`, new accounts use the same default, and all existing fields remain intact. Running the migration repeatedly is safe in the normal sequential CLI workflow. The avatar endpoint requires authentication, CSRF and an allow-listed avatar ID. The browser picker never uploads a photo.

## PostgreSQL / Vercel

Back up the production database before any migration. In a trusted local environment configured with your existing production `DATABASE_URL` (with TLS) and `SECRET_KEY`, run `python -m flask --app app init-accounts` once before deploying the code. Verify that the command targets the intended DB and that your database role has schema migration permission. This uses `ALTER TABLE ns_users ADD COLUMN IF NOT EXISTS avatar_id TEXT NOT NULL DEFAULT 'avatar-01'`. Keep the existing production environment configuration and deploy the new static SVG assets. Do not use SQLite for production accounts on Vercel. Do not commit credentials or backups.

## Changes

- Larger account dropdown, with current avatar and account identity, keyboard-accessible actions, outside-click/Escape dismissal and a responsive avatar selection dialog. Native dialog provides modal focus handling; the menu has an entrance animation.
- Compact profile page, avatar edit affordance, saved scans shortcut, unchanged password and logout forms.
- Prominent score ring; up to four key insights derived from the existing classification data; detailed nutrient totals are expandable.
- Top three contributors plus an Others group, with full breakdowns in disclosure sections; percentages retain the server's precision (small rounding differences are possible).
- Product cards keep their original images and scores, with tags, warnings and expandable serving controls, full nutritional tables, sources and score methodology. Failed products retain retry actions.
- At most three recommendation cards initially; previously analysed alternatives are labelled separately from unverified general suggestions. Original review, suggestions, technical explanations and limitations remain accessible.
- The report's hidden search row no longer occupies space in analysis mode. Catalogue search, basket quantities, retries, API calls and scoring code are not changed. No changes were made to NutriBudget files (none were supplied).

## Testing performed

- Python syntax compilation of changed account backend; JS syntax checks; Jinja template parsing; all ten SVG XML files parse.
- Actual supplied SQLite database was copied into a temporary location (one account, zero saved scans). The exact migration function was executed twice using a SQLite adapter: original user columns, scan rows and authentication counters unchanged, default avatar correct, integrity and foreign-key checks pass. Fresh SQLite schema also initialized twice successfully. Original database was not modified or included in the ZIP.
- All ten existing serving/scoring unit tests passed.
- Chromium fixture test using rendered Jinja account markup, real updated frontend JS/CSS and mocked avatar-save response: dialog selection, visual refresh, Escape, and dropdown/modal/page width at 320, 390 and 1280px passed. Basket report rendered from fixture data generated by the original Python scoring/review functions: original score, top three + Others, all contributors, expandable nutrition, serving controls and responsive widths passed. This was not a live Flask/API test; product and avatar asset loading over HTTP was not exercised in that fixture.
- Flask/Werkzeug dependencies unavailable in the build environment, and package installation was unavailable. Full backend account registration/login/logout, CSRF route, password change, PostgreSQL, camera/Groq/Tesseract, OFF/Swiggy/Open Prices live calls, and physical iOS/Android testing were not performed. Added `tests/test_avatar.py` for local Flask verification. Existing tests remain in your project. Check these locally before deployment.

## Security

The original uploaded `.env` contained credentials. Rotate the exposed Groq key and session secret separately, and update your local/production environment. Rotating the session secret signs existing sessions out, but does not delete accounts or scan history. Neither the `.env` nor the supplied database is included in this patch.
