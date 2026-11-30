# Run for Hope Test Preview

A server-rendered event preview with SQLite, closed-loop course maps, a finisher-medal preview, a simulator and a separate **Razorpay test-mode** checkout. Neither flow collects real money or issues valid race entries. Use fictional names and test details only.

## Run Locally

Python 3.12 is required. From the project root, use the existing `.venv`, or create one with `uv venv --python 3.12 .venv` if it does not exist. Do not replace an existing environment without checking it first.

```powershell
uv pip install --python .venv/Scripts/python.exe -r demo/requirements.txt
& .venv/Scripts/python.exe -m uvicorn demo.app:app --host 127.0.0.1 --port 8787 --no-access-log
```

Open **http://127.0.0.1:8787**. If the port is already occupied, choose another port in the server command and open that address. Keep the local server bound to loopback. For a disposable public testing site, use the Render setup below; this is not a production registration service.

The [HTML template](docs/wireframe.html) is now server-rendered with Jinja2; open it through the local server, not directly as a file. Restart the server after editing [event config](backend/app/config/event.yaml).

Local secrets belong in `.env`, which is git-ignored along with its variants. [The example](.env.example) contains empty placeholders only. `python-dotenv` loads the root file without overriding existing environment variables. Never commit or share the filled file. On Render, enter secrets directly in the service's Environment settings, not in the repository.

## Render Free Preview

[render.yaml](render.yaml) defines one **free** Python 3.12.12 web service in Singapore. It serves the website and API together, with SQLite on ephemeral local storage. It does not provision a paid disk, external database or real payment gateway.

1. Put this project in a GitHub, GitLab or Bitbucket repository that Render can access. Include `demo`, `docs`, `backend` (including the licensed PDF font), `frontend/public`, `render.yaml` and `.gitignore`. Public assets and the font are required at startup. Never upload `.venv`, `.env`, database files or actual participant data. A private repository is suitable.
2. Sign in at <https://dashboard.render.com/> directly. Do not share account passwords or API keys in chat.
3. Choose **New > Blueprint**, connect that repository and select its branch. Leave the service root at the repository root.
4. Check that the preview contains only one web service with **Free** selected, then deploy. Automatic deployments are disabled; deploy later changes manually.
5. Once the deploy is live, use the actual `onrender.com` URL shown on the service page. Check `/api/health`, open the website and test a fictional registration through simulated success, failure and cancellation.

For manual **New > Web Service** setup, select Python 3 and Free, set `PYTHON_VERSION=3.12.12`, use `pip install -r demo/requirements.txt` as the build command, and use the exact start command in [render.yaml](render.yaml). Set the health check path to `/api/health`.

Render supplies `RENDER_EXTERNAL_HOSTNAME` automatically. The app accepts that exact `onrender.com` hostname, requires its HTTPS origin for writes, and issues Secure session cookies. The start command does not trust forwarded headers: the public origin comes from deployment configuration, not request headers. Custom domains are not configured by this preview.

Hosted writes share a **60-per-minute** SlowAPI limit across testers. Hosted storage is capped at **1,000 demo registrations**; existing request replays, payment outcomes and clearing your own entries remain available at the storage cap. Rate limiting uses process memory, so keep the configured single worker. These are basic demo safeguards, not production authentication or denial-of-service protection. Anyone with the URL can open the demo; use fictional names only.

**Render Free sleeps after 15 minutes of inactivity and may take about a minute to wake up. SQLite data is lost on sleep, restart or redeploy.** The checkout displays this warning. A lost database means old entries and demo bibs may no longer exist; restart the test flow. No backup or durable data retention is promised. See [Render Free limits](https://render.com/docs/free).

Local tests cover Render-style request handling. A live deployment and public URL still require a connected repository and an authenticated Render account.

## Try The Checkout

1. Choose a lane, enter a fictional name and a 10-digit Indian mobile number, select a shirt size, and acknowledge the demo notice.
2. Select **Try demo checkout**. The server saves an entry and a pending simulated payment.
3. Choose **Simulate success**, **Simulate failure**, or **Cancel demo payment**. No card, UPI ID, gateway keys or actual payment details are requested.
4. Success produces a visibly prefixed `DEMO-` bib. Failure/cancellation never produces a bib. Every result remains labelled as a simulation.
5. Close/reopen a pending checkout, or use **Resume demo** in the saved-entry list. Reload to see persistence. Completed simulations cannot be changed; start another demo to try a different outcome.

Category prices are **3K: INR 250** and **7K: INR 300**, controlled by `categories[].fee_inr` in YAML for both checkout paths. Payments remain test-only, not valid race entries. Shirt sizes are the even-numbered sizes **28 through 50**. The browser collects ten mobile digits; the API requires `+91` followed by a valid ten-digit Indian mobile number. Client-supplied amounts are rejected. Event facts are read from validated YAML and supplied to the server-rendered page and `/api/event`; the browser's branding translations use that same config.

## Branding And Content

[Event config](backend/app/config/event.yaml) owns event names, organiser identity, bilingual logo alternatives, named contacts, Instagram links and route configuration. [Pydantic models](backend/app/config/models.py) validate phone/display-number agreement, URLs, coordinates, water-station distances and required local asset paths before startup. Kalpaganur remains in the venue and affiliate addresses.

Public views: `/`, `/about`, `/contact`, `/terms`, `/privacy`, `/refund`, `/pricing` and `/volunteer`. Policies and association history remain explicitly marked drafts. Named contact links use `tel:` and WhatsApp with the configured event name. The language control translates event/organiser branding, not the whole interface.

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

The builder validates GPX/GeoJSON coordinate agreement and loop closure, copies logo originals byte-for-byte, and generates responsive medal copies, the manifest and 1200x630 logo/title/medal social image:

```powershell
& .venv/Scripts/python.exe scripts/build-public-assets.py
```

When the input package is absent, the builder can use the existing root routes and public originals. Render serves already-generated assets. Rebuild after changing event branding, then include generated files in deployment. The original logo is not recoloured or re-encoded.

### Verify Before Publishing

- Confirm Tamil event/association wording and logo alternatives.
- Confirm Tamil medal wording, draft caption and eligibility. The supplied medal image says **2027**, while the configured event is in **2026**; the preview visibly discloses this mismatch.
- Confirm Instagram: configured `adhithakarikaln_aura`; the poster spells `adhithakarikalan_aura`.
- Confirm school-ground venue coordinates and course start/finish locations with the organiser.
- Confirm the association's legal name against Razorpay KYC before any real payment integration.
- Supply the start time, registration dates, inclusions and approved legal policies; reconfirm category fees before opening real registration.
- TODO: supply an updated `assets/poster.jpg`. The old event-title poster is not displayed.

## Local Data

SQLite creates `demo.sqlite3` outside the public directory. Simulator tables retain fictional name, phone, category, shirt size and outcome. The separate test-payment tables also retain the test email, provider order/payment IDs, webhook event IDs/body hashes, refunds, bib sequence and confirmation jobs/PDFs. Name, email and phone prefill Razorpay checkout. No card details or gateway secrets are stored in the database. Application webhook logs contain only event types and outcomes. Startup adds missing phone columns to existing demo databases without deleting records; older rows retain an empty phone and their historical shirt size.

A random httpOnly, SameSite browser cookie scopes entry access. Its lifetime is 24 hours; expiry removes access, not the underlying database records. The cookie is not Secure on loopback HTTP and is Secure when the Render hostname is configured. This is not production authentication.

**Clear my demo entries** deletes simulator records only. **Start another test** resets the checkout form, not saved Razorpay test records. To reset all local test data, stop the server first and remove the demo SQLite file and any associated WAL/SHM files. Database files, `.venv`, `.env` and bytecode are git-ignored. Do not enter real participant data.

The simulator shows the latest 10 session entries. Request keys, serialized SQLite writes and unique constraints prevent duplicate order creation, webhook processing and bib assignment while the database exists. There are no production slot holds or verified race-entry claims.

## Administrator Access

Open **http://127.0.0.1:8787/admin**. Access is disabled until a valid `ADMIN_PASSWORD_HASH` is configured. There is no default password, public signup or password-reset endpoint.

Generate a cryptographically random 43-character password locally:

```powershell
& .venv/Scripts/python.exe scripts/configure-admin.py
```

The setup command preserves other `.env` settings and adds an Argon2id hash, not a plaintext password. It writes the generated password to `.env.admin-credentials.json`, outside the public directory and ignored by Git. On Windows this file is restricted to the current account; on other systems it is created with mode 0600. Open it privately, put the password in a password manager, then delete the temporary credentials file. Never paste its contents into chat, tickets, source control or email. Restart the server after setup. Environment variables take precedence over `.env`.

For an intentional password reset, run the same command with `--rotate` and restart **all** app instances. This invalidates old sessions. The command otherwise refuses to replace existing credentials. To disable admin access, set `ADMIN_PASSWORD_HASH` to an empty value and restart. On Render, enter only the generated hash in the service's private Environment settings and redeploy/restart; never upload the credentials file. These local admin changes are not deployed automatically.

The read-only workspace combines Razorpay TEST and simulator records, including participant name, phone, email where collected, category, shirt size, amount, status, bib, registration time, provider references, refunded amount, and confirmation email/PDF state. Search names, contacts, bibs and IDs; filter by source, category, payment status and shirt size. Historical records may have blank phone numbers or letter-based sizes. No edit, delete, refund or payment-confirmation commands are exposed to this administrator.

**Export Excel** downloads a genuine `.xlsx` workbook containing all matching records, not just the current page, up to 10,000 rows. Narrow the filters for larger datasets. Phone numbers remain text and participant input cannot become spreadsheet formulas. Exports contain personal information: restrict access, keep them off public/shared folders and delete them according to the organiser's retention policy. Exports are not encrypted by this app.

Security controls include Argon2id password hashing, hashed opaque session tokens stored server-side, HttpOnly/SameSite=Strict cookies, hosted Secure cookies, 15-minute idle and 8-hour absolute expiry, server-side logout, password-rotation invalidation, strict same-origin login/logout/export checks, CSRF tokens, parameterized queries, escaped participant text, no-store responses, anti-framing and a self-only admin Content Security Policy. Participant data and credentials are not put in browser localStorage. Administrator logs contain actions/counts, not passwords or participant details.

Login attempts are limited to five per connection IP and twenty total in 15 minutes, including successful attempts. Counters persist in SQLite across normal local process restarts; waiting 15 minutes restores access. The limiter deliberately ignores untrusted forwarded-IP headers. Behind Render's proxy, testers may share the same connection-IP limit. A global limit also lets an attacker temporarily deny new logins; it is not a replacement for upstream abuse protection.

**Before public use with real participant data:** require HTTPS and an MFA-protected identity-aware proxy or equivalent managed administrator identity, add edge rate limits, durable storage/backups, monitoring and access review, and obtain an independent security review. This is one shared administrator account, not individual administrator roles or an "unbreakable" system. Keep the single-worker preview configuration. Render Free's ephemeral SQLite also loses sessions, counters and registrations when its filesystem is replaced. The overall application remains TEST-only.

Admin backend tests cover authentication, origin/CSRF rejection, idle/absolute expiry, password rotation, persistent throttling, hosted cookies/headers, filtered exports, formula injection and fail-closed configuration. The browser test uses synthetic API fixtures to check login, filtering, details, literal HTML-like names, downloads, logout, expired-session cleanup and mobile/desktop layout. Screenshots are under `artifacts/admin`.

## Course Maps

The **Know the course** section highlights the selected 3K or 7K route and shows the other route faintly. GeoJSON supplies the course lines, start/finish, kilometre points, water stations, distance and elevation gain. Elevation strips use the supplied track heights and Leaflet distance calculations, with configured water-station markers. Selecting a race lane also selects its map; browsing maps does not change the registration form.

- 3K: [GeoJSON](3k.geojson), [GPX](3k.gpx); measured 3.40 km, elevation gain 33 m, water at 1.7 km.
- 7K: [GeoJSON](7k.geojson), [GPX](7k.gpx); measured 7.33 km, elevation gain 67 m, water at 2.5/5.0 km.

Both courses close at their configured `start_finish` point. Maps use one combined flag per course, direction arrows follow the coordinate order, and measured distance labels come from `distance_m`. The category labels remain 3K/7K. Profiles use the supplied elevations.

Root and public route files now contain the supplied v2 loops, replacing v1 routes with separate endpoints. The download endpoint serves only the four allowlisted public GPX/GeoJSON files. No other project files are exposed by this endpoint.

The map uses pinned Leaflet 1.9.4 from unpkg, with integrity checks, and attributed OpenStreetMap tiles. The fit control uses a pinned Lucide icon. Map JavaScript and tiles load as the section approaches the viewport. An internet connection is needed for the map assets; route details and downloads remain available if the map library fails. HTTP hosting is required. Course metadata is displayed as supplied, not as certification of the route or a replacement for organiser instructions.

After pushing an update, use **Manual Deploy > Deploy latest commit** on Render's `track-demo-preview` service. Automatic deploys are disabled. A redeploy clears the hosted demo SQLite data.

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

## Razorpay Test Mode

Final endpoint after deployment: **https://track-demo-preview.onrender.com/api/webhooks/razorpay**

FastAPI serves pages and APIs together; no separate frontend proxy is required. Only this webhook path bypasses browser-origin/demo-header checks, and it requires the SDK's raw-body signature verification. Missing configuration returns 503; invalid signatures return 400. The body is bounded to 256 KiB.

Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` and `RAZORPAY_WEBHOOK_SECRET` in local `.env` or Render's Environment settings. Only test-prefixed key IDs enable checkout. Category prices come from YAML; the old `RAZORPAY_TEST_AMOUNT_PAISE` variable is ignored and can be removed from existing environment settings. Only the public key ID reaches the browser, in the `/api/registrations` response; secrets remain server-side.

Checkout's `name`, `description`, `image`, `key` and `order_id` options match [Standard Checkout documentation](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/). The browser callback only starts status polling. Matching captured-payment webhooks are the authority for confirmation.

Supported events: `payment.captured`, `payment.failed`, `order.paid`, `refund.processed`. Webhook event IDs and payment IDs are idempotent, amount/currency/order must match, late failures do not undo capture, and refunds received before capture are retained. Full or partial refunds block bib downloads pending organiser review. A timed-out order creation is not automatically retried because it may already exist at Razorpay; reconcile it before another attempt.

Confirmation jobs and PDFs are stored in SQLite. Background work happens after the webhook response, and pending PDF work retries when the owner checks status. Optional SMTP uses STARTTLS and `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`. Without SMTP, PDF downloads still work and email status is `disabled`. Delivery failures/ambiguous sends require operator review; there is no claim of exactly-once SMTP delivery. Durable workers/retries remain a go-live requirement.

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

- Upgrade to paid Render web hosting and paid PostgreSQL **before live mode**. Free web instances sleep and lose SQLite state; free Render PostgreSQL, if provisioned, has an expiry. No paid services are created by this update.
- Migrate data with reviewed migrations, add durable confirmation workers, backups, reconciliation, authenticated recovery/check-in, slot caps, consent/privacy controls and abuse protection.
- Verify organiser KYC, fees, medal year/design, route approval and legal policies. Replace TEST-only fulfilment with a separately reviewed production flow; simply inserting live keys will not enable this preview.
- An optional custom domain requires trusted-host/public-origin configuration and HTTPS. Update the Razorpay webhook URL and branding URLs when changing domains.
- After the production gate is approved, use live keys and a **new live-mode webhook secret**, configure live event subscriptions, and verify a controlled live transaction.

## Scope

This is the user-requested interactive demo extension to Phase 1, not completion of the original scaffold or registration phases. SQLite is the chosen demo database; PostgreSQL 16 remains the production plan unless revised. The existing HTML preview is retained rather than prematurely migrating the public site to React.

Razorpay test webhooks, TEST PDF/email generation and a read-only password-protected administrator workspace are implemented. Real registration, production slot holds, formal migrations, full consents, individual admin/check-in roles, Turnstile, QR/calendar delivery, legal approval and full Tamil localisation remain pending. Pledge counts and legal pages are placeholders. Do not expose simulator endpoints as a production registration service.

See [design specification](docs/design.md) and [research](docs/research.md) for the larger phased plan.