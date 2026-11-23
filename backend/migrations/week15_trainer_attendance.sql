-- Week 15 additive Trainer account and class attendance migration.
-- PREPARED ONLY. Do not run until the live target schema has been verified
-- and this migration has been approved. Run on the intended Supabase project
-- in a transaction. It refuses existing added columns/tables; the only
-- existing constraint it replaces is users_role_check, so Trainer can be a
-- valid role without changing current user rows.

BEGIN;

DO $$
DECLARE
  required_column RECORD;
  required_key RECORD;
  required_relationship RECORD;
  existing_role_check TEXT;
  target_table TEXT;
BEGIN
  FOR required_column IN
    SELECT * FROM (VALUES
      ('users', 'user_id', 'integer'),
      ('users', 'role', 'character varying'),
      ('members', 'member_id', 'integer'),
      ('trainers', 'trainer_id', 'integer'),
      ('trainers', 'full_name', 'character varying'),
      ('classes', 'class_id', 'integer'),
      ('classes', 'trainer_id', 'integer'),
      ('classes', 'start_time', 'timestamp without time zone'),
      ('classes', 'end_time', 'timestamp without time zone'),
      ('class_details', 'class_id', 'integer'),
      ('class_details', 'branch_id', 'integer'),
      ('branches', 'branch_id', 'integer'),
      ('trainer_branches', 'trainer_id', 'integer'),
      ('trainer_branches', 'branch_id', 'integer'),
      ('bookings', 'booking_id', 'integer'),
      ('bookings', 'member_id', 'integer'),
      ('bookings', 'class_id', 'integer'),
      ('bookings', 'booking_status', 'character varying')
    ) AS required(table_name, column_name, data_type)
  LOOP
    IF NOT EXISTS (
      SELECT 1
      FROM information_schema.columns AS actual
      WHERE actual.table_schema = 'public'
        AND actual.table_name = required_column.table_name
        AND actual.column_name = required_column.column_name
        AND actual.data_type = required_column.data_type
    ) THEN
      RAISE EXCEPTION 'Week 15 stopped: expected public.%.% with type % was not found.',
        required_column.table_name, required_column.column_name, required_column.data_type;
    END IF;
  END LOOP;

  FOR required_relationship IN
    SELECT * FROM (VALUES
      ('classes', 'trainer_id', 'trainers', 'trainer_id'),
      ('class_details', 'class_id', 'classes', 'class_id'),
      ('class_details', 'branch_id', 'branches', 'branch_id'),
      ('trainer_branches', 'trainer_id', 'trainers', 'trainer_id'),
      ('trainer_branches', 'branch_id', 'branches', 'branch_id'),
      ('bookings', 'member_id', 'members', 'member_id'),
      ('bookings', 'class_id', 'classes', 'class_id')
    ) AS required(table_name, column_name, referenced_table, referenced_column)
  LOOP
    IF NOT EXISTS (
      SELECT 1
      FROM pg_constraint AS fk
      JOIN pg_class AS source_table
        ON source_table.oid = fk.conrelid
      JOIN pg_namespace AS source_schema
        ON source_schema.oid = source_table.relnamespace
      JOIN pg_attribute AS source_column
        ON source_column.attrelid = fk.conrelid
       AND source_column.attnum = fk.conkey[1]
       AND NOT source_column.attisdropped
      JOIN pg_class AS target_table
        ON target_table.oid = fk.confrelid
      JOIN pg_namespace AS target_schema
        ON target_schema.oid = target_table.relnamespace
      JOIN pg_attribute AS target_column
        ON target_column.attrelid = fk.confrelid
       AND target_column.attnum = fk.confkey[1]
       AND NOT target_column.attisdropped
      WHERE fk.contype = 'f'
        AND fk.convalidated
        AND cardinality(fk.conkey) = 1
        AND cardinality(fk.confkey) = 1
        AND source_schema.nspname::text = 'public'
        AND source_table.relname::text = required_relationship.table_name
        AND source_column.attname::text = required_relationship.column_name
        AND target_schema.nspname::text = 'public'
        AND target_table.relname::text = required_relationship.referenced_table
        AND target_column.attname::text = required_relationship.referenced_column
    ) THEN
      RAISE EXCEPTION 'Week 15 stopped: expected foreign key public.%.% -> public.%.% was not found.',
        required_relationship.table_name, required_relationship.column_name,
        required_relationship.referenced_table, required_relationship.referenced_column;
    END IF;
  END LOOP;

  -- The new foreign keys must reference the intended primary keys, not merely
  -- similarly named columns with a different constraint shape.
  FOR required_key IN
    SELECT * FROM (VALUES
      ('users', 'user_id'),
      ('members', 'member_id'),
      ('trainers', 'trainer_id'),
      ('classes', 'class_id'),
      ('bookings', 'booking_id')
    ) AS required(table_name, column_name)
  LOOP
    IF NOT EXISTS (
      SELECT 1
      FROM information_schema.table_constraints AS tc
      JOIN information_schema.key_column_usage AS kcu
        ON kcu.constraint_schema = tc.constraint_schema
       AND kcu.constraint_name = tc.constraint_name
       AND kcu.table_schema = tc.table_schema
       AND kcu.table_name = tc.table_name
      WHERE tc.table_schema = 'public'
        AND tc.table_name = required_key.table_name
        AND tc.constraint_type = 'PRIMARY KEY'
        AND kcu.ordinal_position = 1
        AND kcu.column_name = required_key.column_name
        AND (
          SELECT count(*)
          FROM information_schema.key_column_usage AS all_pk_columns
          WHERE all_pk_columns.constraint_schema = tc.constraint_schema
            AND all_pk_columns.constraint_name = tc.constraint_name
            AND all_pk_columns.table_schema = tc.table_schema
            AND all_pk_columns.table_name = tc.table_name
        ) = 1
    ) THEN
      RAISE EXCEPTION 'Week 15 stopped: public.%.% is not the expected primary key.',
        required_key.table_name, required_key.column_name;
    END IF;
  END LOOP;

  IF EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'users' AND column_name = 'trainer_id'
  ) THEN
    RAISE EXCEPTION 'Week 15 stopped: public.users.trainer_id already exists; inspect it first.';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'users'
      AND column_name = 'role'
      AND is_nullable = 'NO'
      AND (character_maximum_length IS NULL OR character_maximum_length >= 7)
  ) THEN
    RAISE EXCEPTION 'Week 15 stopped: public.users.role must be NOT NULL and able to store the Trainer role.';
  END IF;

  SELECT pg_get_constraintdef(oid)
    INTO existing_role_check
  FROM pg_constraint
  WHERE conrelid = 'public.users'::regclass
    AND conname = 'users_role_check'
    AND contype = 'c';

  IF existing_role_check IS NULL
     OR position('member' IN existing_role_check) = 0
     OR position('staff' IN existing_role_check) = 0
     OR position('admin' IN existing_role_check) = 0 THEN
    RAISE EXCEPTION 'Week 15 stopped: the existing users_role_check does not match the reviewed roles.';
  END IF;

  IF EXISTS (
    SELECT 1 FROM public.users
    WHERE role IS NULL OR role NOT IN ('member', 'staff', 'admin')
  ) THEN
    RAISE EXCEPTION 'Week 15 stopped: users contains a role outside the reviewed current role set.';
  END IF;

  FOREACH target_table IN ARRAY ARRAY['class_checkin_codes', 'class_attendance'] LOOP
    IF to_regclass('public.' || target_table) IS NOT NULL THEN
      RAISE EXCEPTION 'Week 15 stopped: public.% already exists; inspect it instead of replacing it.', target_table;
    END IF;
  END LOOP;
END $$;

-- Explicit, nullable account-to-trainer link. It is never populated by email
-- matching; an Admin must select a specific trainers.trainer_id.
ALTER TABLE public.users ADD COLUMN trainer_id INTEGER;
ALTER TABLE public.users
  ADD CONSTRAINT users_trainer_id_fkey
  FOREIGN KEY (trainer_id) REFERENCES public.trainers(trainer_id) ON DELETE RESTRICT;
ALTER TABLE public.users
  ADD CONSTRAINT users_trainer_id_key UNIQUE (trainer_id);

-- The existing role CHECK must be replaced so PostgreSQL accepts Trainer.
-- Existing user role values remain unchanged.
ALTER TABLE public.users DROP CONSTRAINT users_role_check;
ALTER TABLE public.users
  ADD CONSTRAINT users_role_check
  CHECK (role IN ('member', 'trainer', 'staff', 'admin'));
ALTER TABLE public.users
  ADD CONSTRAINT users_trainer_role_link_check
  CHECK (
    (role = 'trainer' AND trainer_id IS NOT NULL)
    OR (role <> 'trainer' AND trainer_id IS NULL)
  );

-- Each row represents one class session. The six-digit value is only returned
-- by the protected Trainer/Staff/Admin endpoint during its short check-in window.
CREATE TABLE public.class_checkin_codes (
  class_id INTEGER PRIMARY KEY
    REFERENCES public.classes(class_id) ON DELETE CASCADE,
  code VARCHAR(6) NOT NULL
    CONSTRAINT class_checkin_codes_code_length_check CHECK (code ~ '^[0-9]{6}$'),
  generated_by_user_id INTEGER
    REFERENCES public.users(user_id) ON DELETE SET NULL,
  generated_at TIMESTAMP WITH TIME ZONE NOT NULL
);

-- A row is created only after a member has a confirmed booking and attempts
-- check-in. No-show is derived after classes.end_time; it is not fabricated
-- or written into the bookings/payment statuses.
CREATE TABLE public.class_attendance (
  booking_id INTEGER PRIMARY KEY
    REFERENCES public.bookings(booking_id) ON DELETE CASCADE,
  status VARCHAR(20) NOT NULL DEFAULT 'not_checked_in'
    CONSTRAINT class_attendance_status_check
    CHECK (status IN ('not_checked_in', 'attended')),
  failed_attempts INTEGER NOT NULL DEFAULT 0
    CONSTRAINT class_attendance_attempts_check CHECK (failed_attempts BETWEEN 0 AND 5),
  locked_until TIMESTAMP WITH TIME ZONE,
  checked_in_at TIMESTAMP WITH TIME ZONE,
  updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT class_attendance_checkin_time_check CHECK (
    (status = 'attended' AND checked_in_at IS NOT NULL)
    OR (status = 'not_checked_in' AND checked_in_at IS NULL)
  )
);
CREATE INDEX class_attendance_locked_until_idx
  ON public.class_attendance (locked_until);

COMMIT;
