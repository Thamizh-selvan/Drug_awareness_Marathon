# Research: Running Event Information Architecture

Phase 1. Reviewed 2026-11-26. Research is limited to public page content and links; no accounts were created and no registrations or payments were submitted. Observations describe the retrieved pages, not a complete usability audit. No reference site's copy, imagery, logos, or visual styling is reused.

## Observed Sources

| Source | Observed information architecture | Decision for this project |
| --- | --- | --- |
| [Tata Mumbai Marathon](https://tatamumbaimarathon.procam.in/) | Prominent sign-in/register link, event date/countdown, race categories, initiatives, philanthropy, results, partners, and detailed policy links including medical advisory, consent, waiver and entry rules. | Put date, categories and registration first. Make medical information and consent reachable before checkout, not only in the footer. |
| [TCS World 10K Bengaluru](https://tcsworld10k.procam.in/) | Sign-in portal, event overview, race-category navigation, community initiatives, philanthropy, sponsors, results, medical advisory and entry rules. | Give the cause its own section but preserve a direct route into registration. Distinguish partner roles; hide the strip when empty. |
| [Kaveri Trail Marathon](https://kaveritrailmarathon.com/) | Distances and registration status grouped under fees; transport information, category-change/refund rules, race cutoffs, support contacts and business address. | Show fees and availability together. Cover transport, category changes, cutoffs and refund eligibility in FAQs, without borrowing their rules. |
| [Chennai Marathon](https://thechennaimarathon.com/) | Visible registration-closed state and registration verification, runner community, training, accreditations, media, partners, terms, contact and privacy. Terms address age at event date, bib collection, medical responsibility and event cancellation. | Build honest closed/pending states and a recovery path for existing runners. Ask the organiser for bib collection, eligibility and cancellation policy. Do not imply accreditation or medical arrangements we cannot verify. |
| [London Marathon](https://www.londonmarathonevents.co.uk/london-marathon) | Distinct charity/international/virtual entry paths; training, fundraising, volunteering, results, partners and entry conditions. The older domain redirects here. | Keep pledge-only participation separate from paid registration. Provide volunteer access without giving volunteers organiser permissions. |
| [Berlin Marathon](https://www.bmw-berlin-marathon.com/en/) | Current page bridges to a new edition/brand and lottery entry while retaining results, galleries, videos and finisher content; footer includes accessibility and participation terms. | Model pre-event, race-day and post-event states. Keep photo/results content distinct from active registration. |

Retrieval limits: the Chennai Trail Marathon domain and an attempted TCS category FAQ URL did not yield usable content. No findings are attributed to those pages. FAQ recommendations below are our synthesis of the retrieved entry rules and support content, not copied FAQ answers. External checkout steps behind sign-in were not inspected.

## Proposed Runner Journey

1. Identify the event, date, venue, cause and registration status immediately.
2. Compare distances, fees, minimum age, available places and inclusions before providing personal information.
3. Review route/safety information; choose a category using a keyboard-accessible control.
4. Complete runner, emergency and consent details; review the provisional bib and exact payable total.
5. Pay through hosted Checkout, or confirm a genuinely free category without the gateway.
6. See an explicit pending state until server confirmation; then obtain bib, calendar entry and sharing options.
7. Recover a registration or resend the bib without exposing private details or creating a duplicate entry.

The scrolling race is a navigation aid, not a prerequisite: visitors can jump directly to registration, pricing, accessibility information or contact. No scroll hijacking, forced animations, or unlock-to-proceed sections.

## FAQ Topics To Resolve

- Eligibility: age on event day, minors/guardians, walking, accessibility and category changes.
- Entry: opening/closing dates, exact fees, inclusions, available places and duplicate registrations.
- Payment: interrupted Checkout, money debited but confirmation pending, bib resend and support.
- Race day: reporting/start time, transport/parking, bib collection, ID requirements, baggage and cutoffs.
- Safety: hydration, medical support, emergency instructions, weather and cancellation.
- Policies: refund request deadline versus refund processing time, transfers, privacy and guardian consent.

Unknown answers remain pending. Do not claim refreshments, medals, insurance, certified distances or guaranteed prizes without organiser confirmation.

## Official Technical Documentation Checked

These are planning checks, not proof of an integration. No packages were installed or versions selected in Phase 1. Recheck relevant documentation and package compatibility immediately before implementing each integration.

| Documentation | Verified guidance | Consequence |
| --- | --- | --- |
| [Razorpay Standard Checkout](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/) | Create Orders server-side; amount is an integer in currency subunits; pass the returned order ID to Checkout. The handler receives payment ID, order ID and signature. Verify using the server-stored order ID. Python examples use `client.order.create` and `client.utility.verify_payment_signature`. Receipt maximum is 40 characters. | Use a registration UUID as receipt, INR paise and the official SDK. Never trust client amount or returned order ID as the canonical order. Signature success alone must not issue a bib. |
| [Razorpay webhook validation](https://razorpay.com/docs/webhooks/validate-test/) | HMAC-SHA256 over raw request body using webhook secret; Python SDK exposes `verify_webhook_signature`. Duplicate events are identified by `x-razorpay-event-id`; delivery order is not guaranteed. | Validate before parsing, deduplicate events transactionally and make confirmation independently idempotent per payment/registration. A public reachable staging endpoint is needed; localhost is not a webhook destination. The current page lists restrictions on common tunnel domains, so confirm the actual staging hostname. |
| [Razorpay test integration](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/#2-test-integration) | Test UPI IDs include `success@razorpay` and `failure@razorpay`; domestic Visa example is `4100 2800 0000 1007`, with random CVV and future expiry. UPI Intent/QR needs separate live-mode consideration. | Recheck these values in Phase 4 before putting them in README. Real test-mode Checkout and webhook evidence are distinct from mocked tests. Never use real card data in automated tests. |
| [FastAPI tutorial](https://fastapi.tiangolo.com/tutorial/) | Official tutorial covers request models, dependency injection, security, CORS, testing and development server workflow. | Keep validation/server authorization in FastAPI. Pydantic v2 and Python 3.12 are project requirements; verify installed compatibility during Phase 2. This tutorial read did not validate a database or scheduler design. |
| [Vite guide](https://vite.dev/guide/) | React TypeScript template exists; current guide states Node 20.19+ or 22.12+, with possible stricter template requirements. | Check the installed Node runtime and package engines before scaffolding. Explicitly retain React 18 instead of inheriting an unconstrained template version. |
| [Tailwind with Vite](https://tailwindcss.com/docs/installation/using-vite) | Current setup uses `tailwindcss`, `@tailwindcss/vite`, the Vite plugin and `@import "tailwindcss"`. | Do not mix older configuration tutorials with the selected release. Check browser support against the Android target. |
| [Motion React installation](https://motion.dev/docs/react-installation) | Current docs use the `motion` package and `motion/react` imports, require React 18.2+, and need no special Vite configuration. | The brief fixes **Framer Motion**. Keep `framer-motion`, verify its published package/peer dependencies and corresponding APIs in Phase 3; do not silently switch packages based on the renamed documentation. |

## Design Implications

- Keep the event identity and practical information above the fold; show a hint of the next section.
- Use a short direct registration route alongside the longer race-page story.
- Represent unknown price, sold out, closed, free and paid as different states.
- Never invent a countdown target from a date whose start time is unknown.
- Route and elevation illustrations must not look like a verified course before route data exists.
- External references supplied information architecture only. The original track, bib and podium compositions are developed for this brief.