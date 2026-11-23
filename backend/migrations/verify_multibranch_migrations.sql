-- Read-only verification queries for Week 13 and Week 14.
-- Run after both migrations on staging; every mismatch query should return 0 rows.

-- 1) The requested three demonstration branches and their supplied addresses.
SELECT branch_id, branch_name, address, city
FROM public.branches
ORDER BY branch_name;

SELECT
  count(*) AS total_branch_rows,
  count(*) FILTER (WHERE branch_name IN ('Gym Central', 'Gym East', 'Gym West')) AS demo_branch_rows,
  count(*) FILTER (WHERE
    (branch_name = 'Gym Central' AND address = 'Dostyk Avenue, Almaty, Kazakhstan') OR
    (branch_name = 'Gym East' AND address = 'Al-Farabi Avenue, Almaty, Kazakhstan') OR
    (branch_name = 'Gym West' AND address = 'Abay Avenue, Almaty, Kazakhstan')
  ) AS correctly_addressed_demo_rows
FROM public.branches;

-- 2) Expected existing class-to-branch mapping and trainer IDs.
WITH expected(class_id, class_name, trainer_id, branch_name) AS (
  VALUES
    (1,  'Yoga',              1, 'Gym Central'),
    (2,  'Pilates',           2, 'Gym East'),
    (3,  'Strength Training', 3, 'Gym West'),
    (5,  'Yoga',              1, 'Gym Central'),
    (9,  'Pilates',           3, 'Gym East'),
    (7,  'Strength Training', 2, 'Gym West'),
    (11, 'Cardio',            4, 'Gym Central'),
    (4,  'Yoga',              1, 'Gym East'),
    (8,  'Pilates',           3, 'Gym West'),
    (6,  'Strength Training', 2, 'Gym Central'),
    (10, 'Cardio',            4, 'Gym East')
)
SELECT expected.class_id, expected.class_name, expected.branch_name
FROM expected
LEFT JOIN public.classes AS gym_class ON gym_class.class_id = expected.class_id
LEFT JOIN public.class_details AS details ON details.class_id = expected.class_id
LEFT JOIN public.branches AS branch ON branch.branch_id = details.branch_id
WHERE gym_class.class_id IS NULL
   OR gym_class.class_name IS DISTINCT FROM expected.class_name
   OR gym_class.trainer_id IS DISTINCT FROM expected.trainer_id
   OR branch.branch_name IS DISTINCT FROM expected.branch_name;

-- No class may be missing branch metadata; expected result is 0.
SELECT count(*) AS classes_without_branch
FROM public.classes AS gym_class
LEFT JOIN public.class_details AS details ON details.class_id = gym_class.class_id
WHERE details.class_id IS NULL OR details.branch_id IS NULL;

-- 3) The trainer/branch bridge must contain exactly the distinct pairs implied
-- by the mapped existing classes: expected result is 0 rows.
WITH expected(class_id, class_name, trainer_id, branch_name) AS (
  VALUES
    (1,  'Yoga',              1, 'Gym Central'),
    (2,  'Pilates',           2, 'Gym East'),
    (3,  'Strength Training', 3, 'Gym West'),
    (5,  'Yoga',              1, 'Gym Central'),
    (9,  'Pilates',           3, 'Gym East'),
    (7,  'Strength Training', 2, 'Gym West'),
    (11, 'Cardio',            4, 'Gym Central'),
    (4,  'Yoga',              1, 'Gym East'),
    (8,  'Pilates',           3, 'Gym West'),
    (6,  'Strength Training', 2, 'Gym Central'),
    (10, 'Cardio',            4, 'Gym East')
), expected_links AS (
  SELECT DISTINCT expected.trainer_id, expected.branch_name FROM expected
), actual_links AS (
  SELECT trainer_branch.trainer_id, branch.branch_name
  FROM public.trainer_branches AS trainer_branch
  JOIN public.branches AS branch ON branch.branch_id = trainer_branch.branch_id
), differences AS (
  (SELECT * FROM expected_links EXCEPT SELECT * FROM actual_links)
  UNION ALL
  (SELECT * FROM actual_links EXCEPT SELECT * FROM expected_links)
)
SELECT * FROM differences ORDER BY trainer_id, branch_name;

-- Every non-null class trainer must be assigned to that class's branch;
-- expected result is 0 rows.
SELECT gym_class.class_id, gym_class.trainer_id, branch.branch_name
FROM public.classes AS gym_class
JOIN public.class_details AS details ON details.class_id = gym_class.class_id
JOIN public.branches AS branch ON branch.branch_id = details.branch_id
WHERE gym_class.trainer_id IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM public.trainer_branches AS trainer_branch
    WHERE trainer_branch.trainer_id = gym_class.trainer_id
      AND trainer_branch.branch_id = details.branch_id
  );

-- 4) Core-table counts compared with the read-only audit snapshot immediately
-- before this preparation (users 8, members 6, trainers 4, classes 11,
-- bookings 6, payments 5, notifications 13). Differences require review.
SELECT 'users' AS table_name, count(*) AS actual_rows, 8 AS audited_before_rows FROM public.users
UNION ALL SELECT 'members', count(*), 6 FROM public.members
UNION ALL SELECT 'trainers', count(*), 4 FROM public.trainers
UNION ALL SELECT 'classes', count(*), 11 FROM public.classes
UNION ALL SELECT 'bookings', count(*), 6 FROM public.bookings
UNION ALL SELECT 'payments', count(*), 5 FROM public.payments
UNION ALL SELECT 'notifications', count(*), 13 FROM public.notifications
ORDER BY table_name;

-- 5) Week 14's initial snapshots must keep unknown historical times NULL.
-- Immediately after migration, initial_event_count should equal booking_count,
-- null_timestamp_count should equal initial_event_count, and status_mismatches
-- should be 0. Later real events have non-initial event keys and timestamps.
SELECT
  (SELECT count(*) FROM public.bookings) AS booking_count,
  count(*) AS initial_event_count,
  count(*) FILTER (WHERE occurred_at IS NULL) AS null_timestamp_count,
  count(*) FILTER (WHERE occurred_at IS NOT NULL) AS invented_timestamp_count,
  count(*) FILTER (WHERE NOT EXISTS (
    SELECT 1 FROM public.bookings AS booking
    WHERE booking.booking_id::text = substring(event.event_key from 9)
      AND lower(trim(booking.booking_status)) = event.status
  )) AS status_mismatches
FROM public.booking_events AS event
WHERE event.event_key LIKE 'initial-%';
