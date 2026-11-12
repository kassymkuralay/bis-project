-- =====================================================================
-- Week 11 - check relations and data of the project database (SQLite)
-- Author: Kassym Gulnaz.  Read-only: these queries change nothing.
-- Run:  sqlite3 -header -column backend/gym_booking.db < check_database_sqlite.sql
-- Sections 2-6: an empty result = OK.
-- =====================================================================

.print '=== 1. ALL RELATIONSHIPS (foreign keys) ==='
SELECT 'bookings' AS child_table, "from" AS fk_column, "table" AS parent_table, "to" AS parent_column, on_delete
FROM pragma_foreign_key_list('bookings')
UNION ALL
SELECT 'gym_classes', "from", "table", "to", on_delete FROM pragma_foreign_key_list('gym_classes')
UNION ALL
SELECT 'payments', "from", "table", "to", on_delete FROM pragma_foreign_key_list('payments');

.print ''
.print '=== 2. ORPHAN RECORDS (expected: empty) ==='
SELECT 'booking without user' AS problem, b.id FROM bookings b
LEFT JOIN users u ON u.id = b.user_id WHERE u.id IS NULL
UNION ALL
SELECT 'booking without class', b.id FROM bookings b
LEFT JOIN gym_classes c ON c.id = b.gym_class_id WHERE c.id IS NULL
UNION ALL
SELECT 'class with unknown trainer', c.id FROM gym_classes c
LEFT JOIN trainers t ON t.id = c.trainer_id
WHERE c.trainer_id IS NOT NULL AND t.id IS NULL
UNION ALL
SELECT 'payment without booking', p.id FROM payments p
LEFT JOIN bookings b ON b.id = p.booking_id WHERE b.id IS NULL;

.print ''
.print '=== 3. booked_count CORRECT? (expected: empty) ==='
SELECT c.id, c.title, c.booked_count AS saved_count, COUNT(b.id) AS real_count
FROM gym_classes c
LEFT JOIN bookings b ON b.gym_class_id = c.id AND b.status = 'booked'
GROUP BY c.id, c.title, c.booked_count
HAVING c.booked_count <> COUNT(b.id);

.print ''
.print '=== 4. OVERBOOKED CLASSES (expected: empty) ==='
SELECT id, title, capacity, booked_count FROM gym_classes WHERE booked_count > capacity;

.print ''
.print '=== 5. TRAINER NAME MATCHES trainer_id (expected: empty) ==='
SELECT c.id, c.title, c.trainer AS name_in_class, t.full_name AS name_in_trainers
FROM gym_classes c JOIN trainers t ON t.id = c.trainer_id
WHERE c.trainer <> t.full_name;

.print ''
.print '=== 6. PAYMENT CONSISTENCY (expected: empty) ==='
SELECT 'paid but booking cancelled' AS problem, p.id FROM payments p
JOIN bookings b ON b.id = p.booking_id
WHERE p.status = 'paid' AND b.status = 'cancelled'
UNION ALL
SELECT 'amount differs from class price', p.id FROM payments p
JOIN bookings b ON b.id = p.booking_id
JOIN gym_classes c ON c.id = b.gym_class_id
WHERE p.status = 'paid' AND p.amount <> c.price
UNION ALL
SELECT 'paid without paid_at', p.id FROM payments p
WHERE p.status = 'paid' AND p.paid_at IS NULL;

.print ''
.print '=== 7. BOOKINGS WITH PAYMENTS ==='
SELECT b.id AS booking, u.name AS member, c.title AS class, b.status AS booking_status,
       p.amount, p.method, p.status AS payment_status, p.paid_at
FROM bookings b
JOIN users u       ON u.id = b.user_id
JOIN gym_classes c ON c.id = b.gym_class_id
LEFT JOIN payments p ON p.booking_id = b.id
ORDER BY b.id DESC LIMIT 10;
