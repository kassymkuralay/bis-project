# Project overview — Form & Field (Gym Booking System)

## Problem and users
Gym members in Almaty book group classes through phone calls, Instagram messages or paper lists. They cannot see free places in real time, they forget bookings, and they do not know when a class is moved. Gym administrators keep schedules, payments and attendance in different spreadsheets, so they cannot see which classes are full or how much money each class brings.

**Users:** gym members, trainers, and administrators/staff of a multi-branch fitness studio.

## Aim
Build a web system where members can find, book and pay for gym classes in a few clicks, and where trainers and administrators manage classes, attendance and payments in one place.

## Objectives (each one can be checked)
1. A member can register, log in, search classes, trainers and branches, filter the schedule, book or cancel a class, and see current availability.
2. A member can pay for a class or buy a membership (demo payment) and see the payment history and receipt.
3. Members get in-app notifications when a booking, payment or class schedule changes.
4. Administrators manage classes, users and roles, and see an overview dashboard (bookings, occupancy, revenue).
5. The interface works in three languages (English, Russian, Kazakh), and an AI support chat answers questions and recommends classes from real site data.
6. A member with an active membership can issue a 24-hour Guest Pass; another Member can use it for one free booking, then check in through the normal attendance flow.

## Competitor analysis

| Competitor | What they do well | Weak points | How we are different |
|---|---|---|---|
| **1Fit** (Kazakhstan, subscription to many gyms) | One subscription for many studios; big partner network in Almaty | Built for the aggregator, not for one gym: the gym does not own the member data and pays a commission; no gym-level admin analytics | A gym's own system: the gym keeps its members, prices and data; admin dashboard and payment statistics for the owner |
| **Mindbody** (global gym software) | Very complete: scheduling, payments, marketing, mobile app | Expensive monthly fee, English-first, complex setup; no Kazakh language | Free/low-cost, simple setup, Kazakh + Russian + English interface |
| **Instagram / WhatsApp + Google Sheets** (what many local gyms use now) | Free and familiar to everyone | Manual, error-prone, no real-time places, no reminders, no statistics | Real-time capacity, automatic notifications, attendance and revenue reports |

## SWOT

| Strengths | Weaknesses |
|---|---|
| Full flow in one system: booking → payment → attendance → review<br>Three languages including Kazakh<br>AI support chat with personal recommendations that cannot invent classes<br>Role-based access (member, trainer, admin) and automated tests | Payments are simulated (demo), no real payment provider yet<br>No native mobile app (responsive web only)<br>Free hosting tiers: cold starts on Render, Gemini free quota |
| **Opportunities** | **Threats** |
| Many small Kazakh gyms still use Instagram and spreadsheets<br>Kaspi payment integration<br>Selling it as a SaaS to several gyms; analytics as a paid feature | Strong aggregators (1Fit) and global tools (Mindbody)<br>Personal-data and payment security requirements<br>Dependence on third-party services (Gemini, Supabase, Render) |

## Diagrams
- Use-case diagram: [diagrams/use_case.png](diagrams/use_case.png) (source: [use_case.dot](diagrams/use_case.dot))
- Complete ER diagram (all 32 PostgreSQL tables): [pre-Week-18 A2 PNG](diagrams/er.png), [updated scalable SVG](diagrams/er.svg), and [updated Mermaid source](diagrams/er.mmd). Week 18 adds nullable Guest Pass recipient and booking links without adding tables; use the updated SVG/source as the current version. The full diagram is retained as a reference; use the smaller A4 sheets in a printed report.
- A4 landscape ER sheets, exported at 300 dpi with field text sized to approximately 10 pt at the full printed size:
  - [Users and roles — PNG](diagrams/er_users_roles.png) · [SVG](diagrams/er_users_roles.svg) · [source](diagrams/er_users_roles.mmd)
  - [Classes, branches and bookings — PNG](diagrams/er_classes_bookings.png) · [SVG](diagrams/er_classes_bookings.svg) · [source](diagrams/er_classes_bookings.mmd)
  - [Membership lifecycle and branch access — PNG](diagrams/er_memberships_payments.png) · [SVG](diagrams/er_memberships_payments.svg) · [source](diagrams/er_memberships_payments.mmd)
  - [Payments and checkout — PNG](diagrams/er_payments_checkout.png) · [SVG](diagrams/er_payments_checkout.svg) · [source](diagrams/er_payments_checkout.mmd)
  - [Attendance and reviews — PNG](diagrams/er_attendance_reviews.png) · [SVG](diagrams/er_attendance_reviews.svg) · [source](diagrams/er_attendance_reviews.mmd)
  - [Member services and notifications — updated SVG](diagrams/er_member_services.svg) · [source](diagrams/er_member_services.mmd) · (the existing PNG is a pre-Week-18 export)
- Architecture: [diagrams/architecture.png](diagrams/architecture.png) (source: [architecture.mmd](diagrams/architecture.mmd))

The ER sources list the PostgreSQL tables, columns, primary keys, and foreign keys from `backend/app/postgres_models.py`, including attendance, trainer snapshots from `week17_trainer_review_ratings.sql`, and the nullable Guest Pass recipient/booking links from `week18_guest_pass_booking_links.sql`. Historical attendance, reviews and Guest Pass redemptions remain unattributed when the original relationship cannot be verified. The six A4 sheets together cover all 32 tables; cross-sheet foreign keys retain their physical target names in the field labels.

See also: [Requirements.md](Requirements.md) (functional and non-functional requirements).
