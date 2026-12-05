# AI usage

We used AI tools as assistants. Every AI suggestion was read, run and tested by the team member who committed it; nobody committed code they could not explain. No API keys, passwords or personal data were pasted into AI tools.

The product itself also uses AI: the **AI support chat** calls Google Gemini from the backend (`backend/app/support.py`). The key lives only in server environment variables (`GEMINI_API_KEY`), never in GitHub or the browser.

## By team member

Each member fills in their own rows (student ID, no names).

### 24B032147 — Requirements, admin overview, notifications, AI support chat

| AI tool | Used for | What I checked or changed |
|---|---|---|
| Claude | Explaining the existing FastAPI/React code and planning where my parts fit without touching teammates' files | Checked every proposed edit against the files; kept changes in shared files (`main.py`, `App.tsx`) to a few lines and told the team |
| Claude | Drafting `admin_overview.py`, `notifications.py` and their tests | Found that SQLite drops the UTC marker, so admin times were shown 5 hours early; added `as_utc()` and a test. Ran all tests before each push |
| Claude | Drafting the AI support chat (`support.py`, `SupportChat.tsx`) and recommendations (`recommendations.py`) | Tested in the browser: fixed an expired model name, added a model fallback chain and timeouts, moved date/time calculation from the AI into code after the AI mixed up "tomorrow", made recommendations rule-based so the AI cannot invent classes |
| Claude | UI feedback (notification toast shown once, readable font sizes) | Checked every page visually; changed only `font-size` values in `styles.css` and verified that no other property changed |

### 24B032146 — Application and Development

| AI tool | Used for | What I checked or changed |
|---|---|---|
| ChatGPT | Requirements, implementation planning, and booking and membership business rules | Used it to clarify the work before coding. I checked the resulting rules against the existing flows in backend/app/postgres_api.py, frontend/src/bookingRules.ts, and backend/app/time_utils.py, including the Almaty calendar-day boundaries. |
| OpenAI Codex | Class pages, class search and filters, booking and cancellation | Used it to inspect and change frontend/src/ClassesPage.tsx, frontend/src/App.tsx, and backend/app/postgres_api.py. I checked that search, date, trainer, type, branch, and sorting filters work together, and reviewed the backend duplicate, capacity, booking, and cancellation tests in backend/tests/test_postgres_api.py. |
| OpenAI Codex | Membership lifecycle and demo payment connection | Worked on frontend/src/MembershipsPage.tsx, frontend/src/PaymentReceipt.tsx, backend/app/postgres_api.py, and backend/migrations/week16_membership_lifecycle.sql. I checked purchase, renewal, cancellation, plan-change, receipt, and membership-coverage flows with the isolated backend tests. |
| OpenAI Codex | Responsive UI, navigation, and localization | Worked on frontend/src/App.tsx, frontend/src/AppLayout.tsx, frontend/src/styles.css, and frontend/src/i18n.ts. I reviewed the Guest, Member, Trainer, Staff, and Admin views and checked that the English, Russian, and Kazakh labels remained available. |
| OpenAI Codex | PostgreSQL migrations and trainer rating snapshots | Reviewed backend/migrations/week15_trainer_attendance.sql and week17_trainer_review_ratings.sql, plus the matching PostgreSQL models and tests. I fixed a PostgreSQL migration catalog-column reference: the old information_schema.key_column_usage query used referenced_* fields that view does not provide, so the preflight now checks relationships with pg_constraint and pg_attribute. I also kept trainer snapshots nullable so historical attendance and reviews are not assigned to a trainer without evidence. |
| OpenAI Codex | Schedule performance optimization | Checked backend/app/postgres_api.py, backend/app/database.py, frontend/src/api.ts, and their regression tests. The recorded schedule timing improved from 18.1 seconds to 1.70–1.86 seconds for warm requests; I also checked that retries and caching did not make booking or private member data stale. |
| OpenAI Codex | Team integration, testing, and deployment preparation | Reviewed teammate changes, resolved integration issues, and ran the backend and frontend tests, TypeScript typecheck, production build, Python compile check, and git diff checks. I also checked public health/readiness and frontend connectivity. I did not perform live PostgreSQL write-path testing for this release. |
| OpenAI Codex | Global search and localization | Updated the integrated search across classes, trainers and branches in `frontend/src/GlobalSearch.tsx`, `frontend/src/api.ts`, and `backend/app/postgres_api.py`. Checked the search tests for partial and case-insensitive matching, empty results and limited public fields; checked difficulty labels, class counts and search labels in `frontend/src/i18n.ts` and `frontend/src/classLabels.ts` for EN/RU/KK. |
| OpenAI Codex | Guest Pass booking and attendance permissions | Updated `backend/app/postgres_api.py`, `backend/app/postgres_models.py`, `backend/app/schemas.py` and the related frontend flows. Checked the isolated backend tests for membership eligibility, one-use redemption, zero-charge booking, capacity, cancellation, role restrictions and check-in. The project owner applied the additive Week 18 migration in Supabase; my follow-up read-only connection was unavailable, so I have not claimed live PostgreSQL verification. |

### 24B032145 – Data & Database

| Task | AI tool | What AI gave me | What I checked or changed |
|---|---|---|---|
| Database schema and ER diagram (users, classes, bookings, payments, memberships) | Claude | Draft SQL tables, keys and notes on normalization | Ran the SQL in DataGrip, checked primary and foreign keys and that each booking links one member to one class session; renamed some columns to match our backend models |
| Payment statistics API (`backend/app/payment_stats.py`) | Claude | Draft FastAPI endpoint with totals, revenue by day, method and source | Made it read-only and admin-only; checked the numbers against the payments table (total 56,500 ₸, 8 paid payments, average 7,063 ₸); fixed dates shown in UTC instead of local time |
| Payment dashboard page (`frontend/src/PaymentStatsDashboard.tsx`) | Claude | React component with KPI cards, 7/30/90-day filter and bar chart | Tested on the live site; found that days with no payments were painted black and fixed it (PR #11); added a table view and EN/RU/KK texts |
| Admin page speed and fixes (PR #15) | Claude | Short read cache in `api.ts`, background loading of admin pages, Notifications loading fix | Checked that any create, update or delete clears the cache so old data is not shown; checked that Refresh buttons always load new data; did not change backend or the database |

I did not run any migrations on the shared Supabase database, and I never put passwords or keys in the repository.

### 24B032148 — Testing, Analytics & Integration

| AI tool | Used for | What I checked or changed |
|---|---|---|
| Claude | Helped me connect class reviews to the attendance journal in `reviewable_classes` and `save_class_review` | Made the changes myself and checked how reviews and attendance work in the code and on the site |
| Claude | Code for the class attendance journal (Mark present / Undo mark, access only for the class trainer and the admin) and site design (favicon, card hover, page fade-in, Back to top button in EN/RU/KZ, reduced-motion support) | Ran the frontend tests and checked the buttons and animations in the browser |
| Claude | Restricting class reviews to members marked as attended: server check with 403 error, error message in `ReviewsPage.tsx`, EN/RU/KZ translations, backend test case | Applied the changes line by line in the GitHub editor and reviewed the diff in PR #16 |
| Claude | Structuring test case documents (weeks 10–12, 36 test cases) and explaining Git workflow (branch, pull request, Vercel "Deployment was blocked") | Ran every test case on the real site myself and recorded actual results; worked in branch `aihanym-att` and opened PR #16 |

### 24B031673 — Profile, password recovery, guest passes, promo codes and class reviews

| AI tool | Used for | What I checked or changed |
|---|---|---|
| ChatGPT / OpenAI Codex | Understanding the existing project and preparing promo code and class review changes | Integrated the AI-assisted changes, checked the changed files in my branch and ran the frontend build locally. |
| ChatGPT / OpenAI Codex | Reviewing payment amounts and password recovery | Integrated fixes for receipts showing the original price after a discount and for expired recovery locks. The assistant ran regression tests in an isolated environment. |
| ChatGPT / OpenAI Codex | Guest Pass loading, recovery messages and form readability | Integrated the loading correction, localized recovery messages, larger labels and mobile checkout layout adjustments. Checked that the production build passed. |
| ChatGPT | Git workflow and troubleshooting | Checked my Git author name and verified email, committed as my own account, pushed banu-check-fixes and opened a pull request for review. |

The assistant reported 75 backend and 27 frontend tests passing during my earlier review, plus browser checks against an isolated test database. These are earlier results, separate from the team's later test totals. I did not independently repeat the backend/browser tests or verify the live Supabase write flows. Local account testing was blocked because my frontend could not reach the backend. I did not run migrations on the shared Supabase database.
