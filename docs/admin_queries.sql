-- =====================================================================
-- Admin page: SQL behind each KPI (owner: Nazym, Week 11)
-- The backend (backend/app/admin_overview.py) runs the same logic through
-- SQLAlchemy. Run these in pgAdmin to show the numbers come from the database.
-- =====================================================================

-- 1. Users per role (KPI "Users")
SELECT role, COUNT(*) AS users
FROM users
GROUP BY role
ORDER BY role;

-- 2. Number of trainers and classes (KPI "Classes")
SELECT
    (SELECT COUNT(*) FROM trainers)    AS total_trainers,
    (SELECT COUNT(*) FROM gym_classes) AS total_classes;

-- 3. Bookings per status (KPI "Active bookings")
SELECT status, COUNT(*) AS bookings
FROM bookings
GROUP BY status;

-- 4. Overall occupancy % (KPI "Occupancy")
SELECT
    SUM(booked_count) AS booked_places,
    SUM(capacity)     AS total_places,
    ROUND(100.0 * SUM(booked_count) / NULLIF(SUM(capacity), 0), 1) AS occupancy_percent
FROM gym_classes;

-- 5. Occupancy per class, most popular first ("Class occupancy" list)
SELECT
    id,
    title,
    trainer,
    starts_at,
    booked_count,
    capacity,
    ROUND(100.0 * booked_count / NULLIF(capacity, 0), 1) AS occupancy_percent
FROM gym_classes
ORDER BY occupancy_percent DESC, booked_count DESC, starts_at;

-- 6. All bookings with member and class ("All bookings" table)
SELECT
    b.id,
    b.status,
    b.created_at,
    u.name      AS member_name,
    u.email     AS member_email,
    c.title     AS class_title,
    c.starts_at AS class_starts_at,
    c.trainer
FROM bookings b
JOIN users u       ON u.id = b.user_id
JOIN gym_classes c ON c.id = b.gym_class_id
ORDER BY b.created_at DESC
LIMIT 200;
