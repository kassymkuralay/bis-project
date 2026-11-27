# Banu: promo codes and class reviews

## Changes
- Checkout: promo input, Apply/Remove, original price, discount and final KZT amount; English, Russian and Kazakh messages.
- Server validates the code against deployment configuration and calculates the discount from the locked class price. Checkout recalculates it and rejects a stale or missing expected total before creating a booking/payment.
- Class reviews: keyboard-accessible native radio buttons styled as five stars, selected rating, existing comments and API save/update. A save disables the other review forms until it completes.
- Guest Pass, feedback page, migrations and database schema are unchanged.

## Enable promo codes (backend maintainer)
This feature extends the existing PostgreSQL API adapter used by Supabase. Deploy the backend changes together with the frontend. No migrations or SQL scripts are needed.
Set the backend environment variable (Render environment settings, or backend/.env for a configured development server):

```text
PROMO_CODES_JSON={"WELCOME10":10,"TEAM15":15}
```

Restart/redeploy the backend after changing it. Codes are reusable percentage discounts for new individual class checkout only. Values must be greater than 0 and less than 100. Codes use A-Z, 0-9, underscore and hyphen, max 32 characters; input is trimmed and uppercased. Keep configuration keys uppercase. Remove a code from configuration to deactivate it. No codes are enabled by default.

This version does not add a code-management screen, per-member redemption limits, expiration dates, membership discounts, or promo support for legacy unpaid bookings. Existing payment.amount stores the discounted total; class.price remains the published price. Payment history therefore retains the paid amount. Payments remain the project's existing DEMO simulation, not real bank charges.
The old local SQLite API does not implement the project's class checkout endpoint; validate this feature through the PostgreSQL adapter fixture below or a team-approved test deployment. Never change the shared Supabase database for testing.

## Validation
- npm test: 25 existing frontend tests passed.
- npm run build: TypeScript and Vite passed.
- python -m unittest discover -s tests: 69 backend tests passed, including 3 new promo integration tests (isolated SQLite fixture using PostgreSQL mappings).
- Promo tests cover discounted amount persisted in payment, confirmed booking, forged client amount ignored, unknown/disabled/configuration-changed codes rejected, missing expected amount rejected, member authorization, price changes and no records written on invalid checkout.
- React component interaction checks passed in a DOM simulation: invalid promo blocks checkout, valid promo sends the discounted total to payment, and a three-star review saves with its comment.
- No live Supabase calls or migrations were executed.
- Browser visual check could not run: installed Chromium launcher has no browser binary, and browser download was blocked. Verify laptop/mobile appearance after applying the changes.

## Manual checks after backend deployment
1. Sign in as a Member, choose a paid class and open checkout.
2. Enter WELCOME10 and Apply. For 2500 KZT, discount is 250 KZT and total is 2250 KZT.
3. Edit the code: discount disappears and payment stays disabled until applying it or removing it.
4. Try an invalid code, then Remove; normal checkout should become available.
5. Pay and check the payment history total.
6. Open Reviews, choose 3 stars, type a comment and save; reload and confirm the saved rating/comment. Existing backend rules allow only the member's confirmed completed bookings.
7. Check both pages at phone width and use Tab/arrow keys to select a rating.

## PR description
Add promo validation and discounted checkout, and replace class-review rating dropdown with accessible stars. Promo codes are server-configured and revalidated at payment time; no schema changes. Validation: frontend build, 25 frontend tests and 69 isolated backend tests. Requires backend deployment and PROMO_CODES_JSON configuration. Guest Pass untouched. Do not merge until team review.
