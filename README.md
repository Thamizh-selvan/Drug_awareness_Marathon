# Continuous Track Demo

A local design prototype with an original relay-baton mascot, SQLite-backed demo entries, and a **simulated payment gateway**. It does not call Razorpay, charge money, reserve race slots or issue valid race bibs. Use fictional names only.

## Run Locally

Python 3.12 is required. From the project root, use the existing `.venv`, or create one with `uv venv --python 3.12 .venv` if it does not exist. Do not replace an existing environment without checking it first.

```powershell
uv pip install --python .venv/Scripts/python.exe -r demo/requirements.txt
& .venv/Scripts/python.exe -m uvicorn demo.app:app --host 127.0.0.1 --port 8787 --no-access-log
```

Open **http://127.0.0.1:8787**. If the port is already occupied, choose another port in the server command and open that address. Keep the local server bound to loopback. For a disposable public testing site, use the Render setup below; this is not a production registration service.

Opening [the HTML](docs/wireframe.html) directly still displays the track and mascot, but payment actions require the local server. Restart the server after editing [event config](backend/app/config/event.yaml).

## Render Free Preview

[render.yaml](render.yaml) defines one **free** Python 3.12.12 web service in Singapore. It serves the website and API together, with SQLite on ephemeral local storage. It does not provision a paid disk, external database or real payment gateway.

1. Put this project in a GitHub, GitLab or Bitbucket repository that Render can access. Include `demo`, `docs`, `backend/app/config/event.yaml`, `render.yaml`, `.gitignore` and the four root-level route files linked below. Never upload `.venv`, `.env`, database files or actual participant data. A private repository is suitable.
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

The sample INR 250 amount is under `demo.amount_paise` in YAML. It is **not** an event entry fee; real category fees remain TBD. Client-supplied amounts are rejected. Event facts are read from YAML via `/api/event`; the i18n file remains a fallback for file-based preview only.

## Local Data

SQLite creates `demo.sqlite3` in the project root, outside the publicly served `docs` directory. SQLAlchemy 2 manages the two demo tables: `demo_registrations` and `demo_payments`. Data includes the fictional name, category, shirt size, timestamps and simulated outcome. No phone, email or financial credentials are collected.

A random httpOnly, SameSite browser cookie scopes entry access. Its lifetime is 24 hours; expiry removes access, not the underlying database records. The cookie is not Secure on loopback HTTP and is Secure when the Render hostname is configured. This is not production authentication.

**Clear my demo entries** deletes the current browser's demo registrations and payments. To reset all local test data, stop the server first and remove the demo SQLite file and any associated WAL/SHM files. Database files, `.venv`, `.env` and bytecode are git-ignored. Do not put real participant data into this prototype.

The browser shows the most recent 10 entries in its session. Repeated creation with the same request key is idempotent, and SQLite write transactions serialize simulated payment transitions. This is not a production slot-cap or webhook concurrency implementation.

## Course Maps

The **Know the course** section has separate 3K and 7K views. GeoJSON supplies the course lines, start/finish, kilometre points, water stations, distance and elevation gain. Selecting a race lane also selects its map; browsing maps does not change the registration form.

- 3K: [GeoJSON](3k.geojson), [GPX](3k.gpx); supplied distance 3.00 km, elevation gain 30 m.
- 7K: [GeoJSON](7k.geojson), [GPX](7k.gpx); supplied distance 7.00 km, elevation gain 63 m.

The four original files remain at the repository root and are served byte-for-byte from `/routes/3k.geojson`, `/routes/3k.gpx`, `/routes/7k.geojson` and `/routes/7k.gpx`. No other project files are exposed by this endpoint. Include all four files when committing and deploying route updates.

The map uses pinned Leaflet 1.9.4 from unpkg, with integrity checks, and attributed OpenStreetMap tiles. The fit control uses a pinned Lucide icon. Map JavaScript and tiles load as the section approaches the viewport. An internet connection is needed for the map assets; route details and downloads remain available if the map library fails. HTTP hosting is required for the interactive map; direct file preview provides download links only. Course metadata is displayed as supplied, not as certification of the route or a replacement for organiser instructions.

After pushing an update, use **Manual Deploy > Deploy latest commit** on Render's `track-demo-preview` service. Automatic deploys are disabled. A redeploy clears the hosted demo SQLite data.

## Mascot

**Hope** is an original smiling relay baton with a green sprout, running shoes and a welcoming wave. The message is "Pass hope forward": community care and drug-free living, without stigma. The editable original is [mascot.svg](docs/mascot.svg); its name and supporting copy live in [the i18n resource](docs/i18n/en.js). It appears beside the desktop start line, in the pledge section, and in the demo checkout.

## Verification

```powershell
& .venv/Scripts/python.exe -m unittest demo.test_app -v
```

Eleven backend tests cover success/persistence/replay, failure and cancellation, concurrent duplicate creation, validation/server-owned amount, session isolation/cross-origin rejection, clearing local data/database download prevention, Render host/HTTPS-cookie checks, TLS termination, shared write throttling, the hosted storage cap and exact route downloads with a file allowlist. Dependencies are pinned to versions actually installed in the Python 3.12 environment. The installed Starlette test client emits a deprecation warning about httpx; tests currently pass.

Browser checks executed against the local app: successful simulated payment, pending-checkout reuse, failure/cancellation without bibs, persistence after refresh and process restart, event hydration, image loading and horizontal overflow at 390px/1440px. These are simulator checks, **not Razorpay test-mode verification**.

## Scope

This is the user-requested interactive demo extension to Phase 1, not completion of the original scaffold or registration phases. SQLite is the chosen demo database; PostgreSQL 16 remains the production plan unless revised. The existing HTML preview is retained rather than prematurely migrating the public site to React.

Real registration, Razorpay webhooks/signatures, slot holds, formal migrations, full form validation/consents, admin roles, Turnstile, email/PDF/QR, legal review, full Tamil localization and production security/performance gates remain pending. The pledge counter and legal pages are still design placeholders. Do not expose the demo payment endpoints on a production deployment.

See [design specification](docs/design.md) and [research](docs/research.md) for the larger phased plan.