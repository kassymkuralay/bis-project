# Form & Field — Gym Booking System

| | |
|---|---|
| **Lecture time** | Friday 13:00–16:00 |
| **Group number and name** | 8 — CoreFive |
| **Team number** | 8 |
| **Project name** | Gym Booking System (Form & Field) |
| **Live site** | https://bis-project-five.vercel.app |

## Team

| Student ID | GitHub username | My contribution |
|---|---|---|
| 24B032146 | [kassymkuralay](https://github.com/kassymkuralay) | Team lead, deployment (Vercel, Render, Supabase), class pages and filters, memberships and one-time sessions |
| 24B032147 | [NazymKassymbay](https://github.com/NazymKassymbay) | Requirements, admin overview dashboard, notifications, AI support chat with personal class recommendations |
| 24B032145 | [gu1nazz](https://github.com/gu1nazz) | Payments: payment history, status, amounts; admin payment statistics dashboard |
| 24B032148 | [Aihanymk](https://github.com/Aihanymk) | Class feedback, attendance tracking (trainer check-in) |
| 24B031673 | [banubajmahan35-art](https://github.com/banubajmahan35-art) | Profile, password reset/recovery, guest passes, promo codes, class reviews |

## What the system does

Members find and book gym classes, use an eligible membership or a member-issued Guest Pass, pay for single sessions, cancel bookings, check in with a class code, and review attended classes. Trainers manage check-in for their own classes; Staff has read-only attendance access; administrators manage classes, users, bookings, payments and Guest Pass history. The interface works in **English, Russian and Kazakh**, with global search for classes, trainers and branches and an **AI support chat** based on the real schedule.

### Demo components

| Component | Status | Where in the code |
|---|---|---|
| 5+ functions: register/login, class search, booking and cancellation, Guest Pass, demo payment and receipts, memberships, notifications, attendance, reviews, AI support chat | Works | `backend/app/`, `frontend/src/` |
| Multi-language (EN / RU / KK) | Works | [`frontend/src/i18n.ts`](frontend/src/i18n.ts) |
| Search (classes, trainers and branches; class schedule filters remain available) | Works | [`frontend/src/GlobalSearch.tsx`](frontend/src/GlobalSearch.tsx), [`frontend/src/ClassesPage.tsx`](frontend/src/ClassesPage.tsx), `/api/search` in `backend/app/postgres_api.py` |
| Admin panel (overview, classes, users, bookings, payments) | Works | [`frontend/src/AdminOverview.tsx`](frontend/src/AdminOverview.tsx), [`backend/app/admin_overview.py`](backend/app/admin_overview.py), [`PaymentStatsDashboard.tsx`](frontend/src/PaymentStatsDashboard.tsx) |

### Repository structure

| Folder | What is inside |
|---|---|
| `frontend/src/` | React + TypeScript code (the website) |
| `backend/app/` | FastAPI code (the API) |
| `backend/tests/`, `frontend/tests/` | Automated tests |
| `backend/migrations/` | Reviewed SQL migrations for PostgreSQL |
| `seed/` | Demo data and demo logins for local development |
| `docs/` | Project overview, use-case and architecture diagrams, complete 32-table ER reference, and readable A4 ER diagram set, including Week 18 Guest Pass links |
| `AI_USAGE.md` | Which AI tools we used and what we checked |

Secrets are never committed: copy `backend/.env.example` and `frontend/.env.example` and fill in your own values.

### Quick start with demo data

After the backend setup below, run `python ../seed/seed_demo.py` from `backend/`, then log in as **aru@gym.kz / MemberDemo123!** (member) or **admin@gym.kz / AdminDemo123!** (admin). Demo accounts only, local SQLite only — see [`seed/README.md`](seed/README.md).

---

## Overview

React + TypeScript + Vite frontend and FastAPI backend for members, trainers, staff, and administrators. The application includes multilingual search across classes, trainers and branches; class booking and cancellation; one-use Guest Pass booking; simulated payments; memberships; trainer-generated attendance check-in codes; notifications; profile settings; and role-protected management pages.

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

Production deployments use the main branch on both Render and Vercel. Render builds the FastAPI service from backend/ using render.yaml; Vercel builds the frontend from frontend/. The kuralay branch is for integration and review, not production deployment. See [DEPLOYMENT.md](DEPLOYMENT.md) for environment setup. Hosting credentials belong in the hosting provider's private environment settings, never in source code or frontend variables. Payments are simulated by the application; no external payment provider is configured by these deployment files.
