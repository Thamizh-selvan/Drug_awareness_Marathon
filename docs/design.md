# The Track: Design Specification

Status: Phase 1 design with a user-requested local checkout/SQLite extension. See [research](research.md) and [run instructions](../README.md). Opening [the wireframe](wireframe.html) directly displays the design; saved entries and simulated payment actions require the local FastAPI server. This is not a real event registration system.

## Local Demo Extension

The user approved a placeholder gateway and simple database, so the preview now has a deliberately isolated demo backend using Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 and SQLite. Event YAML and `/api/event` have been introduced early; earlier references to introducing them in Phase 2 below describe the original production roadmap. No full phase has been silently completed or authorized.

Demo entries store a test name, category, shirt size and simulated payment outcome. The sample amount is separate from unknown event fees. Pending, successful, failed and cancelled outcomes are explicit; only successful simulations display a `DEMO-` bib, always marked invalid for entry. Native dialog behavior, error states, retry-safe request keys and a private saved-entry list support the local workflow. A browser session can clear its own demo entries. No actual gateway credentials or financial data are involved.

The original relay-baton mascot, Hope, appears beside the desktop track and within the pledge area and checkout. Its sprout and welcoming expression reinforce drug-free living and community support without stigmatizing people. Supporting copy remains in i18n; the mascot does not alter the continuous course or obscure form controls.

This extension takes precedence over the earlier static-only statements in this document. The production React/Framer Motion implementation, PostgreSQL migration, real registration/payment flow and remaining phase gates are still pending.

## Revised Direction: One Continuous Course

The revised Phase 1 brief replaces the conventional hero-plus-bands composition with a single continuous athletics-track scene. The page is one environment from START to FINISH, not a stack of separately coloured sections. A textured red course curves beside a deep-green infield; white lane paint, start/finish stripes and distance markings share one document coordinate system. Text is unframed on the infield with a continuous reading shade, never on opaque section backgrounds that interrupt the image.

The local preview uses `track-scene.js` to draw original raster artwork on one viewport-sized canvas. Scrolling reveals another portion of the same course; no separate image is loaded, repeated or restarted at section boundaries. Texture and lane coordinates are anchored to the document, not the viewport. A small original runner follows scrolling and changes lanes with category selection. Native scrolling is preserved; there is no scroll hijacking, pinning or autonomous animation loop. Reduced motion removes the runner while preserving the static course and active navigation marker.

Desktop exposes a broad track beside the reading area and a course-position display. Mobile keeps the same continuous artwork with tighter geometry and a bottom navigation rail; both runner lanes stay visible. Section anchors remain semantic and independently navigable. The provisional bib is the only paper-like framed object, not a pattern repeated across the page.

This supersedes the initial isolated poster-hero and alternating section-band treatment. The poster is still needed for social sharing and event artwork, but must not replace the continuous course with a separate hero background. The renderer is a Phase 1 design prototype, not a substitution for the agreed React/Framer Motion production stack.

## Scope And Source Of Truth

The approved stack remains React 18 + TypeScript + Vite, Tailwind, Framer Motion, React Router, React Hook Form + Zod, i18next; Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PostgreSQL 16, official Razorpay SDK, structlog and slowapi. Supporting services are Turnstile, SMTP, qrcode, a PDF renderer and Docker Compose with nginx. No stack substitution is proposed.

Phase 2 will introduce `backend/app/config/event.yaml`, preserving the supplied event values and every TBD. It will be the authoritative event source, exposed through an explicitly allowlisted `/api/event` response. Environment secrets never belong in that response. Event facts must not be embedded in production components, CSS, PDF templates or email templates. Language copy belongs in i18n resources.

For this serverless Phase 1 preview only, `docs/i18n/en.js` holds a clearly scoped display fixture. It is not an alternative production config. Replace fixture consumption with `/api/event` in Phase 3; there must be no manually maintained production copy of dates, prices or capacity.

Required config additions to settle in Phase 2: category distance, bib starting number, display colour and inclusions; translated venue/content; race-day reporting/cutoff/bib-collection details; route GeoJSON and checkpoint metadata; partners/gallery lists; refund request and processing periods; legal review status; optional analytics settings. Unknowns normalize to null internally, never zero. Price zero means free; an unknown fee does not. Unresolved fee/cap/age or required registration dates prevent registration, while the public site remains readable. Initial runtime registration override is closed.

Runtime editing must not create a second event source: approved safe fields update the mounted YAML atomically with validation, serialization and an audit record. Operational availability/counters stay in PostgreSQL. Category price/eligibility/date changes after entries exist are restricted; existing registrations retain their original terms and amount. Replica-safe config editing needs an explicit design before moving beyond the single-VPS target.

## Sitemap

| Route | Purpose and access |
| --- | --- |
| `/` | Full race page with section anchors and persistent registration access. |
| `/register` | Lane selection, runner details, declarations, review and payment. Preserve selection when navigating from home. |
| `/register/success/:regId` | Pending, confirmed, failed/expired and refund states. Registration ID alone is not authorization; use a scoped capability/session. |
| `/bib/:publicToken` | Opaque, unguessable public bib, QR and download; explicitly exclude DOB, phone, email, guardian and medical details. No indexing. |
| `/pledge` | Standalone pledge; no purchase required; minimal name/village data and separate consent. |
| `/about`, `/contact`, `/pricing` | Organiser identity, contact channels, exact fees/inclusions and availability. |
| `/terms`, `/privacy`, `/refund-policy` | Mandatory Indian-context policy drafts, labelled `DRAFT - review before go-live` until approved. |
| `/admin/*` | Login, dashboard, entries, refunds, offline registration, config and check-in; server-enforced roles. |

The public header contains the event identity, Race/Route/Cause links, EN/TA language selection and Register. Small screens use a compact header and accessible disclosure menu. Footer exposes every mandatory informational/policy route without a menu. Wireframe links are local section anchors; production routes are not created in Phase 1.

## Visual System

| Token | Value | Use |
| --- | --- | --- |
| Saffron | `#FFC20E` | Primary starter-flag CTA and podium emphasis, charcoal text. |
| Track | `#D7263D` | Progress lane and selected lane, white text after contrast verification. |
| Deep blue | `#1E3A8A` | Secondary category identity and informational accents. |
| Field green | `#2E7D32` | Pledge and confirmed-state accents, always accompanied by text/icon. |
| Infield | `#133C33` | Continuous textured field beneath the entire page, with darker reading shade. |
| Off-white | `#FAF7F0` | Limited paper/bib surfaces, not an all-beige page. |
| Charcoal | `#1A1A1A` | Headings and stadium clock. |
| White | `#FFFFFF` | Primary text and track markings; no opaque white section bands. |

Final display font: self-hosted Bebas Neue, with a condensed fallback. Body: self-hosted Inter. Tamil: Noto Sans Tamil, with Mukta Malar as an alternative after native-language review. The low-fi preview uses local font fallbacks to work offline; it is not a final typography proof. No external font requests. Use tabular numerals for clock, bib and count. Never condense Tamil text or apply negative tracking.

Mobile body 16px, section headings 34px, desktop section headings 48px, hero heading 54px mobile / 88px desktop. Use breakpoint sizes, not viewport-scaled fonts. Tamil headings may require a smaller fixed size and greater line height. Reading area is constrained to the infield on desktop; mobile uses a 20px left gutter and extra right clearance for the track. Sections are transparent, unframed regions of the continuous course. Touch targets are at least 44px where feasible; the compact distance rail also needs production accessibility review. Bibs and repeated items may have borders and radii up to 8px.

Use Lucide for production tool icons. The runner glyph is an original illustration, not an icon replacement or a copy of the poster character. Do not copy competitor media or introduce stock photos. Use organiser-supplied poster at `assets/poster.jpg` for approved event artwork/social sharing when available and permission is confirmed. Generate responsive AVIF/WebP derivatives, keep essential text as HTML, retain an uncropped poster view, and verify legibility. The current preview generates its own continuous course artwork and makes no request for the missing poster or external images.

## Race Page Sections

| Marker / anchor | Content and composition | Interaction, fallback and data |
| --- | --- | --- |
| START / `start` | Event name as a large saffron H1 over the continuous track/infield, bilingual tagline, date and venue. Painted START line belongs to the same background as later markers. Stadium DD:HH:MM:SS clock and starter-flag Register CTA. | No fake time: show `--` digits and start-time-pending when TBD. Compute the real target using configured timezone; no midnight guess. At zero show race-day/post-event state. Subtle visual BANG on activation/hover, no audio or flashing; never delay navigation. |
| 1K / `lanes` | Two top-down track lanes with large distance numerals, fee, slots, min age and inclusions. | Native radio-group semantics, text plus colour, arrow-key navigation. Selected runner moves between lanes only in full-motion mode. API capacity is informative; server transaction decides admission. Distinguish loading, unknown, full, unavailable, free and priced. |
| 2K / `route` | Horizontal elevation/checkpoint strip, category switch and route details. | Until real route/elevation data exists, use an explicitly schematic strip without fabricated heights, coordinates or station distances. Once supplied, lazy-load Leaflet/OpenStreetMap with attribution and a textual checkpoint list; never load map JS on initial page load. |
| 3K / `registration` | Build-your-bib introduction and direct entry route. | Full form lives on `/register`; live bib has provisional XXXX, selected category, name and shirt size. No generated-looking real bib or QR before confirmation. |
| 4K / `pledge` | Hopeful drug-awareness pledge and count, open to everyone. | Explicit opt-in, separate from compulsory declarations. Counter is server-backed, not a marketing number. Show unavailable rather than zero on error. Certificate optional in Phase 4. |
| 5K / `prizes` | Configured total over a three-place podium composition. | Do not imply equal splits or gender/age awards. Show Details soon until breakdown is provided. Mobile podium remains legible without horizontal scrolling. |
| 6K / `faq` | Native-style accessible accordion grouped around entry, payment and race day. | Deep-linkable questions, keyboard activation, expanded state. Answers sourced from approved config/copy; unknowns remain explicit. |
| 7K / `community` | Config-driven partner strip and post-event gallery space. | Partners hidden if empty. Gallery is a clear post-event placeholder without fake photos or inaccessible controls. Honour image consent and lazily load approved photos. |
| FINISH / `contact` | Organiser contact, venue, social channel and policy links. | Missing phone/email/address are pending text, never fake tel/mailto links. Verified values become actionable links. |

Desktop navigation is a subdued left-hand distance rail; the actual track is the large continuous background, not a decorative sidebar. A course-position display updates the active marker and page percentage. Mobile navigation moves to a bottom rail, with safe-area padding and no overlap with controls or the keyboard. It does not compete with a second fixed CTA. The original runner follows scroll position on the background; page progress is not a claim about physical running distance. Do not hijack scroll or pin content. Hide the moving glyph and keep a nonanimated indicator for reduced motion. Native anchors remain usable without animation JavaScript.

The revised wireframe demonstrates the continuous course, scroll-following runner, active distance markers, lane choice, bib preview and FAQ disclosure. The canvas uses document-space geometry and deterministic texture, limits pixel density to 2, draws only the viewport, and repaints on scroll/layout/selection changes rather than running a perpetual animation. Full application motion, API polling, i18n and production asset optimization remain Phase 3 work.

## Registration And Confirmation

1. Choose an eligible category, showing cost, remaining slots, age rule and registration window.
2. Enter full name, gender, DOB, +91 mobile, email, city/village, category, shirt size, emergency name/phone and optional blood group. Compute age at race date on both client and server; do not use a rounded day count.
3. Require separate medical declaration, liability waiver and DPDP consent. Pledge is optional and unchecked. Detect under-18s from DOB, require guardian name/phone/consent regardless of whether a user remembered to select a minor toggle; legal review must settle verifiable parental consent requirements.
4. Review bib preview and exact total; verify Turnstile server-side. Start the 15-minute hold only when the server accepts the registration, not while the visitor types. Use server expiry for the countdown and recovery.
5. Free price zero bypasses Checkout and enters the same atomic confirmation/bib pipeline. Nonzero price creates a server Order; open Standard Checkout with handler, not callback_url. Preserve the registration across an interrupted checkout; never imply the order was cancelled solely because the modal closed.
6. Signature verification moves only an eligible pending entry to PAID_UNCONFIRMED; never downgrade an already confirmed entry. Show "Payment received. Waiting for confirmation." Poll a protected status endpoint with bounded backoff, giving support/recovery options on prolonged delay.
7. A verified capture/paid webhook confirms once, assigns an atomic category bib, and schedules PDF/QR/email via durable retryable work. Finish-tape and stamp happen once; reduced-motion users see the final state directly. Only now expose downloads.
8. Confirmation offers PDF, timezone-correct ICS, WhatsApp text and an image download/Web Share option. A website cannot promise direct Instagram Story posting; offer native sharing where supported and download fallback. Public bib/QR contains only the public token and approved display fields.

Mobile registration is single-column: category > form groups > bib/review > submit. Desktop uses the same reading order with a sticky, compact preview beside the form. Error summary links to fields, inline errors remain visible, and focus moves to the first invalid field. No public/form PII in URLs, analytics, localStorage or logs. The prototype name field is in-memory only and never sends data.

## Payment And Capacity Decisions To Carry Forward

- Lock the category counter using PostgreSQL `SELECT ... FOR UPDATE`; include confirmed entries and active holds in capacity. Allocate sequential bibs per category atomically; bib starting values belong in config. Enforce database uniqueness, including the normalized mobile + DOB + category active-confirmed duplicate rule and offline confirmations.
- Do not hold a DB row lock across a slow Razorpay HTTP request. Reserve/commit a hold, create the Order, then attach it durably. Plan crash/timeout recovery without blindly creating duplicate Orders or losing capacity.
- Store unique webhook event IDs and unique payment IDs. `payment.captured` and `order.paid` may refer to the same payment: one bib, one confirmation transition, one logical email. Failed attempts cannot reverse a later captured payment. Refund events need refund-level identity; payment-level deduplication must not swallow later refunds.
- Check persisted order binding, expected INR amount/currency, capture status and relevant entity relationships, not just the signature. Refund processing updates state only when reconciled to the correct payment/refund.
- Expire pending holds using a durable scheduled job, not a per-request in-process timer. Confirm-versus-expire races use the same lock. A capture arriving after release must never oversell: reacquire capacity atomically or enter a visible exception/refund workflow. This needs organiser approval before Phase 4.
- Every 30 minutes reconcile PAID_UNCONFIRMED Orders using authenticated provider reads. The brief reserves automatic confirmation for captured/paid webhooks: under that rule reconciliation records evidence and alerts/retries webhook recovery, but does not invent a webhook. Approve a captured-provider-API fallback explicitly if desired. Also reconcile Order-creation ambiguity and late captures.
- Keep durable confirmation side effects separate from DB commits (outbox or equivalent). Retrying PDF/email must not allocate another bib or hold a webhook response open. Schema additions for jobs, sessions, audit and refunds are to be finalized in their implementation phases.

## Data, Privacy And Admin

Core tables: categories, registrations (all form/consent fields, status, unique bib and public token, hold and audit timestamps), payments (unique provider IDs, amount and JSONB payload), webhook_events, pledges, checkins and admin_users. Restrict access to provider payloads: they may contain PII even when logs are masked. Record consent version/time, restrict retention, redact logs and define deletion/support procedures in the privacy draft. Public pledge response exposes only a count, not a directory of names/villages.

Admin uses bcrypt and opaque server-managed sessions in Secure, httpOnly, SameSite cookies, CSRF protection, expiry/logout and rate-limited login. Every admin endpoint checks role. Volunteers can look up/check in approved bib fields; only admins can export PII, change config, refund, resend or enter offline registrations. Cash entries use CONFIRMED_OFFLINE and the same capacity/bib rules.

Dashboard: category/status/day counts, revenue, slots, shirt-size totals and pledges. Entries: search, filters, CSV/Excel with formula-injection protection, resend, refunds and offline entry. Scan view: camera permission/error states, manual lookup fallback, HTTPS requirement. Queue minimal opaque scan tokens and idempotency keys in IndexedDB for flaky networks; show "Queued, not yet checked in", reauthorize and validate on sync, handle duplicates, expire queue and clear on logout. Never claim a server check-in occurred while offline.

## Legal Draft Plan

About, Contact, Pricing, Terms, Privacy and Cancellation/Refund pages are mandatory project deliverables for Phase 3. All must show a visible draft label until organiser review, and use config legal identity/contact details. Do not describe draft generation as legal advice or guaranteed Razorpay approval.

Privacy draft must specify purposes, data fields, processors (gateway/email/anti-bot/hosting), retention, rights/contact, guardian consent and DPDP Act 2023 review. Verify current applicable rules with qualified review before launch. Optional awareness pledge or publicity consent cannot be bundled into registration consent. Refund draft separates request window, approval time and bank-credit time in days, plus cancellation/postponement, failed/duplicate payments and offline payments. Missing policy periods block go-live, not invite invented commitments.

## Components And Delivery Budget

Public: EventProvider, LanguageSwitch, RaceHeader, TrackProgress, StartLineHero, SplitClock, StarterFlagLink, LanePicker, CategoryAvailability, RouteStrip, LazyRouteMap, BibPreview, PledgePanel, PrizePodium, FAQAccordion, PartnerStrip, Gallery, ContactBlock and PolicyLayout.

Registration: RunnerFields, EmergencyFields, GuardianFields, ConsentGroup, TurnstileField, ReviewSummary, HoldTimer, CheckoutLauncher, PaymentStatus, FinishTape, PublicBib and ShareActions.

Admin: SessionGuard, Metrics, RegistrationTable, ExportActions, RefundDialog, OfflineEntryForm, ConfigEditor, CheckInScanner and ScanSyncQueue. UI guards are convenience only, never the authorization boundary.

Initial JS budget: less than 200 KB gzip across initial route scripts, measured from actual build output. Lazy-load registration/schema tooling, Framer Motion features where practical, Leaflet, admin charts/scanner and Checkout. Keep PDF/QR generation server-side. Reserve image dimensions, self-host subset fonts and avoid animation on layout properties. Framer Motion is the selected library; no GSAP addition. Use native disclosure/controls before introducing dependencies.

SEO in Phase 3: server/prerendered route-specific metadata for crawlers, English/Tamil metadata and language attributes, SportsEvent JSON-LD from config, canonical URLs, sitemap and robots. Omit unknown time/geo/offers rather than fabricate values. Open Graph/Twitter cards use the actual poster. Exclude admin, success and public-token pages from indexing; robots is not access control. Optional Plausible/Umami must be cookieless and reviewed with the complete third-party setup before claiming a banner is unnecessary.

## Verification And Phase Gates

| Phase | Deliverable and exit check |
| --- | --- |
| 1 | Research, this spec and local HTML. Check 390px/1440px layout, anchor targets, keyboard lane choice, bib preview and pending-data states. Stop for approval. |
| 2 | Monorepo, pinned compatible dependencies, complete `.env.example`, ignored `.env`, Compose nginx/backend/Postgres 16, YAML loader, initial Alembic migrations, `/api/event`, health/readiness. Verify config validation, no secret exposure, migration and Compose startup. Stop. |
| 3 | Public sections, actual EN/TA i18n, clock/motion, config-fed lanes, legal drafts, SEO. Give 390px and 1440px screenshots; keyboard, reduced-motion and basic accessibility checks. Stop. |
| 4 | Test-mode orders/verify/webhooks, capacity, bib/PDF/QR/SMTP, free path, recovery and jobs. Pytest valid/invalid signatures, event/payment idempotency, real PostgreSQL concurrency, age boundaries and free path with mocked Razorpay HTTP; Vitest schema/bib tests; Playwright real test-mode Checkout through confirmed bib using a reachable webhook endpoint. Clearly separate mocks from provider tests. Stop. |
| 5 | Auth/roles, dashboard/exports/refunds/offline entries, camera/manual check-in, queued sync. Test denied access, CSRF, duplicate scan, reconnect, session expiry and refund recovery. Stop. |
| 6 | Restrictive same-origin CORS, CSP verified with Razorpay/Turnstile, TLS via Caddy/Let's Encrypt, rate limits, no PII logs, backups and restore rehearsal, security/performance pass. Lighthouse mobile >=90 performance and >=95 accessibility, initial JS <200 KB gzip; archive actual measurements. README covers current provider test details, deploy/rollback, live keys, webhook dashboard setup, legal approval and backup procedures. |

No quality gate is claimed complete until executed in its phase. Full performance, Tamil accessibility and payment/security audits do not apply to this static sketch. Later phases require separate go-ahead.

### Phase 1 Checks Executed

On 2026-11-26, opened the local HTML directly in the integrated browser and ran Playwright checks at 390x900 and 1440x900. Both had no document horizontal overflow, no empty event-copy bindings and no broken section anchors; the next section began inside the first viewport. Also checked 390x844 for the mobile composition.

Keyboard ArrowRight changed the selected native lane radio and updated the bib category. A synthetic preview name and shirt size updated the bib correctly. FAQ disclosure opened, and reduced-motion emulation reported no runner animation. Preview values were reset after checking. VS Code reported no diagnostics in the HTML or its copy fixture. These checks do not certify the future production UI, payment flow, performance budget or legal compliance.

Revision checks on the same date: rendered and inspected the continuous course at 390px and 1440px, with transparent backgrounds on every main section and no horizontal overflow. After viewport repaint settled, a sampled row of the same course coordinates matched pixel-for-pixel at scroll offsets 400 and 600 on each width. Verified canvas track pixels, reduced-motion runner removal, keyboard lane selection and bib updates. At mobile scroll offsets 0, 800, 1600 and 2400, pixel checks found the runner's yellow jersey inside the viewport in the second lane. Initial samples taken during resize/repaint were inconclusive and were rerun after paint; these are prototype checks, not a production performance certification.

## Open Questions

1. Supply the event poster at `assets/poster.jpg` and confirm permission to use it. Confirm official English/Tamil spelling and a Tamil copy reviewer.
2. Confirm start/reporting times, coordinates, approved routes, stations, cutoffs, accessibility and bib collection.
3. Confirm category fees (explicit zero if free), caps, minimum ages, inclusions and registration opening/closing times.
4. Supply KYC-matching organiser name, support phone/email/address, prize breakdown and approved refund periods/policies.
5. Before Phase 4, approve the late-capture/no-capacity refund policy and whether authenticated captured-payment reconciliation may confirm without a webhook.
6. Before deployment, identify domain, SMTP provider, Turnstile configuration and a public staging webhook host. Enter secrets only through local environment configuration, never chat or frontend code.