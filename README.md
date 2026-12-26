# Run for Hope Test Preview

A server-rendered event site with PostgreSQL (SQLite fallback), closed-loop course maps, registration, and separately gated Razorpay test/live checkout. The default test mode and simulator never collect real money or issue valid race entries. Use fictional details in test mode. Live mode requires matching live credentials and an explicit enable flag; see **Live Payments** below.

## Run Locally

Python 3.12 is required. From the project root, use the existing `.venv`, or create one with `uv venv --python 3.12 .venv` if it does not exist. Do not replace an existing environment without checking it first.

```powershell
uv pip install --python .venv/Scripts/python.exe -r demo/requirements.txt
& .venv/Scripts/python.exe -m uvicorn demo.app:app --host 127.0.0.1 --port 8787 --no-access-log
```

Open **http://127.0.0.1:8787**. If the port is already occupied, choose another port in the server command and open that address. Keep the local server bound to loopback. For a disposable public testing site, use the Render setup below; this is not a production registration service.

The [HTML template](docs/wireframe.html) is now server-rendered with Jinja2; open it through the local server, not directly as a file. Restart the server after editing [event config](backend/app/config/event.yaml).

Local secrets belong in `.env`, which is git-ignored along with its variants. [The example](.env.example) contains empty placeholders only. `python-dotenv` loads the root file without overriding existing environment variables. Never commit or share the filled file. On Render, enter secrets directly in the service's Environment settings, not in the repository.

## Local PostgreSQL

[compose.yaml](compose.yaml) runs PostgreSQL 16 in Docker, bound only to `127.0.0.1:55432`. Database: `attur_run_for_hope`; role: `attur`. The randomly generated password is stored privately in the ignored `.env.postgres` file. Do not share that file or print expanded Compose configuration.

First-time setup, after installing Python dependencies:

```powershell
& .venv/Scripts/python.exe scripts/local-postgres.py init
docker compose --env-file .env.postgres up -d --wait --wait-timeout 120 postgres
```

For an existing SQLite database, first start the latest app once using SQLite so its schema is current, then stop the app before migration. Keep it stopped through activation:

```powershell
& .venv/Scripts/python.exe scripts/local-postgres.py migrate --app-stopped
& .venv/Scripts/python.exe scripts/local-postgres.py verify
& .venv/Scripts/python.exe scripts/local-postgres.py activate --app-stopped
```

Migration snapshots SQLite, copies all application tables in a transaction, compares every row including PDFs, and preserves integer sequence high-water marks. It refuses to overwrite a non-empty PostgreSQL target. The original SQLite file remains untouched; snapshots are under `artifacts/backups`, and a counts-only report is under `artifacts/postgres-migration.json`. Verification uses database-independent primary-key ordering. The `verify` command compares against the migration snapshot and is only expected to match before new PostgreSQL writes.

Activation adds only `DATABASE_URL` to `.env`, preserving other settings. Restart the app using the command above; `/api/health` must report `"database":"postgresql"`. PostgreSQL must be running whenever the app starts. With no `DATABASE_URL`, the app uses SQLite. Explicit SQLite paths in tests override the environment. Both `postgresql://` and `postgresql+psycopg://` URLs select Psycopg 3. PostgreSQL transactions use advisory locking for existing write workflows; sequences remain unique but may have gaps after rollbacks.

For subsequent starts, run the Docker `up` command above, then start Uvicorn. To stop the database after stopping the app:

```powershell
docker compose --env-file .env.postgres stop postgres
```

Data lives in the named volume `attur-run-for-hope_postgres-data`, surviving container restarts and recreation. **Never run `docker compose down -v` unless you intend to delete that data.** A volume is not a backup. Create a consistent PostgreSQL custom-format backup while the container is running:

```powershell
& .venv/Scripts/python.exe scripts/local-postgres.py backup
```

The command saves a timestamped dump under `artifacts/backups`, restricts file access to the current account, and checks that `pg_restore` can read its archive catalogue. This is not a restore rehearsal. For recovery, use PostgreSQL 16 `pg_restore --exit-on-error --no-owner --dbname=<empty-recovery-database> <dump>` against a separate empty database, verify its records, then arrange a controlled switch. Do not restore over the active database. Keep encrypted off-device copies according to an approved retention policy; local dumps are not encrypted.

Removing `DATABASE_URL` switches back to the old SQLite state, **not** to a current copy of PostgreSQL. Do not use that as rollback after new PostgreSQL writes without reconciling those records. This local setup does not change Render storage or enable live payments.

Optional PostgreSQL integration tests use temporary isolated schemas and remove only those schemas:

```powershell
& .venv/Scripts/python.exe -c "import os, pytest; os.environ['RUN_POSTGRES_TESTS'] = '1'; raise SystemExit(pytest.main(['demo/test_postgres.py', '-q']))"
```

## Render Free Preview

[render.yaml](render.yaml) defines one **free** Python 3.12.12 web service in Singapore. It serves the website and API together, with SQLite on ephemeral local storage. It does not provision a paid disk, external database or real payment gateway.

1. Put this project in a GitHub, GitLab or Bitbucket repository that Render can access. Include `demo`, `docs`, `backend` (including the licensed PDF font), `frontend/public`, `render.yaml` and `.gitignore`. Public assets and the font are required at startup. Never upload `.venv`, `.env`, database files or actual participant data. A private repository is suitable.
2. Sign in at <https://dashboard.render.com/> directly. Do not share account passwords or API keys in chat.
3. Choose **New > Blueprint**, connect that repository and select its branch. Leave the service root at the repository root.
4. Check that the preview contains only one web service with **Free** selected, then deploy. Automatic deployments are disabled; deploy later changes manually.
5. Once the deploy is live, use the actual `onrender.com` URL shown on the service page. Check `/api/health`, open the website and test a fictional registration through simulated success, failure and cancellation.

For manual **New > Web Service** setup, select Python 3 and Free, set `PYTHON_VERSION=3.12.12`, use `pip install -r demo/requirements.txt` as the build command, and use the exact start command in [render.yaml](render.yaml). Set the health check path to `/api/health`.

Render supplies `RENDER_EXTERNAL_HOSTNAME` automatically. The app accepts that exact `onrender.com` hostname, requires its HTTPS origin for writes, and issues Secure session cookies. The start command does not trust forwarded headers: the public origin comes from deployment configuration, not request headers. Custom domains are not configured by this preview.

Hosted writes share a **60-per-minute** SlowAPI limit across testers. There is no overall registration-count cap. Rate limiting uses process memory, so keep the configured single worker. These are basic demo safeguards, not production authentication or denial-of-service protection. Anyone with the URL can open the demo; use fictional names only.

**Render Free sleeps after 15 minutes of inactivity and may take about a minute to wake up. SQLite data is lost on sleep, restart or redeploy.** The checkout displays this warning. A lost database means old entries and demo bibs may no longer exist; restart the test flow. No backup or durable data retention is promised. See [Render Free limits](https://render.com/docs/free).

Local tests cover Render-style request handling. A live deployment and public URL still require a connected repository and an authenticated Render account.

## Paid Hosted Deployment

The primary deployment is <https://atturrunforhope.onrender.com>. Its separately managed Render service is `atturrunforhope`, in Singapore, with 512 MB RAM / 0.5 CPU compute. The original `track-demo-preview` service and its Free-only [render.yaml](render.yaml) remain separate; do not apply that Blueprint to the paid service.

Use the same Python version, build command, single-worker start command and health path documented above. Automatic deployments remain off. The paid database is `atturrunforhope-db`: PostgreSQL 16, Singapore, 256 MB RAM / 0.1 CPU, 1 GB storage, with storage autoscaling and high availability disabled. Base monthly pricing is USD 7 web + USD 6 database + USD 0.30 storage = **USD 13.30**, before taxes, currency/card fees and metered usage. The Hobby workspace does not require a paid workspace upgrade.

Set `DATABASE_URL` privately in the web service's Environment settings to this database's **internal** connection URL. Never put it in source, logs or chat. Deploy the PostgreSQL-capable revision and verify `/api/health` reports `"database":"postgresql"`; merely creating a database does not connect the application. The hosted database starts empty by choice: local test registrations and backups stay local. Keep external database access disabled when only Render's private network needs access.

Paid web compute does not make the application's local filesystem durable. Registration records and generated PDFs are durable only when stored in the connected PostgreSQL database. Verify persistence across a web-service restart and review Render's backups/recovery settings; keep independent encrypted backups and rehearse recovery before real participant use. Do not remove `DATABASE_URL` or roll back to SQLite-only code after PostgreSQL receives writes. The old SQLite state is not a current copy of PostgreSQL.

On the Hobby workspace, Render's paid database provides a three-day point-in-time recovery window once initialization finishes. **Recovery > Create export** creates an on-demand logical snapshot retained by Render for at least seven days; this is not a scheduled daily export. Download completed exports into private, Git-ignored `artifacts/backups`, restrict their file permissions, and keep an encrypted off-device copy under an approved retention policy. Local archives are not encrypted automatically.

Verify an export before relying on it: extract the `.dir.tar.gz` in a temporary location (Linux handles Render's timestamp directory names), inspect its catalogue with `pg_restore --list`, then restore into a separate empty PostgreSQL database using `pg_restore --exit-on-error --no-owner --no-acl`. Compare all application tables, record counts and sequence state, and retain a checksum/verification report. Never restore over the active hosted or local database. A downloaded archive containing only an empty `public` schema is not an application backup; request a fresh export after database initialization. Remove only the temporary verification database after successful checks.

Admin credentials and Razorpay configuration are separate from the infrastructure upgrade. Upgrading hosting alone does not activate payments. Keep the old preview's test webhook separate from the primary site's live webhook; never copy live credentials into the old preview.

## Try The Checkout

1. Choose a lane, enter a fictional name and a 10-digit Indian mobile number, select a shirt size, and acknowledge the demo notice.
2. Select **Try demo checkout**. The server saves an entry and a pending simulated payment.
3. Choose **Simulate success**, **Simulate failure**, or **Cancel demo payment**. No card, UPI ID, gateway keys or actual payment details are requested.
4. Success produces a visibly prefixed `DEMO-` bib. Failure/cancellation never produces a bib. Every result remains labelled as a simulation.
5. Close/reopen a pending checkout, or use **Resume demo** in the saved-entry list. Reload to see persistence. Completed simulations cannot be changed; start another demo to try a different outcome.

Category prices are **3K: INR 250** and **7K: INR 300**, controlled by `categories[].fee_inr` in YAML for both checkout paths. Test payments are not valid race entries; live checkout is separately gated below. Shirt sizes are the even-numbered sizes **28 through 50**. The browser collects ten mobile digits; the API requires `+91` followed by a valid ten-digit Indian mobile number. Client-supplied amounts are rejected. Event facts are read from validated YAML and supplied to the server-rendered page and `/api/event`; the browser's branding translations use that same config.

## Branding And Content

[Event config](backend/app/config/event.yaml) owns event names, organiser identity, bilingual logo alternatives, named contacts, Instagram links and route configuration. [Pydantic models](backend/app/config/models.py) validate phone/display-number agreement, URLs, coordinates, water-station distances and required local asset paths before startup. Kalpaganur remains in the venue and affiliate addresses.

Public views: `/`, `/about`, `/contact`, `/terms`, `/privacy`, `/refund`, `/pricing` and `/volunteer`. Confirmed event rules, prizes and cancellation/no-refund terms are published; the association profile and operational privacy-retention details still await organizer confirmation. Named contact links use `tel:` and WhatsApp with the configured event name. The language control translates event/organiser branding, not the whole interface.

The v2 package at `inputs/inputs_1` had misleading filenames and no actual event YAML or 3K GeoJSON. With approval, config uses the supplied prompt, medal captions are marked drafts, and 3K GeoJSON is reconstructed from the GPX track and waypoints. Originals remain untouched. [Asset builder](scripts/build-public-assets.py) uses this verified mapping:

| Input | Actual asset |
| --- | --- |
| `README (1).md` | 3K GPX |
| `CLAUDE_CODE_PROMPT (1).md` | 7K GPX |
| `event.update (1).yaml` | 7K GeoJSON |
| `3k.gpx` / `7k (1).gpx` | Medal JPG / WebP |
| `logo-32 (1).png` | Original 1024px association logo |
| `finisher-medal.webp` / `association-logo (1).png` | 512px / 192px logos |
| `favicon (1).ico` / `finisher-medal.jpg` | 180px / 32px logos |
| `logo-512 (1).png` | ICO favicon |

The builder validates GPX/GeoJSON coordinate agreement and loop closure, preserves the current canonical logo, and generates logo sizes, responsive medal copies, the manifest and 1200x630 logo/title/medal social image. To replace only branding, run `scripts/build-public-assets.py --brand-only --logo-source "path/to/logo.jpeg"` with the project Python interpreter. This leaves routes and medals unchanged. The canonical logo and generated sizes use the organiser-supplied gold association artwork from December 18, 2026:

```powershell
& .venv/Scripts/python.exe scripts/build-public-assets.py
```

When the input package is absent, the builder can use the existing root routes and public originals. Render serves already-generated assets. Rebuild after changing event branding, then include generated files in deployment. The original logo is not recoloured or re-encoded.

### Verify Before Publishing

- Confirm Tamil event/association wording and logo alternatives.
- Confirm Tamil medal wording, draft caption and eligibility. The supplied medal image says **2027**, while the configured event is in **2026**; the preview visibly discloses this mismatch.
- Official Instagram: `https://www.instagram.com/ak_aura26/`. Event announcements: `https://whatsapp.com/channel/0029VbEFGYQ1XqubJbDyAC21`. Both are highlighted in a gold announcement band with the existing mascot below the homepage header, and repeated in the contact section and footer. No static participant counter or automatic 1,500-entry cutoff is added.
- Confirm school-ground venue coordinates and course start/finish locations with the organiser.
- Confirm the association's legal name against Razorpay KYC before any real payment integration.
- Supply the start time, registration dates, inclusions and approved legal policies; reconfirm category fees before opening real registration.
- TODO: supply an updated `assets/poster.jpg`. The old event-title poster is not displayed.

## Local Data

Storage uses PostgreSQL when `DATABASE_URL` is configured, otherwise SQLite creates `demo.sqlite3` outside the public directory. Simulator tables retain fictional name, phone, category, shirt size and outcome. The separate payment tables retain participant details, persisted payment mode, email, provider order/payment IDs, webhook event IDs/body hashes, refunds, bib sequence and confirmation jobs/PDFs. Name, email and phone prefill Razorpay checkout. No card details or gateway secrets are stored in the database. Application webhook logs contain only event types and outcomes. Startup adds missing columns without deleting records; older rows retain their historical values.

A random httpOnly, SameSite browser cookie scopes entry access. Its lifetime is 24 hours; expiry removes access, not the underlying database records. The cookie is not Secure on loopback HTTP and is Secure when the Render hostname is configured. This is not production authentication.

**Clear my demo entries** deletes simulator records only in test mode. Starting another registration resets the checkout form, not saved payment records. Deleting the SQLite file does not reset PostgreSQL. Back up the active database before any intentional reset. Database files, backups, `.venv`, `.env` and bytecode are git-ignored. Use fictional participant data in local tests and previews.

The simulator shows the latest 10 session entries. Request keys, serialized database writes and unique constraints prevent duplicate order creation, webhook processing and bib assignment while the database exists. Simulator entries never verify real payment or race registration. No overall participant cap is imposed.

## Administrator Access

Open **http://127.0.0.1:8787/admin**. Access is disabled until a valid `ADMIN_PASSWORD_HASH` is configured. There is no default password, public signup or password-reset endpoint.

Generate a cryptographically random 43-character password locally:

```powershell
& .venv/Scripts/python.exe scripts/configure-admin.py
```

The setup command preserves other `.env` settings and adds an Argon2id hash, not a plaintext password. It writes the generated password to `.env.admin-credentials.json`, outside the public directory and ignored by Git. On Windows this file is restricted to the current account; on other systems it is created with mode 0600. Open it privately, put the password in a password manager, then delete the temporary credentials file. Never paste its contents into chat, tickets, source control or email. Restart the server after setup. Environment variables take precedence over `.env`.

For an intentional password reset, run the same command with `--rotate` and restart **all** app instances. This invalidates old sessions. The command otherwise refuses to replace existing credentials. To disable admin access, set `ADMIN_PASSWORD_HASH` to an empty value and restart. On Render, enter only the generated hash in the service's private Environment settings and redeploy/restart; never upload the credentials file. These local admin changes are not deployed automatically.

For a separate hosted password without changing local credentials, run:

```powershell
& .venv/Scripts/python.exe scripts/configure-admin.py --hosted
```

This creates `.env.hosted-admin` containing only `ADMIN_PASSWORD_HASH`, and `.env.hosted-admin-credentials.json` containing the private password. Both files are Git-ignored and restricted to the current account. Use Render **Environment > Edit > Add variable options > Import from .env > Choose a file** to import only `.env.hosted-admin`, then save and deploy. Do not upload either file through **Secret Files**, and never upload the password JSON. Existing `DATABASE_URL` and `PYTHON_VERSION` must remain unchanged. The hosted login is <https://atturrunforhope.onrender.com/admin>; move its password to your password manager and keep credential files closed when sharing editor context. Use `--hosted --rotate` only for an intentional hosted-password reset.

The workspace combines mode-labelled Razorpay live/test, simulator and admin-recorded cash entries. It includes participant name, phone, email where collected, address, category, shirt size, amount, status, registration number, bib, registration time, provider references, refunded amount, and confirmation email/PDF state. Search names, contacts, registration numbers, bibs, school/group names, receipt references and addresses; filter by source, category, payment status and shirt size. Historical records may have blank phone/address fields or letter-based sizes. Admins can record cash batches, correct participant details and permanently delete eligible unpaid entries. There are no refund or manual online-payment confirmation commands.

**Delete selected** permanently removes explicitly selected eligible entries from the current page (up to 100). Review the names and type `DELETE` in the confirmation dialog. Selection is cleared on refresh, filtering, paging and session expiry; there is no automatic duplicate detection or all-results deletion. Only pending/failed/cancelled entries without an issued number, BIB history, payment/receipt or confirmation history are eligible, including entries linked to Razorpay orders. Cash, paid, refunded and order-creation entries are protected. Deletion does not cancel a Razorpay order: a retry or late payment after deletion requires manual reconciliation in Razorpay and will not restore the registration or issue a BIB. Protected rows show the reason. The server rechecks eligibility, status and revision under the payment/allocation transaction lock and rejects the entire batch if any selected entry is missing, changed or protected. Simulator payment rows are removed with their eligible registration; issued numbers are never removed or reused by deletion. A minimal audit record retains the ID, source, status, revision, payment mode, Razorpay order ID, timestamp and administrator credential fingerprint, not participant values. No undo is available.

**Public registration deadline:** Monday, 21 December 2026 at 7:22 PM IST (`2026-12-21T13:52:00Z`), configured in `backend/app/config/event.yaml`. Public registration creation, retry and correction are rejected at or after the deadline using server time, including a recheck under the write lock. Admin cash registration remains available. Already-started payments can still be confirmed by webhook; status checks and issued BIB downloads remain available. The public page shows a pausable deadline/WhatsApp ticker, switches to organiser telephone links when closed, and synchronizes its timer with `/api/payments/config` instead of trusting the visitor's clock. No scheduled deployment or cron job is required. This does not cancel existing Razorpay orders.

**Export Excel** downloads a genuine `.xlsx` workbook containing all matching records, not just the current page, up to 10,000 rows. Narrow the filters for larger datasets. Phone numbers remain text and participant input cannot become spreadsheet formulas. Exports contain personal information: restrict access, keep them off public/shared folders and delete them according to the organiser's retention policy. Exports are not encrypted by this app.

**Export T-shirt list** downloads `tshirt-printing.xlsx` for the printing vendor with exactly three columns: **T-shirt printing name**, **T-shirt size**, and **Registration number**. It follows the current dashboard filters across all pages (up to 10,000 rows), but includes only paid cash entries and confirmed live Razorpay entries with issued registration numbers. Test, simulator, pending, failed and refunded entries are excluded. Rows are sorted by registration number; names retain their exact case, spaces and Unicode, and formula-like names remain literal text. Missing historical printing names stay blank rather than being replaced with the participant's name. No contact, birth-date, payment or differently-abled information is included. The original full Excel export remains available. Share the vendor file only with the intended vendor and retain it only as needed for printing.

**Export contacts** downloads `paid-contacts.xlsx` with exactly **Participant name** and **Contact number**, using the participant's registered name and phone/WhatsApp number. It includes only paid cash entries and confirmed live Razorpay payments, excluding test, simulator, pending, failed and partially or fully refunded entries. Current dashboard filters apply across all pages, up to 10,000 rows, sorted by participant name. A missing historical registration number does not exclude an otherwise paid participant; blank historical contact numbers stay blank. Each participant remains a separate row, including shared family/group contact numbers. Names and phone numbers are literal text, preserving country-code prefixes and preventing spreadsheet formulas. Keep this personal-data export restricted to authorised organisers; the T-shirt vendor export still contains no contact details.

Security controls include Argon2id password hashing, hashed opaque session tokens stored server-side, HttpOnly/SameSite=Strict cookies, hosted Secure cookies, 15-minute idle and 8-hour absolute expiry, server-side logout, password-rotation invalidation, strict same-origin login/logout/export checks, CSRF tokens, parameterized queries, escaped participant text, no-store responses, anti-framing and a self-only admin Content Security Policy. Participant data and credentials are not put in browser localStorage. Administrator logs contain actions/counts, not passwords or participant details.

Login attempts are limited to five per connection IP and twenty total in 15 minutes, including successful attempts. Counters persist in the active database across normal local process restarts; waiting 15 minutes restores access. The limiter deliberately ignores untrusted forwarded-IP headers. Behind Render's proxy, testers may share the same connection-IP limit. A global limit also lets an attacker temporarily deny new logins; it is not a replacement for upstream abuse protection.

**Before public use with real participant data:** require HTTPS and an MFA-protected identity-aware proxy or equivalent managed administrator identity, add edge rate limits, durable storage/backups, monitoring and access review, and obtain an independent security review. This is one shared administrator account, not individual administrator roles or an "unbreakable" system. Keep the single-worker configuration. Render Free's ephemeral SQLite also loses sessions, counters and registrations when its filesystem is replaced. Live payment activation does not implement MFA, individual roles or an independent security review.

Admin backend tests cover authentication, origin/CSRF rejection, idle/absolute expiry, password rotation, persistent throttling, hosted cookies/headers, filtered exports, formula injection and fail-closed configuration. The browser test uses synthetic API fixtures to check login, filtering, details, literal HTML-like names, downloads, logout, expired-session cleanup and mobile/desktop layout. Screenshots are under `artifacts/admin`.

## Public Languages

Checkout shows a compact Terms & Conditions link instead of the full rules inline. It opens a scrollable native dialog containing the unchanged rules, declarations and single required acceptance checkbox; Escape/close restores focus, and starting another registration clears consent. Missing consent opens the dialog when the other fields are valid. Both English and Tamil are supported.

The course map has separate fit-route and expand/collapse controls. Expansion opens a full-window dialog with both route choices and zoom controls; Escape restores the original map location and focus. Original route geometry is unchanged. The canvas runner uses the shared expressive-eyed mascot, aligns with the painted start/finish stripes, and finishes through a split ribbon with localized visual cheers and a brief confetti burst. Reduced motion suppresses the moving runner/celebration. Playwright interaction and canvas-pixel evidence is saved under `artifacts/usability`.

After server-verified payment confirmation, the public checkout shows a success message, the existing T-shirt/registration number, one of ten original running quotes, and a countdown to the configured event start. Quote selection is random per registration and saved in that browser; refreshes and language changes keep the same quote. A brief confetti burst runs once per registration per browser session, except with reduced motion enabled. Pending, failed and refunded states never show the success panel. Both countdowns clamp to zero and switch to race-day text at the start; no payment or numbering logic changes.

The public English/Tamil switch covers navigation, rules, consent, privacy/refund/pricing pages, forms, validation, checkout states, route checkpoints, map controls and elevation labels. The selection is stored as `event-language` and survives navigation/reloads. Site-owned text and accessible labels are translated through `docs/i18n/ta.js` and reversible bindings in `docs/site-content.js`; participant inputs, exact printing names, identifiers, API values and route data are never translated. Dynamic content is localized as it is added. Update the translation catalog when changing English copy; browser coverage scans all public pages and tests asynchronous checkout/map updates and both language directions.

Razorpay receives its documented `config.display.language` value (`tam` or `en`) when a checkout opens. Provider language configuration is verified with a mock, not a real payment. Both test and live pages have Tamil coverage. Third-party street-map image labels, original artwork and generated PDF/email documents are outside this page switch. Tamil wording should receive an organizer/native-speaker review.

## Event Day Collection And Attendance

Organisers use the separate `/organiser` page, not `/admin`. Its passphrase, sessions, cookies, CSRF tokens and login throttling are independent of administrator access. Organiser credentials cannot access registration editing, exports, cash registration or deletion. Do not share the admin password with collection volunteers.

Choose a separate memorable passphrase (8-256 characters) privately in the terminal:

```powershell
& .venv/Scripts/python.exe scripts/configure-admin.py --organiser --hosted
```

Only an Argon2id `ORGANISER_PASSWORD_HASH` is stored in the private `.env.hosted-organiser` file; no plaintext passphrase is saved. Import that file privately into the Render service environment and deploy, retaining all existing settings. Omit `--hosted` for local `.env` setup. Use `--rotate` for an intentional change; deploying the new hash invalidates old organiser sessions without changing admin access. Never paste passwords or environment files into chat or commit them. Without a valid hash, organiser access is disabled. Sign-in is rate-limited; sessions expire after 15 minutes idle or 8 hours absolute.

Search by **Mobile number** using the exact 10-digit Indian number, optionally prefixed with `+91`. All eligible participants sharing that number are listed with their issued T-shirt/registration number, participant name and T-shirt printing name. A single match also opens participant details. Alternatively, enter exactly the last four digits of the issued number, including leading zeros: `0813` finds `AK 260813` (and the legacy unspaced format). Leave both search fields empty to list eligible participants. Filter by category, T-shirts given/pending, goodies given/pending and attended/not attended. All entered filters combine; **Clear filters** resets them. The list is paginated. Summary counts show given and pending for the chosen category, independent of list status/number/mobile filters. Only paid cash and confirmed live online participants with issued numbers are eligible; simulator entries, test payments, unpaid entries and refunded entries are excluded.

Update **T-shirt**, **Goodies** and **Attendance** directly in each list row, then select that row's **Save**. **Cancel** discards the row's unsaved changes. Only one row is edited at a time; save or cancel before changing filters, pages or participants. Mobile rows keep the participant's identity and controls together without horizontal scrolling. The details button and four-digit lookup still open the fuller participant view with printing name, phone and saved timestamps, where **Save statuses** remains available. All three statuses are independent; collection does not automatically mark attendance. **Clear filters** resets the lookup and list. Saved timestamps display in IST; totals and filtered rows refresh after saving or a new lookup. Use **Find / refresh** to pick up other volunteers' changes.

Uncheck a status and save to correct a mistake. Changes and corrections are audited with previous/new timestamps and the authenticated credential fingerprint; a shared organiser credential does not identify individual volunteers. Existing statuses remain in `admin_event_day`, separately from payments and participant details. Competing or stale edits return a conflict and require another lookup. After a network error, look up the participant again before retrying because the first save may have reached the server. Event-day data is not added to public search responses or the existing registration exports.

## Admin Location Filters

The admin registration list has **District** and **State / UT (PIN)** filters. Both combine with search, source, category, payment status, T-shirt size and differently-abled filters. The location summary counts **all registrations matching these filters**, including pending, failed, test and simulator records unless excluded by a filter. Counts cover the complete matching result, not just the current page. **Location breakdown** shows registrations per district and state/UT. District groups ignore case and surrounding spaces; spelling variants are not guessed or merged. The district total counts distinct recorded district names, not verified administrative boundaries.

State/UT is inferred from the exact recorded six-digit PIN using a bundled [GeoNames India postal-code reference](https://download.geonames.org/export/zip/IN.zip), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The snapshot contains 19,206 unambiguous PIN mappings; 32 ambiguous/unclassified PINs are excluded. Blank, unmatched or ambiguous PINs appear as **Unknown**, which is shown separately and excluded from the known-state total. Blank districts are also Unknown. This is a postal-reference classification, not verification of a participant's residence; source coverage, historic administrative names and incorrectly entered PINs can affect results. Participant-supplied districts are not overwritten by postal data.

No participant data is sent to GeoNames. The bundled JSON records its source URL, retrieval date, source SHA-256 and excluded PINs. It is loaded into the separate `admin_postal_states` reference table on first startup inside the existing serialized transaction; existing participant/payment records are untouched. Repeat startup leaves the populated reference table intact. Full Excel exports respect both filters and include **State / UT (PIN reference)**; the privacy-limited contact and T-shirt exports retain their existing columns.

To regenerate the bundled reference, download the source ZIP and run `python scripts/build-postal-states.py path/to/IN.zip`. The generator checks sample mappings and minimum coverage before writing the JSON. Deploying a changed reference to an already populated database requires a separately reviewed reference-table refresh; merely replacing the file does not rewrite database rows.

## Cash Registrations And Numbers

**On-the-spot cash** in `/admin` is a separate minimal-entry option: only player name, exact T-shirt name, category (3K/7K), and Indian mobile number, plus **Cash received in full**. It uses configured category fees, immediately saves `PAID_CASH`, generates an `ONSPOT-<request UUID>` receipt reference, and displays the shared AK registration number. **Next player** starts a fresh entry. No Razorpay call, automatic message, or email is made. Existing full cash/CSV registration remains available.

This minimal workflow is an explicit exception to the full information/acknowledgement requirements below. Email, shirt size, address, DOB, division and policy acceptance remain blank; acknowledgement flags are false and the optional disability declaration remains unknown. Age/prize eligibility cannot be computed; organisers must verify age eligibility and any required guardian/participant consent at the desk. Recording a T-shirt name does not override the existing late-registration no-personalised-printing policy. Existing full edit requires the missing details and actual confirmations before saving.

`POST /api/admin/on-spot-registrations` requires admin authentication, same-origin and CSRF protection. Saves use the existing database write lock and number allocator, including gap recovery and reserved-number protection. Repeating the same request UUID/payload returns the same entry; changed details with that UUID are rejected. After an uncertain response the dialog retains the original request and offers **Retry same registration**, including after closing/reopening the dialog in the same page. Reloading the page discards this in-memory retry state: search for the entry before starting another registration. A new request UUID is a new player; this is not identity-based duplicate detection. Quick entries appear in the normal admin/organiser lists and paid exports, with missing fields left blank.

Numbers **AK 260009**, **AK 260023** and **AK 260139** are reserved and skipped by automatic allocation for online, individual cash and school-batch registrations. Existing issued numbers and idempotent retries remain unchanged. Reserved numbers are not assigned automatically or made available through the participant-edit form.

Online test and organizer cash registrations require a separate `tshirt_name`, `date_of_birth` (`YYYY-MM-DD`), `prize_division` (`boys`/`girls`), and explicit `rules_acknowledged`, `no_refund_acknowledged`, `instagram_confirmed`, and `whatsapp_confirmed` values. **3K participation is open to all ages, with competitive prizes restricted to under-15s. 7K is for ages 15 and above.** Ages are measured on 27 December 2026; under-18 participants also require `guardian_consent`. Admin details and Excel exports show race-day age and competitive-prize age eligibility, subject to prize verification. T-shirt printing names preserve case, Unicode and spacing exactly; blank, control-character and over-120-character names are rejected, not transformed. T-shirt colours will identify age groups; no colour assignments have been supplied. The phone field is the participant/guardian's active WhatsApp contact. WhatsApp and Instagram are self-confirmations, not account verification.

Online registration reopens on **Wednesday, 23 December 2026, from 1:00 PM until 7:00 PM IST** (07:30-13:30 UTC, closing instant excluded). The server enforces both boundaries; an already-open page refreshes availability at opening and closes at the deadline. Admin cash entry and confirmation of existing payments remain available outside the online window. Earlier issued numbers and registrations are unchanged.

Registrations created from **23 December 2026, 00:00 IST**, including cash entries, include a T-shirt **without personalised name printing** because of the limited production time. The original registration timestamp determines this, not the payment-confirmation date. The public ticker, pre-payment notice and rules explain the restriction in English and Tamil; affected booking confirmations, PDFs, HTML emails and admin cash WhatsApp drafts repeat the notice. Earlier registrations do not receive the restriction. Names remain recorded for participant identification. WhatsApp links prepare drafts and do not send automatically.

Policy version `2026-12-22-r3` and acknowledgement time are stored for new entries. Existing acceptance records are not rewritten during migration. The admin edit form clears confirmations for older rules versions and requires fresh participant confirmations; ordinary corrections under the same rules preserve the existing acceptance timestamp. Additive migrations leave missing historical fields blank/false, never invent consent. No Aadhaar data is collected: original or digital evidence is presented privately at prize verification only. The public simulator remains a fictional checkout exercise, not an actual registration.

The confirmed start is **27 December 2026 at 6:00 AM IST** (`2026-12-27T06:00:00+05:30`) at Govt. Higher Secondary School, Kalpaganur. Public time labels derive from the event configuration; the countdown and structured event metadata use the timezone-qualified timestamp. The live countdown clamps to zero at the start. Special recognition gifts are offered separately to participants over 60 and participants with disabilities, regardless of placing; satisfying both conditions is not required. Registration offers a voluntary differently-abled self-declaration for special-prize planning; no medical details or proof are requested.

The optional `is_differently_abled` boolean is separate from required rules acceptance. Public registration, admin cash entry and participant edits support it. Historical/omitted responses stay **Not recorded** (`null`), not an inferred negative; unchecked new responses are **Not selected**. Protected admin details, filters and Excel exports show the response. The paid opt-in count covers all matching filtered records, not just the current page: paid cash and confirmed live online entries only, excluding simulator/test, unpaid, failed and refunded entries. It does not award prizes automatically. The response is not included in public confirmation, provider requests or WhatsApp drafts.

Published Boys/Girls awards are separate for each category: 3K INR 5,000 / 3,500 / 2,000; 7K INR 7,000 / 5,000 / 3,000. Each division's places 4-10 receive Special Prizes and 11-20 Gifts, without invented cash values. No-refund terms preserve mandatory legal rights and duplicate/erroneous collection corrections. Provider refund reconciliation remains operational. Cancellation/postponement does not remove the organizer's obligation to supply promised items/benefits. Phone, SMS/WhatsApp and official Instagram communications are organizer obligations, not newly implemented messaging integrations. Medical/ambulance support is stated as Sundaram Hospital. Route data, assets and map presentation are unchanged.

In `/admin`, choose **Cash registration**. Enter the school/group name and a unique cash receipt reference. For one player, fill the form; for a school list, choose **School list (CSV)**, download the template and upload a UTF-8 CSV with up to 100 players. Preview the list and total, confirm **Cash received in full**, then choose **Record paid cash**. A 50-player school batch requires one receipt and one save, not 50 online payments. Amounts use the configured category fees: 3K INR 250 and 7K INR 300. Discounts, partial payments and payment-method conversions are not supported.

The template columns are `name,email,phone,category,shirt_size,area_name,post,taluk,district,pincode,tshirt_name,date_of_birth,prize_division,rules_acknowledged,no_refund_acknowledged,instagram_confirmed,whatsapp_confirmed,guardian_consent`. Use `true`/`false` in confirmation columns; the first four must be `true`, and guardian consent must be `true` for under-18s. Record actual participant declarations, not assumed consent. Email is optional for cash entries; a parent/school contact number may be shared across players. Other fields are required. Use `3k`/`7k`, even shirt sizes 28-50, and a ten-digit Indian WhatsApp number (optionally prefixed with `+91`). PIN codes must have six digits and cannot start with zero; this checks format, not a postal-address registry. CSV files are limited to 256 KB and 100 players per batch, not an event-wide participant limit. A bad row prevents the entire save. Identical participant rows are rejected.

Cash registration does not contact Razorpay. Entries are explicitly marked **PAID_CASH / Paid by cash**, with group and receipt details in admin search and Excel exports. Cash confirmation is the administrator's assertion that payment was received, not a verified bank transaction. Retrying the same batch is idempotent, and a receipt cannot be recorded twice. A new receipt with a new request is a separate batch; there is no universal identity-based duplicate check. Cash entries do not generate Razorpay TEST bibs or send confirmation emails automatically.

The current CSV template appends optional `is_differently_abled`: use `true` only for a voluntary participant declaration, `false` for not selected, or leave blank for not recorded. Older templates without this column remain accepted.

In admin rows and details, **Send confirmation on WhatsApp** opens a prefilled draft for each paid cash entry with a valid WhatsApp number and issued registration number. The organiser must review and send it manually. The draft includes name, number, category, cash amount and configured event date/time/venue, never the self-declaration, DOB or address. Nothing is sent automatically and the website does not track delivery or mark a message as sent. This action is not on public registration and is not offered for online/unpaid entries.

Runner numbers use **AK 260001, AK 260002** format, including the space after AK. New online test/live registrations receive a number only when a verified captured-payment webhook confirms the entry, not when Checkout opens or its browser callback runs. Pending, failed and abandoned attempts keep their registration UUID as a reference and consume no runner number. Cash entries receive numbers immediately when the organiser records payment. The unassigned artwork preview displays **AK 260000**; it is not an allocated number. Admin single entries, school batches and verified online payments share the same database-backed allocator and transaction lock; admins cannot supply or edit the number. Duplicate or late capture events reuse the existing number. Startup backfill is restricted to confirmed/paid-cash entries, so restarting does not number unpaid attempts.

Every previously issued number remains attached to its original entry, including older unpaid registrations and refunded entries. No issued number is reclaimed, renumbered or freed by this change. Database unique indexes reject duplicate codes, including variants with the space removed. Allocation skips reserved and occupied codes; it never uses a browser counter or resets the sequence on deployment. Following the December database outage, future registrations fill all unused printed-number gaps in ascending order starting at **AK 260001**, then continue above the highest issued code. Reserved numbers remain excluded, including during startup backfill. Printed numbers are independent of internal auto-increment IDs, so sequence jumps or rolled-back allocations do not force new printed-number gaps. The allocator checks the entire number table under the existing transaction lock, including legacy codes without spaces and legacy rows whose blank code implies their original ID-based number. Number rows must be retained even when a registration is no longer paid. Numbers alone are **not proof of current payment status** and do not replace TEST/DEMO bib validity labels. Issued numbers appear in online status, admin details, cash results, exports and confirmation PDFs/emails. Simulator records keep their DEMO identifiers and do not consume this allocator. Existing PDFs are not rewritten.

Open participant details and choose **Edit participant** to correct name, email, phone, address or T-shirt size. Paid 3K entries can also be upgraded to 7K after collecting the fee difference in cash. Select **7K**, enter a unique **Upgrade cash receipt reference**, confirm the participant requested 7K and the full difference was received, then save. At current fees the difference is INR 50 (INR 250 to INR 300); the server calculates it from the configured 7K fee and original recorded payment. Participants must be at least 15 on race day, with guardian consent where required. Pending, failed, refunded and test online entries cannot be upgraded; 7K-to-3K downgrades are not supported.

Upgrades retain the issued registration/BIB number, original payment amount/method, Razorpay order/payment references and cash-batch receipt. Separate `upgrade_cash_paise`, `upgrade_receipt_reference` and `upgraded_at` fields record the top-up; admin details and Excel show original payment, upgrade cash and combined total. The original amount remains the basis for Razorpay capture/refund reconciliation. Refunding the original online payment invalidates the entry but does not silently refund or remove its separately recorded cash top-up. No new online order is created and there is no automatic refund or email resend. Existing entries migrate with zero top-up and blank upgrade metadata, without renumbering.

Stale concurrent edits and duplicate upgrade receipts are rejected. Historical entries need missing required contact/address fields filled before saving. Cash creation, category upgrades and corrections have a database audit trail of action, record ID, changed field names, timestamp and administrator credential fingerprint, without duplicating participant values. Existing sent emails cannot be recalled; a corrected online bib PDF is regenerated on the next owner status check, with the current category and payment breakdown. A revision guard prevents an older render from restoring a stale PDF during an edit.

**These changes do not activate live Razorpay.** A Free preview using SQLite can lose cash records and the numbering sequence on restart/redeploy. Use connected PostgreSQL for durable storage, verify backups and recovery, and complete the approved event details and live-payment launch requirements before actual school payments. Only use fictional data while evaluating this preview.

## Course Maps

The **Know the course** section highlights the selected 3K or 7K route and shows the other route faintly. GeoJSON supplies the course lines, start/finish, kilometre points, water stations, distance and elevation gain. Elevation strips use the supplied track heights and Leaflet distance calculations, with configured water-station markers. Selecting a race lane also selects its map; browsing maps does not change the registration form.

- 3K: [GeoJSON](3k.geojson), [GPX](3k.gpx); measured 3.40 km, elevation gain 33 m, water at 1.7 km.
- 7K: [GeoJSON](7k.geojson), [GPX](7k.gpx); measured 7.33 km, elevation gain 67 m, water at 2.5/5.0 km.

Both courses close at their configured `start_finish` point. Maps use one combined flag per course, direction arrows follow the coordinate order, and measured distance labels come from `distance_m`. The category labels remain 3K/7K. Profiles use the supplied elevations.

Root and public route files now contain the supplied v2 loops, replacing v1 routes with separate endpoints. The download endpoint serves only the four allowlisted public GPX/GeoJSON files. No other project files are exposed by this endpoint.

The map uses pinned Leaflet 1.9.4 from unpkg, with integrity checks, and attributed OpenStreetMap tiles. The fit control uses a pinned Lucide icon. Map JavaScript and tiles load as the section approaches the viewport. An internet connection is needed for the map assets; course details remain available if the map library fails. Public GPX/GeoJSON download controls have been removed; original files and the allowlisted route endpoint are retained for the maps and existing integrations. HTTP hosting is required. Course metadata is displayed as supplied, not as certification of the route or a replacement for organiser instructions.

The public footer does not link to internal design/research documents. The root static mount serves browser asset types only: Markdown, raw HTML templates and the API schema are not public endpoints. Rendered public pages and the authenticated admin application remain available. Development-only About/pledge placeholders and preview-only fallback text are removed; participant-facing safety, legal and medal-artwork caveats remain.

After pushing an update, use **Manual Deploy > Deploy latest commit** on Render's `atturrunforhope` service. Automatic deploys are disabled. Verify PostgreSQL health after deployment. The separate `track-demo-preview` service remains unchanged unless explicitly deployed; its ephemeral SQLite data can be lost on redeploy.

OpenStreetMap requires browser tile requests to include an accurate Referer. The app uses `Referrer-Policy: strict-origin-when-cross-origin`, which sends only the site origin to cross-site tile servers, not the page path or query. Do not replace it with `no-referrer`: that violates the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/) and can produce blocked map images. Normal browser tile caching remains enabled.

## Mascot

**Hope** is an original smiling relay baton with a green sprout, running shoes and a welcoming wave. The message is "Pass hope forward": community care and drug-free living, without stigma. The editable original is [mascot.svg](docs/mascot.svg); its name and supporting copy live in [the i18n resource](docs/i18n/en.js). It appears beside the desktop start line, in the pledge section, and in the demo checkout.

## Verification

```powershell
& .venv/Scripts/python.exe -m pytest demo -q
& .venv/Scripts/python.exe scripts/audit-secrets.py
npm ci
npx playwright install chromium
npm test
npm run build
npm run test:e2e
```

Start the local server before Playwright. Set `PREVIEW_URL` to test a different local port. `npm run build` checks static JavaScript syntax; this server-rendered prototype has no Vite bundle or frontend compilation step.

Backend checks cover simulator safeguards, closed loops, medal files, signed raw-body validation, server-owned amounts, duplicate and out-of-order events, refunds, session ownership and TEST PDFs. Vitest checks profiles. Playwright covers public branding, simulator persistence, both viewport sizes and the rule that an SDK callback alone cannot show confirmation.

Current screenshots are under `artifacts/v2/390` and `artifacts/v2/1440`, including the medal. Route/profile snapshots hide the fixed navigation overlay. `artifacts/v2/confirmed-test-bib.pdf` and its rendered previews come from signed synthetic webhook fixtures, **not a payment observed in the Razorpay dashboard**. The browser payment test mocks Checkout and API responses; provider end-to-end verification remains a separate gate. Artifacts are git-ignored.

V2 local mobile Lighthouse: **99 performance / 100 accessibility**, CLS **0**. The JSON report is in `artifacts/v2/lighthouse-mobile.json`. Local scores are not guarantees for Render or third-party tile delivery. Lighthouse is temporary audit tooling, not a project dependency, because its dependency chain had unresolved advisories.

## Live Payments

If a participant corrects details after Checkout has opened or an order response was lost, the browser recovers the existing request and uses an owner-checked `PATCH /api/registrations/{id}`. Pending/failed entries can update validated participant details while retaining their request key, provider order and registration number. Category/fee changes, confirmed/refunded payments and uncertain order creation are blocked with organiser guidance. The browser never automatically rotates the request key or creates a second order to resolve a details conflict. This does not replace the explicit **Start another registration** action for a genuinely separate participant.

Checkout highlights PhonePe, Google Pay and CRED in a preferred UPI-intent block, then UPI and the remaining default payment methods. It uses Razorpay's mobile-web shortcodes `phonepe`, `google_pay` and `cred`; this is CRED UPI, not a separate CRED Pay integration. Desktop web uses UPI QR instead of launching phone apps. Availability depends on the device/browser and enabled merchant methods; Razorpay's personalized recommendations may appear above custom blocks. Configuration tests use mocked Checkout and do not prove app launch or payment success on a real phone.

The primary endpoint is `https://atturrunforhope.onrender.com/api/webhooks/razorpay`. Use a separate webhook in Razorpay **Live Mode**, subscribing to `payment.captured`, `payment.failed`, `order.paid`, and `refund.processed`. Configure automatic payment capture in Razorpay. The old preview and local test credentials are separate and must remain unchanged.

- `RAZORPAY_MODE=test` is the default; only `rzp_test_` keys enable test checkout.
- `RAZORPAY_MODE=live` accepts only `rzp_live_` keys, with both API and webhook secrets present.
- Live order creation additionally requires `RAZORPAY_LIVE_ENABLED=true`. Stage with `false`, verify the integration, then explicitly enable it.
- To pause new live payments, set `RAZORPAY_LIVE_ENABLED=false` and redeploy. Keep the live credentials and webhook configured: signed confirmations/refunds for existing orders continue to work while order creation is paused.
- Never commit credentials. Downloaded `rzp-key*.csv`, `.env.razorpay-live`, other `.env.*` files and artifacts are ignored. Keep credentials outside served directories and restrict local file access.

The database stores each registration's payment mode. Additive startup migrations mark historical online entries, events and refunds as test records; numbers and existing confirmations are preserved. Test and live browser request/history keys are separate. Mode-mismatched registration retries and webhook matches cannot convert a historical test entry into a real entry. Simulator writes are disabled in live mode.

Live payment confirmation requires a correctly signed, matching captured-payment event, not the browser SDK callback. Fees are server-owned. Confirmed live bibs use the existing shared `AK 26...` registration number; historical TEST bibs keep their TEST prefix. Refunded entries cannot download bibs. PDF/email content distinguishes test and live payments. SMTP is optional: without it, the confirmation page still offers a private PDF download and reports email delivery as disabled.

Live-mode tests use isolated databases and mocked gateway calls. Browser tests render live templates through an isolated FastAPI test client and mock payment APIs; they do not create real payments. A read-only API authentication check and signed endpoint check are not proof of an actual customer capture or provider-to-server webhook delivery. Do not create production test registrations or make a charge without separate approval.

The current Render shared outbound CIDR ranges cannot be entered into Razorpay's single-IP-only allowlist. The owner explicitly accepted Razorpay's no-IP-whitelist risk/terms; no dedicated-IP purchase is authorized. Protect the API secret, keep it server-side, and rotate it if exposed.

## Razorpay Test Mode

Final endpoint after deployment: **https://track-demo-preview.onrender.com/api/webhooks/razorpay**

FastAPI serves pages and APIs together; no separate frontend proxy is required. Only this webhook path bypasses browser-origin/demo-header checks, and it requires the SDK's raw-body signature verification. Missing configuration returns 503; invalid signatures return 400. The body is bounded to 256 KiB.

Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` and `RAZORPAY_WEBHOOK_SECRET` in local `.env` or the test service's Render Environment settings. With `RAZORPAY_MODE=test`, only test-prefixed key IDs enable checkout. Category prices come from YAML; the old `RAZORPAY_TEST_AMOUNT_PAISE` variable is ignored and can be removed from existing environment settings. Only the public key ID reaches the browser, in the `/api/registrations` response; secrets remain server-side.

Checkout's `name`, `description`, `image`, `key` and `order_id` options match [Standard Checkout documentation](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/). The browser callback only starts status polling. Matching captured-payment webhooks are the authority for confirmation.

Supported events: `payment.captured`, `payment.failed`, `order.paid`, `refund.processed`. Webhook event IDs and payment IDs are idempotent, amount/currency/order must match, late failures do not undo capture, and refunds received before capture are retained. Full or partial refunds block bib downloads pending organiser review. A timed-out order creation is not automatically retried because it may already exist at Razorpay; reconcile it before another attempt.

Confirmation jobs and PDFs are stored in the active database. Background work happens after the webhook response, and pending PDF work retries when the owner checks status. Optional SMTP uses STARTTLS and `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`. Without SMTP, PDF downloads still work and email status is `disabled`. Delivery failures/ambiguous sends require operator review; there is no claim of exactly-once SMTP delivery. Durable workers/retries remain a go-live requirement.

### Test Checklist

The opt-in local smoke test uses actual Razorpay **test** Orders and mock-bank successes for both categories. Start the local server on port 8787 with test keys and SMTP disabled, then run:

```powershell
$env:RAZORPAY_SMOKE = '1'
try {
	& .\node_modules\.bin\playwright.cmd test --grep sandbox
} finally {
	Remove-Item Env:RAZORPAY_SMOKE
}
```

This creates test registrations and sandbox payments; normal Playwright runs skip it. The helper [local webhook smoke test](scripts/smoke-local-webhook.py) verifies captured payment details through Razorpay's authenticated API, then replays a signed event to localhost. It also checks tamper rejection and duplicate handling. **This is not evidence of Razorpay-to-localhost webhook delivery.** Do not expose localhost or change the hosted webhook merely to run this test.

Verified on 2026-11-30: actual sandbox captures at INR 250 / size 28 and INR 300 / size 50; local signed replay produced persistent `TEST-` bibs and downloadable PDFs. Evidence is under `artifacts/smoke/results.json`, with checkout/confirmation screenshots and per-category PDFs. SMTP was disabled; actual hosted webhook delivery remains a separate gate.

1. Enter test credentials directly in Render and restart/deploy. Never paste secrets into chat or source.
2. In Razorpay **Test Mode**, add the endpoint above, set the same webhook secret, and subscribe to all four supported events.
3. Open the site's Razorpay test checkout, use fictional details and a documented Razorpay test payment method. Do not use real card details.
4. Confirm the dashboard payment is **captured** and webhook delivery returns **200**.
5. Confirm the registration becomes **CONFIRMED** with one `TEST-` bib; download it and check organiser, contacts and loop distance. Refresh and replay the webhook: the bib must not change.
6. Test failure and refund outcomes. A failed payment cannot generate a bib, and refunded registrations cannot download one.
7. Verify SMTP separately using an address you control; record provider delivery evidence before claiming email delivery works.

## Go-live

- Verify the paid Render service is connected to paid PostgreSQL **before live mode**, including restart persistence, monitoring and recovery. Free web instances sleep and lose SQLite state; free Render PostgreSQL, if provisioned, has an expiry. Paid infrastructure alone does not make this application production-ready.
- Maintain reviewed migrations, durable confirmation workers, backups, reconciliation, authenticated recovery/check-in, consent/privacy controls and abuse protection. There is no overall participant cap.
- Verify organiser KYC, fees, medal year/design, route approval and legal policies. Live fulfilment is mode-aware; simply inserting live keys without the explicit mode and enable settings does not activate checkout.
- An optional custom domain requires trusted-host/public-origin configuration and HTTPS. Update the Razorpay webhook URL and branding URLs when changing domains.
- After the production gate is approved, use live keys and a **new live-mode webhook secret**, configure live event subscriptions, and verify a controlled live transaction.

## Scope

This is the user-requested interactive demo extension to Phase 1, not completion of the original scaffold or registration phases. PostgreSQL 16 is supported locally through Docker and on the paid Render deployment; SQLite remains the fallback for tests and the separate Free preview. The existing HTML preview is retained rather than prematurely migrating the public site to React.

Razorpay live/test webhooks and PDF/email generation, shared registration numbers, confirmed event rules/acknowledgements, public English/Tamil pages and a password-protected administrator workspace with cash batches and participant corrections are implemented. Formal versioned migrations, operational privacy/legal approval, individual admin/check-in roles, Turnstile and QR/calendar delivery remain operational follow-ups or future work. Pledge counts remain placeholders. No overall participant cap is imposed. Simulator writes are disabled in live mode. Deployment configuration controls whether new live payments are enabled; actual live capture/settlement and SMTP delivery require separate verification.

See [design specification](docs/design.md) and [research](docs/research.md) for the larger phased plan.