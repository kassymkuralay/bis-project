# Deployment preparation

This project is prepared for a FastAPI service on Render, a Vite static site on Vercel, and the existing Supabase PostgreSQL database. These instructions do not apply migrations or create hosting resources.

## 1. Keep configuration private

- Do not upload `backend/.env`, `backend/.env.staging`, or any production credential file. The root `.gitignore` excludes `.env` files.
- Keep `backend/.env.example` and `frontend/.env.example` as placeholder/local templates only.
- Generate a new production `JWT_SECRET_KEY` with at least 32 random characters. Save it only in Render's environment settings.
- Use Supabase's SSL-required connection string. Prefer the Supabase session pooler for hosted app connections, and store the URL only in Render's `DATABASE_URL` secret setting.
- Never place the Supabase URL or JWT secret in `VITE_API_URL`, frontend source, `vercel.json`, or GitHub.

## 2. Set up the Vercel project and obtain its origin

1. Import the GitHub repository in Vercel, set **Production Branch** to `main`, and set **Root Directory** to `frontend`. Keep `kuralay` as the integration/review branch, not the production source.
2. Set `npm run build` as the build command and `dist` as the output directory.
3. Vercel can make the initial static build without `VITE_API_URL`; API-backed interactions will show a clear configuration error until the backend is ready. Copy the intended stable Vercel production origin for the backend CORS settings.

## 3. Deploy the backend on Render

1. In Render, choose **New → Blueprint**, select the repository, and set the service's production branch to `main`. Render reads the root `render.yaml` and creates the `gym-booking-api` web service from `backend/`. Do not use `kuralay` as the production source.
2. In the Render service environment, set the private values for `DATABASE_URL`, `JWT_SECRET_KEY`, `CORS_ORIGINS`, and `FRONTEND_BASE_URL`.
   - `DATABASE_URL`: SQLAlchemy URL in the form `postgresql+psycopg://<user>:<password>@<session-pooler-host>:5432/postgres?sslmode=require`. Use the Supabase session pooler, keep the real credentials only in Render's private environment settings, and do not use the old local PostgreSQL host. The `+psycopg` driver name is required because the backend installs psycopg 3, not psycopg2.
   - `JWT_SECRET_KEY`: newly generated production-only key, not a development or staging key.
   - `CORS_ORIGINS`: the exact Vercel production origin(s), comma-separated, with no path.
   - `FRONTEND_BASE_URL`: the primary Vercel HTTPS origin, with no trailing slash.
3. Keep `DATABASE_SSLMODE=require`. The Blueprint starts FastAPI with Render's `$PORT` and uses `/api/health` as its liveness check. This route stays responsive when Supabase is temporarily unavailable; it does not imply database readiness.
4. Confirm `/api/health` and `/api/health/ready` return success from the Render service before connecting the frontend. Readiness applies bounded PostgreSQL connect and pool timeouts and returns HTTP 503 when the database cannot be reached.

The normal production startup must not create tables or run migrations. Review and apply database migrations separately to a staging copy first; do not run them from the Render start command.

## 4. Finish the frontend environment on Vercel

1. Add `VITE_API_URL` as a Vercel environment variable for Production and Preview, set to the Render API's public HTTPS origin (no trailing slash).
2. Redeploy the frontend. Check direct navigation and refresh on `/classes`, `/bookings`, `/account`, `/staff/attendance`, and `/admin/users`. `frontend/vercel.json` supplies the SPA route fallback.
3. If using a custom Vercel domain, add that exact origin to Render's `CORS_ORIGINS` and update `FRONTEND_BASE_URL`, then redeploy the backend.

The production frontend does not fall back to localhost when `VITE_API_URL` is missing; API requests show a clear configuration error instead. Set the Vercel variable before expecting API-backed pages to work.

## 5. Final deployment checks

- Verify public health and database readiness endpoints.
- Log in using existing authorized staging accounts; do not create or change production users during deployment checks.
- Check Member, Trainer, Staff, and Admin navigation and protected API endpoints.
- Check class availability, booking, demo payment, cancellation/refund, check-in and attendance against staging data only.
- Confirm CORS allows only the intended frontend domains and that no credentials appear in browser bundles, Git history, or logs.
- Real email delivery is available only after SMTP settings are configured and tested. Payments in this project are simulated; no real payment provider is configured by this deployment plan.

## 6. AI support chat (optional)

- Create a free Gemini API key at https://aistudio.google.com/apikey.
- In Render, add `GEMINI_API_KEY` as a private environment value of `gym-booking-api` and redeploy. Never put the key in GitHub, `vercel.json` or any `VITE_` variable.
- `GEMINI_MODEL` is a comma-separated list: the main model first, then backups used when Google reports it busy (503), over quota (429) or retired (404).
- Without a key the chat still works with built-in quick answers, so the site does not break.

