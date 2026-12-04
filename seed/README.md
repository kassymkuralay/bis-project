# seed/ — demo data

`seed_demo.py` fills the **local SQLite** database with demo accounts, trainers and upcoming classes.

```bash
cd backend
source .venv/bin/activate
python ../seed/seed_demo.py
```

| Role | Email | Demo password |
|---|---|---|
| Admin | admin@gym.kz | AdminDemo123! |
| Member (user) | aru@gym.kz | MemberDemo123! |

These are demo-only accounts for local testing. The script refuses to run against PostgreSQL, so it cannot change the deployed database. Running it again is safe: existing rows are kept.
