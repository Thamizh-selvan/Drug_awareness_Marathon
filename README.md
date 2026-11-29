# Attur Run for Hope Demo

A local design prototype with an original relay-baton mascot, SQLite-backed demo entries, and a **simulated payment gateway**. It does not call Razorpay, charge money, reserve race slots or issue valid race bibs. Use fictional names only.

## Run Locally

Python 3.12 is required. From the project root, use the existing `.venv`, or create one with `uv venv --python 3.12 .venv` if it does not exist. Do not replace an existing environment without checking it first.

```powershell
uv pip install --python .venv/Scripts/python.exe -r demo/requirements.txt
& .venv/Scripts/python.exe -m uvicorn demo.app:app --host 127.0.0.1 --port 8787 --no-access-log
```

Open **http://127.0.0.1:8787**. If the port is already occupied, choose another port in the server command and open that address. Keep the local server bound to loopback. For a disposable public testing site, use the Render setup below; this is not a production registration service.

The [HTML template](docs/wireframe.html) is now server-rendered with Jinja2; open it through the local server, not directly as a file. Restart the server after editing [event config](backend/app/config/event.yaml).

## Render Free Preview

[render.yaml](render.yaml) defines one **free** Python 3.12.12 web service in Singapore. It serves the website and API together, with SQLite on ephemeral local storage. It does not provision a paid disk, external database or real payment gateway.

1. Put this project in a GitHub, GitLab or Bitbucket repository that Render can access. Include `demo`, `docs`, `backend/app/config`, `frontend/public`, `render.yaml` and `.gitignore`. The generated public brand and route assets are required at startup. Never upload `.venv`, `.env`, database files or actual participant data. A private repository is suitable.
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

1. Choose a lane, enter a fictional name and shirt size, and acknowledge the demo notice.
2. Select **Try demo checkout**. The server saves an entry and a pending simulated payment.
3. Choose **Simulate success**, **Simulate failure**, or **Cancel demo payment**. No card, UPI ID, gateway keys or actual payment details are requested.
4. Success produces a visibly prefixed `DEMO-` bib. Failure/cancellation never produces a bib. Every result remains labelled as a simulation.
5. Close/reopen a pending checkout, or use **Resume demo** in the saved-entry list. Reload to see persistence. Completed simulations cannot be changed; start another demo to try a different outcome.

The sample INR 250 amount is under `demo.amount_paise` in YAML. It is **not** an event entry fee; real category fees remain TBD. Client-supplied amounts are rejected. Event facts are read from validated YAML and supplied to the server-rendered page and `/api/event`; the browser's branding translations use that same config.

## Branding And Content

[Event config](backend/app/config/event.yaml) owns event names, organiser identity, bilingual logo alternatives, named contacts, Instagram links and route configuration. [Pydantic models](backend/app/config/models.py) validate phone/display-number agreement, URLs, coordinates, water-station distances and required local asset paths before startup. Kalpaganur remains in the venue and affiliate addresses.

Public views: `/`, `/about`, `/contact`, `/terms`, `/privacy`, `/refund` and `/pricing`. Policies and association history remain explicitly marked drafts. Named contact links use `tel:` and WhatsApp with the configured event name. The language control translates event/organiser branding, not the whole interface.

The supplied `inputs` package had misleading filenames, including binary images named as route/config files. Originals were preserved. [Asset builder](scripts/build-public-assets.py) maps those originals by their verified contents, copies logo bytes unchanged, updates public GPX metadata, and generates the manifest and 1200x630 social image:

```powershell
& .venv/Scripts/python.exe scripts/build-public-assets.py
```

Rebuilding requires the original local input package; Render serves the already-generated `frontend/public` files and does not need that package. Rebuild after changing event branding, then include the generated assets in the next deployment. The source logo is not recoloured or filtered.

### Verify Before Publishing

- Confirm Tamil event/association wording and logo alternatives.
- Confirm Instagram: configured `adhithakarikaln_aura`; the poster spells `adhithakarikalan_aura`.
- Confirm school-ground venue coordinates and course start/finish locations with the organiser.
- Confirm the association's legal name against Razorpay KYC before any real payment integration.
- Supply the start time, real fees, registration dates, inclusions and approved legal policies.
- TODO: supply an updated `assets/poster.jpg`. The old event-title poster is not displayed.

## Local Data

SQLite creates `demo.sqlite3` in the project root, outside the publicly served `docs` directory. SQLAlchemy 2 manages the two demo tables: `demo_registrations` and `demo_payments`. Data includes the fictional name, category, shirt size, timestamps and simulated outcome. No phone, email or financial credentials are collected.

A random httpOnly, SameSite browser cookie scopes entry access. Its lifetime is 24 hours; expiry removes access, not the underlying database records. The cookie is not Secure on loopback HTTP and is Secure when the Render hostname is configured. This is not production authentication.

**Clear my demo entries** deletes the current browser's demo registrations and payments. To reset all local test data, stop the server first and remove the demo SQLite file and any associated WAL/SHM files. Database files, `.venv`, `.env` and bytecode are git-ignored. Do not put real participant data into this prototype.

The browser shows the most recent 10 entries in its session. Repeated creation with the same request key is idempotent, and SQLite write transactions serialize simulated payment transitions. This is not a production slot-cap or webhook concurrency implementation.

## Course Maps

The **Know the course** section highlights the selected 3K or 7K route and shows the other route faintly. GeoJSON supplies the course lines, start/finish, kilometre points, water stations, distance and elevation gain. Elevation strips use the supplied track heights and Leaflet distance calculations, with configured water-station markers. Selecting a race lane also selects its map; browsing maps does not change the registration form.

- 3K: [GeoJSON](3k.geojson), [GPX](3k.gpx); supplied distance 3.00 km, elevation gain 30 m.
- 7K: [GeoJSON](7k.geojson), [GPX](7k.gpx); supplied distance 7.00 km, elevation gain 63 m.

Root route files remain available; GPX creator/event-name metadata now uses the new brand without changing coordinates. The download endpoint serves the four allowlisted files from `frontend/public/routes` at `/routes/3k.geojson`, `/routes/3k.gpx`, `/routes/7k.geojson` and `/routes/7k.gpx`. No other project files are exposed by this endpoint.

The map uses pinned Leaflet 1.9.4 from unpkg, with integrity checks, and attributed OpenStreetMap tiles. The fit control uses a pinned Lucide icon. Map JavaScript and tiles load as the section approaches the viewport. An internet connection is needed for the map assets; route details and downloads remain available if the map library fails. HTTP hosting is required. Course metadata is displayed as supplied, not as certification of the route or a replacement for organiser instructions.

After pushing an update, use **Manual Deploy > Deploy latest commit** on Render's `track-demo-preview` service. Automatic deploys are disabled. A redeploy clears the hosted demo SQLite data.

OpenStreetMap requires browser tile requests to include an accurate Referer. The app uses `Referrer-Policy: strict-origin-when-cross-origin`, which sends only the site origin to cross-site tile servers, not the page path or query. Do not replace it with `no-referrer`: that violates the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/) and can produce blocked map images. Normal browser tile caching remains enabled.

## Mascot

**Hope** is an original smiling relay baton with a green sprout, running shoes and a welcoming wave. The message is "Pass hope forward": community care and drug-free living, without stigma. The editable original is [mascot.svg](docs/mascot.svg); its name and supporting copy live in [the i18n resource](docs/i18n/en.js). It appears beside the desktop start line, in the pledge section, and in the demo checkout.

## Verification

```powershell
& .venv/Scripts/python.exe -m pytest demo/test_app.py -q
npm ci
npx playwright install chromium
npm test
npm run build
npm run test:e2e
```

Start the local server before Playwright. Set `PREVIEW_URL` to test a different local port. `npm run build` checks static JavaScript syntax; this server-rendered prototype has no Vite bundle or frontend compilation step.

Fourteen backend tests cover simulator transactions and ownership, hosting safeguards, exact allowlisted downloads, referrer policy, public config and asset validation. Two Vitest checks cover profile rendering and missing elevations. Three Playwright tests cover public-page branding/old-name regression, contacts and language alternatives, simulated checkout persistence, route comparison and horizontal overflow at 390px/1440px. These are simulator checks, **not Razorpay test-mode verification**.

Playwright saves header, hero, footer, contact, both routes and elevation captures under `artifacts/rebrand/390` and `artifacts/rebrand/1440`. Long route-section snapshots hide the fixed navigation overlay for readability. Artifacts are git-ignored. No confirmed e-bib screenshot is supplied: real confirmation/PDF generation is not implemented.

Local homepage Lighthouse 12.6.1 results: mobile **99 performance / 100 accessibility**, desktop **100 / 100**, and mobile CLS **0**. JSON reports are in `artifacts/rebrand`. These are local measurements, not guarantees for Render or third-party tile delivery. Lighthouse was used temporarily, then removed from project dependencies because its transitive audit chain had unresolved advisories.

## Scope

This is the user-requested interactive demo extension to Phase 1, not completion of the original scaffold or registration phases. SQLite is the chosen demo database; PostgreSQL 16 remains the production plan unless revised. The existing HTML preview is retained rather than prematurely migrating the public site to React.

Real registration, Razorpay webhooks/signatures, slot holds, formal migrations, full form validation/consents, admin roles, Turnstile, email/PDF/QR, legal review, full Tamil localization and production security/performance gates remain pending. The pledge counter and legal pages are still design placeholders. Do not expose the demo payment endpoints on a production deployment.

See [design specification](docs/design.md) and [research](docs/research.md) for the larger phased plan.