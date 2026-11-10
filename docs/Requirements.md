# Gym Booking System — Requirements

| | |
|---|---|
| **Team** | CoreFive |
| **Owner** | Kassymbay Nazym — Systems Analysis & Requirements |
| **Version** | 1.0 · Week 10 |
| **Stack** | React + TypeScript · FastAPI · PostgreSQL (SQLite fallback) |

---

## Weekly status — Nazym

### What I completed this week (Week 10)

| # | Result | Where in this file | Size |
|---|---|---|---|
| 1 | Defined the **problem, users and 3 roles** with clear permissions (can / cannot) | Sections 1–2 | 3 roles · 401/403 rules |
| 2 | Wrote **12 functional requirements** with priorities | Section 3 | 12 FR (11 Must, 1 Should) |
| 3 | Wrote **10 user stories with 23 acceptance criteria** in Given / When / Then form | Section 4 | 10 US · 23 AC |
| 4 | Defined **10 business rules** and where each rule is enforced (database or backend) | Section 5 | 10 BR |
| 5 | Built the **current vs planned table** — every feature mapped to its requirements and its week | Section 7 | 14 features |
| 6 | Added **5 non-functional requirements** and the **out-of-scope** list | Sections 6, 8 | 5 NFR · 4 out of scope |
| 7 | **Trainers table and roles in the database** (promised last check): defined the Trainers entity, its 1 : M link to Classes and the `role` field for Member / Staff / Admin; implemented with Gulnaz | Section 9 + pgAdmin | 1 table · 1 FK · 3 roles |

**Why it matters:** every developer task, database rule and test case in our project now comes from one written source. Aihanym's test cases check the acceptance criteria; Gulnaz's database enforces the business rules; Kuralay's endpoints implement the functional requirements.

### What I will complete next week (Week 11)

| # | Measurable task | Result I will show | Depends on |
|---|---|---|---|
| 1 | **UML Class Diagram** of our 5 database tables with attributes, keys and 1 : M relationships | Diagram that matches the tables in pgAdmin one to one | Gulnaz — final table structure |
| 2 | **Activity Diagram** of the booking process, including the 3 error paths: class full, already booked, not logged in | Walk through the booking flow on the diagram | — |
| 3 | **Requirements ↔ tests check:** match Aihanym's 12 test cases to my 23 acceptance criteria and update the status table after the Week 11 demo | Table: user story → test case → Done / Planned | Aihanym — test results |

**Deadline:** next practical lesson (Week 11).

---

## 1. Problem and purpose

**Problem.** Gym members cannot see the class schedule online or book a place. Staff manage bookings by hand and do not know which classes are full or popular.

**Solution.** A web system where members book classes online, staff manage classes and trainers, and the admin sees live booking numbers.

**Main user process — must work end to end by Week 15:**

```mermaid
flowchart LR
    A[Register] --> B[Log in] --> C[View classes<br/>trainer + free places] --> D[Book a class] --> E[My Bookings] --> F[Cancel booking]
```

---

## 2. Users and roles

| Role | Who | Goal | Can | Cannot |
|---|---|---|---|---|
| **Member** | Gym client | Book classes quickly | Register, log in, edit own profile, view classes, book, cancel **own** bookings | See other members' data; open staff/admin pages |
| **Staff** | Reception, coordinator | Run the daily schedule | Create/edit classes, add/edit trainers, assign trainers, see who booked | Manage user roles; open KPI dashboard |
| **Admin** | Gym manager | Control the system, see results | Everything staff can + manage users and roles + KPI dashboard | — |

**Access rule:** checks happen on the **backend**, not only by hiding buttons.
- Not logged in → **401 Unauthorized**
- Logged in, but wrong role → **403 Forbidden**

---

## 3. Functional requirements

| ID | The system shall… | Role | Priority | Week |
|---|---|---|---|---|
| FR-01 | let a new user register with name, email and password | Member | Must | 10 |
| FR-02 | reject registration with an email that is already used | Member | Must | 10 |
| FR-03 | let a registered user log in and log out | All | Must | 10 |
| FR-04 | let a user edit own name and email | All | Must | 10 |
| FR-05 | show upcoming classes with date, time, trainer and free places | All | Must | 11 |
| FR-06 | let a logged-in member book a class | Member | Must | 11 |
| FR-07 | show the member own bookings ("My Bookings") | Member | Must | 11 |
| FR-08 | let a member cancel own booking and return the place | Member | Must | 11 |
| FR-09 | let staff create and edit classes | Staff, Admin | Must | 12 |
| FR-10 | let staff add/edit trainers and assign a trainer to a class | Staff, Admin | Must | 12 |
| FR-11 | block staff/admin pages for users without that role | All | Must | 12 |
| FR-12 | show the admin KPIs: users, bookings, popular classes, occupancy % | Admin | Should | 13 |

---

## 4. User stories and acceptance criteria

Each acceptance criterion (AC) is a check that Aihanym can turn directly into a test case.

### US-01 · Register · FR-01, FR-02
*As a gym member, I want to create an account, so that I can book classes online.*

| AC | Given | When | Then |
|---|---|---|---|
| 1.1 | I am on the registration page | I enter name, a new email and a password | Account is created with role = Member |
| 1.2 | The email is already registered | I submit the form | I see "Email already registered"; no account is created |
| 1.3 | A required field is empty | I submit | I see which field is missing |

### US-02 · Log in · FR-03
*As a registered user, I want to log in, so that I can use the features of my role.*

| AC | Given | When | Then |
|---|---|---|---|
| 2.1 | Correct email and password | I log in | I am taken to the class list |
| 2.2 | Wrong password | I log in | I see "Invalid email or password" (does not say which one) |

### US-03 · Edit profile · FR-04
*As a user, I want to change my name and email, so that my data stays correct.*

| AC | Given | When | Then |
|---|---|---|---|
| 3.1 | I am logged in | I change my name and save | New name is shown and saved in the database |
| 3.2 | Another user has this email | I save | Change is rejected |

### US-04 · View classes · FR-05
*As a member, I want to see upcoming classes with trainer and free places, so that I can choose one.*

| AC | Given | When | Then |
|---|---|---|---|
| 4.1 | Classes exist | I open the class list | I see name, date, time, trainer and free places |
| 4.2 | A class has already started | I open the list | It is not available for booking |

### US-05 · Book a class · FR-06 — core story
*As a member, I want to book a place in a class, so that my place is guaranteed.*

| AC | Given | When | Then |
|---|---|---|---|
| 5.1 | The class has free places | I click Book | Booking is saved; free places −1 |
| 5.2 | The class is full | I click Book | "Class is full"; no booking |
| 5.3 | I already booked this class | I click Book again | "Already booked"; no second booking |
| 5.4 | I am not logged in | I try to book | Request rejected — 401 |

### US-06 · My Bookings · FR-07
*As a member, I want to see my bookings, so that I know where and when to go.*

| AC | Given | When | Then |
|---|---|---|---|
| 6.1 | I have bookings | I open My Bookings | I see **only my own** bookings with class, date, time, trainer |

### US-07 · Cancel a booking · FR-08
*As a member, I want to cancel a booking, so that another member can take the place.*

| AC | Given | When | Then |
|---|---|---|---|
| 7.1 | Active booking for a future class | I click Cancel | Status = Cancelled; free places +1 |
| 7.2 | The booking belongs to another member | I try to cancel it | Request rejected — 403 |
| 7.3 | I cancelled a booking | I book the same class again | Allowed if places are free |

### US-08 · Manage trainers · FR-10
*As staff, I want to add trainers and assign them to classes, so that members know who leads each class.*

| AC | Given | When | Then |
|---|---|---|---|
| 8.1 | I am staff | I add a trainer with name and specialization | Trainer appears in the list |
| 8.2 | A trainer exists | I assign the trainer to a class | Trainer name is shown on the class page |
| 8.3 | A trainer still has classes | Someone tries to delete the trainer | System returns an error |

### US-09 · Role protection · FR-11
*As an admin, I want each role to see only its own functions, so that data and settings are safe.*

| AC | Given | When | Then |
|---|---|---|---|
| 9.1 | I am logged in as a member | I open a staff or admin page | 403 Forbidden |

### US-10 · KPI dashboard · FR-12
*As an admin, I want to see booking numbers, so that I can plan classes and trainers.*

| AC | Given | When | Then |
|---|---|---|---|
| 10.1 | I am admin | I open the dashboard | I see total users, total bookings, popular classes, occupancy % |
| 10.2 | A new booking is made | I refresh the dashboard | The numbers change |

---

## 5. Business rules

| ID | Rule | Enforced in | Linked AC |
|---|---|---|---|
| BR-01 | One email = one account | Database (UNIQUE) + backend | 1.2, 3.2 |
| BR-02 | Bookings cannot exceed class capacity | Database + backend | 5.2 |
| BR-03 | No double booking of the same class | Database + backend | 5.3 |
| BR-04 | A member cancels only own bookings | Backend | 7.2 |
| BR-05 | Cancel returns the place; re-booking is allowed | Backend | 7.1, 7.3 |
| BR-06 | Every class has one trainer; a trainer leads many classes (1 : M) | Database (foreign key) | 8.2 |
| BR-07 | A trainer with classes cannot be deleted | Database (FK restriction) | 8.3 |
| BR-08 | A started class cannot be booked or cancelled | Backend | 4.2 |
| BR-09 | Only logged-in users book (401); only staff/admin manage (403) | Backend | 5.4, 9.1 |
| BR-10 | Passwords are never stored in plain text | Backend (hashing) | — |

---

## 6. Non-functional requirements

| ID | Area | Requirement |
|---|---|---|
| NFR-01 | Security | Passwords hashed; protected endpoints need a token; secrets in environment variables, never in GitHub |
| NFR-02 | Usability | Every error shows a clear message ("Class is full", "Already booked") |
| NFR-03 | Reliability | Database can be restored from a backup file |
| NFR-04 | Performance | Class list and booking respond in under 2 seconds with test data |
| NFR-05 | Portability | System starts from a link or one command, not only on a developer laptop |

---

## 7. Current vs planned features

"Done" = can be shown live. Status is checked in the running system before every practical lesson.

| Feature | Requirements | Week | Status |
|---|---|---|---|
| Registration | FR-01, FR-02 | 10 | In progress — verify live |
| Login / logout | FR-03 | 10 | In progress — verify live |
| Profile editing | FR-04 | 10 | In progress — verify live |
| Database: 5 tables, trainers 1 : M classes | BR-06 | 10 | In progress — verify in pgAdmin |
| Class list with trainer and free places | FR-05 | 11 | Planned |
| Book a class | FR-06 | 11 | Planned |
| My Bookings | FR-07 | 11 | Planned |
| Cancel a booking | FR-08 | 11 | Planned |
| Token protection (401) | BR-09 | 11 | Planned |
| Class management by staff | FR-09 | 12 | Planned |
| Trainer management | FR-10, BR-07 | 12 | Planned |
| Role-based access (403) | FR-11 | 12 | Planned |
| Capacity and double-booking rules | BR-02, BR-03 | 13 | Planned |
| KPI dashboard | FR-12 | 13 | Planned |

---

## 8. Out of scope (until Week 15)

- Online payment for memberships
- Separate mobile app (the website works in mobile browsers)
- Waiting list for full classes
- Several trainers for one class (possible later with a link table)

---

## 9. Data requirements: trainers and roles in the database

Task from the last status check: **"add trainers tables / roles in database"**. Designed by Nazym, implemented in PostgreSQL together with Gulnaz (Data & Database).

### 9.1 Trainers table

| Column | Type | Rule | Why |
|---|---|---|---|
| trainer_id | SERIAL | Primary key | Unique identifier |
| first_name | VARCHAR(50) | NOT NULL | Shown on the class page |
| last_name | VARCHAR(50) | NOT NULL | Shown on the class page |
| specialization | VARCHAR(50) | NOT NULL | Yoga, boxing, CrossFit — helps members choose |
| phone | VARCHAR(20) | — | Staff contact |
| email | VARCHAR(100) | UNIQUE | No duplicate trainers |
| is_active | BOOLEAN | DEFAULT TRUE | A trainer who leaves is deactivated, not deleted |

**Relationship:** `classes.trainer_id` → foreign key → `trainers.trainer_id`, **ON DELETE RESTRICT**.
One trainer leads many classes; each class has one trainer (**1 : M**). Supports BR-06, BR-07, US-08.

### 9.2 Roles

| Column | Table | Type | Rule |
|---|---|---|---|
| role | users | VARCHAR(10) | NOT NULL, DEFAULT 'member', CHECK (role IN ('member', 'staff', 'admin')) |

- A new user always gets role = **member** (AC 1.1).
- Only an admin can change a role (Section 2).
- The backend reads this field to return **403** for pages the role may not open (FR-11, BR-09).

### 9.3 Evidence

| Check | How to show it |
|---|---|
| Trainers table exists | pgAdmin → `trainers` table with test rows |
| 1 : M link works | `SELECT c.class_name, t.first_name, t.last_name FROM classes c JOIN trainers t ON t.trainer_id = c.trainer_id;` |
| Trainer with classes cannot be deleted | `DELETE FROM trainers WHERE trainer_id = 1;` → foreign key error |
| Roles stored in the database | `SELECT email, role FROM users;` → member / staff / admin |
