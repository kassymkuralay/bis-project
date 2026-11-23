# Form & Field — Gym Booking System

React + TypeScript + Vite frontend and FastAPI backend for members, trainers, staff, and administrators. The application includes class and branch browsing, class booking, simulated payments, memberships, trainer attendance/check-in, notifications, profile settings, and role-protected management pages.

## Local development

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

If no local `backend/.env` exists, copy the safe template with `cp -n .env.example .env`, then set a private `JWT_SECRET_KEY`. The example uses SQLite as a local default. SQLite startup initialization is limited to that development database. PostgreSQL startup does not create tables or run migrations; use reviewed SQL migrations separately.

Start FastAPI from `backend/`:

```bash
uvicorn app.main:app --reload
```

The API is at `http://127.0.0.1:8000`, OpenAPI/Swagger is at `http://127.0.0.1:8000/docs`, and readiness is at `http://127.0.0.1:8000/api/health/ready`.

### Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Vite prints the local website URL, usually `http://127.0.0.1:5173`. Local development uses `VITE_API_URL=http://127.0.0.1:8000` from the frontend template. Production builds require `VITE_API_URL` to be set to the hosted API origin; they do not fall back to localhost.

## Checks

```bash
# frontend/
npm test
npm run typecheck
npm run build

# backend/
python -m unittest discover -s tests
python -m compileall -q app tests
```

The backend test suite sets an isolated SQLite test URL. It does not verify live Supabase connectivity or PostgreSQL locking behavior.

## Deployment

See [DEPLOYMENT.md](DEPLOYMENT.md) for Render and Vercel configuration. Hosting credentials belong in the hosting provider's private environment settings, never in source code or frontend variables. Payments are simulated by the application; no external payment provider is configured by these deployment files.
