# Form & Field — Gym Booking System

A beginner friendly starter for a university project. It has a React and TypeScript frontend, a FastAPI backend, role based permissions, class booking, and English/Russian labels.

## What is included

- Member registration, login, and server-side logout.
- Member, staff, and admin roles. Public registration always creates a member.
- Class schedules, trainer and class search, remaining capacity, booking, and cancellation.
- Atomic capacity updates and a unique database constraint to prevent overbooking and duplicate bookings.
- Staff and admins can create, edit, and delete classes.
- Admins can create accounts, search people, change roles, and remove accounts.
- Passwords are hashed with Argon2. The API validates account and class input.
- OpenAPI documentation is available at /docs while the backend is running.
- SQLite is used for the first local run. PostgreSQL is optional and is not contacted by default.

## First run: backend

Open Terminal and go to this project's backend folder:

    cd "gym-booking-system/backend"
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

Copy .env.example to .env. Replace JWT_SECRET_KEY with a private random value of at least 32 characters. You can generate one in Terminal with:

    python3 -c 'import secrets; print(secrets.token_urlsafe(48))'

Copy the generated value into .env without sharing it. Keep .env private; it is ignored by Git. The example does not contain a usable password or key.

Start the API:

    uvicorn app.main:app --reload

The API runs at http://localhost:8000. Open http://localhost:8000/docs to explore the endpoints. The first run creates a local gym_booking.db file in the backend folder. It does not connect to or change PostgreSQL.

## First run: frontend

Open a second Terminal window:

    cd "gym-booking-system/frontend"
    npm install
    npm run dev

Open the local address printed by Vite, usually http://localhost:5173.

## Make the first administrator

Public account registration is always a member account. To set up the first admin, stop the backend and run this once from the backend folder, with the virtual environment active:

    python create_admin.py

The program asks for an email and prompts for the password without showing what you type. Use at least 10 characters with a letter and a number. Sign in through the app after restarting the backend. Use the admin area to add staff, manage people, and create classes. You can also register as a member from the sign-in card.

## PostgreSQL later

The project has the PostgreSQL driver installed, but it does not use a database server unless DATABASE_URL is set. When you are ready, ask your instructor which database to use and get a dedicated project database. Then set DATABASE_URL in your private .env to a connection string in this format:

    postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE

Do not point this project at an existing database until you have permission and know which tables it contains. The application creates its own tables at startup; it does not drop or alter unrelated tables.

## Useful commands

From frontend/, npm run typecheck checks TypeScript and npm run build creates a production frontend build.

From backend/, python -m compileall app create_admin.py checks Python syntax. GET /api/health is a small API availability check.

